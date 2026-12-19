"""RGB 프레임·손 좌표·영상 라벨을 로컬 captures/rgb/<trial_id>/ 에 보관한다.

frames/000000.jpg  브라우저가 손 추적에 넣은 것과 같은 스냅샷의 원본 프레임
summary.json       시행 목록에 쓰는 요약
trial.json         frame_id별 시각·좌표·추적 상태 (image_saved는 디스크에서 확인)
labels/<검토자>.json 엄지·약지 구간 라벨. 구간이 없는 프레임은 '검토 안 함'이다.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LABEL_FINGERS = ("thumb", "index", "middle", "ring", "pinky")
LABELS = ("tap_attempt", "non_tap", "unknown")
_ID = re.compile(r"[0-9A-Za-z_-]{1,40}")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_frame_id(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{secrets.token_hex(4)}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    os.replace(temporary, path)


class RgbStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._lock = threading.Lock()

    def _dir(self, trial_id: str) -> Path:
        path = self.root / trial_id
        if not _ID.fullmatch(trial_id) or not path.is_dir():
            raise ValueError("RGB 시행을 찾을 수 없습니다.")
        return path

    def _label_path(self, trial_id: str, reviewer: Any) -> Path:
        if not isinstance(reviewer, str) or not _ID.fullmatch(reviewer):
            raise ValueError("검토자 ID는 영문·숫자·_·- 40자 이하로 입력하세요.")
        return self._dir(trial_id) / "labels" / f"{reviewer}.json"

    def frame_path(self, trial_id: str, frame_id: int) -> Path:
        return self._dir(trial_id) / "frames" / f"{frame_id:06d}.jpg"

    def start(self) -> dict[str, Any]:
        trial_id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
        (self.root / trial_id / "frames").mkdir(parents=True)
        return {"trial_id": trial_id}

    def save_frame(self, trial_id: str, frame_id: int, body: bytes) -> dict[str, Any]:
        path = self.frame_path(trial_id, frame_id)
        if not body.startswith(b"\xff\xd8"):
            raise ValueError("JPEG 프레임이 아닙니다.")
        if (path.parents[1] / "trial.json").exists():
            raise ValueError("이미 저장을 마친 시행입니다.")
        try:
            with path.open("xb") as file:
                file.write(body)
        except FileExistsError as exc:
            raise ValueError("이미 저장한 프레임 ID입니다.") from exc
        return {"ok": True}

    def finish(self, trial_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        directory, rows = self._dir(trial_id), payload.get("frames")
        if not isinstance(rows, list) or not rows:
            raise ValueError("저장할 프레임이 없습니다.")
        previous = None
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or row.get("frame_id") != index:
                raise ValueError("frame_id는 0부터 빠짐없이 이어져야 합니다.")
            t_ms = row.get("t_ms")
            if not _is_number(t_ms) or (previous is not None and t_ms <= previous):
                raise ValueError("프레임 시각은 증가해야 합니다.")
            for key in ("landmarks", "world_landmarks"):
                points = row.get(key)
                if points is not None and not (isinstance(points, list) and len(points) == 21):
                    raise ValueError("손 좌표는 21개이거나 비어 있어야 합니다.")
            previous = t_ms
            row["image_saved"] = self.frame_path(trial_id, index).is_file()
        with self._lock:
            # 응답만 유실된 저장은 다시 받되, 라벨이 붙은 뒤에는 원본을 바꾸지 않는다.
            if (directory / "labels").exists():
                raise ValueError("라벨이 있는 시행은 다시 저장할 수 없습니다.")
            _write_json(directory / "trial.json", {
                **payload, "schema_version": 1, "kind": "pthoven_rgb_trial", "trial_id": trial_id,
                "contact_verified": False, "truth": None})
            summary = self._summary(trial_id, payload)
            _write_json(directory / "summary.json", summary)
        return summary

    @staticmethod
    def _summary(trial_id: str, trial: dict[str, Any]) -> dict[str, Any]:
        rows = trial["frames"]
        return {"trial_id": trial_id, "frames": len(rows),
                "missing_images": sum(not row["image_saved"] for row in rows),
                "missing_landmarks": sum(row.get("landmarks") is None for row in rows),
                **{key: trial.get(key) for key in (
                    "person_id", "session_id", "setup_id", "scenario", "selected_finger", "duration_ms")}}

    def trials(self) -> dict[str, Any]:
        found = sorted(self.root.glob("*/summary.json"), reverse=True)
        return {"trials": [json.loads(path.read_text(encoding="utf-8")) for path in found]}

    def trial(self, trial_id: str) -> dict[str, Any]:
        path = self._dir(trial_id) / "trial.json"
        if not path.is_file():
            raise ValueError("저장을 마치지 못한 시행입니다.")
        return json.loads(path.read_text(encoding="utf-8"))

    def labels(self, trial_id: str, reviewer: Any) -> dict[str, Any]:
        path = self._label_path(trial_id, reviewer)
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        return {"reviewer": reviewer, "revision": 0, "intervals": []}

    def save_labels(self, trial_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        path = self._label_path(trial_id, payload.get("reviewer"))
        rows = self.trial(trial_id)["frames"]
        intervals = self._check_intervals(payload.get("intervals"), rows)
        with self._lock:
            current = self.labels(trial_id, payload["reviewer"])
            if payload.get("base_revision") != current["revision"]:
                raise ValueError("다른 창에서 라벨을 먼저 저장했습니다. 시행을 다시 불러오세요.")
            saved = {"schema_version": 1, "kind": "pthoven_rgb_labels", "trial_id": trial_id,
                     "reviewer": payload["reviewer"], "revision": current["revision"] + 1,
                     "updated_at": datetime.now(timezone.utc).isoformat(), "evidence": "rgb_review",
                     "contact_verified": False, "intervals": intervals}
            _write_json(path, saved)
        return saved

    @staticmethod
    def _check_intervals(intervals: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not isinstance(intervals, list):
            raise ValueError("라벨 구간 목록이 필요합니다.")
        clean = []
        for item in intervals:
            if not isinstance(item, dict) or item.get("finger") not in LABEL_FINGERS or item.get("label") not in LABELS:
                raise ValueError("손가락 또는 라벨 종류가 올바르지 않습니다.")
            first, last = item.get("first_frame_id"), item.get("last_frame_id")
            if not (_is_frame_id(first) and _is_frame_id(last) and 0 <= first <= last < len(rows)):
                raise ValueError("라벨 구간이 시행 범위를 벗어났습니다.")
            if item["label"] == "tap_attempt" and not (rows[first]["image_saved"] and rows[last]["image_saved"]):
                raise ValueError("RGB 이미지가 없는 프레임은 타건 시도의 시작·끝이 될 수 없습니다.")
            clean.append({"finger": item["finger"], "label": item["label"],
                          "first_frame_id": first, "last_frame_id": last,
                          "first_t_ms": rows[first]["t_ms"], "last_t_ms": rows[last]["t_ms"]})
        clean.sort(key=lambda item: (item["first_frame_id"], item["finger"]))
        for finger in LABEL_FINGERS:
            own = [item for item in clean if item["finger"] == finger]
            if any(b["first_frame_id"] <= a["last_frame_id"] for a, b in zip(own, own[1:])):
                raise ValueError("같은 손가락의 라벨 구간이 겹칩니다.")
        return clean


RGB = RgbStore(Path(__file__).resolve().parents[1] / "captures" / "rgb")
