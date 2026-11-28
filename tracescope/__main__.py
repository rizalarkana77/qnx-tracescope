"""QNX TraceScope — host tool for QNX kernel traces.

Usage:
  python3 -m tracescope gen  [--seed N] [--out samples/demo.qtr]
  python3 -m tracescope parse <file.qtr|trace.txt> [--json]
  python3 -m tracescope stats <file>
  python3 -m tracescope serve [--port 8765] [--trace file]
"""

import argparse
import json
import sys

from . import generator, parser, stats


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tracescope", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gen", help="generate a synthetic trace")
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--out", default="samples/demo.qtr")
    g.add_argument("--text-out", default=None, help="also write traceprinter-style text")

    p = sub.add_parser("parse", help="parse a trace and print a summary")
    p.add_argument("file")
    p.add_argument("--json", action="store_true")

    s = sub.add_parser("stats", help="print statistics as JSON")
    s.add_argument("file")

    v = sub.add_parser("serve", help="serve the web UI")
    v.add_argument("--port", type=int, default=8765)
    v.add_argument("--trace", default=None, help="trace file to preload")

    args = ap.parse_args(argv)

    if args.cmd == "gen":
        trace = generator.generate(seed=args.seed)
        parser.write_binary(trace, args.out)
        print(f"wrote {args.out}: {len(trace.events)} events, "
              f"{trace.duration_us:.1f} us, {trace.header['cpu_num']} CPUs")
        if args.text_out:
            with open(args.text_out, "w") as f:
                f.write(generator.to_traceprinter_text(trace))
            print(f"wrote {args.text_out} (traceprinter-style text)")

    elif args.cmd == "parse":
        trace = parser.parse_file(args.file)
        if args.json:
            print(json.dumps(trace.to_dict(), indent=1))
        else:
            h = trace.header
            print(f"{args.file}: {h.get('format')} sys={h.get('sysname')} "
                  f"machine={h.get('machine')} cpus={h.get('cpu_num')} "
                  f"cps={h.get('cycles_per_sec')}")
            print(f"events={len(trace.events)} duration={trace.duration_us:.1f} us")
            for e in trace.events[:10]:
                print(" ", e)

    elif args.cmd == "stats":
        trace = parser.parse_file(args.file)
        print(json.dumps(stats.compute(trace), indent=1))

    elif args.cmd == "serve":
        from .server import serve
        serve(port=args.port, trace_path=args.trace)


if __name__ == "__main__":
    sys.exit(main())
