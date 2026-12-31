/* Private per-job Euler time step. Only identical jobs reuse this on the same
 * machine. Keep the GPU patch order separate from CPU latent order. */
#ifndef STARGATE_H3_STEP_STATE_H
#define STARGATE_H3_STEP_STATE_H
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <unistd.h>
#include <sys/stat.h>

static int sg_load_step(const char *path, int gpu, int steps, float *v, size_t nv, float *a, size_t na) {
    if (!path) return 0;
    FILE *file = fopen(path, "rb");
    if (!file) return 0;
    uint64_t hdr[6]={0};
    int ok=fread(hdr,sizeof hdr,1,file)==1 && hdr[0]==0x534745554c455201ULL &&
        hdr[1]==(uint64_t)gpu && hdr[2]==(uint64_t)steps && hdr[3]==nv && hdr[4]==na &&
        hdr[5]>0 && hdr[5]<(uint64_t)steps &&
        fread(v,sizeof *v,nv,file)==nv && fread(a,sizeof *a,na,file)==na &&
        fgetc(file)==EOF && !ferror(file);
    fclose(file);
    for(size_t i=0;ok && i<nv;i++) ok=isfinite(v[i]);
    for(size_t i=0;ok && i<na;i++) ok=isfinite(a[i]);
    if(ok) printf("STAGE Metal · 从第 %llu/%d 步后续算\n",(unsigned long long)hdr[5],steps);
    return ok?(int)hdr[5]:-1;
}

static int sg_save_step(const char *path, int gpu, int steps, int done,
                        const float *v, size_t nv,const float *a,size_t na) {
    uint64_t hdr[6]={0x534745554c455201ULL,(uint64_t)gpu,(uint64_t)steps,nv,na,(uint64_t)done};
    char tmp[4096];
    if (snprintf(tmp,sizeof tmp,"%s.XXXXXX",path)>=(int)sizeof tmp) return 0;
    int fd=mkstemp(tmp);
    if (fd<0) return 0;
    FILE *file=fdopen(fd,"wb");
    if(!file){close(fd);unlink(tmp);return 0;}
    int ok=fwrite(hdr,sizeof hdr,1,file)==1 &&
           fwrite(v,sizeof *v,nv,file)==nv && fwrite(a,sizeof *a,na,file)==na;
    if(fclose(file)!=0) ok=0;
    if(!ok || rename(tmp,path)!=0){unlink(tmp);return 0;}
    printf("STAGE Metal · 已保存采样断点 %d/%d\n",done,steps);
    return 1;
}
#endif
