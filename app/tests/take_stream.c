/* Exercise the production audio join, color guard and FFmpeg encoder with synthetic VAE output. */
#include "h3_private.h"
#include <assert.h>
static int test_sound(const char *weights,const char *shader,const float *z,int n,
                      h3_audio_vae_progress progress,void *ctx,h3_audio_waveform *out,char *err,size_t l){
    assert(n>0 && n<=576);
    out->channels=2;out->sample_rate=32000;out->samples=n*800;
    out->pcm=calloc(2*out->samples,sizeof(float));
    for(int i=0;i<out->samples;i++) out->pcm[i]=.01f*sinf(i*.05f);
    return 1;
}
static h3_video_vae_decoder *test_load(const char*w,const char*shader,int h,int width,
                        h3_video_vae_progress progress,void *ctx,char *err,size_t size){
    return (h3_video_vae_decoder*)1;
}
static int test_frames(h3_video_vae_decoder *d,const float *v,int t,h3_video_chunk_callback cb,
            void *ctx,h3_gpu_stats *st,char *err,size_t size){
    int n=h3_video_step_frame(t);
    float *pixels=calloc(128*128*3*17,sizeof(float));
    for(int i=0;i<n;i+=17){
        for(int j=0;j<128*128*3*17;j++)pixels[j]=.4f+.1f*((j/3+i)%128)/128;
        if(!cb(ctx,pixels,n-i<17?n-i:17,128,128,err,size)){free(pixels);return 0;}
    }
    free(pixels);return 1;
}
#define h3_audio_vae_decode test_sound
#define h3_video_vae_decoder_load test_load
#define h3_video_vae_decoder_decode_streamed test_frames
#define h3_video_vae_decoder_free(x) ((void)0)
#include "../chain.c"
