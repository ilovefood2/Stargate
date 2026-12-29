/* Short-lived helpers for H3 image generation and video continuation. */
#include "h3_image.h"
#include "h3_latent_upscale.h"
#include <CoreGraphics/CoreGraphics.h>
#include <ImageIO/ImageIO.h>
#include <signal.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static volatile int cancelled;
static void stop_handler(int sig) { (void)sig; cancelled = 1; }
static void report(const char *phase, int step, int total, void *context) {
    (void)context;
    printf("PROGRESS %s %d/%d\n", !strcmp(phase,"denoise") ? "图片采样" : phase, step, total);
}

static int save_png(const char *file, const h3_image_result *img) {
    CGColorSpaceRef color = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGDataProviderRef data = CGDataProviderCreateWithData(NULL,img->rgb,(size_t)img->width*img->height*3,NULL);
    CGImageRef image = data && color ? CGImageCreate(img->width,img->height,8,24,img->width*3,
        color,kCGImageAlphaNone,data,NULL,false,kCGRenderingIntentDefault) : NULL;
    CFURLRef url=CFURLCreateFromFileSystemRepresentation(NULL,(const UInt8 *)file,strlen(file),false);
    CGImageDestinationRef dest = url ? CGImageDestinationCreateWithURL(url,CFSTR("public.png"),1,NULL) : NULL;
    if (dest && image) CGImageDestinationAddImage(dest,image,NULL);
    int ok = dest && image && CGImageDestinationFinalize(dest);
    if (dest) CFRelease(dest);
    if (url) CFRelease(url);
    if (image) CGImageRelease(image);
    if (data) CGDataProviderRelease(data);
    if (color) CGColorSpaceRelease(color);
    return ok;
}

int main(int argc, char **argv) {
    setvbuf(stdout,NULL,_IOLBF,0);
    char err[1024]={0};
    if (argc==8 && !strcmp(argv[1],"upscale")) {
        if (chdir(argv[7])) { perror("Resources"); return 1; }
        h3_latent_upscaler *u=h3_latent_upscaler_open(argv[2],"h3_shaders.metal",err,sizeof err);
        int ok=u && h3_latent_upscale_file(u,argv[3],argv[4],atoi(argv[6])/16,atoi(argv[5])/16,
                                           NULL,NULL,err,sizeof err);
        if (u) h3_latent_upscaler_free(u);
        if (!ok) fprintf(stderr,"%s\n",err);
        return ok ? 0 : 1;
    }
    if (argc==9 && !strcmp(argv[1],"tail")) {
        if (chdir(argv[8])) { perror("Resources"); return 1; }
        if (h3_continuation_latent_from_video(argv[2],argv[3],atoi(argv[4]),atoi(argv[5]),
                                             atoi(argv[6]),argv[7],err,sizeof err)) return 0;
        fprintf(stderr,"%s\n",err);
        return 1;
    }
    if (argc<10 || argc>10+H3_IMAGE_MAX_REFERENCES || strcmp(argv[1],"image")) return 2;
    if (chdir(argv[9])) { perror("Resources"); return 1; }
    signal(SIGTERM,stop_handler);
    h3_image_ctx *ctx=h3_image_load_dir(argv[2],"h3_shaders.metal",err,sizeof err);
    if (!ctx) { fprintf(stderr,"%s\n",err); return 1; }
    h3_image_info info={0};
    h3_image_get_info(ctx,&info);
    if (info.model != H3_IMAGE_MODEL_H3 || !info.has_text_encoder || info.steps!=6) {
        fputs("需要 MiniMax H3 Image 和文本编码器\n",stderr);
        h3_image_free(ctx);
        return 1;
    }
    h3_image_reference refs[H3_IMAGE_MAX_REFERENCES]={0};
    h3_image_params p={.prompt=argv[4], .width=atoi(argv[5]), .height=atoi(argv[6]),
                       .seed=strtoull(argv[7],NULL,10), .progress=report, .cancel_requested=&cancelled};
    if (strcmp(argv[8],"edit")==0) {
        for (int i=10;i<argc;i++) refs[p.reference_count++].path=argv[i];
        if (p.reference_count) p.references=refs;
    } else if (argc==11) {
        p.init_image_path=argv[10]; p.init_strength=strtof(argv[8],NULL);
    } else { h3_image_free(ctx); return 2; }
    h3_image_result result={0};
    int ok=h3_image_generate(ctx,&p,&result,err,sizeof err);
    if (ok && !cancelled) ok=save_png(argv[3],&result);
    if (!ok) fprintf(stderr,"%s\n",err[0]?err:"PNG 写入失败");
    h3_image_result_free(&result);
    h3_image_free(ctx);
    return ok && !cancelled ? 0 : 1;
}
