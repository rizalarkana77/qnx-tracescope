# QNX TraceScope

**A lightweight host tool that turns QNX kernel traces into an interactive
timeline** — built for the QNX Global Hackathon (host-tool category).

QNX developers capture kernel traces with `tracelogger` and read them with
`traceprinter`, but the output is a wall of text. TraceScope parses that
trace and renders it the way you actually debug scheduling problems:
per-CPU lanes of running threads, IPC markers, interrupt markers, mutex
blocks, zoom/filter controls, and the statistics that matter — context
switches, per-thread CPU time, IPC round-trip latency, interrupt handler
duration, and priority-inversion suspects.

No QNX SDP installation is required to run TraceScope: it is a pure
Python 3 (stdlib-only) host tool that runs on any Linux/macOS/Windows
development machine. To analyse a **real** trace from a QNX 8.0 target,
capture it on the target and feed TraceScope the `traceprinter` output
(see "Using a real QNX 8.0 trace" below).

## Quick start

```sh
cd qnx-tracescope
python3 -m tracescope gen --out samples/demo.qtr --text-out samples/demo-traceprinter.txt
python3 -m tracescope serve --port 8765 --trace samples/demo.qtr
# open http://127.0.0.1:8765/
```

CLI:

```sh
python3 -m tracescope parse  samples/demo.qtr            # summary
python3 -m tracescope parse  samples/demo.qtr --json     # full JSON
python3 -m tracescope stats  samples/demo.qtr            # statistics JSON
python3 -m tracescope parse  samples/demo-traceprinter.txt
```

Tests (stdlib `unittest`, no dependencies):

```sh
python3 -m unittest discover -s tests -v
```

## What the UI shows

- **Stat cards** — event count, trace duration, context switches, IPC
  round-trips with avg/max latency, interrupt count + handler duration,
  priority-inversion suspects.
- **Timeline canvas** — one lane per CPU; coloured bars are thread
  running intervals (colour = `pid:tid`, hover for priority and exact
  µs range); ▲ interrupt entry, ● IPC send/receive/reply, ▮ mutex block.
  Zoom + scroll sliders and per-class filter checkboxes.
- **Threads table** — priority, run count, total CPU time, share.
- **Priority-inversion suspects** — moments where a high-priority thread
  sits blocked in `THMUTEX` while a lower-priority thread runs on the
  same CPU.
- **Event table** — first 200 events matching the active filter.
- **Upload** — drop in a `.qtr` binary or a `traceprinter` `.txt` file
  and the whole view re-renders.

## Supported trace formats

### 1. `traceprinter` text output (real QNX traces)

The format produced by the QNX `traceprinter` utility
(docs.qnx.com → *traceprinter*), e.g.:

```
TRACEPRINTER version 1.02
 -- HEADER FILE INFORMATION --
    TRACE_CYCLES_PER_SEC:: 736629000
        TRACE_CPU_NUM:: 1
        TRACE_SYSNAME:: QNX
 -- KERNEL EVENTS --
t:0x4f854048 CPU:00 THREAD  :THCREATE      pid:1511472 tid:1
t:0x4f854140 CPU:00 THREAD  :THRUNNING     pid:1511472 tid:1
```

TraceScope parses the header block (`TRACE_CYCLES_PER_SEC`,
`TRACE_CPU_NUM`, `TRACE_SYSNAME`, `TRACE_MACHINE`, `TRACE_SYS_RELEASE`)
and every event line (`t:` 64-bit cycle timestamp, `CPU:`, class,
event, `pid:`/`tid:`/other params). Event class and event names follow
the QNX System Analysis Toolkit taxonomy: `CONTROL`, `INT_ENTR`,
`INT_EXIT`, `THREAD` (`THCREATE`, `THRUNNING`, `THREADY`, `THSTOPPED`,
`THSEND`, `THRECEIVE`, `THREPLY`, `THMUTEX`, `THNANOSLEEP`, …),
`PROCESS`, `COMM`, `KER_CALL`, `KER_EXIT`, `SYSTEM`, `USER`, `PMU`.

### 2. TraceScope binary container (`.qtr`, for demos/tests)

A compact binary format modelled on the QNX `.kev` kernel-event file
(header + linear stream of fixed-size event records), written by the
bundled synthetic-trace generator so the tool can be demoed and tested
without a QNX target. Layout (little-endian):

**Header — 128 bytes**

