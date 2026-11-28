"""Parsers for QNX kernel traces.

Two input formats are supported:

1. TraceScope binary container (``.qtr``) — a compact binary format modelled
   on the QNX ``.kev`` kernel event file produced by ``tracelogger``:
   a fixed header (magic, version, cycles/sec, CPU count, system name)
   followed by a linear stream of fixed-size event records carrying a
   64-bit cycle timestamp, CPU id, event class/event codes and the
   pid/tid/param triple that traceprinter prints for THREAD events.
   See README.md for the byte layout. The bundled generator writes this
   format so the tool can be demoed without a QNX target.

2. ``traceprinter`` text output — the real thing. On a QNX 8.0 target (or
   host with the SDP) run::

       tracelogger -f trace.kev        # capture on target
       traceprinter -f trace.kev > trace.txt

   and load ``trace.txt`` here. Lines look like::

       t:0x4f854048 CPU:00 THREAD  :THCREATE      pid:1511472 tid:1
       t:0x4f854140 CPU:00 THREAD  :THRUNNING     pid:1511472 tid:1

   The header block printed by traceprinter (TRACE_CYCLES_PER_SEC,
   TRACE_CPU_NUM, TRACE_SYSNAME, ...) is parsed when present.
"""

import re
import struct

from .events import CLASSES, EVENTS, Event, Trace

MAGIC = b"QNXTRC01"
HEADER_LEN = 128
EVENT_SIZE = 24
_HEADER = struct.Struct("<8sHBBI Q I I 16s 16s Q I")   # 76 bytes, padded to 128
_EVENT = struct.Struct("<QIIHBBI")                     # 24 bytes


def write_binary(trace, path):
    """Serialise a Trace to the TraceScope binary container."""
    h = trace.header
    header = _HEADER.pack(
        MAGIC, 1, 0, 0, HEADER_LEN,
        h.get("cycles_per_sec", 1_000_000_000),
        h.get("cpu_num", 1),
        EVENT_SIZE,
        h.get("sysname", "QNX").encode()[:16],
        h.get("machine", "x86pc").encode()[:16],
        h.get("boot_time_unix", 0),
        len(trace.events),
    )
    header = header + b"\x00" * (HEADER_LEN - len(header))
    from .events import CLASS_CODES, EVENT_CODES
    with open(path, "wb") as f:
        f.write(header)
        for e in trace.events:
            f.write(_EVENT.pack(
                e.ts_cycles, e.pid, e.tid,
                EVENT_CODES.get(e.cls, {}).get(e.event, 0),
                e.cpu, CLASS_CODES.get(e.cls, 9), e.param,
            ))


def parse_binary(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < HEADER_LEN or data[:8] != MAGIC:
        raise ValueError("not a TraceScope binary trace (bad magic)")
    (magic, version, endian, _res, header_len, cps, cpu_num, ev_size,
     sysname, machine, boot_time, num_events) = _HEADER.unpack_from(data, 0)
    if endian != 0:
        raise ValueError("big-endian traces are not supported yet")
    if ev_size != EVENT_SIZE:
        raise ValueError(f"unsupported event size {ev_size}")
    header = {
        "format": "tracescope-binary", "version": version,
        "cycles_per_sec": cps, "cpu_num": cpu_num,
        "sysname": sysname.split(b"\x00")[0].decode(errors="replace"),
        "machine": machine.split(b"\x00")[0].decode(errors="replace"),
        "boot_time_unix": boot_time, "declared_events": num_events,
    }
    events = []
    off = header_len
    while off + EVENT_SIZE <= len(data):
        ts, pid, tid, ev_code, cpu, cls_code, param = _EVENT.unpack_from(data, off)
        cls = CLASSES.get(cls_code, "USER")
        event = EVENTS.get(cls, {}).get(ev_code, f"EV{ev_code}")
        events.append(Event(ts, cpu, cls, event, pid, tid, param))
        off += EVENT_SIZE
    events.sort(key=lambda e: e.ts_cycles)
    return Trace(header, events)


# --------------------------------------------------------------------------
# traceprinter text format
# --------------------------------------------------------------------------

_LINE = re.compile(
    r"t:0x([0-9a-fA-F]+)\s+CPU:(\d+)\s+(\S+)\s*:(\S+)?\s*(.*)$")
_HDR = re.compile(r"TRACE_([A-Z_]+)::\s*(.+)$")
_KV = re.compile(r"(\w+):([^\s]+)")


def parse_traceprinter_text(text):
    header = {"format": "traceprinter-text", "cycles_per_sec": 1_000_000_000,
              "cpu_num": 1, "sysname": "QNX", "machine": "unknown"}
    events = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = _HDR.search(line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if key == "CYCLES_PER_SEC":
                header["cycles_per_sec"] = int(val)
            elif key == "CPU_NUM":
                header["cpu_num"] = int(val)
            elif key == "SYSNAME":
                header["sysname"] = val
            elif key == "MACHINE":
                header["machine"] = val
            elif key == "SYS_RELEASE":
                header["sys_release"] = val
            elif key == "FILE_NAME":
                header["file_name"] = val
            continue
        m = _LINE.match(line)
        if not m:
            continue
        ts = int(m.group(1), 16)
        cpu = int(m.group(2))
        cls = m.group(3).strip()
        event = (m.group(4) or "").strip()
        rest = m.group(5) or ""
        kv = dict(_KV.findall(rest))
        pid = int(kv.get("pid", 0)) if kv.get("pid", "0").lstrip("-").isdigit() else 0
        tid = int(kv.get("tid", 0)) if kv.get("tid", "0").lstrip("-").isdigit() else 0
        param = 0
        for key in ("param", "coid", "scoid", "ret_val", "inkernel"):
            if key in kv:
                try:
                    param = int(kv[key], 0)
                except ValueError:
                    param = 0
                break
        extra = {k: v for k, v in kv.items() if k not in ("pid", "tid")}
        events.append(Event(ts, cpu, cls, event, pid, tid, param, extra))
    events.sort(key=lambda e: e.ts_cycles)
    if events:
        header["cpu_num"] = max(header["cpu_num"], max(e.cpu for e in events) + 1)
    return Trace(header, events)


def parse_file(path):
    """Auto-detect format by magic / extension and parse."""
    with open(path, "rb") as f:
        head = f.read(8)
    if head == MAGIC:
        return parse_binary(path)
    with open(path, "r", errors="replace") as f:
        return parse_traceprinter_text(f.read())
