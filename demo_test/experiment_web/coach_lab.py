"""Connect the pair detector to the same scoring, coaching and report pipeline as songs."""

from pathlib import Path
from threading import Lock
from uuid import uuid4

import cv2
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pthoven_vision import scoring
from pthoven_vision.live_coach import Coach, TEMPOS
from motion_lab import dispatch
from models.pair_sequence import GAP_MS, REST_MS, VERSION, PairSession

# Finger identity defines each virtual pad. No physical key/contact claim.
PADS = {"index": (8, "C4", 60, 0.25), "middle": (12, "D4", 62, 0.75)}
PATTERN = ("index", "middle", "both", "middle", "index", "both")
LEAD = 1400
CHART = dict(
    alignment_policy="paired-keys-window250.v1",
    id="pair-drill-v1",
    time_signature=(3, 4),
    evaluation_policy=dict(
        assess_onsets=True,
        assess_duration=False,
        assess_velocity=False,
        observations_must_not_be_snapped_to_reference=True,
    ),
    notes=[
        dict(
            id=f"{beat}-{name}",
            midi=midi,
            key=key,
            onset_quarter=float(beat),
            duration_quarter=0.5,
            source_measure_id=f"m{1 + beat // 3}",
        )
        for beat, label in enumerate(PATTERN)
        for name, (_, key, midi, _) in PADS.items()
        if label in (name, "both")
    ],
)


class Drill:
    def __init__(self, root, hand):
        self.hand = hand
        self.session_id = "pair-" + uuid4().hex
        self.clock_id = "media-" + self.session_id
        self.calibration_version = self.geometry_version = self.epoch = self.config_version = 1
        self.scored = 0
        self.coach = Coach(root, self.session_id)

    def prepare(self, bpm, ack):
        if bpm not in TEMPOS:
            raise ValueError("템포를 다시 선택하세요.")
        self.bpm, self.ack = bpm, ack
        self.usable, self.events = [], []
        self.previous = None
        self.frames = self.valid = 0
        self.attempt = None

    def observe(self, result, data):
        t = data["time"]
        if self.attempt is None:
            self.attempt = scoring.open_attempt(
                self, song_id=CHART["id"], bpm=self.bpm, guide_t0_ms=t + REST_MS + LEAD, chart=CHART
            )
            self.coach.apply(self.ack, self.attempt)
            self.config_version = self.attempt["context"].actual_config.config_version
        if result["state"] != "playing":
            return
        self.frames += 1
        if result["phase"] == "unknown":
            self.previous = None
            return
        self.valid += 1
        if self.previous is not None and t - self.previous <= GAP_MS:
            if self.usable and self.usable[-1]["end_ms"] == self.previous:
                self.usable[-1]["end_ms"] = t
            else:
                self.usable.append(dict(start_ms=self.previous, end_ms=t))
        self.previous = t
        for finger, (n, key, midi, pad) in PADS.items():
            if result["label"] not in (finger, "both"):
                continue
            ref = f"{self.attempt['context'].attempt_id}-{self.frames}-{finger}"
            self.events.append(
                dict(
                    schema_version="virtual-input.v1",
                    event_id="event-" + ref,
                    candidate_id="candidate-" + ref,
                    candidate_frame_id=self.frames,
                    t_ms=t,
                    emitted_ms=t,
                    source="camera_pose",
                    track_id=self.hand,
                    finger=finger,
                    kind="pose_tap_candidate",
                    contact_verified=False,
                    model_ref=VERSION,
                    policy_version=CHART["id"],
                    image_xy_normalized=data["points"][n][:2],
                    key_space_xy=[pad, 0.5],
                    virtual_key=key,
                    midi_note=midi,
                    input_status="accepted_provisional",
                    quality_flags=[],
                    evidence_refs=[ref],
                )
            )

    def export(self):
        start = dict(
            session_id=self.session_id,
            clock_id=self.clock_id,
            command_epoch=self.epoch,
            calibration_version=self.calibration_version,
            geometry_version=self.geometry_version,
            config_version=self.config_version,
        )
        return dict(
            schema_version="b02-input-run.v1",
            start=start,
            proposals=[],
            virtual_inputs=[dict(**start, **event) for event in self.events],
            quality=dict(
                finger_unknown_intervals={},
                usable_intervals=self.usable,
                unknown_intervals=[],
                denominators=dict(
                    processed_frame_count=self.frames,
                    usable_observation_count=self.valid,
                    count_scope="attempt",
                ),
            ),
        )

    def finish(self):
        score = scoring.score_attempt(self, self.attempt, self.scored + 1, self.coach.root.parent)
        self.scored += 1
        score["coach"] = self.coach.finish(self.attempt, self.coach.choose(self.attempt, score))
        return score


def add_routes(app, records):
    runs, lock = {}, Lock()

    def asset(name):
        def serve():
            return FileResponse(Path(__file__).parent / "web" / name)

        return serve

    for name in ("motion-lab.html", "motion-lab.mjs", "camera-session.mjs", "tap-live-diagnostics.mjs"):
        app.add_api_route("/" + name, asset(name), methods=["GET"], name=name)

    @app.get("/", include_in_schema=False)
    def home():
        """The drill is the main screen. The song guide stays at /index.html."""
        return RedirectResponse("/motion-lab.html?mode=pair")

    @app.get("/api/health")
    def health():
        return dict(
            pair=True,
            multi=True,
            isolation=True,
            diagnostics=True,
            drill=dict(pattern=PATTERN, lead=LEAD, tempos=TEMPOS),
        )

    @app.post("/motion")
    def motion(data: dict):
        try:
            with lock:
                result = dispatch(runs, data)
                run = runs.get(data.get("id"))
                if isinstance(run, PairSession):
                    if data["action"] == "pair_begin":
                        run.guided = data["step"] == "test" and data.get("guided") is True
                        if data["step"] != "test":
                            run.drill = None
                        if run.guided:
                            if not getattr(run, "drill", None):
                                run.drill = Drill(records, run.hand)
                            run.drill.prepare(data["bpm"], data.get("coach_ack"))
                    if (
                        data["action"] == "frame"
                        and getattr(run, "guided", False)
                        and result["state"] != "missing"
                    ):
                        run.drill.observe(result, data)
                        if result["state"] == "done":
                            result["score"] = run.drill.finish()
                return result
        except (ValueError, KeyError, IndexError, TypeError, cv2.error) as exc:
            return JSONResponse(
                dict(error=str(exc) if isinstance(exc, ValueError) else "입력 형식을 확인하세요."), 400
            )
