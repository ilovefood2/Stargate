/* No GPU and no user material. Test the real native H3 conditioning layout,
 * file loader, resizer and color guard on small deterministic tensors. */
#include <assert.h>
#define main chain_cli
#include "../chain.c"
#undef main

int main(int argc,char **argv){
    assert(argc==3);
    char err[512]={0};
    h3_temporal_shape src=h3_temporal(90),dst=h3_temporal(141);
    float video[24*27*64],audio[64*150];
    for(int i=0;i<24*27*64;i++) video[i]=(i/64)%27;
    for(int i=0;i<64*150;i++) audio[i]=i%150;
    assert(h3_latent_file_write(argv[1],video,src.video_t,8,8,audio,src.audio_t,90,err,sizeof err));
    h3_params p=H3_PARAMS_DEFAULT;
    p.continue_latent_path=p.suffix_latent_path=argv[1];
    p.continue_frames=39;p.suffix_frames=22;
    h3_continuation front,back;
    assert(h3_continuation_plan(&p,0,8,8,dst,&front,err,sizeof err));
    assert(h3_continuation_plan(&p,1,8,8,dst,&back,err,sizeof err));
    assert(front.steps==12 && back.steps==7 && front.keyframes[0]==0 &&
           back.keyframes[0]==119 && back.keyframes[6]==137);
    assert(front.audio_t==65 && back.audio_t==37 && fabs(back.audio_start-119*5./3)<1e-5);
    float *v=NULL,*a=NULL;
    size_t nv=0,na=0;
    assert(h3_continuation_rows(&p,&front,&v,&nv,&a,&na,err,sizeof err));
    assert(v[0]==15 && a[0]==85 && a[na-1]==149);
    size_t pv=nv,pa=na;
    assert(h3_continuation_rows(&p,&back,&v,&nv,&a,&na,err,sizeof err));
    assert(v[pv]==0 && v[nv-1]==6 && a[pa]==0 && a[na-1]==36);
    int keys[19];
    memcpy(keys,front.keyframes,12*sizeof(int));
    memcpy(keys+12,back.keyframes,7*sizeof(int));
    h3_layout_spec spec={4,dst.video_t,8,8,dst.audio_t,141,keys,19,NULL,0,65,
                         front.audio_start,37,back.audio_start};
    h3_layout layout={0};
    assert(h3_layout_build(&spec,&layout,err,sizeof err));
    assert(layout.audio_cond_rows*32==na && layout.img_cond_rows*96==nv);
    h3_layout_free(&layout);
    free(v);free(a);
    p.suffix_frames=56;
    assert(!h3_continuation_plan(&p,1,8,8,src,&back,err,sizeof err));
    p.forced_audio_path="external";
    assert(h3_continuation_plan(&p,1,8,8,dst,&back,err,sizeof err) && back.audio_t==0);
    char *args[]={"chain","resize",argv[1],argv[2],"192","160",NULL};
    assert(!chain_cli(6,args));
    Clip clip={0};
    assert(open_clip(argv[2],&clip));
    assert(clip.w==12 && clip.h==10 && clip.t==27 && clip.n==90);
    assert(clip.v[120*15]==15 && clip.audio[149]==149);
    munmap(clip.map,clip.bytes);
    Stream s={.guard=1};
    float f[16*16*3];
    unsigned char u[16*16*3];
    for(int i=0;i<16*16*3;i++) f[i]=.4f;
    stabilize(&s,f,u,16,16);s.done++;
    for(int i=0;i<16*16*3;i++) f[i]=.44f;
    for(int j=0;j<20;j++){stabilize(&s,f,u,16,16);s.done++;}
    assert(u[0]<112 && u[0]>102);
    for(int i=0;i<16*16*3;i++) f[i]=.8f;
    stabilize(&s,f,u,16,16);
    assert(u[0]==204);
    puts("Native H3LT boundaries, AV layout, resize, drift and cut reset passed");
    return 0;
}
