"""Read-only B-04/B-05 evidence for one explicitly scoped intervention per bundle."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from typing import Protocol

from .contracts import PracticeSnapshot, AlignmentResult, QualityAssessment
from .intervention_adapter import adapt_intervention
from .b06 import B06Context, B06Result
from .reassessment_readiness import ComparisonInputs, check_readiness
from .report_contracts import ReportClaim, ReportEvidenceReference
from .storage import PracticeStore


class ExternalEvidenceReader(Protocol):
    def read(self, reference: ReportEvidenceReference) -> dict | None:
        """Return fresh authorized JSON, None if absent, ValueError on conflict."""
        ...


KEYS = {"coach_plan": "decision_id", "validated_plan": "validation_id",
        "command_ticket": "command_id", "application_ack": "command_id",
        "intervention_record": "intervention_id", "execution_context": "baseline_snapshot_ref",
        "evidence_index": None}


class OfflineEvidenceReader:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def read(self, reference: ReportEvidenceReference) -> dict | None:
        kind = reference.evidence_kind
        if kind not in KEYS:
            raise ValueError("UNKNOWN_SOURCE")
        try:
            data = json.loads((self.directory / f"{kind}.json").read_bytes())
        except FileNotFoundError:
            return None
        if not isinstance(data, dict):
            raise ValueError("INVALID_SOURCE")
        key = KEYS[kind]
        if key:
            _require(data.get(key) == reference.evidence_ref)
        if "session_id" in data:
            _require(data["session_id"] == reference.session_id)
        if "attempt_ref" in data:
            _require(reference.attempt_ids == (data["attempt_ref"],))
        return data


def _require(ok):
    if not ok:
        raise ValueError("EXTERNAL_EVIDENCE_CONFLICT")


def _digest(data):
    return sha256(json.dumps(data, sort_keys=True, allow_nan=False,
                             separators=(",", ":")).encode()).hexdigest()


def _focus(plan, index, snapshot, alignment, quality, ticket):
    """Only render a single B03-backed error range, never the model's free text."""
    sid = snapshot.snapshot_id
    refs = plan["evidence_refs"]
    _require(plan["action"] == "intervene" and sid in refs and len(set(refs)) == len(refs))
    by_kind = {}
    for key in refs:
        row = index[key]
        _require(row["evidence_ref"] == key and row["session_id"] == snapshot.session_id
                 and row["attempt_id"] == snapshot.attempt_id
                 and row["exercise_ref"] == snapshot.exercise_ref
                 and row["versions"] == ticket["expected_versions"])
        values = {k: v["value"] for k, v in row["values"].items()}
        if key == sid:
            _require(values["source_snapshot"] == snapshot.model_dump(mode="json"))
        else:
            _require(values["query_snapshot_ref"] == sid
                     and values["query_state_version"] == snapshot.state_version)
        _require(row["kind"] not in by_kind)
        by_kind[row["kind"]] = values

    segment = by_kind["get_segment_evidence"]
    tracking = by_kind["get_tracking_summary"]
    for item in (segment, tracking):
        _require(item["source_snapshot_ref"] == sid and item["quality_ref"] == snapshot.quality_ref
                 and item["source_attempt_id"] == snapshot.attempt_id)
    _require(segment["alignment_ref"] == snapshot.alignment_ref
             and tracking["clock_id"] == snapshot.clock_id)
    change, = [x for x in ticket["change_set"] if x["operation"] == "set_practice_range"]
    lo, hi = (change["arguments"][key] for key in ("start_index", "end_index"))
    _require(snapshot.actual_config.start_index <= lo <= hi <= snapshot.actual_config.end_index)
    pairs = [p for p in alignment.pairs if p.target and lo <= p.target.note_index <= hi]
    _require([p.target.note_index for p in pairs] == list(range(lo, hi + 1)) and segment["pairs"] ==
             [p.model_dump(mode="json") for p in pairs])
    start, end = pairs[0].target.expected_onset_ms, pairs[-1].target.expected_offset_ms
    _require(tracking["window"] == {"start_ms": start, "end_ms": end}
             and not any(i.start_ms < end and i.end_ms > start for i in quality.unknown_intervals)
             and any(i.start_ms <= start and i.end_ms >= end for i in quality.usable_intervals))
    counts = {f"{label}_count": sum(p.classification == label for p in pairs)
              for label in ("wrong", "missed", "unknown", "matched")}
    _require(not counts["unknown_count"] and counts["wrong_count"] + counts["missed_count"] > 0)
    facts = {"analysis_snapshot": snapshot.metrics.model_dump(),
             "get_segment_evidence": dict(counts, evaluable_count=len(pairs),
                                          range={"start_index": lo, "end_index": hi}),
             "get_tracking_summary": {"unknown_intervals": []}}
    if "get_attempt_history" in by_kind:
        history = by_kind["get_attempt_history"]
        # Only the number returned by the lookup, never a claim about all prior practice.
        facts["get_attempt_history"] = {"returned_count": len(history["items"])}
    seen = set()
    for claim in plan["claims"]:
        ref, field = claim["evidence_ref"], claim["field"]
        _require(ref in refs)
        kind = index[ref]["kind"]
        unit = ("ms" if field.endswith("_ms") else "ratio" if field.endswith("_ratio")
                else "count") if kind == "analysis_snapshot" else None
        value = facts[kind][field]
        _require(isinstance(claim["field"], str) and (kind, field) not in seen and claim["unit"] == unit
                 and claim["value"] == value and type(claim["value"]) is type(value)
                 and index[ref]["values"][field] == {"value": value, "unit": unit})
        seen.add((kind, field))
    _require(all(("get_segment_evidence", name) in seen for name in
                 ("range", "wrong_count", "missed_count", "evaluable_count", "unknown_count"))
             and ("get_tracking_summary", "unknown_intervals") in seen)
    details = []
    for pair in pairs:
        n = pair.target
        if pair.classification == "wrong":
            details.append(f"{n.note_index+1}번째 {n.virtual_key} 대신 {pair.event.virtual_key} 입력")
        elif pair.classification == "missed":
            details.append(f"{n.note_index+1}번째 {n.virtual_key} 입력 누락")
    return (f"코치는 관측이 가능한 {lo+1}~{hi+1}번째 음표를 집중 연습 대상으로 선정했습니다. "
            + ", ".join(details) + "이 확인됐습니다.")


