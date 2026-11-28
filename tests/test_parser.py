"""Unit tests: binary round-trip, traceprinter-text parsing, stats correctness.

Run:  python3 -m unittest discover -s tests -v
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tracescope import generator, parser, stats  # noqa: E402
from tracescope.events import Event, Trace  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(__file__), "fixture_traceprinter.txt")


class TestBinaryRoundTrip(unittest.TestCase):
    def test_generate_parse_roundtrip(self):
        trace = generator.generate(seed=7)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.qtr")
            parser.write_binary(trace, path)
            back = parser.parse_binary(path)
        self.assertEqual(len(back.events), len(trace.events))
        self.assertEqual(back.header["cpu_num"], 2)
        self.assertEqual(back.header["cycles_per_sec"], 1_000_000_000)
        self.assertEqual(back.events[0].event, "TRACE_START")
        ts = [e.ts_cycles for e in back.events]
        self.assertEqual(ts, sorted(ts))

    def test_bad_magic_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "bad.qtr")
            with open(path, "wb") as f:
                f.write(b"NOTATRACE" + b"\x00" * 200)
            with self.assertRaises(ValueError):
                parser.parse_binary(path)


class TestTraceprinterText(unittest.TestCase):
    def test_fixture_parses(self):
        trace = parser.parse_file(FIXTURE)
        self.assertEqual(trace.header["cycles_per_sec"], 736629000)
        self.assertEqual(trace.header["cpu_num"], 1)
        self.assertEqual(trace.header["sysname"], "QNX")
        kinds = {(e.cls, e.event) for e in trace.events}
        self.assertIn(("THREAD", "THCREATE"), kinds)
        self.assertIn(("THREAD", "THRUNNING"), kinds)
        self.assertIn(("PROCESS", "PROCCREATE_NAME"), kinds)

    def test_text_roundtrip_of_generated(self):
        trace = generator.generate(seed=3)
        text = generator.to_traceprinter_text(trace)
        back = parser.parse_traceprinter_text(text)
        self.assertEqual(len(back.events), len(trace.events))
        self.assertEqual(back.header["cycles_per_sec"], 1_000_000_000)


class TestStats(unittest.TestCase):
    def _hand_trace(self):
        # 1 GHz: 1 cycle = 1 ns. Thread 10:1 runs 100us, IPC round trip 50us.
        ev = [
            Event(0, 0, "THREAD", "THCREATE", 10, 1, 20),
            Event(0, 0, "THREAD", "THCREATE", 20, 1, 10),
            Event(1000, 0, "THREAD", "THRUNNING", 10, 1, 20),
            Event(101000, 0, "THREAD", "THSTOPPED", 10, 1),          # 100 us run
            Event(200000, 0, "THREAD", "THSEND", 10, 1, 7),
            Event(210000, 0, "THREAD", "THRECEIVE", 20, 1, 7),       # 10 us delivery
            Event(250000, 0, "THREAD", "THREPLY", 20, 1, 7),         # 50 us round trip
            Event(300000, 0, "INT_ENTR", "INT_ENTR", 0, 0, 11),
            Event(305000, 0, "INT_EXIT", "INT_EXIT", 0, 0, 11),      # 5 us handler
            Event(400000, 0, "THREAD", "THRUNNING", 20, 1, 10),
            Event(500000, 0, "THREAD", "THSTOPPED", 20, 1),
        ]
        return Trace({"cycles_per_sec": 1_000_000_000, "cpu_num": 1}, ev)

    def test_hand_computed_stats(self):
        s = stats.compute(self._hand_trace())
        self.assertEqual(s["context_switches"], 2)
        self.assertAlmostEqual(s["threads"]["10:1"]["run_us"], 100.0, places=3)
        self.assertEqual(s["ipc"]["count"], 1)
        self.assertAlmostEqual(s["ipc"]["delivery_us_avg"], 10.0, places=3)
        self.assertAlmostEqual(s["ipc"]["roundtrip_us_avg"], 50.0, places=3)
        self.assertEqual(s["interrupts"]["count"], 1)
        self.assertAlmostEqual(s["interrupts"]["duration_us_avg"], 5.0, places=3)

    def test_generated_trace_stats_sane(self):
        trace = generator.generate(seed=42)
        s = stats.compute(trace)
        self.assertGreater(s["context_switches"], 50)
        self.assertGreater(s["ipc"]["count"], 0)
        self.assertGreater(s["interrupts"]["count"], 0)
        self.assertGreaterEqual(len(s["priority_inversions"]), 1,
                                "generator plants one inversion episode")
        total_run = sum(t["run_us"] for t in s["threads"].values())
        self.assertGreater(total_run, 0)


if __name__ == "__main__":
    unittest.main()
