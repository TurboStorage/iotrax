"""Local check for ioTraX: runs the IOMonitor smoke tests in tests/ with stubbed GUI, psutil and PDH.

No window is built, no real disk counter is read, and CSV output goes to a temp folder. Run from the repo root:
    python check.py
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    cmd = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]
    rc = subprocess.call(cmd, cwd=ROOT)
    subprocess.call([sys.executable, "lint_log.py"], cwd=ROOT)
    return rc


if __name__ == "__main__":
    sys.exit(main())
