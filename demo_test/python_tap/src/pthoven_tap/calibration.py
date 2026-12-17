"""개인별 기준·들림 보정과 TIP/관절 독립 신호 구성."""
from __future__ import annotations

import numpy as np
from .geometry import (
    ANGLE_INDICES, FEATURE_NAMES, FINGERS, THUMB_ELEVATION_NAMES,
    THUMB_ELEVATION_SPACE, TIP_INDICES, extract_features, length_quality, unpack_frame,
)
from .temporal import CausalFeatureMedian

ALGORITHM = "python_tip_angles_v1"
MIN_SNR = 2.
MIN_SEPARATION = 2.5


def robust_stats(matrix):
    center = np.median(matrix, axis=0)
    mad = np.median(np.abs(matrix - center), axis=0) * 1.4826
    q1, q3 = np.percentile(matrix, [25, 75], axis=0)
    return center, np.maximum(np.maximum(mad, (q3 - q1) / 1.349), .01)


def fit_group(base, delta, noise, present, indices, min_snr=MIN_SNR):
    """Shared calibration projection for Tap Lab and the B-01 session."""
    selected = np.zeros(8, dtype=bool)
    idx = list(indices)
    selected[idx] = present[idx] & (np.abs(delta[idx]) / noise[idx] >= min_snr)
    weights = np.where(selected, 1 / noise**2, 0.)
    separation = float(np.sqrt(np.sum(weights * delta**2)))
    group = {"weights": weights.tolist(), "base": base.tolist(), "delta": delta.tolist()}
    return group, selected, separation


class CalibrationError(ValueError):
    def __init__(self, code, message, diagnostics=None):
        super().__init__(message); self.code = code; self.diagnostics = diagnostics or {}


def summarize(frames, finger, *, feature_space=None):
    if not isinstance(frames, list) or len(frames) > 5000:
        raise ValueError("보정에는 최대 5,000개의 프레임을 사용합니다.")
    rows = []; timed = []
    for frame in frames:
        try:
            world, image = unpack_frame(frame)
            feature = extract_features(world, finger, image, feature_space=feature_space)
            rows.append(feature)
            timed.append((frame.get("t_ms") if isinstance(frame, dict) else None, feature))
        except (ValueError, TypeError, KeyError, IndexError):
            pass
    if len(rows) < 5 or len(rows) < len(frames) * .7:
        raise CalibrationError("landmarks_missing", "유효한 관절 프레임이 부족합니다.", {"input_frames": len(frames), "valid_frames": len(rows)})
    matrix = np.stack([r["vector"] for r in rows])
    present = np.stack([r["present"] for r in rows]).all(axis=0)
    # Paired camera observations share the median/MAD/IQR estimator with B-01.
    # Keep the old 3D-only diagnostic format on its original estimator.
    if present.all():
        center, noise = robust_stats(matrix)
        return {"rows": rows, "filtered_rows": causal_filtered_rows(timed),
                "mean": center, "std": noise, "present": present,
                "lengths": np.median(np.stack([r["lengths"] for r in rows]), axis=0),
                "palm_width": float(np.median([r["palm_width"] for r in rows])),
                "stats": {"input_frames": len(frames), "valid_frames": len(rows),
                          "used_frames": len(rows), "outlier_frames": 0,
                          "estimator": "median_mad_iqr"}}
    # 순간적인 외곽치만 제거: 안정적인 소수만 골라 보정을 통과시키지 않는다.
    center = np.median(matrix, axis=0)
    deviation = np.linalg.norm((matrix - center)[:, present], axis=1)
    mid = np.median(deviation); mad = np.median(np.abs(deviation - mid))
    kept = [r for r, d in zip(rows, deviation) if d <= max(.03, mid + 3.5 * 1.4826 * mad)]
    if len(kept) < max(5, len(frames) * .7):
        raise CalibrationError("capture_quality_low", "추적 이상 프레임이 너무 많습니다.")
    matrix = np.stack([r["vector"] for r in kept])
    return {"rows": kept, "filtered_rows": causal_filtered_rows(timed), "mean": matrix.mean(axis=0), "std": matrix.std(axis=0), "present": present,
            "lengths": np.median(np.stack([r["lengths"] for r in kept]), axis=0),
            "palm_width": float(np.median([r["palm_width"] for r in kept])),
            "stats": {"input_frames": len(frames), "valid_frames": len(rows), "used_frames": len(kept), "outlier_frames": len(rows) - len(kept)}}