def _settings(cfg):
    return (f"{cfg.bpm:g} BPM, {cfg.start_index+1}~{cfg.end_index+1}번째 음표, "
            f"힌트 {cfg.hint_level}단계(v{cfg.config_version})")


def _matches_review(packet: dict, store: PracticeStore, result: B06Result) -> bool:
    """Replay the join against exactly the authorized, independently replayed target."""
    saved = result.target_review
    event = result.reassessment_event
    report = result.comparability_report
    if saved is None or report.before_snapshot_ref != packet["baseline_snapshot"]["snapshot_id"]:
        return False
    inputs = ComparisonInputs(
        comparison_id=result.comparison_id, review_event_id=event.event_id,
        context=B06Context(session_id=event.session_id, command_epoch=event.command_epoch),
        policy=report.policy)
    joined = check_readiness(packet, store=store, review=saved.review,
                             after_snapshot_ref=report.after_snapshot_ref, inputs=inputs)
    return (joined.request is not None
            and joined.request.intervention == saved.intervention
            and report.after_attempt_id == saved.intervention.effective_attempt_ref
            and event.snapshot_ref == report.after_snapshot_ref
            and event.intervention_ref == saved.intervention.intervention_id)


def resolve_external(reader: ExternalEvidenceReader, references, snapshot: PracticeSnapshot,
                     alignment: AlignmentResult, quality: QualityAssessment,
                     store: PracticeStore):
    claims, issues, _ = resolve_external_review(reader, references, snapshot, alignment, quality, store)
    return claims, issues


