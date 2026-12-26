"""Run both camera experiences and B-03 through B-07 on one loopback port."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
LAB = ROOT / "demo_test/experiment_web"
sys.path[:0] = [
    str(ROOT / p) for p in ("vision/src", "analysis/src", "demo_test/python_tap/src")
] + [str(LAB)]

import uvicorn
from pthoven_vision import live_coach
from pthoven_vision.api import create_app
from pthoven_vision.gemini import Gemini
from coach_lab import add_routes as add_v1
from octave import add_octave


def add_routes(app, records):
    add_v1(app, records)
    add_octave(app, records)


def app():
    return create_app(extra_routes=add_routes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8780)
    parser.add_argument(
        "--gemini",
        action="store_true",
        help="send practice scores to Gemini for coaching",
    )
    args = parser.parse_args()
    if args.gemini:
        live_coach.gemini = Gemini.from_env()
        print(f"코치 · {live_coach.gemini.model}", flush=True)
    print(
        f"Pthoven · http://127.0.0.1:{args.port}/motion-lab.html?mode=multi", flush=True
    )
    print(f"Ver 2 · http://127.0.0.1:{args.port}/v2.html", flush=True)
    uvicorn.run(app(), host="127.0.0.1", port=args.port, access_log=False)
