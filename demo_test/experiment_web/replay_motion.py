"""Offline replay of the local RGB captures. No files are written."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from models.palm_motion import Extractor, Detector, Profile, VERSION


def samples(path):
    trial = json.loads(path.read_text())
    ext = Extractor(trial["selected_finger"])
    previous = None
    for row in trial["frames"]:
        if row["tracking"]["reason"] != "ok":
            ext.previous = None
            yield None
            continue
        jpg = path.parent / "frames" / f"{row['frame_id']:06d}.jpg"
        if not row["image_saved"] or not jpg.is_file():
            continue
        data = jpg.read_bytes()
        if data == previous:
            continue
        previous = data
        gray = cv2.imdecode(
            np.frombuffer(data, np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_4
        )
        try:
            yield (
                ext.read(row["t_ms"], gray, row["landmarks"], row["world_landmarks"])
                if gray is not None
                else None
            )
        except (ValueError, cv2.error):
            ext.previous = None
            yield None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demo", type=Path, help="one normal demonstration trial.json")
    parser.add_argument("trials", type=Path, nargs="+")
    args = parser.parse_args()

    def key(path):
        trial = json.loads(path.read_text())
        return tuple(trial[k] for k in ("hand_side", "selected_finger"))

    demo = [s for s in samples(args.demo) if s is not None and s.t < 6500]
    profile = Profile.fit(
        [s for s in demo if s.t < 850], [s for s in demo if s.t >= 850]
    )
    print(
        json.dumps(
            dict(
                version=VERSION, demo=args.demo.parent.name, threshold=profile.threshold
            )
        )
    )
    for path in args.trials:
        if key(path) != key(args.demo) or path.samefile(args.demo):
            parser.error("서로 다른 기록과 동일한 손·손가락이 필요합니다.")
        stream = list(samples(path))
        detector = Detector(profile, [s for s in stream if s is not None and s.t < 850])
        events = []
        unknown = 0
        for s in stream:
            if s is not None and s.t < 850:
                continue
            result = detector.update(s)
            unknown += result["state"] == "unknown"
            if result["event"] and 1000 <= s.t < 11000:
                events.append(s.t)
        print(
            json.dumps(
                dict(
                    trial=path.parent.name,
                    candidates=len(events),
                    times_ms=events,
                    samples=len(stream),
                    unknown=unknown,
                    contact_verified=False,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
