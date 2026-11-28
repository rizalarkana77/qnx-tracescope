"""Statistics over a parsed QNX trace.

Computes the numbers a QNX developer actually asks traceprinter for:
  * context switches (THRUNNING transitions) per CPU and per thread
  * per-thread CPU time (sum of THRUNNING intervals)
  * IPC latency: THSEND -> THRECEIVE (delivery) and THSEND -> THREPLY
    (round trip), paired by message id in `param`
  * interrupt count and handler duration (INT_ENTR -> INT_EXIT)
  * priority-inversion suspects: a high-priority thread blocked in
    THMUTEX while a lower-priority thread runs on the same CPU.
    Priority is taken from the THRUNNING/THCREATE `param`.
"""


def _us(cycles, cps):
    return cycles * 1_000_000 / cps


def compute(trace):
    cps = trace.cycles_per_sec
    evs = trace.events
    stats = {
        "event_count": len(evs),
        "duration_us": round(trace.duration_us, 3),
        "cpu_num": trace.header.get("cpu_num", 1),
        "by_class": {},
        "context_switches": 0,
        "context_switches_per_cpu": {},
        "threads": {},          # "pid:tid" -> {...}
        "ipc": {"count": 0, "delivery_us": [], "roundtrip_us": []},
        "interrupts": {"count": 0, "by_irq": {}, "duration_us": []},
        "priority_inversions": [],
    }
    for e in evs:
        stats["by_class"][e.cls] = stats["by_class"].get(e.cls, 0) + 1

    # --- thread run intervals + context switches -------------------------
    running_since = {}   # (pid,tid) -> (ts, cpu, prio)
    last_running = {}    # cpu -> (pid,tid)
    prio_of = {}
    blocked = []         # (pid, tid, prio, cpu, ts) waiting on mutex
    for e in evs:
        key = (e.pid, e.tid)
        if e.cls == "THREAD" and e.event == "THCREATE" and e.param:
            prio_of[key] = e.param
        if e.cls == "THREAD" and e.event == "THRUNNING":
            if e.param:
                prio_of[key] = e.param
            stats["context_switches"] += 1
            stats["context_switches_per_cpu"][e.cpu] = \
                stats["context_switches_per_cpu"].get(e.cpu, 0) + 1
            running_since[key] = (e.ts_cycles, e.cpu)
            # priority-inversion check: lower-prio thread runs while a
            # higher-prio thread is blocked on a mutex on this CPU
            run_prio = prio_of.get(key, 0)
            for (bpid, btid, bprio, bcpu, bts) in blocked:
                if bcpu == e.cpu and bprio > run_prio:
                    stats["priority_inversions"].append({
                        "blocked": f"{bpid}:{btid}", "blocked_prio": bprio,
                        "running": f"{e.pid}:{e.tid}", "running_prio": run_prio,
                        "cpu": e.cpu,
                        "at_us": round(_us(e.ts_cycles, cps), 3),
                    })
            last_running[e.cpu] = key
        elif e.cls == "THREAD" and e.event in ("THSTOPPED", "THDEAD", "THNANOSLEEP",
                                                "THSEND", "THMUTEX", "THCONDVAR"):
            if key in running_since:
                start, _cpu = running_since.pop(key)
                th = stats["threads"].setdefault(
                    f"{e.pid}:{e.tid}",
                    {"pid": e.pid, "tid": e.tid, "run_us": 0.0, "runs": 0,
                     "prio": prio_of.get(key, 0)})
                th["run_us"] += _us(e.ts_cycles - start, cps)
                th["runs"] += 1
            if e.event == "THMUTEX":
                blocked.append((e.pid, e.tid, prio_of.get(key, 0), e.cpu, e.ts_cycles))
        elif e.cls == "THREAD" and e.event in ("THREADY", "THRECEIVE", "THREPLY"):
            blocked = [b for b in blocked if (b[0], b[1]) != key]

    # close still-running intervals at trace end
    if evs:
        end = evs[-1].ts_cycles
        for (pid, tid), (start, _cpu) in running_since.items():
            th = stats["threads"].setdefault(
                f"{pid}:{tid}",
                {"pid": pid, "tid": tid, "run_us": 0.0, "runs": 0,
                 "prio": prio_of.get((pid, tid), 0)})
            th["run_us"] += _us(end - start, cps)
            th["runs"] += 1
    for th in stats["threads"].values():
        th["run_us"] = round(th["run_us"], 3)

    # --- IPC latency -------------------------------------------------------
    sends = {}   # msg_id -> ts
    for e in evs:
        if e.cls != "THREAD":
            continue
        if e.event == "THSEND":
            sends[e.param] = e.ts_cycles
        elif e.event == "THRECEIVE" and e.param in sends:
            stats["ipc"]["delivery_us"].append(
                round(_us(e.ts_cycles - sends[e.param], cps), 3))
        elif e.event == "THREPLY" and e.param in sends:
            stats["ipc"]["roundtrip_us"].append(
                round(_us(e.ts_cycles - sends[e.param], cps), 3))
            stats["ipc"]["count"] += 1
    for k in ("delivery_us", "roundtrip_us"):
        vals = stats["ipc"][k]
        stats["ipc"][k + "_avg"] = round(sum(vals) / len(vals), 3) if vals else 0.0
        stats["ipc"][k + "_max"] = max(vals) if vals else 0.0

    # --- interrupts ---------------------------------------------------------
    int_open = {}
    for e in evs:
        if e.event == "INT_ENTR":
            int_open[(e.cpu, e.param)] = e.ts_cycles
            stats["interrupts"]["count"] += 1
            stats["interrupts"]["by_irq"][str(e.param)] = \
                stats["interrupts"]["by_irq"].get(str(e.param), 0) + 1
        elif e.event == "INT_EXIT" and (e.cpu, e.param) in int_open:
            dur = _us(e.ts_cycles - int_open.pop((e.cpu, e.param)), cps)
            stats["interrupts"]["duration_us"].append(round(dur, 3))
    durs = stats["interrupts"]["duration_us"]
    stats["interrupts"]["duration_us_avg"] = \
        round(sum(durs) / len(durs), 3) if durs else 0.0
    stats["interrupts"]["duration_us_max"] = max(durs) if durs else 0.0

    return stats