def causal_filtered_rows(timed):
    """상대 기준 판정기와 같은 5프레임·100ms 인과적 중앙값 필터를 통과한 특징.

    프레임 시각이 없거나 단조 증가하지 않는 이전 형식은 필터를 적용할 수 없어 None을 돌려준다.
    """
    times = [t for t, _ in timed]
    if not timed or any(isinstance(t, bool) or not isinstance(t, (int, float)) or not np.isfinite(t) for t in times) \
            or any(b <= a for a, b in zip(times, times[1:])):
        return None
    f = CausalFeatureMedian(); out = []
    for t, feature in timed:
        out.append(f.update(t, feature)[0])
    return out


def group_signal(feature, model, group):
    g = model["groups"][group]
    weights, delta = np.asarray(g["weights"]), np.asarray(g["delta"])
    selected = weights > 0
    if not selected.any() or not np.asarray(feature["present"])[selected].all():
        return {"valid": False, "score": None, "residual": None}
    diff = feature["vector"] - np.asarray(g["base"])
    energy = float(np.sum(weights * delta ** 2))
    if energy <= 0:
        return {"valid": False, "score": None, "residual": None}
    score = float(np.sum(weights * diff * delta) / energy)
    residual = float(np.sqrt(np.sum(weights * (diff - delta * score) ** 2) / energy))
    return {"valid": bool(-.5 <= score <= 2 and residual <= .8), "score": score, "residual": residual}


def measure(feature, model):
    geometry = length_quality(feature["lengths"], model["length_reference"], feature["palm_width"], model["palm_reference"])
    tip, angles = group_signal(feature, model, "tip"), group_signal(feature, model, "angles")
    image_visibility = feature.get("image_visibility", {"valid": True})
    valid = geometry["valid"] and tip["valid"] and angles["valid"] and image_visibility["valid"]
    score = (tip["score"] + angles["score"]) / 2 if tip["score"] is not None and angles["score"] is not None else None
    return {"valid": bool(valid), "score": score, "tip": tip, "angles": angles, "geometry": geometry,
            "image_visibility": image_visibility,
            "tip_local": feature["tip_local"], "tip_image": feature["tip_image"],
            "tip_vector": ((feature["vector"] - np.asarray(model["groups"]["tip"]["base"])) * np.sqrt(model["groups"]["tip"]["weights"]) /
                           max(float(np.sqrt(np.sum(np.asarray(model["groups"]["tip"]["weights"]) * np.asarray(model["groups"]["tip"]["delta"]) ** 2))), 1e-9)).tolist(),
            "confidence": float(geometry["confidence"] / (1 + (tip["residual"] or 0) + (angles["residual"] or 0)))}


def calibrate(rest_frames, lift_frames, finger):
    if finger not in FINGERS:
        raise ValueError("지원하지 않는 손가락입니다.")
    try:
        return _calibrate(rest_frames, lift_frames, finger)
    except CalibrationError as error:
        if finger != "thumb" or error.code != "angles_unobservable":
            raise
        return _calibrate(rest_frames, lift_frames, finger, feature_space=THUMB_ELEVATION_SPACE)


