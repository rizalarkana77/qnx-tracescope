"""TraceScope event model + QNX trace event taxonomy.

Class and event names follow the public QNX System Analysis Toolkit
documentation (docs.qnx.com, "Classes and events" / traceprinter utility):

  Classes: CONTROL, INT_ENTR, INT_EXIT, THREAD, VTHREAD, PROCESS, COMM,
           KER_CALL, KER_EXIT, SYSTEM, USER, PMU
  THREAD events: THCREATE, THRUNNING, THREADY, THSTOPPED, THSEND,
           THRECEIVE, THREPLY, THMUTEX, THCONDVAR, THNANOSLEEP, THJOIN,
           THINTR, THSEM, THWAITPAGE, THDEAD, THDESTROY, ...
  PROCESS events: PROCCREATE, PROCCREATE_NAME, PROCDESTROY, PROCDESTROY_NAME

Timestamps are CPU clock cycles (64-bit), exactly like the `clk_time`
field that traceprinter prints. Convert with cycles_per_sec from the
trace header.
"""

# Class codes used in the TraceScope binary container.
CLASSES = {
    0: "CONTROL",
    1: "INT_ENTR",
    2: "INT_EXIT",
    3: "THREAD",
    4: "PROCESS",
    5: "COMM",
    6: "KER_CALL",
    7: "KER_EXIT",
    8: "SYSTEM",
    9: "USER",
    10: "VTHREAD",
    11: "PMU",
}
CLASS_CODES = {v: k for k, v in CLASSES.items()}

# Event codes, grouped per class. Names match traceprinter labels.
EVENTS = {
    "CONTROL": {0: "TIME", 1: "BUFFER", 2: "TRACE_START", 3: "TRACE_STOP"},
    "INT_ENTR": {0: "INT_ENTR"},
    "INT_EXIT": {0: "INT_EXIT"},
    "THREAD": {
        0: "THCREATE", 1: "THRUNNING", 2: "THREADY", 3: "THSTOPPED",
        4: "THSEND", 5: "THRECEIVE", 6: "THREPLY", 7: "THMUTEX",
        8: "THCONDVAR", 9: "THNANOSLEEP", 10: "THJOIN", 11: "THINTR",
        12: "THSEM", 13: "THWAITPAGE", 14: "THDEAD", 15: "THDESTROY",
        16: "THSIGSUSPEND", 17: "THSIGWAITINFO", 18: "THNET_SEND",
        19: "THNET_REPLY",
    },
    "PROCESS": {
        0: "PROCCREATE", 1: "PROCCREATE_NAME",
        2: "PROCDESTROY", 3: "PROCDESTROY_NAME",
    },
    "COMM": {0: "SND", 1: "RCV", 2: "RPLY", 3: "SND_PULSE_EXE", 4: "RCV_PULSE"},
    "KER_CALL": {0: "MSG_SENDV", 1: "MSG_RECEIVE", 2: "MSG_REPLY",
                 3: "THREAD_CREATE", 4: "THREAD_DESTROY", 5: "SYNCMUTEX_LOCK",
                 6: "SYNCMUTEX_UNLOCK", 7: "CLOCK_TIME"},
    "KER_EXIT": {0: "MSG_SENDV", 1: "MSG_RECEIVE", 2: "MSG_REPLY",
                 3: "THREAD_CREATE", 4: "THREAD_DESTROY", 5: "SYNCMUTEX_LOCK",
                 6: "SYNCMUTEX_UNLOCK", 7: "CLOCK_TIME"},
    "SYSTEM": {0: "SYS_START", 1: "SYS_STOP"},
    "USER": {0: "USER_EVENT"},
    "VTHREAD": {0: "VTHCREATE", 1: "VTHRUNNING", 2: "VTHREADY", 3: "VTHDEAD"},
    "PMU": {0: "PMU_TYPE", 1: "PMU_COUNTER"},
}
EVENT_CODES = {
    cls: {name: code for code, name in table.items()}
    for cls, table in EVENTS.items()
}


class Event:
    __slots__ = ("ts_cycles", "cpu", "cls", "event", "pid", "tid", "param", "extra")

    def __init__(self, ts_cycles, cpu, cls, event, pid=0, tid=0, param=0, extra=None):
        self.ts_cycles = int(ts_cycles)
        self.cpu = int(cpu)
        self.cls = cls
        self.event = event
        self.pid = int(pid)
        self.tid = int(tid)
        self.param = int(param)
        self.extra = extra or {}

    def to_dict(self, cycles_per_sec=1_000_000_000):
        return {
            "ts_cycles": self.ts_cycles,
            "ts_us": round(self.ts_cycles * 1_000_000 / cycles_per_sec, 3),
            "cpu": self.cpu,
            "class": self.cls,
            "event": self.event,
            "pid": self.pid,
            "tid": self.tid,
            "param": self.param,
            "extra": self.extra,
        }

    def __repr__(self):
        return (f"<Event t={self.ts_cycles} cpu={self.cpu} {self.cls}:{self.event} "
                f"pid={self.pid} tid={self.tid} param={self.param}>")


class Trace:
    """A parsed trace: header metadata + ordered events."""

    def __init__(self, header, events):
        self.header = header          # dict
        self.events = events          # list[Event], sorted by ts_cycles
        self.cycles_per_sec = header.get("cycles_per_sec", 1_000_000_000)

    @property
    def duration_us(self):
        if not self.events:
            return 0.0
        span = self.events[-1].ts_cycles - self.events[0].ts_cycles
        return span * 1_000_000 / self.cycles_per_sec

    def to_dict(self):
        return {
            "header": self.header,
            "duration_us": round(self.duration_us, 3),
            "event_count": len(self.events),
            "events": [e.to_dict(self.cycles_per_sec) for e in self.events],
        }
