"""Smoke tests for the IOMonitor core of ioTraX: rate math, history and CSV logging.

The GUI, psutil, matplotlib and the Windows PDH API are replaced with stubs before ioTraX is imported. No window is
built, no real disk counter is read, and CSV output goes to a temp folder. win32pdh is blocked on purpose so the
psutil latency fallback is the path under test.
"""

import importlib
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class _Anything(types.ModuleType):
    """A module whose every other attribute is a MagicMock, so GUI and plotting names exist but do nothing."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        value = mock.MagicMock(name=f"{self.__name__}.{name}")
        setattr(self, name, value)
        return value


def _stub(name):
    module = _Anything(name)
    sys.modules[name] = module
    return module


class _Counters:
    def __init__(self, read_bytes=0, write_bytes=0, read_count=0, write_count=0, read_time=0, write_time=0):
        self.read_bytes = read_bytes
        self.write_bytes = write_bytes
        self.read_count = read_count
        self.write_count = write_count
        self.read_time = read_time
        self.write_time = write_time


_FAKE_COUNTERS = {"PhysicalDrive0": _Counters()}

psutil = _stub("psutil")
psutil.disk_io_counters = lambda perdisk=False: dict(_FAKE_COUNTERS)
for name in ("customtkinter", "tkinter", "tkinter.filedialog", "tkinter.messagebox", "matplotlib",
             "matplotlib.pyplot", "matplotlib.backends", "matplotlib.backends.backend_tkagg",
             "matplotlib.animation", "matplotlib.figure"):
    _stub(name)
sys.modules["customtkinter"].CTk = object  # App subclasses CTk at import time; the GUI itself is never built
sys.modules["win32pdh"] = None  # ImportError inside ioTraX, so _HAS_PDH is False

ioTraX = importlib.import_module("ioTraX")


class _FakeClock:
    def __init__(self, now):
        self.now = now

    def time(self):
        return self.now

    def strftime(self, fmt):
        return "2026-12-05 00:00:00"


class IOMonitorTests(unittest.TestCase):
    def setUp(self):
        _FAKE_COUNTERS["PhysicalDrive0"] = _Counters()
        self.clock = _FakeClock(100.0)
        self.patch = mock.patch.object(ioTraX, "time", self.clock)
        self.patch.start()
        self.monitor = ioTraX.IOMonitor()

    def tearDown(self):
        self.monitor.stop_logging()
        self.patch.stop()

    def test_rates_are_computed_from_counter_deltas(self):
        _FAKE_COUNTERS["PhysicalDrive0"] = _Counters(
            read_bytes=2 * 1024 * 1024, write_bytes=1024 * 1024, read_count=10, write_count=5,
            read_time=50, write_time=25,
        )
        self.clock.now = 102.0  # two seconds later
        self.monitor.update()
        h = self.monitor.history["PhysicalDrive0"]
        self.assertAlmostEqual(h["read_speed"][-1], 1.0)   # 2 MiB over 2 s
        self.assertAlmostEqual(h["write_speed"][-1], 0.5)  # 1 MiB over 2 s
        self.assertAlmostEqual(h["iops"][-1], 7.5)         # 15 ops over 2 s
        self.assertAlmostEqual(h["read_size"][-1], 204.8)  # 2 MiB / 10 ops, in KB
        self.assertAlmostEqual(h["read_latency"][-1], 5.0)  # psutil fallback: read_time / read_count

    def test_no_elapsed_time_changes_nothing(self):
        before = len(self.monitor.history["PhysicalDrive0"]["iops"])
        self.monitor.update()  # clock has not moved
        self.assertEqual(len(self.monitor.history["PhysicalDrive0"]["iops"]), before)

    def test_history_is_capped_at_max_samples(self):
        for i in range(1, ioTraX.MAX_SAMPLES + 5):
            _FAKE_COUNTERS["PhysicalDrive0"] = _Counters(read_bytes=i, read_count=i)
            self.clock.now = 100.0 + i
            self.monitor.update()
        self.assertEqual(len(self.monitor.history["PhysicalDrive0"]["read_speed"]), ioTraX.MAX_SAMPLES)

    def test_logging_writes_header_and_rows_to_temp_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.monitor.start_logging(tmp, "fixture")
            _FAKE_COUNTERS["PhysicalDrive0"] = _Counters(read_bytes=1024 * 1024, read_count=1)
            self.clock.now = 101.0
            self.monitor.update()
            self.monitor.stop_logging()
            files = [f for f in os.listdir(tmp) if f.startswith("fixture_") and f.endswith(".csv")]
            self.assertEqual(len(files), 1)
            lines = Path(tmp, files[0]).read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("Timestamp,Read MB/s"))
            self.assertEqual(len(lines), 2)
            self.assertIn("2026-12-05 00:00:00", lines[1])

    def test_log_names_are_unpredictable_and_never_reuse_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.monitor.start_logging(tmp, "same")
            self.monitor.stop_logging()
            self.monitor.start_logging(tmp, "same")
            self.monitor.stop_logging()
            self.assertEqual(len([f for f in os.listdir(tmp) if f.startswith("same_")]), 2)


if __name__ == "__main__":
    unittest.main()
