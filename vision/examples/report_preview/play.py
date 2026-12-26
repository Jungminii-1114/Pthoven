"""Synthetic practice session: a whole song, four attempts. Only the player is made up.

The taps go through the product scorer, coach, tempo command and comparison (B-03 to B-07).
"""

import json
from pathlib import Path
import random
import subprocess
from types import SimpleNamespace
from uuid import uuid4

from pthoven_vision import scoring
from pthoven_vision.live_coach import Coach

ROOT = Path(__file__).resolve().parents[3]
SONG = "schumann-op68-03-m1-8"
KEYS = {"C4": (60, "thumb"), "D4": (62, "index"), "E4": (64, "middle"), "F4": (65, "ring"), "G4": (67, "pinky")}
FRAME = 33

# One entry per attempt. Note numbers start at 1. skip: no tap. swap: another key. extra: one more tap after.
# hidden: the camera loses the hand for these notes. late: habit in ms per key. rush: ms gained per note.
ATTEMPTS = [
    dict(skip=[7, 12, 22, 25], swap={9: "F4", 14: "D4", 24: "F4"}, extra={16: "D4"}, hidden=[],
         late={"F4": 85, "G4": 60}, rush=-4.0, jitter=38),
    dict(skip=[12, 25], swap={9: "F4", 24: "F4"}, extra={}, hidden=[],
         late={"F4": 70, "G4": 45}, rush=-2.4, jitter=30),
    dict(skip=[], swap={24: "F4"}, extra={}, hidden=[18, 19],
         late={"F4": 48, "G4": 22}, rush=-0.8, jitter=20),
    dict(skip=[25], swap={}, extra={}, hidden=[],
         late={"F4": 52, "G4": 30}, rush=-1.6, jitter=23),
]


class Run:
    """The B-02 output shape of one input run, filled with made-up taps."""

    calibration_version = geometry_version = epoch = config_version = 1

    def __init__(self, records):
        self.records = records
        self.session_id = "report-" + uuid4().hex
        self.clock_id = "media-" + self.session_id
        self.coach = Coach(records, self.session_id)
        self.now = 1000.0
        self.count = 0

    def tap(self, t, key):
        midi, finger = KEYS[key]
        ref = f"tap-{uuid4().hex}"
        self.events.append(dict(
            schema_version="virtual-input.v1", event_id="event-" + ref, candidate_id="candidate-" + ref,
            candidate_frame_id=int(t // FRAME), t_ms=t, emitted_ms=t, source="camera_pose", track_id="Right",
            finger=finger, kind="pose_tap_candidate", contact_verified=False, model_ref="synthetic",
            policy_version=SONG, image_xy_normalized=[0.5, 0.5], key_space_xy=[0.5, 0.5], virtual_key=key,
            midi_note=midi, input_status="accepted_provisional", quality_flags=[], evidence_refs=[ref]))

    def export(self):
        start = dict(session_id=self.session_id, clock_id=self.clock_id, command_epoch=self.epoch,
                     calibration_version=self.calibration_version, geometry_version=self.geometry_version,
                     config_version=self.config_version)
        frames = int(sum(i["end_ms"] - i["start_ms"] for i in self.usable) // FRAME)
        return dict(schema_version="b02-input-run.v1", start=start, proposals=[],
                    virtual_inputs=[{**start, **e} for e in self.events],
                    quality=dict(finger_unknown_intervals={}, usable_intervals=self.usable, unknown_intervals=[],
                                 denominators=dict(processed_frame_count=frames, usable_observation_count=frames,
                                                   count_scope="attempt")))

    def play(self, plan, bpm, ack, rng):
        t0 = self.now + 4000
        attempt = scoring.open_attempt(self, song_id=SONG, bpm=bpm, guide_t0_ms=t0)
        self.coach.apply(ack, attempt)
        self.config_version = attempt["context"].actual_config.config_version
        self.events, end = [], attempt["context"].end_ms
        notes = attempt["chart"]["notes"]
        at = [t0 + n["onset_quarter"] * 60000 / bpm for n in notes]
        for i, (note, onset) in enumerate(zip(notes, at), 1):
            if i in plan["skip"] or i in plan["hidden"]:
                continue
            key = plan["swap"].get(i, note["key"])
            off = plan["late"].get(note["key"], 0) + plan["rush"] * i + rng.gauss(0, plan["jitter"])
            # Camera frames are 33 ms apart, so a tap can only land on a frame.
            self.tap(round((onset + max(-230, min(230, off))) / FRAME) * FRAME, key)
            if i in plan["extra"]:
                self.tap(round((onset + 0.5 * 60000 / bpm) / FRAME) * FRAME, plan["extra"][i])
        self.events.sort(key=lambda e: e["t_ms"])
        self.usable = [dict(start_ms=self.now, end_ms=end + 500)]
        if plan["hidden"]:
            a, b = at[plan["hidden"][0] - 1] - 300, at[plan["hidden"][-1] - 1] + 300
            self.usable = [dict(start_ms=self.now, end_ms=a), dict(start_ms=b, end_ms=end + 500)]
        self.count += 1
        score = scoring.score_attempt(self, attempt, self.count, self.records)
        score["coach"] = self.coach.finish(attempt, self.coach.choose(attempt, score))
        self.now = end + 1500
        return score

    def accept(self, command):
        """Same browser module the page uses when the player presses the tempo button."""
        request = dict(ticket=command["ticket"], state=command["state"], policy=command["policy"],
                       next_attempt=command["next_id"], client_now_ms=self.now, client_expiry_ms=self.now + 5000)
        out = subprocess.check_output(["node", str(ROOT / "vision/examples/dh_command_client.mjs")],
                                      input=json.dumps(request), text=True)
        return json.loads(out)["applied"]["data"]


def practice(folder):
    """Four attempts: 66 BPM, two tempo cuts the coach proposes, then 60 BPM picked by the player."""
    rng, run = random.Random(7), Run(Path(folder))
    scores, bpm, ack = [], 66, None
    for i, plan in enumerate(ATTEMPTS):
        scores.append(run.play(plan, bpm, ack, rng))
        command = scores[-1]["coach"].get("command")
        ack = run.accept(command) if command and i < 2 else None
        bpm = ack["applied_values"]["bpm"] if ack else 60
    records = [json.loads(line) for line in (Path(folder) / f"{run.session_id}.jsonl").read_text().splitlines()]
    return SimpleNamespace(session_id=run.session_id, scores=scores, records=records)
