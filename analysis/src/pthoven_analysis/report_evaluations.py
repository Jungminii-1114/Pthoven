"""Deterministic B-07 statements from replayed B-03 evaluations."""
from .evaluation_links import HAND_METRICS, TEMPO_METRICS, digest
from .report_contracts import ReportClaim


LABELS = {
    "pitch_accuracy_ratio": "음정 정확도",
    "hand_compliance_ratio": "지정 손 준수율",
    "strict_hand_accuracy_ratio": "StrictHandAccuracy",
    "timing_mae_ms": "타이밍 MAE",
    "estimated_bpm": "추정 BPM",
    "tempo_error_ratio": "상대 BPM 오차",
    "tempo_accuracy_ratio": "템포 정확도",
    "tempo_cv": "템포 변동계수",
    "tempo_stability_ratio": "템포 안정성",
}
HANDS = {"left": "왼손", "right": "오른손"}


def _fmt(value, key):
    if value is None:
        return "미측정"
    if key.endswith("_ratio"):
        return f"{value:.2%}"
    if key == "tempo_cv":
        return f"{value:.4f}"
    return f"{value:.2f}" + ("ms" if key.endswith("_ms") else " BPM")


def evaluation_claims(kind, saved, snapshot):
    prefix = f"시도 {snapshot.attempt_id}"
    revision = digest(saved)
    refs = (snapshot.snapshot_id, snapshot.alignment_ref, snapshot.quality_ref)

    def claim(name, text, limitation=False):
        return ReportClaim(claim_id=f"evaluation:{name}:{revision}",
            section="uncertainties" if limitation else "observations",
            claim_type="uncertainty" if limitation else "observation",
            statement=f"{prefix} · {text}", session_id=snapshot.session_id,
            attempt_ids=(snapshot.attempt_id,), evidence_refs=refs)

    if kind == "hand":
        for hand, label in HANDS.items():
            m = getattr(saved, hand)
            values = [f"{LABELS[k]} {_fmt(getattr(m, k), k)}({m.denominators[k]}개)"
                      for k in HAND_METRICS]
            coverage = _fmt(m.evaluation_coverage_ratio, "coverage_ratio")
            known = m.denominators["evaluation_coverage_ratio"]
            yield claim(hand, f"{label} 담당 음표 {m.expected_note_count}개. "
                        f"평가 가능 비율 {coverage}({m.evaluable_note_count}/{known}개). "
                        + ", ".join(values) + ".")
            if m.reasons:
                yield claim(hand+"-limits", f"{label} 평가 제한 및 판정 근거 · " + ", ".join(m.reasons), True)
        if saved.unassigned_note_count:
            yield claim("unassigned", f"담당 손 정보가 없는 음표 {saved.unassigned_note_count}개를 제외했습니다.", True)
    else:
        m = saved.metrics
        values = [f"추정 {_fmt(m.estimated_bpm, 'estimated_bpm')}"]
        values.extend(f"{LABELS[k]} {_fmt(getattr(m, k), k)}" for k in TEMPO_METRICS[1:])
        yield claim("tempo", f"목표 {m.target_bpm:g} BPM. " + ", ".join(values)
                    + f". 평가 가능 간격 {m.valid_interval_count}/{m.expected_interval_count}개"
                    + f"({_fmt(m.tempo_coverage_ratio, 'coverage_ratio')}).")
        if m.reason_codes:
            lines = []
            if m.measurement_status == "limited":
                lines.append("일부 간격 또는 적은 표본에서 얻은 값이므로 전체 연주로 일반화할 수 없습니다.")
            if m.estimated_bpm is None:
                lines.append(f"BPM 추정에 유효 간격 {saved.policy.min_bpm_interval_count}개가 필요합니다.")
            if m.tempo_cv is None:
                lines.append(f"안정성 측정에 유효 간격 {saved.policy.min_stability_interval_count}개가 필요합니다.")
            codes = sorted({r for i in saved.intervals for r in i.reason_codes})
            yield claim("tempo-limits", " ".join(lines + [", ".join(m.reason_codes + codes)]), True)


def change_claims(result, comparison):
    report = result.comparability_report
    revision = digest(comparison)
    scope = dict(session_id=report.session_id,
        attempt_ids=(report.before_attempt_id, report.after_attempt_id),
        evidence_refs=(result.comparison_id, report.before_snapshot_ref, report.after_snapshot_ref))

    def limitation(name, text):
        return ReportClaim(claim_id=f"evaluation:{result.comparison_id}:{name}:{revision}",
                           section="uncertainties", claim_type="uncertainty", statement=text, **scope)

    if comparison.changed_conditions:
        a, b = comparison.target_bpms
        tempo = f"목표 BPM이 {a:g}에서 {b:g}로 변경됐습니다. " if a != b else ""
        yield limitation("conditions", tempo + "연습 조건이 달라 동일 조건의 실력 향상으로 해석할 수 없습니다. "
                         + ", ".join(comparison.changed_conditions))
    for name, problems in (("손별", comparison.hand_issues), ("템포", comparison.tempo_issues)):
        if problems:
            yield limitation(name, f"{name} 비교 보류 · " + ", ".join(problems))
    for change in (*comparison.hand_changes, *comparison.tempo_changes):
        hand, _, key = change.metric.rpartition(".")
        label = (HANDS[hand]+" " if hand else "") + LABELS[key]
        size = f"공통 {'음표' if hand else '간격'} {change.denominator}/{change.eligible}개"
        if change.delta is None:
            yield limitation(change.metric, f"{label} 변화 미측정({size}). " + ", ".join(change.reasons))
            continue
        if key.endswith("_ratio"):
            delta = f"{change.delta*100:+.2f}%p"
        else:
            delta = ("+" if change.delta > 0 else "") + _fmt(change.delta, key)
        text = f"{label} {_fmt(change.before, key)} → {_fmt(change.after, key)} ({delta}, {size})."
        yield ReportClaim(claim_id=f"evaluation:{result.comparison_id}:{change.metric}:{revision}",
                          claim_type="conditional_change", section="changes", metric_name=change.metric,
                          unit="bpm" if key == "estimated_bpm" else "ms" if key.endswith("_ms") else "ratio",
                          value=change.delta, denominator=change.denominator,
                          excluded_count=change.eligible-change.denominator, statement=text, **scope)
    if any(c.reasons and c.delta is not None for c in comparison.tempo_changes):
        yield limitation("common-tempo", "템포 비교는 양쪽에서 유효한 공통 간격에 한정됩니다. "
                         "표본 제한이 있어 전체 연주를 대표하지 않습니다.")
