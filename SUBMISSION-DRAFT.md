# Devpost submission draft — QNX Global Hackathon (NOT submitted)

**Project name:** QNX TraceScope

**Tagline:** Turn QNX kernel traces into an interactive timeline — see
scheduling, IPC latency and priority inversion at a glance.

**Category:** Host tool for QNX 8.0 development (runs on the development
host; analyses traces captured from QNX 8.0 targets).

## Inspiration
`tracelogger` + `traceprinter` are powerful, but their output is a wall
of text. Finding a priority inversion or an IPC latency spike in 100k
lines of `THRUNNING`/`THSEND` events is painful. TraceScope renders the
same data as a per-CPU timeline with the statistics computed for you.

## What it does
- Parses real `traceprinter` text output (header + event lines, QNX SAT
  class/event taxonomy, 64-bit cycle timestamps) and a compact binary
  container modelled on the QNX `.kev` format.
- Interactive web UI: per-CPU timeline lanes, thread running bars,
  interrupt/IPC/mutex markers, zoom + scroll, per-class filters.
- Statistics: context switches, per-thread CPU time, IPC delivery and
  round-trip latency (THSEND→THRECEIVE→THREPLY), interrupt handler
  duration, and automatic priority-inversion suspects.
- Ships a deterministic synthetic trace generator (2 CPUs, IPC, IRQs,
  one planted priority-inversion episode) so anyone can try it without
  a QNX target; real traces load via the upload button.

## How we built it
Pure Python 3 stdlib (no dependencies) + vanilla JS/canvas UI. Event
taxonomy and the traceprinter line format come from the public QNX
System Analysis Toolkit documentation. The SDP is deliberately not
required on the host — TraceScope consumes the documented output of
`tracelogger`/`traceprinter`, which keeps it usable on any dev machine.

## Challenges
- Pairing IPC events correctly (send/receive/reply by message id) and
  closing running intervals on every blocking event (THSEND, THMUTEX,
  THNANOSLEEP, …), not just THSTOPPED.
- Detecting priority inversion from the stream: a thread blocked in
  THMUTEX while a lower-priority thread runs on the same CPU.
- The build VM has ~7.7 GB RAM (below the SDP 8.0 8 GB minimum), so the
  project is architected as an SDP-free host tool; QEMU validation is
  planned on a bigger host (steps in README).

## Accomplishments
- 6 unit tests green, including hand-computed statistics verified
  against a known event stream.
- Demo trace (2,600 events, 2 CPUs): 650 context switches, 75 IPC
  round-trips, 146 interrupts, planted priority inversion detected.
- Web UI + JSON API + file upload smoke-tested end to end.

## What's next
- Validate against a real QNX 8.0 QEMU guest trace (plan in README).
- Parse the raw `.kev` binary directly (currently via traceprinter
  text, the documented interchange format).
- Wide/fast-mode kernel-call argument decoding, per-CPU utilisation
  heatmap, trace diffing.

## Built with
Python 3 (stdlib), HTML/CSS/JS canvas. No external dependencies.

## Try it
```
python3 -m tracescope gen --out samples/demo.qtr
python3 -m tracescope serve --trace samples/demo.qtr   # http://127.0.0.1:8765/
```