def _calibrate(rest_frames, lift_frames, finger, *, feature_space=None):
    rest = summarize(rest_frames, finger, feature_space=feature_space)
    lift = summarize(lift_frames, finger, feature_space=feature_space)
    feature_names = THUMB_ELEVATION_NAMES if feature_space == THUMB_ELEVATION_SPACE else FEATURE_NAMES
    delta = lift["mean"] - rest["mean"]
    noise = np.maximum(np.maximum(rest["std"], lift["std"]), .01)
    snr = np.abs(delta) / noise
    present = rest["present"] & lift["present"]
    model = {"algorithm": ALGORITHM, "finger": finger, "length_reference": rest["lengths"].tolist(),
             "palm_reference": rest["palm_width"], "groups": {}, "contact_verified": False}
    diagnostics = {"algorithm": ALGORITHM, "finger": finger, "rest": rest["stats"], "lift": lift["stats"], "groups": {}, "phases": {}, "problems": []}
    if feature_space is not None:
        model["feature_space"] = feature_space
        diagnostics["feature_space"] = feature_space
    for name, indices in [("tip", TIP_INDICES), ("angles", ANGLE_INDICES)]:
        group, selected, separation = fit_group(rest["mean"], delta, noise, present, indices)
        model["groups"][name] = group
        diagnostics["groups"][name] = {"selected": [feature_names[i] for i in np.flatnonzero(selected)], "separation": separation,
                                       "snr": {feature_names[i]: float(snr[i]) for i in indices if present[i]}}
        if not selected.any() or separation < MIN_SEPARATION:
            diagnostics["problems"].append(f"{name}_unobservable")
    if not diagnostics["problems"]:
        for phase, summary in [("rest", rest), ("lift", lift)]:
            target = 0 if phase == "rest" else 1

            def motion_quality(rows):
                observed = [measure(r, model) for r in rows]
                noise = {g: float(np.sqrt(np.mean([(r[g]["score"] - target) ** 2 for r in observed]))) for g in ("tip", "angles")}
                motion = [r["tip"]["valid"] and r["angles"]["valid"] and
                          (max(r["tip"]["score"], r["angles"]["score"]) <= .2 if phase == "rest" else min(r["tip"]["score"], r["angles"]["score"]) >= .55) for r in observed]
                return observed, noise, motion

            # 원본 프레임 품질(이전 기준)은 진단에 남긴다. 상대 기준 판정기는 5프레임 인과적
            # 중앙값을 거친 특징을 쓰므로, 시각이 있는 기록은 같은 필터를 거친 특징으로
            # 판정 가능 비율을 평가한다. 들림 폭이 작은 약지처럼 원본 떨림이 들림 폭 대비 큰
            # 손가락이 런타임보다 엄격한 조건으로 탈락하지 않게 한다. 모델 가중치는 바꾸지 않는다.
            raw_observed, raw_noise, raw_motion = motion_quality(summary["rows"])
            filtered = summary.get("filtered_rows")
            if filtered:
                observed, noise_scores, motion_ready = motion_quality(filtered); quality_filter = "causal_feature_median"
            else:
                observed, noise_scores, motion_ready = raw_observed, raw_noise, raw_motion; quality_filter = "none"
            ready = [motion and r["geometry"]["valid"] and r["image_visibility"]["valid"] for motion, r in zip(motion_ready, observed)]
            raw_ready = [motion and r["geometry"]["valid"] and r["image_visibility"]["valid"] for motion, r in zip(raw_motion, raw_observed)]
            geometry = [r["geometry"] for r in observed]
            segment_errors = np.asarray([g["segment_errors"] for g in geometry])
            segment_names = ["CMC–MCP", "MCP–IP", "IP–TIP"] if finger == "thumb" else ["MCP–PIP", "PIP–DIP", "DIP–TIP"]
            diagnostics["phases"][phase] = {"score_noise": noise_scores, "ready_ratio": float(np.mean(ready)),
                "motion_ready_ratio": float(np.mean(motion_ready)), "quality_filter": quality_filter,
                "raw_score_noise": raw_noise, "raw_ready_ratio": float(np.mean(raw_ready)), "raw_motion_ready_ratio": float(np.mean(raw_motion)),
                "geometry_ready_ratio": float(np.mean([g["valid"] for g in geometry])),
                "visibility_ready_ratio": float(np.mean([r["image_visibility"]["valid"] for r in observed])),
                "valid_motion_rejected_by_geometry_ratio": float(np.mean([motion and not r["geometry"]["valid"] for motion, r in zip(motion_ready, observed)])),
                "length_rejected_ratio": float(np.mean([not g["valid"] for g in geometry])),
                "shape_rejected_ratio": float(np.mean([g["shape_error"] > .3 for g in geometry])),
                "scale_rejected_ratio": float(np.mean([g["relative_scale"] < .5 or g["relative_scale"] > 1.8 for g in geometry])),
                "common_scale": float(np.median([g["common_scale"] for g in geometry])),
                "relative_scale": float(np.median([g["relative_scale"] for g in geometry])),
                "shape_error": float(np.median([g["shape_error"] for g in geometry])),
                "shape_error_p95": float(np.percentile([g["shape_error"] for g in geometry], 95)),
                "shape_limit": .3,
                "segments": {name: {"median_error": float(np.median(segment_errors[:, i])),
                                    "p95_error": float(np.percentile(segment_errors[:, i], 95)),
                                    "rejected_ratio": float(np.mean(segment_errors[:, i] > .3))}
                             for i, name in enumerate(segment_names)},
                "old_normalized_length_error": float(np.median([g["raw_error"] for g in geometry]))}
            if max(noise_scores.values()) > .3:
                diagnostics["problems"].append(f"{phase}_score_unstable")
            if np.mean(ready) < .7:
                if diagnostics["phases"][phase]["visibility_ready_ratio"] < .7:
                    diagnostics["problems"].append(f"{phase}_out_of_frame")
                elif np.mean(motion_ready) >= .7 and diagnostics["phases"][phase]["geometry_ready_ratio"] < .7:
                    diagnostics["problems"].append(f"{phase}_geometry_unstable")
                elif np.mean(motion_ready) < .7:
                    diagnostics["problems"].append(f"{phase}_motion_not_separable")
                else:
                    diagnostics["problems"].append(f"{phase}_combined_quality_low")
    if diagnostics["problems"]:
        raise CalibrationError(diagnostics["problems"][0], "TIP·관절 또는 길이 관측이 보정 조건을 만족하지 않습니다. 상세 진단을 확인하세요.", diagnostics)
    model["diagnostics"] = diagnostics
    return model


