"""Synthetic QNX kernel trace generator.

Produces a deterministic (seeded) trace that mimics what ``tracelogger``
captures on a small QNX 8.0 system: process/thread creation, scheduling
(THRUNNING/THREADY/THSTOPPED), message-passing IPC
(THSEND -> THRECEIVE -> THREPLY), interrupts, mutex blocking and one
textbook priority-inversion episode. Used for demos and tests so the
tool works without a QNX target; real traces come from traceprinter
text output (see parser.parse_traceprinter_text).

Scenario (2 CPUs, 1 GHz cycle counter):
  pid 1   procnto      kernel/idle threads
  pid 100 sensor       tid 1 sampler (prio 30), tid 2 ipc-client (prio 20)
  pid 200 logger       tid 1 ipc-server (prio 15)
  pid 300 worker       tid 1 compute (prio 10), tid 2 compute (prio 10)

Priority inversion episode: worker/tid1 (prio 10) takes a mutex,
sensor/tid1 (prio 30) blocks on it (THMUTEX), worker/tid2 (prio 20)
keeps running on the same CPU while the high-priority thread waits.
"""

import random

from .events import Event, Trace

CPS = 1_000_000_000  # 1 GHz -> 1 cycle = 1 ns, easy mental math


def _us(us):
    return int(us * 1000)  # microseconds -> cycles at 1 GHz


def generate(seed=42, duration_us=20_000):
    rng = random.Random(seed)
    events = []

    def ev(ts_us, cpu, cls, event, pid=0, tid=0, param=0, extra=None):
        events.append(Event(_us(ts_us), cpu, cls, event, pid, tid, param, extra))

    header = {
        "format": "tracescope-binary", "version": 1,
        "cycles_per_sec": CPS, "cpu_num": 2,
        "sysname": "QNX", "machine": "x86pc", "boot_time_unix": 1795800000,
    }

    # --- boot / creation -------------------------------------------------
    ev(0, 0, "CONTROL", "TRACE_START")
    ev(0, 0, "PROCESS", "PROCCREATE_NAME", 0, 0, 0, {"name": "proc/boot/procnto-smp-instr"})
    t = 10
    procs = [(100, "sensor"), (200, "logger"), (300, "worker")]
    for pid, name in procs:
        ev(t, 0, "PROCESS", "PROCCREATE_NAME", 1, 0, 0, {"name": name})
        t += 5
    threads = [  # (pid, tid, prio, cpu)
        (1, 1, 5, 0), (1, 2, 5, 1),
        (100, 1, 30, 0), (100, 2, 20, 1),
        (200, 1, 15, 1),
        (300, 1, 10, 0), (300, 2, 20, 0),
    ]
    for pid, tid, prio, cpu in threads:
        ev(t, cpu, "THREAD", "THCREATE", pid, tid, prio)
        t += 3

    # --- main scheduling loop --------------------------------------------
    msg_id = 0
    # thread state: next wake time per (pid,tid)
    runners = {(pid, tid): {"prio": prio, "cpu": cpu}
               for pid, tid, prio, cpu in threads}
    cpu_busy_until = {0: t, 1: t}
    now = t
    inversion_done = False

    while now < duration_us:
        # pick a thread to run on each CPU in round-robin-ish fashion
        for cpu in (0, 1):
            cands = [(k, v) for k, v in runners.items() if v["cpu"] == cpu]
            if not cands:
                continue
            (pid, tid), info = cands[rng.randrange(len(cands))]
            start = max(now, cpu_busy_until[cpu])
            burst = rng.randint(40, 220)
            ev(start, cpu, "THREAD", "THREADY", pid, tid)
            ev(start + 2, cpu, "THREAD", "THRUNNING", pid, tid, info["prio"])
            cpu_busy_until[cpu] = start + burst

            # occasional IPC from sensor client -> logger server
            if (pid, tid) == (100, 2) and rng.random() < 0.7:
                msg_id += 1
                send_t = start + burst // 3
                ev(send_t, cpu, "THREAD", "THSEND", 100, 2, msg_id)
                ev(send_t + rng.randint(3, 15), 1, "THREAD", "THRECEIVE", 200, 1, msg_id)
                ev(send_t + rng.randint(20, 90), 1, "THREAD", "THREPLY", 200, 1, msg_id)
            # occasional interrupt
            if rng.random() < 0.25:
                irq = rng.choice([1, 4, 11, 14])
                it = start + rng.randint(5, max(6, burst - 5))
                ev(it, cpu, "INT_ENTR", "INT_ENTR", 0, 0, irq)
                ev(it + rng.randint(2, 12), cpu, "INT_EXIT", "INT_EXIT", 0, 0, irq)
            # occasional nanosleep
            if rng.random() < 0.2:
                ev(start + burst - 5, cpu, "THREAD", "THNANOSLEEP", pid, tid)
            ev(start + burst, cpu, "THREAD", "THSTOPPED", pid, tid)
        now += rng.randint(30, 90)

        # --- one priority-inversion episode mid-trace -------------------
        if not inversion_done and now > duration_us // 2:
            inversion_done = True
            t0 = now + 10
            ev(t0, 0, "THREAD", "THRUNNING", 300, 1, 10)        # low prio runs, holds mutex
            ev(t0 + 5, 0, "THREAD", "THMUTEX", 100, 1, 0x4D)    # high prio blocks on mutex
            ev(t0 + 8, 0, "THREAD", "THRUNNING", 300, 2, 20)    # medium prio preempts low
            ev(t0 + 400, 0, "THREAD", "THSTOPPED", 300, 2)
            ev(t0 + 405, 0, "THREAD", "THRUNNING", 300, 1, 10)  # low resumes, releases mutex
            ev(t0 + 450, 0, "THREAD", "THREADY", 100, 1)
            ev(t0 + 452, 0, "THREAD", "THRUNNING", 100, 1, 30)  # high finally runs
            now = t0 + 500

    ev(duration_us, 0, "CONTROL", "TRACE_STOP")
    events.sort(key=lambda e: e.ts_cycles)
    header["declared_events"] = len(events)
    return Trace(header, events)


def to_traceprinter_text(trace):
    """Render a Trace in traceprinter-style text (for parser round-trip tests)."""
    h = trace.header
    lines = [
        "TRACEPRINTER version 1.02",
        " -- HEADER FILE INFORMATION --",
        "      TRACE_FILE_NAME:: synthetic.kev",
        "      TRACE_VER_MAJOR:: 1",
        "      TRACE_VER_MINOR:: 01",
        "   TRACE_LITTLE_ENDIAN:: TRUE",
        "       TRACE_ENCODING:: 16 byte events",
        f"  TRACE_CYCLES_PER_SEC:: {h['cycles_per_sec']}",
        f"        TRACE_CPU_NUM:: {h['cpu_num']}",
        f"        TRACE_SYSNAME:: {h['sysname']}",
        f"        TRACE_MACHINE:: {h['machine']}",
        " -- KERNEL EVENTS --",
    ]
    for e in trace.events:
        params = ""
        if e.cls in ("THREAD", "VTHREAD"):
            params = f"pid:{e.pid} tid:{e.tid}"
        elif e.cls == "PROCESS":
            params = f"ppid:{e.pid} pid:{e.param}"
            if e.extra.get("name"):
                params += f" name:{e.extra['name']}"
        elif e.cls in ("INT_ENTR", "INT_EXIT"):
            params = f"inkernel:0x{e.param:x}"
        lines.append(
            f"t:0x{e.ts_cycles:x} CPU:{e.cpu:02d} {e.cls:<9}:{e.event:<16} {params}")
    return "\n".join(lines) + "\n"
