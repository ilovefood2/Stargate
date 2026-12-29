/* Dedicated, single-job process. Do not link the Metal engine into the UI. */
#include "h3.h"
#include "metal_policy.h"
#include <time.h>
#include "h3_refmod.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#include <unistd.h>
#include <CoreGraphics/CoreGraphics.h>
#include <ImageIO/ImageIO.h>
#include <limits.h>

static double seconds_now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}
static volatile int stopped;
static void cancel(int sig) { (void)sig; stopped = 1; }
static int progress(const char *phase, int done, int total, void *unused) {
    (void)unused;
    /* This worker uses the default one-step GPU submission window. Both
     * boundary callbacks can repeat, including the final denoise report. */
    static double first, last;
    static int measured;
    if (total > 0 && (!strcmp(phase, "denoise") || !strcmp(phase, "denoise enqueue"))) {
        double now = seconds_now();
        if (!done && !first) first = last = now;
        if (first && done > measured) {
            printf("TIMING 采样 %d/%d · 本步 %.2f s · 累计 %.2f s · 平均 %.2f s/步\n",
                   done,total,now-last,now-first,(now-first)/done);
            measured = done;
            last = now;
        }
    }
    printf("PROGRESS %s %d/%d\n", phase, done, total);
    return stopped;
}
static int integer(const char *key, int fallback) {
    const char *value = getenv(key);
    return value ? atoi(value) : fallback;
}
// Only expose complete, intermediate frames. The server owns the path.
static int send_preview(const h3_frame *f, void *opaque) {
    const char *path = opaque;
    if (f->denoise_step < 0 || stopped || !f->rgb || !path) return stopped;
    char tmp[PATH_MAX];
    if (snprintf(tmp,sizeof tmp,"%s.part",path)>=(int)sizeof tmp) return stopped;
    CGColorSpaceRef cs=CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGDataProviderRef provider=CGDataProviderCreateWithData(NULL,f->rgb,(size_t)f->stride*f->height,NULL);
    CGImageRef image=cs&&provider ? CGImageCreate(f->width,f->height,8,24,f->stride,cs,
        kCGImageAlphaNone,provider,NULL,false,kCGRenderingIntentDefault):NULL;
    CFURLRef file=CFURLCreateFromFileSystemRepresentation(NULL,(const UInt8*)tmp,strlen(tmp),false);
    CGImageDestinationRef sink=file?CGImageDestinationCreateWithURL(file,CFSTR("public.jpeg"),1,NULL):NULL;
    if (image && sink) {
        CGImageDestinationAddImage(sink,image,NULL);
        if (CGImageDestinationFinalize(sink)) rename(tmp,path);
    }
    if(sink) CFRelease(sink);
    if(file) CFRelease(file);
    if(image) CGImageRelease(image);
    if(provider) CGDataProviderRelease(provider);
    if(cs) CGColorSpaceRelease(cs);
    return stopped;
}
static int inspect(const char *path) {
    h3_lora_info info = {0};
    char reason[512] = {0};
    if (!h3_lora_inspect(path, &info, reason, sizeof reason) || info.projections < 1) {
        fprintf(stderr,"LoRA 无可用层 %s\n",reason);
        return 1;
    }
    printf("LoRA %s · %d blocks · %d projections · %d ignored · rank %d-%d\n",
           info.format, info.blocks, info.projections, info.unsupported, info.rank_min, info.rank_max);
    return 0;
}
/* Header checks run offline, without initializing a transformer or GPU. */
static int describe_refmod(const char *path) {
    h3_refmod_info info = {0};
    char error[512]={0};
    if (!h3_refmod_inspect(path,&info,error,sizeof error)) {
        fprintf(stderr,"%s\n",error);
        return 1;
    }
    for(size_t i=0;i<info.member_count;i++) {
        h3_refmod_member *m=&info.members[i];
        if (!m->supported) continue;
        printf("%d %d %d %zu ",info.bundle?(int)i:-1,m->kind,m->mode,m->tokens);
        /* Encode metadata as hex so arbitrary names cannot start new lines. */
        for(const unsigned char *s=(const unsigned char *)m->name; *s; ++s)
            printf("%02x",(unsigned int)*s);
        putchar('\n');
    }
    h3_refmod_info_free(&info);
    return 0;
}

