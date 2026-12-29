/* Streaming adapter for the two Metal video sessions. Keep RGB and diagnostic
 * channels separate even when a linked framework prints to stdout. */
#define _POSIX_C_SOURCE 200809L
#include "h3_seedvr2.h"
#include "h3_vsr.h"
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static volatile int stopped;
static void stop(int signal_number) { (void)signal_number; stopped=1; }
static int progress(const char *phase, int current, int total, void *opaque) {
    (void)opaque;
    if (current==0 || (current==total && total>1))
        fprintf(stderr, "VSR · %s %d/%d\n", phase, current, total);
    return stopped;
}

static int stream(FILE *sink, h3_vsr_session *swift, h3_seedvr2_video_session *seed,
                  int w, int h, int ow, int oh, int total, char *err, size_t len) {
    size_t insize=(size_t)w*h*3, outsize=(size_t)ow*oh*3;
    int sent=0, received=0;
    while (!stopped && sent<total) {
        int n=seed ? h3_seedvr2_video_session_next_frames(seed) : h3_vsr_session_next_chunk_frames(swift);
        int pending=seed ? h3_seedvr2_video_session_pending_frames(seed) : h3_vsr_session_pending_frames(swift);
        if (n>total-sent) n=total-sent;
        int capacity=n+pending;
        if (n<1 || pending<0 || capacity>64) return 0;
        h3_vsr_image in[64];
        h3_vsr_image_out out[64];
        uint8_t *input=malloc(n*insize), *output=malloc(capacity*outsize);
        if (!input || !output || fread(input,insize,n,stdin)!=(size_t)n) {
            free(input); free(output);
            snprintf(err,len,"Cannot allocate or decode input frames");
            return 0;
        }
        for (int i=0;i<n;i++)
            in[i]=(h3_vsr_image){input+i*insize,w,h,w*3,H3_VSR_RGB24};
        for (int i=0;i<capacity;i++)
            out[i]=(h3_vsr_image_out){output+i*outsize,ow,oh,ow*3,H3_VSR_RGB24};
        sent+=n;
        int done=0;
        int ok=seed ?
            h3_seedvr2_video_session_process(seed,in,n,sent==total,out,capacity,&done,
                                            progress,NULL,&stopped,err,len) :
            h3_vsr_session_process(swift,in,n,sent==total,out,capacity,&done,
                                   progress,NULL,&stopped,err,len);
        free(input);
        if (ok && !stopped && done>=0 && done<=capacity)
            ok=fwrite(output,outsize,done,sink)==(size_t)done;
        else ok=0;
        free(output);
        if (!ok) return 0;
        received+=done;
        fprintf(stderr,"PROGRESS %s %d/%d\n",seed?"SeedVR2":"SwiftVR",received,total);
    }
    return !stopped && received==total && fflush(sink)==0;
}

int main(int argc, char **argv) {
    if (argc!=11) return 2;
    const char *slot=argv[1], *path=argv[2], *shader=argv[3], *cache=argv[4];
    int w=atoi(argv[5]),h=atoi(argv[6]),ow=atoi(argv[7]),oh=atoi(argv[8]);
    int frames=atoi(argv[9]), window=atoi(argv[10]);
    if (w<16 || h<16 || w>4096 || h>4096 || ow<w || oh<h || ow>4096 || oh>4096 ||
        ow*oh>4096*2160 || frames<1 || frames>36000 || (window!=5 && window!=9 && window!=17))
        return 2;
    FILE *sink=fdopen(dup(STDOUT_FILENO),"wb");
    if (!sink || dup2(STDERR_FILENO,STDOUT_FILENO)<0) return 2;
    signal(SIGPIPE,SIG_IGN);
    signal(SIGTERM,stop);
    char err[1024]={0};
    int ok=0;
    if (!strcmp(slot,"seedvr2")) {
        h3_seedvr2_open_params params={.shader_source_path=shader,.color_transfer=1,
                                      .seed=42,.nax_linear=-1,.int8=0};
        h3_seedvr2 *model=NULL;
#ifndef STARGATE_SCALE_TEST
        h3_seedvr2_info info={0};
        if (!h3_seedvr2_inspect_dir(path,&info,err,sizeof err)) goto finish;
        if (!h3_seedvr2_video_output_fits(&info,w,h,ow,oh,window)) {
            snprintf(err,sizeof err,"SeedVR2 size exceeds device budget. Reduce scale or window.");
            goto finish;
        }
        model=h3_seedvr2_open(path,&params,progress,NULL,err,sizeof err);
        if (!model) goto finish;
#else
        (void)params; /* The library's own deterministic, model-free window test. */
#endif
        h3_seedvr2_video_params vp={.window_frames=window,.overlap_frames=window>5?5:1,
                                    .blend=1,.vae_slicing=-1,.color_transfer=-1};
        h3_seedvr2_video_session *s=h3_seedvr2_video_session_open(model,w,h,ow,oh,frames,&vp,err,sizeof err);
        if (s) ok=stream(sink,NULL,s,w,h,ow,oh,frames,err,sizeof err);
        if (s) h3_seedvr2_video_session_close(s);
        if (model) h3_seedvr2_close(model);
    } else if (!strcmp(slot,"swiftvr")) {
        h3_vsr_info info={0};
        if (!h3_vsr_inspect_dir(path,&info,err,sizeof err)) goto finish;
        if (!h3_vsr_output_fits(&info,info.int8_supported,w,h,ow,oh)) {
            snprintf(err,sizeof err,"SwiftVR size exceeds device budget. Reduce scale.");
            goto finish;
        }
        const h3_vsr_precision precision=info.int8_supported?H3_VSR_PRECISION_INT8:H3_VSR_PRECISION_BF16;
        if (!h3_vsr_cache_matches(cache,path)) {
            fprintf(stderr,"STAGE SwiftVR · preparing local cache\n");
            if (!h3_vsr_build_cache(path,cache,precision,shader,progress,NULL,err,sizeof err)) goto finish;
        }
        h3_vsr_open_params params={.cache_path=cache,.shader_source_path=shader,.precision=precision};
        h3_vsr *model=h3_vsr_open(path,&params,progress,NULL,err,sizeof err);
        if (!model) goto finish;
        h3_vsr_session *s=h3_vsr_session_open(model,w,h,ow,oh,frames,err,sizeof err);
        if (s) ok=stream(sink,s,NULL,w,h,ow,oh,frames,err,sizeof err);
        if (s) h3_vsr_session_close(s);
        h3_vsr_close(model);
    }
finish:
    fclose(sink);
    if (!ok) fprintf(stderr,"%s\n",err[0]?err:"Scale worker stopped before completion");
    return ok?0:1;
}
