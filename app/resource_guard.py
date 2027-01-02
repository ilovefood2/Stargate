"""Per-job pressure monitor for macOS. Stop only the worker we launched."""
from collections import deque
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

MiB = 1 << 20
# kern.memorystatus_vm_pressure_level returns the public dispatch bit flags,
# not XNU's internal pressure enum. A restricted process may not have access.
NORMAL, WARN, CRITICAL = 1, 2, 4
LEVELS = {NORMAL: "正常", WARN: "警告", CRITICAL: "危急", None: "未知"}
sysctlbyname = ctypes.CDLL(None).sysctlbyname
sysctlbyname.argtypes = [ctypes.c_char_p, ctypes.c_void_p,
                         ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
sysctlbyname.restype = ctypes.c_int

def pressure_level():
    value = ctypes.c_uint32()
    length = ctypes.c_size_t(ctypes.sizeof(value))
    if sysctlbyname(b"kern.memorystatus_vm_pressure_level", ctypes.byref(value),
                    ctypes.byref(length), None, 0) != 0 or length.value != ctypes.sizeof(value):
        return None
    return value.value if value.value in LEVELS else None

def disk_reason(space, initial):
    return "磁盘空间快速下降或余量不足" if space < max(8*GiB, initial-3*GiB) else ""

class ImagePressure:
    """MLX pages in clean weights as it loads. Track sustained swap over fresh samples."""
    def __init__(self, ram, baseline):
        self.limit = ram * 2 // 3
        self.wired_limit = ram * 3 // 5
        self.baseline = baseline
        self.previous_swap = baseline[1]
        self.writes = deque()
        self.recent = 0
        self.level = None

    def sample(self, now, counters, level):
        self.level = level
        _, swap, wired, available = counters
        written = max(0, swap - self.previous_swap)
        self.previous_swap = swap
        if written:
            self.writes.append((now, written))
        while self.writes and now - self.writes[0][0] > 8:
            self.writes.popleft()
        self.recent = sum(count for _, count in self.writes)
        if level == CRITICAL:
            return "macOS 内存压力已达危急级别"
        if wired - self.baseline[2] > self.wired_limit:
            return "系统固定内存增长过多"
        # An emergency floor remains even if the kernel pressure query is blocked.
        floor = 2 if level == NORMAL else 3
        if available < floor * GiB:
            return f"可回收内存过低（{available/GiB:.1f} GiB）"
        # A single eviction during model load is common. Require material writes
        # in both parts of the window. Never count the same vm_stat sample twice.
        # Measure the span between actual writes, not between polls. Idle
        # periods must never turn an old burst into a sustained stream.
        before = sum(count for stamp, count in self.writes if now - stamp >= 3)
        after = self.recent - before
        threshold = (512 if level == NORMAL else 384) * MiB
        if self.recent >= 2 * GiB or (written >= MiB and self.recent >= threshold and min(before, after) >= 96 * MiB):
            return f"系统短时间内大量写入交换空间（{self.recent/MiB:.0f} MiB），内存压力{LEVELS[level]}"
        return ""

    def limit_reason(self, used):
        if used > self.limit:
            return f"图片进程内存超过保护上限 {self.limit/GiB:.1f} GiB"
        return ""

# Preserve the more conservative MPS/Viggle limits.
def decision(foot,space,baseline,now,initial_space,*,relay=False):
    disk=disk_reason(space,initial_space)
    if disk:return disk
    if foot>20*GiB:return "单进程内存占用超过 20 GiB"
    if now[1]-baseline[1]>256*(1<<20):return "系统已开始大量交换内存"
    # Count free and inactive pages separately from compressor growth. Loading
    # clean, memory-mapped weights can compress idle apps with spare RAM left.
    level=pressure_level() if relay else None
    if level==CRITICAL:return "macOS 内存压力已达危急级别"
    # The external Relay worker maps ~5 GiB of clean weights. Allow extra
    # compression only while the system is healthy, with no swap activity.
    if now[0]-baseline[0]>6*GiB:
        if not (level==NORMAL and now[1]==baseline[1] and now[3]>=10*GiB and
                foot<12*GiB and now[0]-baseline[0]<=9*GiB):
            return "压缩内存增长过多，资源保护已停止任务"
    if now[0]-baseline[0]>3*GiB and now[3]<10*GiB:return "压缩内存快速增加，且可回收内存不足 10 GiB"
    if now[2]-baseline[2]>16*GiB or now[3]<5*GiB:return "系统可回收内存过低"
    return ""

class Budget:
    def __init__(self,root,report=None,*,image=False,relay=False):
        self.relay=relay
        self.root=root
        self.report=report
        self.initial_space=shutil.disk_usage(root).free
        self.baseline=vm()
        if self.initial_space<12*GiB:raise ValueError("此模式启动前需要至少 12 GiB 可用磁盘空间。")
        self.image=None
        if image:
            ram=os.sysconf("SC_PHYS_PAGES")*os.sysconf("SC_PAGESIZE")
            self.image=ImagePressure(ram,self.baseline)
            reason=self.image.sample(time.monotonic(),self.baseline,pressure_level())
            if reason:raise ValueError("图片启动前资源保护 · "+reason)
            print(f"GUARD MLX pressure={LEVELS[self.image.level]} limit={self.image.limit/GiB:.1f}GiB",flush=True)
        elif self.baseline[3]<10*GiB:raise ValueError("请先关闭其他高内存任务后再试。")
        if not footprint(os.getpid()):raise ValueError("无法启用内存监控，任务未启动。")
        print(f"GUARD start disk={self.initial_space/GiB:.2f}GiB reclaimable={self.baseline[3]/GiB:.2f}GiB",flush=True)
    def run(self,proc,end,stats):
        measured=self.baseline
        next_sample=0
        next_report=0
        while not end.wait(.15) and proc.poll() is None:
            try:
                used=footprint(proc.pid)
                if used is None:
                    if proc.poll() is not None:return
                    raise ValueError("无法测量工作进程")
                now=time.monotonic()
                cause=""
                if now>=next_sample:
                    measured=vm()
                    next_sample=now+.7
                    stats['compress']=max(stats['compress'],measured[0]-self.baseline[0])
                    stats['available']=min(stats['available'],measured[3])
                    if self.image:
                        level=pressure_level()
                        if level!=self.image.level:next_report=0
                        cause=self.image.sample(now,measured,level)
                space=shutil.disk_usage(self.root).free
                stats["peak"]=max(stats["peak"],used)
                stats["min"]=min(stats["min"],space)
                stats["swap"]=max(stats["swap"],measured[1]-self.baseline[1])
                if self.image:
                    cause=disk_reason(space,self.initial_space) or cause or self.image.limit_reason(used)
                else:
                    cause=decision(used,space,self.baseline,measured,self.initial_space,relay=self.relay)
            except Exception as e:
                cause="资源监控不可用 "+str(e)
            if not cause and self.report and now>=next_report:
                next_report=now+5
                try:
                    if self.image:self.report(used,measured[3],LEVELS[self.image.level],self.image.recent/MiB)
                    else:self.report(used,measured[3])
                except Exception:pass  # Telemetry must not affect the pressure monitor.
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