static int extract_refmod(int argc,char **argv) {
    if (argc<13 || argc>12+H3_REFMOD_MAX_STACK) return 2;
    signal(SIGTERM,cancel);
    signal(SIGINT,cancel);
    const char *shaders=getenv("STARGATE_RENDER_SHADERS");
    if(shaders && chdir(shaders)) {perror("着色器目录");return 1;}
    h3_refmod_extract_params p={0};
    p.model_dir=argv[2];
    p.output_path=argv[3];
    p.name=argv[4];
    p.kind=(h3_refmod_kind)atoi(argv[5]);
    p.mode=atoi(argv[6]);
    p.resolution_cap=atoi(argv[7]);
    p.latent_frames=atoi(argv[8]);
    p.pool_long_edge=atoi(argv[9]);
    p.optimize_steps=atoi(argv[10]);
    p.max_seconds=atoi(argv[11]);
    p.source_path=argv[12];
    if(argc>13) {
        p.image_paths=(const char *const *)(argv+12);
        p.image_count=(size_t)(argc-12);
    }
    p.cancel_requested=&stopped;
    char error[512]={0};
    if (!h3_refmod_extract(&p,progress,NULL,error,sizeof error)) {
        fprintf(stderr,"%s\n",error);
        return 1;
    }
    return 0;
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc==3 && !strcmp(argv[1],"refmod-info")) return describe_refmod(argv[2]);
    if (argc>1 && !strcmp(argv[1],"extract-refmod")) return extract_refmod(argc,argv);
    if (argc==3 && !strcmp(argv[1],"inspect")) return inspect(argv[2]);
    /* Header inspection only. This must not initialize Metal or load weights. */
    if (argc==3 && !strcmp(argv[1],"describe")) {
        h3_gguf_info f={0};
        char error[512]={0};
        if (!h3_gguf_inspect(argv[2],&f,error,sizeof error)) {
            fprintf(stderr,"%s\n",error);
            return 1;
        }
        printf("{\"dit\":%d,\"encoder\":%d,\"image\":%d,\"both\":%d,"
               "\"blocks\":%d,\"flash\":%d,\"layers\":%d,\"vision\":%d}\n",
               f.role==H3_GGUF_DIT,f.role==H3_GGUF_TEXT_ENCODER,f.still_image,
               f.both_transformers,f.dit_blocks,f.hyperflow,f.text_layers,f.has_vision);
        return 0;
    }
    if (argc==3 && (!strcmp(argv[1],"fl") || !strcmp(argv[1],"ref") || !strcmp(argv[1],"info"))) {
        h3_gguf_info file={0};
        char err[512]={0};
        if (!h3_gguf_inspect(argv[2],&file,err,sizeof err)) {
            fprintf(stderr,"无法识别模型 %s\n",err);return 1;
        }
        printf("%s · %s · %d blocks · %d text layers · vision %d\n",
               file.hyperflow?"HyperFlow":"H3",file.main_type,file.dit_blocks,file.text_layers,file.has_vision);
        if (!strcmp(argv[1],"info")) return 0;
        if (file.hyperflow && file.dit_blocks==(!strcmp(argv[1],"ref")?49:47)) return 0;
        fprintf(stderr,"文件与所选 HyperFlow 模型类型不匹配。\n");
        return 1;
    }
    if (argc<5 || argc>14 || (strcmp(argv[1],"plan") && strcmp(argv[1],"render"))) {
        fprintf(stderr,"Usage: renderer plan|render models output prompt [images...]\n");
        return 2;
    }
    signal(SIGTERM,cancel);
    signal(SIGINT,cancel);
    puts("STAGE 读取模型索引与 Metal 设备");
    h3_ctx *ctx = h3_load_dir(argv[2]);
    if (!ctx) { fprintf(stderr,"模型或 Metal 初始化失败：%s\n", h3_last_error(NULL)); return 1; }
    const h3_device_info *gpu = h3_device(ctx);
    if (gpu) printf("Metal · %s\n",gpu->name);
    h3_params p = H3_PARAMS_DEFAULT;
    p.output_path = argv[3];
    p.width = integer("STARGATE_RENDER_WIDTH",672);
    p.height = integer("STARGATE_RENDER_HEIGHT",384);
    p.frames = integer("STARGATE_RENDER_FRAMES",5);
    p.steps = integer("STARGATE_RENDER_STEPS",4);
    p.seed = (uint64_t)integer("STARGATE_RENDER_SEED",42);
    p.ssd_streaming = 1;
    const char *reuse = getenv("STARGATE_RENDER_REUSE");
    if (reuse && strcmp(reuse, "denoise")==0) p.denoise_reuse=2;
    if (reuse && strcmp(reuse, "core")==0) p.core_reuse=4;
    p.on_progress = progress;
    p.cancel_requested = &stopped;
    const char *preview = getenv("STARGATE_RENDER_PREVIEW");
    if(preview) {
        p.preview_denoise=1;
        p.on_frame=send_preview;
        p.callback_opaque=(void *)preview;
    }
    p.first_frame = getenv("STARGATE_RENDER_FIRST");
    p.last_frame = getenv("STARGATE_RENDER_LAST");
    p.forced_audio_path = getenv("STARGATE_RENDER_AUDIO");
    p.continue_latent_path = getenv("STARGATE_RENDER_CONTINUE_LATENT");
    p.continue_frames = integer("STARGATE_RENDER_OVERLAP", 5);
    p.save_latent_path = getenv("STARGATE_RENDER_SAVE_LATENT");
    if (integer("STARGATE_RENDER_FULL_REF", 0))
        p.reference_image_size = H3_REFERENCE_IMAGE_MAX;
    h3_reference refs[16] = {0};
    for (int i=5;i<argc;i++) {
        char key[64];
        snprintf(key,sizeof key,"STARGATE_RENDER_PROMPT_ONLY%d",i-5);
        refs[p.reference_count++] = (h3_reference){.kind=H3_REFERENCE_IMAGE,
            .path=argv[i], .prompt_only=integer(key,0)};
    }
    for (int i=0;i<4;i++) {
        char name[32];
        snprintf(name,sizeof name,"STARGATE_RENDER_VIDEO%d",i);
        const char *vid=getenv(name);
        snprintf(name,sizeof name,"STARGATE_RENDER_BOUND%d",i);
        const char *aud=getenv(name);
        if (vid) refs[p.reference_count++] = (h3_reference){.kind=aud?H3_REFERENCE_VIDEO_AUDIO:H3_REFERENCE_VIDEO,.path=vid,.audio_path=aud};
    }
    for (int i=0;i<3;i++) {
        char name[32];
        snprintf(name,sizeof name,"STARGATE_RENDER_SOUND%d",i);
        const char *a=getenv(name);
        if (a) refs[p.reference_count++] = (h3_reference){.kind=H3_REFERENCE_AUDIO,.path=a};
    }
    for (int i=0; i<12; ++i) {
        char key[64];
        snprintf(key,sizeof key,"STARGATE_RENDER_REFMOD%d",i);
        const char *path=getenv(key);
        if(!path) break;
        if(p.reference_count>=12) {
            fprintf(stderr,"最多 12 份参考素材（含 RefMod）\n");
            h3_free(ctx);return 1;
        }
        snprintf(key,sizeof key,"STARGATE_RENDER_REFMOD_MEMBER%d",i);
        int member=integer(key,-1);
        snprintf(key,sizeof key,"STARGATE_RENDER_REFMOD_STRENGTH%d",i);
        const char *value=getenv(key);
        refs[p.reference_count++]=(h3_reference){.kind=H3_REFERENCE_REFMOD,.path=path,
            .member=member,.strength=value?strtof(value,NULL):1.0f};
    }
    if (p.reference_count) p.references=refs;
    h3_lora lora = {getenv("STARGATE_RENDER_LORA"),getenv("STARGATE_RENDER_STRENGTH")?strtof(getenv("STARGATE_RENDER_STRENGTH"),NULL):1.0f};
    int status = 1;
    h3_lora stack[8] = {0};
    if (lora.path) stack[p.lora_count++] = lora;
    for (int i=0; i<7; ++i) {
        char name[48];
        snprintf(name,sizeof name,"STARGATE_RENDER_EXTRA_LORA%d",i);
        const char *path=getenv(name);
        if (!path) break;
        snprintf(name,sizeof name,"STARGATE_RENDER_EXTRA_STRENGTH%d",i);
        const char *strength=getenv(name);
        stack[p.lora_count++] = (h3_lora){path,strength?strtof(strength,NULL):1.f};
    }
    if (p.lora_count) {
        for (size_t i=0;i<p.lora_count;i++) {
            if (inspect(stack[i].path)) goto end;
            printf("LoRA %zu/%zu · %.3g\n",i+1,p.lora_count,stack[i].strength);
        }
        p.loras=stack;
        if (!p.reference_count && lora.path) p.audio_sigma_shift=12.0f;
    }
    const char *pika = getenv("STARGATE_RENDER_PIKA");
    if (pika) {
        static const float knots[] = {1.f, .972973f, .923077f, .8f, .571429f, .333333f, 0.f};
        if (!lora.path || !p.reference_count || p.steps!=6 || lora.strength!=1.0f ||
            (strcmp(pika,"lcm") && strcmp(pika,"euler"))) {
            fprintf(stderr,"Pika Ref2VA 参数无效\n");
            goto end;
        }
        p.video_sigmas = knots;
        p.video_sigma_count = sizeof knots / sizeof *knots;
        p.sampler = !strcmp(pika,"lcm") ? H3_SAMPLER_RENOISE : H3_SAMPLER_EULER;
        printf("Pika Ref2VA · %s · 6 steps · Metal\n",pika);
    }
    float levels[41]={0};
    const char *curve = getenv("STARGATE_RENDER_SIGMAS");
    const char *shift = getenv("STARGATE_RENDER_AUDIO_SHIFT");
    if (shift) p.audio_sigma_shift=strtof(shift,NULL);
    p.initial_latent_path=getenv("STARGATE_RENDER_INITIAL");
    if (p.initial_latent_path) {
        const char *a=getenv("STARGATE_RENDER_REFINE");
        if (!a || p.steps!=4 || pika) goto end;
        float sigma=strtof(a,NULL);
        for(int j=0;j<=4;j++) levels[j]=sigma*(4-j)/4.f;
        p.video_sigmas=levels;
        p.video_sigma_count=5;
    } else if (curve) {
        if (pika || p.steps<2 || p.steps>40) goto end;
        for(int j=0;j<=p.steps;j++) {
            char *next=NULL;
            levels[j]=strtof(curve,&next);
            if (next==curve || (j<p.steps ? *next!=',' : *next!='\0')) goto end;
            curve=next+1;
        }
        p.video_sigmas=levels;
        p.video_sigma_count=p.steps+1;
    }
    h3_plan plan={0};
    if (!h3_plan_generation(ctx,argv[4],&p,&plan)) {
        fprintf(stderr,"预检失败：%s\n",plan.message); goto end;
    }
    const char *mode = getenv("STARGATE_RENDER_METAL_MODE");
    h3_stream_config stream = metal_policy(mode, gpu, &plan,
                                            integer("STARGATE_RENDER_LOW_DISK",0));
    if (stream.int8 || stream.cache_blocks || stream.head_major) {
        h3_plan adjusted = {0};
        p.stream = stream;
        if (h3_plan_generation(ctx,argv[4],&p,&adjusted) && adjusted.verdict == H3_PLAN_OK)
            plan = adjusted;
        else p.stream = (h3_stream_config){0};
    }
    if (p.stream.cache_blocks || p.stream.int8 || p.stream.head_major)
        printf("METAL %s · 最多缓存 %u 层 · 按实时内存分配\n",
               p.stream.int8 ? "INT8" : "BF16", p.stream.cache_blocks);
    else printf("METAL BF16 · 原始流式%s\n", mode ? " · 设备或资源条件不满足" : "");
    printf("PLAN %d×%d · %d 帧 · %d 步 · 峰值估算 %.1f / %.1f GiB · %s\n",
        p.width,p.height,p.frames,p.steps, plan.peak_bytes/1073741824.,plan.memory_bytes/1073741824.,plan.peak_stage);
    if (*plan.message) printf("%s\n",plan.message);
    if (plan.verdict==H3_PLAN_TOO_LARGE) {
        fprintf(stderr,"超出内存预算，请降低尺寸或缩短视频。\n");goto end;
    }
    if (!strcmp(argv[1],"plan")) {status=0;goto end;}
    if (stopped) goto end;
    if (plan.verdict==H3_PLAN_TIGHT && integer("STARGATE_RENDER_LOW_DISK",0)) {
        fprintf(stderr,"任务接近内存上限且磁盘紧张，请降低尺寸或缩短视频。\n"); goto end;
    }
    const char *shader_dir=getenv("STARGATE_RENDER_SHADERS");
    if (shader_dir && chdir(shader_dir)) { perror("着色器目录");goto end; }
    double started = seconds_now();
    h3_result *output=h3_generate(ctx,argv[4],&p);
    printf("TIMING Metal · 本次推理 %.2f s\n",seconds_now()-started);
    if (!output) {fprintf(stderr,"渲染失败：%s\n",h3_last_error(ctx)); goto end;}
    printf("完成推理 · %d 帧 · %d fps\n",output->frames,output->fps);
    h3_result_free(output);
    status=0;
end:
    h3_free(ctx);
    return status;
}