def resolve_external_review(reader: ExternalEvidenceReader, references, snapshot: PracticeSnapshot,
                            alignment: AlignmentResult, quality: QualityAssessment,
                            store: PracticeStore, *, review_result: B06Result | None = None):
    """Return claims, source issues and the applied claim only for a proven review link."""
    data, keys, issues, claims = {}, {}, {}, []
    sid = snapshot.snapshot_id
    for ref in references:
        kind = ref.evidence_kind
        try:
            _require(ref.attempt_ids == (snapshot.attempt_id,) and ref.session_id == snapshot.session_id)
            row = reader.read(ref)
            if row is None:
                issues[kind] = "EXTERNAL_SOURCE_MISSING"
                continue
            key = KEYS[kind]
            _require(isinstance(row, dict) and ref.evidence_ref == (row[key] if key else sid))
            if kind == "execution_context":
                _require(ref.evidence_ref == sid)
            _digest(row)
            data[kind], keys[kind] = row, ref.evidence_ref
        except (ValueError, TypeError, KeyError, OSError):
            issues[kind] = "EXTERNAL_SOURCE_INVALID"

    def emit(label, statement, sources, section="actual_actions", extra=()):
        # Bind the exact source revision, including fields not quoted in the report.
        revision = _digest({k: data[k] for k in sources})
        refs = tuple(dict.fromkeys([sid, *(keys[k] for k in sources), *extra]))
        claims.append(ReportClaim(
            claim_id=f"external:{label}:{revision}", statement=statement,
            claim_type={"observations": "observation", "actual_actions": "actual_action",
                        "uncertainties": "uncertainty"}[section],
            section=section, session_id=snapshot.session_id,
            attempt_ids=(snapshot.attempt_id,), evidence_refs=refs))

    core = ("coach_plan", "validated_plan", "command_ticket", "execution_context")
    outcomes = ("application_ack", "intervention_record")
    if not all(k in data for k in core):
        return (), {r.evidence_kind: issues.get(r.evidence_kind, "EXTERNAL_CHAIN_INCOMPLETE")
                    for r in references}, None
    packet = {k: data[k] for k in core}
    packet["baseline_snapshot"] = snapshot.model_dump(mode="json")
    issued = adapt_intervention(packet)
    if issued.stage != "awaiting_confirmation":
        return (), {r.evidence_kind: "COMMAND_CHAIN_CONFLICT" for r in references}, None
    plan, ticket = data["coach_plan"], data["command_ticket"]
    emit("issued", "B-05가 연습 명령을 발행했습니다. 발행 시점의 상태는 적용 대기입니다.", core)
    if "evidence_index" in data:
        try:
            focus = _focus(plan, data["evidence_index"], snapshot, alignment, quality, ticket)
            emit("focus", focus, (*core, "evidence_index"), "observations",
                 (*plan["evidence_refs"], snapshot.alignment_ref, snapshot.quality_ref))
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            issues["evidence_index"] = "COACH_EVIDENCE_NOT_VERIFIED"

    requested = {r.evidence_kind for r in references}
    if not requested.intersection(outcomes):
        return tuple(claims), issues, None
    present = tuple(k for k in outcomes if k in data)
    if any(issues.get(k) == "EXTERNAL_SOURCE_INVALID" for k in outcomes):
        emit("conflict", "명령 적용 근거를 검증할 수 없어 재평가를 보류합니다. 개입 효과는 미측정입니다.",
             core, "uncertainties")
        return tuple(claims), issues, None
    packet.update({k: data[k] for k in present})
    ready = check_readiness(packet, store=store)
    stage = ready.adaptation.stage
    sources = (*core, *present)
    if ready.status == "evidence_conflict":
        issues.update({k: "APPLICATION_EVIDENCE_CONFLICT" for k in present})
        emit("conflict", "명령 적용 근거가 일치하지 않아 재평가를 보류합니다. 개입 효과는 미측정입니다.",
             sources, "uncertainties")
        return tuple(claims), issues, None
    if stage == "confirmed_applied":
        cfg = ready.adaptation.fields["actual_config"]
        emit("applied", f"명령 적용이 확인됐습니다. 변경 전 {_settings(snapshot.actual_config)}, "
             f"변경 후 {_settings(cfg)}입니다.", sources)
        if review_result is not None and _matches_review(packet, store, review_result):
            # Keep the original ACK and issuance history. The replayed target
            # owns current status, not a preflight missing its follow-up inputs.
            return tuple(claims), issues, claims[-1]
    elif stage == "not_applied":
        emit("rejected", "클라이언트가 명령을 거절해 미적용이 확정됐습니다.", sources)
    elif stage == "awaiting_confirmation":
        emit("pending", "명령 적용 확인 대기 중입니다. 현재 근거만으로 적용 여부를 확정할 수 없습니다.",
             sources, "uncertainties")
    else:
        return tuple(claims), issues, None
    reason = {
        "applied_evidence_pending": "적용 근거 보완 대기",
        "awaiting_followup": "후속 연습 대기",
        "not_applied": "미적용으로 비교 제외",
        "awaiting_confirmation": "적용 확인 대기",
    }[ready.status]
    message = f"B-06 재평가 상태는 {reason}입니다. 이 인계 자료에서 개입 효과는 미측정입니다."
    if "AFTER_PRACTICE_UNAVAILABLE" in ready.blockers:
        message += " 후속 연주 기록이 없습니다."
    if "TEST_ATTEMPT_ONLY" in ready.blockers:
        message += " 다음 시도 ID는 시험용입니다."
    if "ACTUAL_CONFIG_REF_MISSING" in ready.blockers:
        message += " 적용 설정의 저장 참조가 없습니다."
    if "REVIEW_DECLARATION_REF_MISSING" in ready.blockers:
        message += " 사전 선언 참조가 없습니다."
    if "PREDECLARED_REVIEW_MISSING" in ready.blockers:
        message += " 사전 선언 원본을 확인하지 못했습니다."
    if "FOLLOWUP_SNAPSHOT_REF_MISSING" in ready.blockers:
        message += " 후속 연습 스냅샷이 연결되지 않았습니다."
    if "COMPARISON_INPUTS_MISSING" in ready.blockers:
        message += " 비교 실행 정보는 제공되지 않았습니다."
    if any(k.startswith("UNCONVERTIBLE_CRITERION:") for k in ready.blockers):
        message += " 변환할 수 없는 재평가 조건이 있습니다."
    emit("readiness", message, sources, "uncertainties")
    return tuple(claims), issues, None
