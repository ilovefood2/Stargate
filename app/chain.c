/* Standalone, post-sampling H3LT tools. No transformer or text encoder loaded.
 * Files are produced by the local worker only. Video is mapped read-only, the
 * VAE keeps its native 17-frame rolling blend across all window boundaries. */
#include "h3_private.h"
#include <sys/mman.h>
#include <fcntl.h>
#include <unistd.h>
#include <signal.h>
#include <spawn.h>
#include <sys/wait.h>
#include <errno.h>
#include <crt_externs.h>

typedef struct {
    int t,h,w,a,n;
    size_t bytes;
    void *map;
    const float *v, *audio;
} Clip;

static volatile sig_atomic_t cancelled;
static void stop(int sig) { (void)sig; cancelled=1; }
static int open_clip(const char *path, Clip *x) {
    int fd=open(path,O_RDONLY|O_NOFOLLOW);
    if(fd<0) return 0;
    int32_t hdr[9];
    struct stat st;
    int ok=!fstat(fd,&st) && S_ISREG(st.st_mode) && read(fd,hdr,sizeof hdr)==sizeof hdr;
    if(ok) {
        x->t=hdr[3]; x->h=hdr[4]; x->w=hdr[5]; x->a=hdr[7]; x->n=hdr[8];
        ok=hdr[0]==0x544c3348 && hdr[1]==1 && hdr[2]==24 && hdr[6]==32 &&
           x->h>=8 && x->h<=128 && x->w>=8 && x->w<=128 && x->h*x->w<=4032 &&
           !(x->h%2 || x->w%2) && x->n>=22 && x->n<=14421 &&
           (x->n-5)%17==0 && x->t==h3_video_latent_t(x->n) && x->a==(x->n*5+1)/3;
    }
    if(ok) {
        size_t count=(size_t)x->t*x->h*x->w*24;
        x->bytes=sizeof hdr+(count+64*x->a)*sizeof(float);
        ok=st.st_size==(off_t)x->bytes;
        if(ok) {
            x->map=mmap(NULL,x->bytes,PROT_READ,MAP_PRIVATE,fd,0);
            ok=x->map!=MAP_FAILED;
            if(ok) {x->v=(const float *)x->map+9; x->audio=x->v+count;}
        }
    }
    close(fd);
    return ok;
}

/* Bound BigVGAN's working set to 14.4 seconds. Both sides see 1.2 s
 * of the same global audio context. Drop the guard samples after decoding. */
static float *sound(const Clip *x,const char *weights,int samples,char *err,size_t size) {
    enum {STEP=480, GUARD=48};
    float *pcm=calloc((size_t)2*samples,sizeof(float));
    float *part=malloc(64*(STEP+GUARD*2)*sizeof(float));
    if(!pcm || !part) goto fail;
    for(int i=0; i<x->a && i*800<samples; i+=STEP) {
        if(cancelled) goto fail;
        int lo=i>GUARD ? i-GUARD : 0;
        int hi=i+STEP+GUARD<x->a ? i+STEP+GUARD : x->a;
        int count=hi-lo;
        for(int c=0;c<64;c++) memcpy(part+c*count,x->audio+c*x->a+lo,count*sizeof(float));
        h3_audio_waveform out={0};
        void *pool=h3_autorelease_push();
        int ok=h3_audio_vae_decode(weights,"h3_shaders.metal",part,count,NULL,NULL,&out,err,size);
        h3_autorelease_pop(pool);
        if(!ok) {h3_audio_waveform_free(&out);goto fail;}
        if(out.channels!=2 || out.samples!=count*800 || out.sample_rate!=32000) {
            h3_audio_waveform_free(&out); goto fail;
        }
        int end=(i+STEP<hi ? i+STEP : hi)*800;
        if(end>samples) end=samples;
        for(int c=0;c<2;c++) memcpy(pcm+c*samples+i*800,
            out.pcm+c*out.samples+(i-lo)*800,(end-i*800)*sizeof(float));
        h3_audio_waveform_free(&out);
        printf("PROGRESS 连续音频 %d/%d\n",end,samples);
    }
    free(part);
    return pcm;
fail:
    free(pcm);free(part);
    return NULL;
}

typedef struct {
    FILE *writer;
    int frames,done,guard;
    float anchor[3],prior[3],bias[3],texture,boost;
    float grid[16*12];
    int moving;
} Stream;

/* Estimate color drift and high-frequency detail on a sparse RGB grid.
 * Let a large scene change reset the running reference. */
