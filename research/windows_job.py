"""Bound child processes in offline Windows rehearsals."""
import os

from reader.codec import check


def bound_windows_job():
    """Limit this short-lived Python run and its own children on the shared Windows host."""
    if os.name != "nt":
        return
    import ctypes as c
    from ctypes import wintypes as w

    class Limits(c.Structure):
        _fields_ = [("process_time", c.c_int64), ("job_time", c.c_int64), ("flags", w.DWORD),
                    ("min_ws", c.c_size_t), ("max_ws", c.c_size_t), ("processes", w.DWORD),
                    ("affinity", c.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD),
                    ("io", c.c_uint64 * 6), ("process_memory", c.c_size_t), ("job_memory", c.c_size_t),
                    ("peak_process", c.c_size_t), ("peak_job", c.c_size_t)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.GetCurrentProcess.restype = w.HANDLE
    process = w.HANDLE(kernel.GetCurrentProcess())
    job = w.HANDLE(kernel.CreateJobObjectW(None, None))
    current, system = c.c_size_t(), c.c_size_t()
    check(bool(job) and kernel.GetProcessAffinityMask(process, c.byref(current), c.byref(system)),
          "cannot establish task limits")
    first = current.value & -current.value
    other = current.value ^ first
    # JOB_OBJECT_LIMIT_AFFINITY and JOB_OBJECT_LIMIT_JOB_MEMORY, inherited by children.
    limits = Limits(flags=0x210, affinity=first | (other & -other), job_memory=896*1024*1024)
    check(kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits))
          and kernel.AssignProcessToJobObject(job, process), "task budget unavailable")
    os.environ.update(RAYON_NUM_THREADS="2", TOKIO_WORKER_THREADS="2")
