/* Dedicated, single-job process. Do not link the Metal engine into the UI. */
#include "h3.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#include <unistd.h>

static volatile int stopped;
static void cancel(int sig) { (void)sig; stopped = 1; }
static int progress(const char *phase, int done, int total, void *unused) {
    (void)unused;
    printf("PROGRESS %s %d/%d\n", phase, done, total);
    return stopped;
}
static int integer(const char *key, int fallback) {
    const char *value = getenv(key);
    return value ? atoi(value) : fallback;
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
int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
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
    p.on_progress = progress;
    p.cancel_requested = &stopped;
    p.first_frame = getenv("STARGATE_RENDER_FIRST");
    p.last_frame = getenv("STARGATE_RENDER_LAST");
    p.forced_audio_path = getenv("STARGATE_RENDER_AUDIO");
    h3_reference refs[15] = {0};
    for (int i=5;i<argc;i++)
        refs[p.reference_count++] = (h3_reference){.kind=H3_REFERENCE_IMAGE, .path=argv[i]};
    for (int i=0;i<3;i++) {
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
    if (p.reference_count) p.references=refs;
    h3_lora lora = {getenv("STARGATE_RENDER_LORA"),getenv("STARGATE_RENDER_STRENGTH")?strtof(getenv("STARGATE_RENDER_STRENGTH"),NULL):1.0f};
    int status = 1;
    if (lora.path) {
        if (inspect(lora.path)) goto end;
        p.loras=&lora; p.lora_count=1;
        if (!p.reference_count) p.audio_sigma_shift=12.0f;
    }
    h3_plan plan={0};
    if (!h3_plan_generation(ctx,argv[4],&p,&plan)) {
        fprintf(stderr,"预检失败：%s\n",plan.message); goto end;
    }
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
    h3_result *output=h3_generate(ctx,argv[4],&p);
    if (!output) {fprintf(stderr,"渲染失败：%s\n",h3_last_error(ctx)); goto end;}
    printf("完成推理 · %d 帧 · %d fps\n",output->frames,output->fps);
    h3_result_free(output);
    status=0;
end:
    h3_free(ctx);
    return status;
}
