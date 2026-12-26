"""Run both camera experiences and B-03 through B-07 on one loopback port."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
LAB = ROOT / "demo_test/experiment_web"
sys.path[:0] = [str(ROOT / p) for p in ("vision/src", "analysis/src", "demo_test/python_tap/src")] + [
    str(LAB)
]

import uvicorn
from pthoven_vision.api import create_app
from coach_lab import add_routes


def app():
    return create_app(extra_routes=add_routes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8780)
    args = parser.parse_args()
    print(f"Pthoven · http://127.0.0.1:{args.port}/motion-lab.html?mode=pair", flush=True)
    uvicorn.run(app(), host="127.0.0.1", port=args.port, access_log=False)