static void stabilize(Stream *s,const float *p,unsigned char *dst,int h,int w) {
    float mean[3]={0},detail=0; int n=0;
    for(int y=2;y<h-2;y+=6) for(int x=2;x<w-2;x+=6) {
        const float *q=p+(y*w+x)*3;
        for(int c=0;c<3;c++) mean[c]+=q[c];
        detail+=fabsf(q[1]-(q[-2]+q[4]+q[1-3*w]+q[1+3*w])*.25f);
        n++;
    }
    float change=0,drift=0;
    for(int c=0;c<3;c++){
        mean[c]/=n;
        change+=fabsf(mean[c]-s->prior[c]);
        drift+=fabsf(mean[c]-s->anchor[c]);
        s->prior[c]=mean[c];
    }
    detail/=n;
    // Estimate composition changes separately from average color.
    float motion=0;
    for(int i=0;i<16*12;i++) {
        int x=(2*(i%16)+1)*w/32,y=(2*(i/16)+1)*h/24;
        const float *px=p+3*(y*w+x);
        float luma=.2126f*px[0]+.7152f*px[1]+.0722f*px[2];
        motion+=fabsf(luma-s->grid[i]);
        s->grid[i]=luma;
    }
    motion/=16*12;
    int moving=motion>(s->guard==2?.14f:.085f);
    int reset=!s->done || change>.17f || motion>.23f || (!moving && s->moving>=4) ||
              drift>(s->guard==2?.57f:.34f);
    s->moving=moving ? s->moving+1 : 0;
    if(reset) {
        if(s->done) printf("STAGE 换景 · 第 %d 帧更新光色参考\n",s->done+1);
        memcpy(s->anchor,mean,sizeof mean);s->texture=detail;
        memset(s->bias,0,sizeof s->bias);s->boost=0;
    }
    float adapt=s->guard==2?.001f:.006f;
    for(int c=0;c<3;c++) {
        float d=s->anchor[c]-mean[c];
        float target=moving ? 0 : fmaxf(-.035f,fminf(.035f,d*.45f));
        s->bias[c]+=.1f*(target-s->bias[c]);
        s->anchor[c]-=adapt*d;
    }
    float target=!moving && detail>.002f ? fmaxf(0,fminf(.16f,.4f*(s->texture/detail-1))) : 0;
    s->boost+=.08f*(target-s->boost);
    s->texture+=adapt*(detail-s->texture);
    for(int y=0;y<h;y++) for(int x=0;x<w;x++) {
        int i=3*(y*w+x);
        float hi=0;
        if(x && y && x<w-1 && y<h-1)
            hi=s->boost*(p[i+1]-.25f*(p[i-2]+p[i+4]+p[i+1-3*w]+p[i+1+3*w]));
        for(int c=0;c<3;c++) dst[i+c]=(unsigned char)lrintf(255*fmaxf(0,fminf(1,p[i+c]+s->bias[c]+hi)));
    }
}

static int write_chunk(void *opaque,const float *rgb,int count,int h,int w,char *err,size_t size) {
    Stream *s=opaque;
    if(cancelled) return 0;
    if(count>s->frames-s->done) count=s->frames-s->done;
    if(count<=0) return 1;
    size_t stride=(size_t)h*w*3;
    unsigned char *buf=s->guard ? malloc(stride*count) : h3_rgb_f32_to_u8(rgb,stride*count);
    if(!buf) return 0;
    for(int i=0;i<count;i++) {
        if(s->guard) stabilize(s,rgb+i*stride,buf+i*stride,h,w);
        s->done++;
    }
    int ok=fwrite(buf,stride,count,s->writer)==(size_t)count;
    if(!ok) snprintf(err,size,"cannot send decoded frames to ffmpeg");
    free(buf);
    printf("PROGRESS 连续画面 %d/%d\n",s->done,s->frames);
    return ok;
}

/* Use the same ffmpeg encoder as the existing export path. Stream RGB to
 * stdin rather than keeping a video-sized temporary file on the internal SSD. */