| Offset | Size | Field |
|---|---|---|
| 0 | 8 | magic `QNXTRC01` |
| 8 | 2 | version (1) |
| 10 | 1 | endianness (0 = little) |
| 11 | 1 | reserved |
| 12 | 4 | header length (128) |
| 16 | 8 | cycles per second |
| 24 | 4 | CPU count |
| 28 | 4 | event record size (24) |
| 32 | 16 | sysname (NUL-padded) |
| 48 | 16 | machine (NUL-padded) |
| 64 | 8 | boot time (unix) |
| 72 | 4 | declared event count |
| 76 | 52 | padding |

**Event record — 24 bytes**

| Offset | Size | Field |
|---|---|---|
| 0 | 8 | timestamp (CPU cycles, u64) |
| 8 | 4 | pid |
| 12 | 4 | tid |
| 16 | 2 | event code (per class) |
| 18 | 1 | CPU id |
| 19 | 1 | class code |
| 20 | 4 | param (priority for THCREATE/THRUNNING, message id for IPC, IRQ for interrupts) |

## Architecture

```
tracescope/
  events.py     event model + QNX class/event taxonomy
  parser.py     .qtr binary parser + traceprinter-text parser (auto-detect)
  generator.py  deterministic synthetic QNX trace (2 CPUs, IPC, IRQs,
                one planted priority-inversion episode)
  stats.py      context switches, per-thread CPU time, IPC latency
                (THSEND→THRECEIVE→THREPLY), IRQ duration, inversion scan
  server.py     stdlib HTTP server: static UI + /api/trace + /api/upload
  __main__.py   CLI: gen / parse / stats / serve
web/            index.html + app.js (canvas timeline) + style.css
tests/          unittest suite + a traceprinter-format fixture
samples/        generated demo trace (.qtr + traceprinter-style .txt)
```

Statistics are computed from the event stream exactly the way a QNX
developer reads them off `traceprinter`: running intervals are
`THRUNNING`→(`THSTOPPED`/`THSEND`/`THMUTEX`/…), IPC latency pairs
`THSEND`/`THRECEIVE`/`THREPLY` by message id, interrupt duration pairs
`INT_ENTR`/`INT_EXIT` per CPU+IRQ.

## Using a real QNX 8.0 trace

1. On the QNX 8.0 target (or QEMU guest built with `mkqnximage`):
   `tracelogger -f /tmp/trace.kev` while your workload runs.
2. Copy `trace.kev` to the host and render it:
   `traceprinter -f trace.kev > trace.txt`
3. Load `trace.txt` in TraceScope (upload button, or
   `python3 -m tracescope serve --trace trace.txt`).

### Validation plan on QNX 8.0 (QEMU)

- Install QNX SDP 8.0 via QNX Everywhere on a host with ≥8 GB RAM
  (the build VM used for this hackathon entry has ~7.7 GB total, so the
  SDP install is intentionally **not** done there — TraceScope itself
  needs no SDP).
- Build a QEMU x86_64 image with `mkqnximage`, boot it
  (`qemu-system-x86_64`, guest RAM 1 GB, SSH on localhost:2222).
- Run a small message-passing workload (two processes exchanging
  `MsgSend`/`MsgReceive`/`MsgReply`), capture with `tracelogger`,
  convert with `traceprinter`, and verify TraceScope's IPC latency and
  context-switch numbers against the raw traceprinter output.

## Verification done

- 6 unit tests pass (`python3 -m unittest discover -s tests`): binary
  round-trip, bad-magic rejection, traceprinter fixture parsing
  (header `TRACE_CYCLES_PER_SEC=736629000` honoured), generated-text
  round-trip, hand-computed stats (100 µs run, 10 µs IPC delivery,
  50 µs round trip, 5 µs IRQ handler), generated-trace sanity
  (context switches > 50, IPC + IRQs present, planted priority
  inversion detected).
- Demo trace: 2,600 events over ~41.9 ms on 2 CPUs → 650 context
  switches, 75 IPC round-trips, 146 interrupts, 5 inversion suspects.
- Web UI smoke-tested: `GET /` 200, `/api/trace` JSON, `/api/upload`
  accepts the traceprinter-text sample and re-renders (2,600 events).

## License

MIT. QNX, Neutrino and traceprinter are trademarks of BlackBerry QNX;
this is an independent host tool that reads their documented output
format.
