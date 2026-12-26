"""Build the sample detailed report from a synthetic practice session.

The taps are made up. Everything after them is the product code.
Run from the project root: vision/.venv/bin/python vision/examples/report_preview/make_report.py
"""

from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "analysis/src"))

from play import practice  # noqa: E402
from pthoven_vision.session_report import load, render  # noqa: E402

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        played = practice(folder)
        data = load(folder, played.session_id, played.scores[-1]["attempt_id"])
    (HERE / "report.html").write_text(render(data, ROOT / "vision/web", sample=True), encoding="utf-8")
    print(HERE / "report.html")