static FILE *start_encoder(char *output,int w,int h,char *audio,pid_t *pid) {
    char dims[40];
    snprintf(dims,sizeof dims,"%dx%d",w,h);
    char *argv[]={"ffmpeg","-v","error","-nostdin","-n","-f","rawvideo",
        "-pixel_format","rgb24","-video_size",dims,"-framerate","24","-i","pipe:0",
        "-f","f32le","-ar","32000","-ac","2","-i",audio,"-map","0:v","-map","1:a",
        "-threads","3","-c:v","libx264","-preset","fast","-crf","13",
        "-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",
        "-metadata","description=AI-generated with MiniMax H3","-metadata","comment=Stargate · MiniMax H3",
        output,NULL};
    int fds[2];
    if(pipe(fds)) return NULL;
    posix_spawn_file_actions_t actions;
    if(posix_spawn_file_actions_init(&actions)) { close(fds[0]);close(fds[1]);return NULL; }
    int failed=posix_spawn_file_actions_adddup2(&actions,fds[0],STDIN_FILENO) ||
        posix_spawn_file_actions_addclose(&actions,fds[0]) ||
        posix_spawn_file_actions_addclose(&actions,fds[1]) ||
        posix_spawnp(pid,argv[0],&actions,NULL,argv,*_NSGetEnviron());
    posix_spawn_file_actions_destroy(&actions);
    close(fds[0]);
    if(failed){close(fds[1]);return NULL;}
    FILE *stream=fdopen(fds[1],"wb");
    if(!stream)close(fds[1]);
    return stream;
}

static int decode(Clip *x,char **args,char *err,size_t size) {
    int frames=atoi(args[6]),guard=atoi(args[7]);
    if(frames<1 || frames>x->n || guard<0 || guard>2 || chdir(args[8])) return 0;
    int samples=(frames*4000+1)/3;
    float *pcm=sound(x,args[4],samples,err,size);
    if(!pcm) return 0;
    char path[PATH_MAX];
    if(snprintf(path,sizeof path,"%s-XXXXXX",args[2])>=(int)sizeof path){free(pcm);return 0;}
    int fd=mkstemp(path);
    FILE *audio=fd>=0 ? fdopen(fd,"wb") : NULL;
    if(!audio){
        if(fd>=0){close(fd);unlink(path);}
        free(pcm);return 0;
    }
    float block[4096*2];
    int ok=1;
    for(int i=0;ok && i<samples;i+=4096){
        int count=samples-i<4096?samples-i:4096;
        for(int j=0;j<count;j++){
            block[2*j]=pcm[i+j];block[2*j+1]=pcm[samples+i+j];
        }
        ok=fwrite(block,2*sizeof(float),count,audio)==(size_t)count;
    }
    free(pcm);
    if(fclose(audio) || !ok || cancelled){unlink(path);return 0;}
    h3_video_vae_set_cancel(&cancelled);
    h3_video_vae_decoder *vae=h3_video_vae_decoder_load(args[3],"h3_shaders.metal",x->h,x->w,NULL,NULL,err,size);
    Stream s={.frames=frames,.guard=guard};
    pid_t child=-1;
    if(vae) s.writer=start_encoder(args[5],x->w*16,x->h*16,path,&child);
    ok=s.writer && h3_video_vae_decoder_decode_streamed(vae,x->v,x->t,write_chunk,&s,NULL,err,size);
    if(s.writer && fclose(s.writer)) ok=0;
    h3_video_vae_decoder_free(vae);
    if(child>0){
        if(!ok || cancelled)kill(child,SIGTERM);
        int status=0;
        pid_t waited;
        do {waited=waitpid(child,&status,0);} while(waited<0 && errno==EINTR);
        if(waited!=child || !WIFEXITED(status) || WEXITSTATUS(status)!=0) ok=0;
    }
    unlink(path);
    return ok && s.done==frames;
}

int main(int argc,char **argv) {
    setvbuf(stdout,NULL,_IOLBF,0);
    signal(SIGTERM,stop); signal(SIGINT,stop); signal(SIGPIPE,SIG_IGN);
    Clip x={0};
    char err[1024]={0};
    if(argc<3 || !open_clip(argv[2],&x)) {fprintf(stderr,"无效的 H3LT 音画文件\n");return 1;}
    int ok=0;
    if(argc==9 && !strcmp(argv[1],"decode")) ok=decode(&x,argv,err,sizeof err);
    else if(argc==6 && !strcmp(argv[1],"resize") && x.n<=362) {
        int w=atoi(argv[4]),h=atoi(argv[5]);
        if(w>=128 && h>=128 && w<=2048 && h<=2048 && w*h<=H3_MAX_PIXELS && !(w%32 || h%32)) {
            w/=16;h/=16;
            float *out=malloc((size_t)24*x.t*h*w*sizeof(float));
            ok=out && h3_refmod_trilinear(x.v,24,x.t,x.h,x.w,x.t,h,w,out) &&
               h3_latent_file_write(argv[3],out,x.t,h,w,x.audio,x.a,x.n,err,sizeof err);
            free(out);
        }
    }
    munmap(x.map,x.bytes);
    if(!ok) fprintf(stderr,"%s\n",*err?err:"连续解码或缩放失败");
    return ok && !cancelled ? 0 : 1;
}