def diagnostic_text(d):
    lines = ["Python 판정 · TIP 궤적 + 관절각 · 공통 스케일/국소 왜곡 분리"]
    if d.get("feature_space") == THUMB_ELEVATION_SPACE:
        lines.append("엄지 보정 · 손바닥 평면에 대한 마디 기울기로 들림을 비교합니다.")
    for k, label in [("rest", "기준"), ("lift", "들림")]:
        if k in d:
            s = d[k]; lines.append(f"{label}: {s.get('used_frames', 0)}/{s.get('input_frames', 0)}프레임 사용")
    for group, label in [("tip", "TIP"), ("angles", "관절각")]:
        if group in d.get("groups", {}):
            g = d["groups"][group]; lines.append(f"{label}: {', '.join(g['selected']) or '구분 가능한 특징 없음'} · 자세 차이 {g['separation']:.2f}")
    for phase, p in d.get("phases", {}).items():
        label = "기준" if phase == "rest" else "들림"
        lines.extend([f"{label} 점수 변동: TIP {p['score_noise']['tip']:.1%} / 관절 {p['score_noise']['angles']:.1%}",
                      f"{label} 동작 신호 통과 {p.get('motion_ready_ratio', p['ready_ratio']):.0%} · 길이 통과 {p.get('geometry_ready_ratio', 1-p['length_rejected_ratio']):.0%}",
                      f"{label} 판정 가능 {p['ready_ratio']:.0%} · 길이 보류 {p['length_rejected_ratio']:.0%}",
                      f"  국소 왜곡 보류 {p['shape_rejected_ratio']:.0%} · 극단 배율 보류 {p['scale_rejected_ratio']:.0%}",
                      f"{label} 공통 배율 {p['common_scale']:.3f} · 손바닥 대비 배율 {p['relative_scale']:.3f}",
                      f"{label} 국소 길이 왜곡 {p['shape_error']:.1%} · 이전 방식 길이 오차 {p['old_normalized_length_error']:.1%}"])
        if p.get("quality_filter") == "causal_feature_median":
            lines.append(f"  판정기와 같은 5프레임 인과 중앙값 기준 · 필터 전 원본: 점수 변동 TIP {p['raw_score_noise']['tip']:.1%} / 관절 {p['raw_score_noise']['angles']:.1%} · 동작 신호 통과 {p['raw_motion_ready_ratio']:.0%} · 판정 가능 {p['raw_ready_ratio']:.0%}")
        if "shape_error_p95" in p:
            lines.append(f"  국소 왜곡 중앙값 {p['shape_error']:.1%} / 95백분위 {p['shape_error_p95']:.1%} · 프레임별 허용 {p['shape_limit']:.0%}")
        for name, s in p.get("segments", {}).items():
            lines.append(f"  {name}: 중앙 오차 {s['median_error']:.1%} · 95백분위 {s['p95_error']:.1%} · 기준 초과 {s['rejected_ratio']:.0%}")
    if d.get("problems"):
        reasons = []
        for problem in d["problems"]:
            phase = "기준" if problem.startswith("rest_") else "들림"
            if problem.endswith("geometry_unstable"):
                reasons.append(f"{problem} · {phase}의 TIP·관절 신호는 구분되지만 길이 검사를 통과한 프레임이 부족합니다.")
            elif problem.endswith("motion_not_separable"):
                reasons.append(f"{problem} · {phase}의 TIP·관절 동작 신호를 안정적으로 구분하지 못합니다.")
            else:
                reasons.append(problem)
        lines.append("보류 사유: " + " / ".join(reasons))
    lines.append("물리 접촉·실제 높이는 확인하지 않습니다.")
    return "\n".join(lines)
