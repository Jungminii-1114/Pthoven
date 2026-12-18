"""B-03 스냅샷과 품질 기록을 B-04 코칭 입력(스냅샷 + 근거)으로 바꾼다.

값을 새로 계산하지 않는다. B-03이 계산하지 못한 지표는 None과 사유로 그대로 넘긴다.
"""
from pthoven_analysis.contracts import PracticeSnapshot as B03Snapshot, QualityAssessment

from .coaching_contracts import Evidence, PracticeSnapshot


class B04InputError(ValueError):
    """스냅샷과 품질 기록이 같은 시도를 가리키지 않는다."""


def coaching_inputs(snapshot: B03Snapshot, quality: QualityAssessment) -> tuple[PracticeSnapshot, dict[str, Evidence]]:
    if quality.quality_id != snapshot.quality_ref:
        raise B04InputError("QUALITY_REF_MISMATCH")
    for field in ("session_id", "attempt_id", "clock_id", "command_epoch", "calibration_version", "geometry_version"):
        if getattr(quality, field) != getattr(snapshot, field):
            raise B04InputError(f"QUALITY_{field.upper()}_MISMATCH")
    if quality.config_version != snapshot.actual_config.config_version:
        raise B04InputError("QUALITY_CONFIG_VERSION_MISMATCH")

    config = snapshot.actual_config.model_dump()
    coaching = PracticeSnapshot(
        snapshot_id=snapshot.snapshot_id, state_version=snapshot.state_version, session_id=snapshot.session_id,
        attempt_id=snapshot.attempt_id, exercise_ref=snapshot.exercise_ref, clock_id=snapshot.clock_id,
        actual_config=config, calibration_version=snapshot.calibration_version,
        geometry_version=snapshot.geometry_version, command_epoch=snapshot.command_epoch,
        observation_status=snapshot.observation_status, contact_verified=False,
        metrics=snapshot.metrics.model_dump(), denominators=snapshot.denominators.model_dump(),
        evidence_refs=[f"metrics:{snapshot.snapshot_id}", f"quality:{snapshot.snapshot_id}"],
        unknown_intervals=[row.model_dump(mode="json") for row in quality.unknown_intervals])

    scope = dict(session_id=snapshot.session_id, attempt_id=snapshot.attempt_id,
                 exercise_ref=snapshot.exercise_ref, versions=coaching.versions())
    # 주장 검증(verify_evidence_bindings)은 {value, unit}만 가진 항목만 받는다. 나머지는 별도 키에 둔다.
    metrics = {item.metric_name: {"value": item.value, "unit": item.unit} for item in snapshot.metric_evidence}
    details = {item.metric_name: {"denominator": item.denominator, "excluded_count": item.excluded_count,
                                  "formula_version": item.formula_version} for item in snapshot.metric_evidence}
    unavailable = {item.metric_name: item.reason_code for item in snapshot.unavailable_metrics}
    evidence = [
        Evidence(evidence_ref=coaching.evidence_refs[0], kind="metrics", **scope, values={
            **metrics, "metric_details": details, "unavailable_reasons": unavailable,
            "source_refs": [snapshot.alignment_ref, snapshot.quality_ref, snapshot.actual_config_ref]}),
        Evidence(evidence_ref=coaching.evidence_refs[1], kind="observation_quality", **scope, values={
            "usable_duration_ms": {"value": quality.denominators.usable_duration_ms, "unit": "ms"},
            "unknown_duration_ms": {"value": quality.denominators.unknown_duration_ms, "unit": "ms"},
            "unknown_interval_count": {"value": len(quality.unknown_intervals), "unit": "count"},
            "observation_status": snapshot.observation_status,
            "reason_codes": list(snapshot.observation_reason_codes),
            "contact_verified": False, "source_refs": [quality.quality_id]}),
    ]
    return coaching, {item.evidence_ref: item for item in evidence}
