"""Per-job pressure monitor for macOS. Stop only the worker we launched."""
import ctypes
import os
import re
import shutil
import subprocess
import threading
import time

GiB=1<<30
libproc=ctypes.CDLL("/usr/lib/libproc.dylib")

def footprint(pid):
    # rusage_info_v0. Clean, file-backed pages don't count toward footprint.
    buf=(ctypes.c_uint64*32)()
    return buf[9] if libproc.proc_pid_rusage(pid,0,buf)==0 else None

def vm():
    raw=subprocess.check_output(['/usr/bin/vm_stat'],text=True,timeout=2)
    size=int(re.search(r'page size of (\d+)',raw)[1])
    counters={k:int(n)*size for k,n in re.findall(r'^([^:]+):\s+(\d+)',raw,re.M)}
    return (counters['Pages occupied by compressor'],counters['Swapouts'],
            counters['Pages wired down'],counters['Pages free']+counters['Pages inactive'])

def decision(foot,space,baseline,now,initial_space):
    if space<max(8*GiB, initial_space-3*GiB):return "磁盘空间快速下降或余量不足"
    if foot>20*GiB:return "单进程内存占用超过 20 GiB"
    if now[1]-baseline[1]>256*(1<<20):return "系统已开始大量交换内存"
    # Count free and inactive pages separately from compressor growth. Loading
    # clean, memory-mapped weights can compress idle apps with spare RAM left.
    if now[0]-baseline[0]>6*GiB:return "压缩内存增加超过 6 GiB"
    if now[0]-baseline[0]>3*GiB and now[3]<10*GiB:return "压缩内存快速增加，且可回收内存不足 10 GiB"
    if now[2]-baseline[2]>16*GiB or now[3]<5*GiB:return "系统可回收内存过低"
    return ""

class Budget:
    def __init__(self,root):
        self.root=root
        self.initial_space=shutil.disk_usage(root).free
        self.baseline=vm()
        if self.initial_space<12*GiB:raise ValueError("此模式启动前需要至少 12 GiB 可用磁盘空间。")
        if self.baseline[3]<10*GiB:raise ValueError("请先关闭其他高内存任务后再试。")
        if not footprint(os.getpid()):raise ValueError("无法启用内存监控，任务未启动。")
        print(f"GUARD start disk={self.initial_space/GiB:.2f}GiB reclaimable={self.baseline[3]/GiB:.2f}GiB",flush=True)
    def run(self,proc,end,stats):
        measured=self.baseline
        next_sample=0
        while not end.wait(.15) and proc.poll() is None:
            try:
                used=footprint(proc.pid)
                if used is None:
                    if proc.poll() is not None:return
                    raise ValueError("无法测量工作进程")
                now=time.monotonic()
                if now>=next_sample:
                    measured=vm()
                    next_sample=now+.7
                    stats['compress']=max(stats['compress'],measured[0]-self.baseline[0])
                    stats['available']=min(stats['available'],measured[3])
                space=shutil.disk_usage(self.root).free
                stats["peak"]=max(stats["peak"],used)
                stats["min"]=min(stats["min"],space)
                stats["swap"]=max(stats["swap"],measured[1]-self.baseline[1])
                cause=decision(used,space,self.baseline,measured,self.initial_space)
            except Exception as e:
                cause="资源监控不可用 "+str(e)
            if cause and proc.poll() is None:
                stats["error"]=cause
                try:proc.kill()
                except ProcessLookupError:pass
                return

    def watch(self,proc):
        end=threading.Event()
        stats=dict(peak=0,min=self.initial_space,swap=0,error="",compress=0,available=self.baseline[3])
        t=threading.Thread(target=self.run,args=(proc,end,stats),daemon=True)
        t.start()
        def finish():
            end.set()
            t.join(timeout=3)
            print(f"GUARD pid={proc.pid} peak_footprint={stats['peak']/GiB:.2f}GiB min_disk={stats['min']/GiB:.2f}GiB swapout_delta={stats['swap']/(1<<20):.1f}MiB",flush=True)
            print(f"GUARD compression_delta={stats['compress']/GiB:.2f}GiB min_reclaimable={stats['available']/GiB:.2f}GiB",flush=True)
            if stats["error"]:raise ValueError("资源保护已停止任务 · "+stats["error"])
        return finish
