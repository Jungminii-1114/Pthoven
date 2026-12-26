"""S-18: deterministic grounded report composition."""

from __future__ import annotations
from .report_external import ExternalEvidenceReader
from .evaluation_links import EvaluationSources

from .contracts import (
    Counter,
    Diagnostic,
    FrozenContract,
    NodeResult,
    Text,
)

from .report_contracts import (
    ClaimUnit,
    FiniteNumber,
    ReportClaim,
    ReportCompositionRequest,
    ReportContext,
    ReportDraft,
    ReportPolicy,
    ReportSectionName,
)

from .report_evidence import (
    AssembledReportEvidence,
    assemble_report_evidence,
)

from .storage import (
    PracticeStore,
    StorageError,
)

from .comparison_storage import ComparisonStore

from typing import Literal

from pydantic import model_validator


# --------------------------------------------------
# 1. Internal numeric fact contracts
# --------------------------------------------------


class NumericReportFact(FrozenContract):

    fact_id: Text

    session_id: Text

    attempt_id: Text

    snapshot_ref: Text

    metric_name: Text

    value: FiniteNumber | None

    unit: ClaimUnit

    denominator: Counter | None

    excluded_count: Counter | None

    formula_version: Text

    input_source: Text

    evidence_type: Text | None

    unavailable_reason: Text | None

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_fact(self):

        if not self.evidence_refs:

            raise ValueError(
                "NUMERIC_FACT_EVIDENCE_MISSING"
            )

        if self.value is None:

            if self.unavailable_reason is None:

                raise ValueError(
                    "NUMERIC_FACT_UNAVAILABLE_REASON_MISSING"
                )

        elif self.unavailable_reason is not None:

            raise ValueError(
                "NUMERIC_FACT_UNAVAILABLE_REASON_CONFLICT"
            )

        return self


class ComparisonNumericFact(FrozenContract):

    fact_id: Text

    session_id: Text

    comparison_ref: Text

    before_snapshot_ref: Text

    after_snapshot_ref: Text

    before_attempt_id: Text

    after_attempt_id: Text

    metric_name: Text

    unit: ClaimUnit

    before_value: FiniteNumber

    after_value: FiniteNumber

    delta: FiniteNumber

    improvement: FiniteNumber

    before_sample_count: Counter

    after_sample_count: Counter

    excluded_count: Counter | None

    input_source: Text

    formula_version: Text

    comparison_scope: Literal[
        "same_conditions",
        "changed_conditions",
    ]

    improvement_direction: Literal[
        "improved",
        "worsened",
        "unchanged",
    ]

    before_evidence_type: Text | None

    after_evidence_type: Text | None

    ability_improvement_confirmed: Literal[
        False
    ] = False

    causal_effect_confirmed: Literal[
        False
    ] = False

    evidence_refs: tuple[Text, ...]


class NumericReportFacts(FrozenContract):

    session_id: Text

    attempt_ids: tuple[Text, ...]

    practice_facts: tuple[
        NumericReportFact, ...
    ]

    comparison_facts: tuple[
        ComparisonNumericFact, ...
    ]

    caveats: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


# --------------------------------------------------
# 2. Supported practice metric definitions
# --------------------------------------------------


PRACTICE_METRIC_UNITS = {

    "evaluable_note_count": "count",

    "excluded_note_count": "count",

    "matched_note_count": "count",

    "wrong_note_count": "count",

    "missed_note_count": "count",

    "extra_note_count": "count",

    "unknown_note_count": "count",

    "matched_note_ratio": "ratio",

    "timing_mae_ms": "ms",

    "timing_sample_count": "count",

    "duration_mae_ms": "ms",
}


COMPARISON_METRIC_UNITS = {

    "matched_note_ratio": "ratio",

    "timing_mae_ms": "ms",
}


# --------------------------------------------------
# 3. Extract stored practice metric facts
# --------------------------------------------------


def _extract_practice_facts(
    evidence: AssembledReportEvidence,
) -> tuple[NumericReportFact, ...]:

    facts = []

    allowed_snapshot_refs = {

        reference.evidence_ref

        for reference in evidence.resolved_references

        if reference.evidence_kind == (
            "practice_snapshot"
        )
    }

    for snapshot in evidence.snapshots:

        if snapshot.snapshot_id not in (
            allowed_snapshot_refs
        ):

            raise ValueError(
                "UNAUTHORIZED_NUMERIC_SNAPSHOT"
            )

        if snapshot.session_id != evidence.session_id:

            raise ValueError(
                "NUMERIC_SNAPSHOT_SESSION_MISMATCH"
            )

        if snapshot.attempt_id not in evidence.attempt_ids:

            raise ValueError(
                "NUMERIC_SNAPSHOT_SCOPE_MISMATCH"
            )

        metrics = snapshot.metrics.model_dump()

        bindings = {}

        for binding in snapshot.metric_evidence:

            if binding.metric_name in bindings:

                raise ValueError(
                    "DUPLICATE_NUMERIC_METRIC_BINDING"
                )

            bindings[binding.metric_name] = binding

        if set(bindings) != set(
            PRACTICE_METRIC_UNITS
        ):

            raise ValueError(
                "NUMERIC_METRIC_COVERAGE_MISMATCH"
            )

        if set(metrics) != set(
            PRACTICE_METRIC_UNITS
        ):

            raise ValueError(
                "UNSUPPORTED_PRACTICE_METRIC_SCHEMA"
            )

        for metric_name, unit in (
            PRACTICE_METRIC_UNITS.items()
        ):

            binding = bindings[metric_name]

            if binding.value != metrics[metric_name]:

                raise ValueError(
                    "NUMERIC_METRIC_VALUE_MISMATCH"
                )

            if binding.unit != unit:

                raise ValueError(
                    "NUMERIC_METRIC_UNIT_MISMATCH"
                )

            if (
                binding.formula_version
                != snapshot.formula_version
            ):

                raise ValueError(
                    "NUMERIC_FORMULA_VERSION_MISMATCH"
                )

            if (
                binding.input_source
                != snapshot.input_source
            ):

                raise ValueError(
                    "NUMERIC_INPUT_SOURCE_MISMATCH"
                )

            if (
                binding.alignment_ref
                != snapshot.alignment_ref

                or binding.quality_ref
                != snapshot.quality_ref

                or binding.actual_config_ref
                != snapshot.actual_config_ref
            ):

                raise ValueError(
                    "NUMERIC_METRIC_REFERENCE_MISMATCH"
                )

            # The metric remains tied to its
            # authorized original snapshot.
            # Supporting references remain available
            # inside the original metric binding.

            facts.append(
                NumericReportFact(

                    fact_id=(
                        f"{snapshot.snapshot_id}"
                        f":{metric_name}"
                    ),

                    session_id=snapshot.session_id,

                    attempt_id=snapshot.attempt_id,

                    snapshot_ref=snapshot.snapshot_id,

                    metric_name=metric_name,

                    value=(
                        None
                        if binding.value is None
                        else float(binding.value)
                    ),

                    unit=binding.unit,

                    denominator=binding.denominator,

                    excluded_count=(
                        binding.excluded_count
                    ),

                    formula_version=(
                        binding.formula_version
                    ),

                    input_source=binding.input_source,

                    evidence_type=snapshot.evidence_type,

                    unavailable_reason=(
                        binding.unavailable_reason
                    ),

                    evidence_refs=(
                        snapshot.snapshot_id,
                    ),
                )
            )

    return tuple(facts)


# --------------------------------------------------
# 4. Extract stored comparison metric facts
# --------------------------------------------------


def _extract_comparison_facts(
    evidence: AssembledReportEvidence,
) -> tuple[ComparisonNumericFact, ...]:

    facts = []

    authorized_refs = {

        (
            reference.evidence_kind,
            reference.evidence_ref,
        )

        for reference in evidence.resolved_references
    }

    snapshots = {

        snapshot.snapshot_id: snapshot

        for snapshot in evidence.snapshots
    }

    for result in evidence.comparisons:

        comparison_ref = result.comparison_id

        # Require explicit permission to use both
        # S-16 and S-17 as report evidence.

        required_refs = {

            (
                "comparability_report",
                comparison_ref,
            ),

            (
                "intervention_comparison",
                comparison_ref,
            ),
        }

        if not required_refs.issubset(
            authorized_refs
        ):

            continue

        report = result.comparability_report

        comparison = result.intervention_comparison

        if report.comparison_scope == "not_comparable":

            continue

        if comparison is None:

            continue

        if report.session_id != evidence.session_id:

            raise ValueError(
                "NUMERIC_COMPARISON_SESSION_MISMATCH"
            )

        if (
            comparison.comparison_scope
            != report.comparison_scope
        ):

            raise ValueError(
                "NUMERIC_COMPARISON_SCOPE_MISMATCH"
            )

        before = snapshots.get(
            report.before_snapshot_ref
        )

        after = snapshots.get(
            report.after_snapshot_ref
        )

        if before is None or after is None:

            raise ValueError(
                "NUMERIC_COMPARISON_SNAPSHOT_MISSING"
            )

        if (
            before.attempt_id
            not in evidence.attempt_ids

            or after.attempt_id
            not in evidence.attempt_ids
        ):

            raise ValueError(
                "NUMERIC_COMPARISON_ATTEMPT_MISMATCH"
            )

        seen_metrics = set()

        for delta in comparison.metric_deltas:

            metric_name = delta.metric_name

            if metric_name in seen_metrics:

                raise ValueError(
                    "DUPLICATE_COMPARISON_METRIC"
                )

            seen_metrics.add(metric_name)

            if metric_name not in (
                COMPARISON_METRIC_UNITS
            ):

                raise ValueError(
                    "UNSUPPORTED_COMPARISON_METRIC"
                )

            if metric_name not in report.comparable_axes:

                raise ValueError(
                    "NONCOMPARABLE_METRIC_DELTA"
                )

            if (
                delta.unit
                != COMPARISON_METRIC_UNITS[metric_name]
            ):

                raise ValueError(
                    "COMPARISON_METRIC_UNIT_MISMATCH"
                )

            if (
                delta.before_snapshot_ref
                != before.snapshot_id

                or delta.after_snapshot_ref
                != after.snapshot_id
            ):

                raise ValueError(
                    "COMPARISON_METRIC_REFERENCE_MISMATCH"
                )

            if (
                delta.input_source != before.input_source

                or delta.input_source != after.input_source
            ):

                raise ValueError(
                    "COMPARISON_INPUT_SOURCE_MISMATCH"
                )

            facts.append(
                ComparisonNumericFact(

                    fact_id=(
                        f"{comparison_ref}"
                        f":{metric_name}"
                    ),

                    session_id=report.session_id,

                    comparison_ref=comparison_ref,

                    before_snapshot_ref=(
                        before.snapshot_id
                    ),

                    after_snapshot_ref=(
                        after.snapshot_id
                    ),

                    before_attempt_id=before.attempt_id,

                    after_attempt_id=after.attempt_id,

                    metric_name=metric_name,

                    unit=delta.unit,

                    before_value=delta.before_value,

                    after_value=delta.after_value,

                    delta=delta.delta,

                    improvement=delta.improvement,

                    before_sample_count=(
                        delta.before_sample_count
                    ),

                    after_sample_count=(
                        delta.after_sample_count
                    ),

                    excluded_count=delta.excluded_count,

                    input_source=delta.input_source,

                    formula_version=delta.formula_version,

                    comparison_scope=(
                        report.comparison_scope
                    ),

                    improvement_direction=(
                        delta.improvement_direction
                    ),

                    before_evidence_type=(
                        before.evidence_type
                    ),

                    after_evidence_type=(
                        after.evidence_type
                    ),

                    evidence_refs=tuple(sorted({

                        comparison_ref,

                        before.snapshot_id,

                        after.snapshot_id,
                    })),
                )
            )

    return tuple(facts)


# --------------------------------------------------
# 5. S-18: Render numeric facts
# --------------------------------------------------


def render_numeric_facts(
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> NumericReportFacts:
    """
    Preserve already calculated values.

    No new metric estimation.
    No replacement of missing metrics with zero.
    No aggregation across separate snapshots.
    No inference of physical contact or ability.
    """

    evidence = AssembledReportEvidence.model_validate(
        evidence.model_dump()
    )

    policy = ReportPolicy.model_validate(
        policy.model_dump()
    )

    practice_facts = _extract_practice_facts(
        evidence
    )

    comparison_facts = ()

    if "changes" in policy.included_sections:

        comparison_facts = _extract_comparison_facts(
            evidence
        )

    caveats = set(evidence.caveats)

    if not practice_facts:

        caveats.add(
            "NO_NUMERIC_PRACTICE_FACTS"
        )

    if not comparison_facts and not any(
        c.claim_type == "conditional_change" and c.section in policy.included_sections
        for c in evidence.evaluation_claims
    ):

        caveats.add(
            "NO_NUMERIC_COMPARISON_FACTS"
        )

    if any(
        fact.value is None
        for fact in practice_facts
    ):

        caveats.add(
            "NUMERIC_FACTS_CONTAIN_UNAVAILABLE_VALUES"
        )

    refs = set()

    for fact in practice_facts:

        refs.update(fact.evidence_refs)

    for fact in comparison_facts:

        refs.update(fact.evidence_refs)

    return NumericReportFacts(

        session_id=evidence.session_id,

        attempt_ids=evidence.attempt_ids,

        practice_facts=practice_facts,

        comparison_facts=comparison_facts,

        caveats=tuple(sorted(caveats)),

        evidence_refs=tuple(sorted(refs)),
    )

# --------------------------------------------------
# 6. Internal explanation contracts
# --------------------------------------------------


class GeneratedReportExplanations(FrozenContract):

    session_id: Text

    attempt_ids: tuple[Text, ...]

    claims: tuple[ReportClaim, ...]

    caveats: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


class SeparatedReportExplanations(FrozenContract):

    session_id: Text

    attempt_ids: tuple[Text, ...]

    summary: Text

    observations: tuple[Text, ...]

    uncertainties: tuple[Text, ...]

    actual_actions: tuple[Text, ...]

    changes: tuple[Text, ...]

    next_practice: tuple[Text, ...]

    claims: tuple[ReportClaim, ...]

    caveats: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


# --------------------------------------------------
# 7. Korean explanation templates
# --------------------------------------------------


METRIC_LABELS = {

    "evaluable_note_count": "평가 가능 음표 수",

    "excluded_note_count": "평가 제외 음표 수",

    "matched_note_count": "일치 음표 수",

    "wrong_note_count": "잘못된 음표 수",

    "missed_note_count": "누락 음표 수",

    "extra_note_count": "추가 가상 입력 수",

    "unknown_note_count": "관측 불가 음표 수",

    "matched_note_ratio": "평가 가능한 음표의 일치율",

    "timing_mae_ms": "타이밍 평균 절대 오차",

    "timing_sample_count": "유효 타이밍 표본 수",

    "duration_mae_ms": "음 길이 평균 절대 오차",
}


UNAVAILABLE_REASON_MESSAGES = {

    "NO_EVALUABLE_NOTES": (
        "평가 가능한 음표가 없습니다."
    ),

    "PRESS_RELEASE_NOT_DEFINED": (
        "누름 및 해제 시점이 정의되지 않았습니다."
    ),
}


CAVEAT_MESSAGES = {

    "PHYSICAL_CONTACT_NOT_VERIFIED": (
        "실제 손가락의 물리적 접촉 여부는 "
        "확인되지 않았습니다."
    ),

    "ABILITY_IMPROVEMENT_NOT_ESTABLISHED": (
        "현재 분석만으로 실제 연주 능력의 "
        "향상을 입증할 수 없습니다."
    ),

    "CAUSAL_EFFECT_NOT_ESTABLISHED": (
        "관측된 변화가 코칭에 의해 발생했다고 "
        "단정할 수 없습니다."
    ),

    "EVIDENCE_TYPE_UNSPECIFIED": (
        "일부 자료의 출처가 명시되지 않았습니다."
    ),

    "SYNTHETIC_REPORT_ONLY": (
        "합성 자료가 포함된 분석 결과이며, "
        "실제 연주 성능을 입증하는 자료가 아닙니다."
    ),

    "REPLAY_PROVENANCE_UNVERIFIED": (
        "재생 자료의 원본 출처에 대한 "
        "추가 확인이 필요합니다."
    ),

    "CAMERA_PROVISIONAL_INPUT": (
        "카메라 기반 잠정 가상 입력을 "
        "분석한 결과입니다."
    ),

    "OBSERVATION_EXCLUSIONS_PRESENT": (
        "일부 음표가 관측 품질 문제로 "
        "평가에서 제외되었습니다."
    ),

    "UNAVAILABLE_METRICS_PRESENT": (
        "현재 근거로 산출할 수 없는 "
        "지표가 있습니다."
    ),

    "PRACTICE_ATTEMPT_EVIDENCE_MISSING": (
        "요청된 일부 연습 시도의 "
        "원본 근거가 부족합니다."
    ),

    "NO_RESOLVED_PRACTICE_EVIDENCE": (
        "확인할 수 있는 연습 분석 근거가 없습니다."
    ),

    "NO_RESOLVED_COMPARISON_EVIDENCE": (
        "확인할 수 있는 개입 전후 비교 근거가 "
        "없습니다."
    ),

    "REPORT_EVIDENCE_INCOMPLETE": (
        "보고서 작성에 필요한 일부 근거를 "
        "확인할 수 없습니다."
    ),

    "ORIGINAL_APPLICATION_ACK_NOT_RESOLVED": (
        "원본 명령 적용 확인 기록을 "
        "조회하지 못했습니다. 실제 조치의 "
        "적용 여부를 독립적으로 확인할 수 없습니다."
    ),

    "NO_NUMERIC_PRACTICE_FACTS": (
        "보고서에 사용할 수 있는 "
        "연습 수치가 없습니다."
    ),

    "NO_NUMERIC_COMPARISON_FACTS": (
        "현재 근거로 보고할 수 있는 "
        "비교 수치가 없습니다."
    ),

    "NUMERIC_FACTS_CONTAIN_UNAVAILABLE_VALUES": (
        "산출 불가 지표는 0으로 대체하지 않았습니다."
    ),
}


SOURCE_LABELS = {

    "real_capture": "실측 자료",

    "annotated_capture": "주석 포함 자료",

    "synthetic_contract_fixture": "합성 자료",

    "replay": "재생 자료",
}


# --------------------------------------------------
# 8. Numeric formatting helpers
# --------------------------------------------------


def _format_numeric_value(
    value: float,
    unit: ClaimUnit,
) -> str:

    if unit == "count":

        if value < 0 or not value.is_integer():

            raise ValueError(
                "INVALID_COUNT_DISPLAY_VALUE"
            )

        return f"{int(value)}개"

    if unit == "ratio":

        if not 0 <= value <= 1:

            raise ValueError(
                "INVALID_RATIO_DISPLAY_VALUE"
            )

        return f"{value * 100:.2f}%"

    if unit == "ms":

        if value < 0:

            raise ValueError(
                "INVALID_TIME_DISPLAY_VALUE"
            )

        return f"{value:.2f}ms"

    if unit == "bpm":

        if value <= 0:

            raise ValueError(
                "INVALID_TEMPO_DISPLAY_VALUE"
            )

        return f"{value:.2f} BPM"

    raise ValueError(
        "UNSUPPORTED_REPORT_DISPLAY_UNIT"
    )


def _format_metric_delta(
    value: float,
    unit: ClaimUnit,
) -> str:

    if unit == "ratio":

        return f"{value * 100:+.2f}%p"

    if unit == "ms":

        return f"{value:+.2f}ms"

    raise ValueError(
        "UNSUPPORTED_DELTA_DISPLAY_UNIT"
    )


def _source_label(
    evidence_type: str | None,
) -> str:

    return SOURCE_LABELS.get(
        evidence_type,
        "출처 미확인 자료",
    )


def _practice_prefix(
    fact: NumericReportFact,
) -> str:

    return (
        f"[{_source_label(fact.evidence_type)} / "
        f"시도 {fact.attempt_id} / "
        f"스냅샷 {fact.snapshot_ref}]"
    )


# --------------------------------------------------
# 9. Generate practice metric explanations
# --------------------------------------------------


def _generate_practice_statement(
    fact: NumericReportFact,
) -> str:

    metric_label = METRIC_LABELS.get(
        fact.metric_name
    )

    if metric_label is None:

        raise ValueError(
            "UNSUPPORTED_EXPLANATION_METRIC"
        )

    prefix = _practice_prefix(fact)

    if fact.value is None:

        reason = UNAVAILABLE_REASON_MESSAGES.get(

            fact.unavailable_reason,

            "현재 근거로 해당 지표를 "
            "산출할 수 없습니다.",
        )

        return (
            f"{prefix} {metric_label}: "
            f"산출 불가. {reason}"
        )

    value = _format_numeric_value(
        fact.value,
        fact.unit,
    )

    statement = (
        f"{prefix} {metric_label}: {value}."
    )

    if fact.metric_name == "matched_note_ratio":

        if fact.denominator is None:

            raise ValueError(
                "MISSING_RATIO_DENOMINATOR"
            )

        statement += (
            f" 평가 가능 음표 "
            f"{fact.denominator}개 기준입니다."
        )

    elif fact.metric_name == "timing_mae_ms":

        if fact.denominator is None:

            raise ValueError(
                "MISSING_TIMING_DENOMINATOR"
            )

        statement += (
            f" 유효 타이밍 표본 "
            f"{fact.denominator}개 기준입니다."
        )

    if fact.metric_name in (

        "matched_note_ratio",

        "timing_mae_ms",

    ):

        if fact.excluded_count is not None:

            statement += (
                f" 해당 지표의 제외 음표 수: "
                f"{fact.excluded_count}개."
            )

    if fact.metric_name == "unknown_note_count":

        statement += (
            " 관측 불가는 실제 연주 누락과 "
            "구분됩니다."
        )

    return statement


def _make_practice_claim(
    fact: NumericReportFact,
) -> ReportClaim:

    section = (

        "uncertainties"

        if fact.value is None

        else "observations"
    )

    return ReportClaim(

        claim_id=(
            f"practice:{fact.fact_id}"
        ),

        claim_type="numeric_fact",

        section=section,

        statement=_generate_practice_statement(
            fact
        ),

        session_id=fact.session_id,

        attempt_ids=(fact.attempt_id,),

        evidence_refs=fact.evidence_refs,

        metric_name=fact.metric_name,

        value=fact.value,

        unit=fact.unit,

        denominator=fact.denominator,

        excluded_count=fact.excluded_count,

        unavailable_reason=(
            fact.unavailable_reason
        ),
    )


# --------------------------------------------------
# 10. Generate comparison explanations
# --------------------------------------------------


def _generate_comparison_statement(
    fact: ComparisonNumericFact,
) -> str:

    metric_label = METRIC_LABELS.get(
        fact.metric_name
    )

    if metric_label is None:

        raise ValueError(
            "UNSUPPORTED_COMPARISON_EXPLANATION"
        )

    before = _format_numeric_value(
        fact.before_value,
        fact.unit,
    )

    after = _format_numeric_value(
        fact.after_value,
        fact.unit,
    )

    delta = _format_metric_delta(
        fact.delta,
        fact.unit,
    )

    before_source = _source_label(
        fact.before_evidence_type
    )

    after_source = _source_label(
        fact.after_evidence_type
    )

    statement = (

        f"[비교 {fact.comparison_ref}] "

        f"{metric_label}: "

        f"시도 {fact.before_attempt_id} "

        f"({before_source}) {before} → "

        f"시도 {fact.after_attempt_id} "

        f"({after_source}) {after}. "

        f"변화량 {delta}. "

        f"공통 비교 범위의 표본 수는 "

        f"이전 {fact.before_sample_count}개, "

        f"이후 {fact.after_sample_count}개입니다."
    )

    if fact.excluded_count is not None:

        statement += (

            f" 공통 비교 범위에서 제외된 "

            f"대상은 {fact.excluded_count}개입니다."
        )

    if fact.comparison_scope == "changed_conditions":

        statement += (

            " 변경된 연습 조건에서 관측된 "

            "지표 차이입니다."
        )

    elif fact.comparison_scope == "same_conditions":

        statement += (

            " 비교 정책상 동일 조건에서 "

            "관측된 지표 차이입니다."
        )

    else:

        raise ValueError(
            "UNSUPPORTED_COMPARISON_SCOPE"
        )

    statement += (

        " 실제 연주 능력 향상이나 "

        "코칭의 인과적 효과를 입증하지 않습니다."
    )

    return statement


def _make_comparison_claim(
    fact: ComparisonNumericFact,
) -> ReportClaim:

    return ReportClaim(

        claim_id=(
            f"comparison:{fact.fact_id}"
        ),

        claim_type="conditional_change",

        section="changes",

        statement=_generate_comparison_statement(
            fact
        ),

        session_id=fact.session_id,

        attempt_ids=(

            fact.before_attempt_id,

            fact.after_attempt_id,
        ),

        evidence_refs=fact.evidence_refs,

        metric_name=fact.metric_name,

        value=fact.delta,

        unit=fact.unit,

        denominator=None,

        excluded_count=fact.excluded_count,
    )


# --------------------------------------------------
# 11. Generate limitation explanations
# --------------------------------------------------


def _make_limitation_claim(
    *,
    claim_id: str,
    statement: str,
    evidence: AssembledReportEvidence,
    evidence_refs: tuple[str, ...],
) -> ReportClaim:

    return ReportClaim(

        claim_id=claim_id,

        claim_type="uncertainty",

        section="uncertainties",

        statement=statement,

        session_id=evidence.session_id,

        attempt_ids=evidence.attempt_ids,

        evidence_refs=evidence_refs,
    )


def _generate_limitation_claims(
    evidence: AssembledReportEvidence,
    numeric_facts: NumericReportFacts,
) -> tuple[ReportClaim, ...]:

    claims = []

    caveats = sorted({

        *evidence.caveats,

        *numeric_facts.caveats,
    })

    for code in caveats:

        statement = CAVEAT_MESSAGES.get(code)

        if statement is None:

            # Keep unknown codes in the internal
            # caveat collection instead of inventing
            # their meaning.

            continue

        claims.append(

            _make_limitation_claim(

                claim_id=f"limitation:{code}",

                statement=statement,

                evidence=evidence,

                evidence_refs=(
                    numeric_facts.evidence_refs
                ),
            )
        )

    for index, item in enumerate(
        evidence.unavailable_evidence,
        start=1,
    ):

        claims.append(

            ReportClaim(

                claim_id=(
                    f"missing-evidence:{index}"
                ),

                claim_type="uncertainty",

                section="uncertainties",

                statement=(

                    ("손별 지표 미측정. 손별 평가 원본이나 연결 근거를 확인할 수 없습니다. "
                     if item.evidence_kind == "hand_evaluation" else
                     "요청된 근거를 사용할 수 없습니다. ")
                    + f"근거 종류: {item.evidence_kind}. "

                    f"참조: {item.evidence_ref}. "

                    f"사유: {item.reason_code}."
                ),

                session_id=evidence.session_id,

                attempt_ids=item.attempt_ids,

                evidence_refs=(),
            )
        )

    return tuple(claims)


# --------------------------------------------------
# 12. S-18: Generate explanations
# --------------------------------------------------


def generate_explanations(
    numeric_facts: NumericReportFacts,
    evidence: AssembledReportEvidence,
    policy: ReportPolicy,
) -> GeneratedReportExplanations:
    """
    Generate deterministic Korean explanations.

    Numerical values remain bound to stored facts.
    No unsupported diagnosis, recommendation,
    causal inference or action execution is added.
    """

    numeric_facts = NumericReportFacts.model_validate(
        numeric_facts.model_dump()
    )

    evidence = AssembledReportEvidence.model_validate(
        evidence.model_dump()
    )

    policy = ReportPolicy.model_validate(
        policy.model_dump()
    )

    if numeric_facts.session_id != evidence.session_id:

        raise ValueError(
            "EXPLANATION_SESSION_MISMATCH"
        )

    if set(numeric_facts.attempt_ids) != set(
        evidence.attempt_ids
    ):

        raise ValueError(
            "EXPLANATION_SCOPE_MISMATCH"
        )

    # Reject numeric facts that differ from
    # the authorized original evidence.

    expected_facts = render_numeric_facts(
        evidence,
        policy,
    )

    if numeric_facts != expected_facts:

        raise ValueError(
            "EXPLANATION_NUMERIC_FACT_MISMATCH"
        )

    claims = []

    for fact in numeric_facts.practice_facts:

        claims.append(
            _make_practice_claim(fact)
        )

    if "changes" in policy.included_sections:

        for fact in numeric_facts.comparison_facts:

            claims.append(
                _make_comparison_claim(fact)
            )

    claims.extend(

        _generate_limitation_claims(

            evidence,

            numeric_facts,
        )
    )

    supplemental = (*evidence.external_claims, *evidence.target_claims, *evidence.evaluation_claims)
    claims.extend(c for c in supplemental if c.section in policy.included_sections)
    claim_ids = [

        claim.claim_id

        for claim in claims
    ]

    if len(set(claim_ids)) != len(claim_ids):

        raise ValueError(
            "DUPLICATE_GENERATED_CLAIM_ID"
        )

    return GeneratedReportExplanations(

        session_id=evidence.session_id,

        attempt_ids=evidence.attempt_ids,

        claims=tuple(claims),

        caveats=tuple(sorted({

            *evidence.caveats,

            *numeric_facts.caveats,
        })),

        evidence_refs=tuple(sorted(set(numeric_facts.evidence_refs).union(
            ref for claim in supplemental for ref in claim.evidence_refs
        ))),
    )


# --------------------------------------------------
# 13. Claim classification rules
# --------------------------------------------------


ALLOWED_CLAIM_SECTIONS = {

    "numeric_fact": {

        "observations",

        "uncertainties",
    },

    "observation": {

        "observations",
    },

    "uncertainty": {

        "uncertainties",
    },

    "actual_action": {

        "actual_actions",
    },

    "conditional_change": {

        "changes",
    },

    "hypothesis": {

        "uncertainties",
    },

    "recommendation": {

        "next_practice",
    },
}


# --------------------------------------------------
# 14. S-18: Separate facts and hypotheses
# --------------------------------------------------


def separate_facts_and_hypotheses(
    explanations: GeneratedReportExplanations,
    policy: ReportPolicy,
) -> SeparatedReportExplanations:
    """
    Classify claims without converting suggestions
    or hypotheses into observed facts.

    This function organizes the draft.
    It does not perform final semantic approval.
    """

    explanations = (
        GeneratedReportExplanations.model_validate(
            explanations.model_dump()
        )
    )

    policy = ReportPolicy.model_validate(
        policy.model_dump()
    )

    section_lines = {

        "observations": [],

        "uncertainties": [],

        "actual_actions": [],

        "changes": [],

        "next_practice": [],
    }

    selected_claims = []

    claim_ids = set()

    allowed_attempts = set(
        explanations.attempt_ids
    )

    allowed_refs = set(
        explanations.evidence_refs
    )

    for claim in explanations.claims:

        if claim.claim_id in claim_ids:

            raise ValueError(
                "DUPLICATE_CLASSIFICATION_CLAIM_ID"
            )

        claim_ids.add(claim.claim_id)

        if claim.session_id != explanations.session_id:

            raise ValueError(
                "CLASSIFICATION_SESSION_MISMATCH"
            )

        if not set(claim.attempt_ids).issubset(
            allowed_attempts
        ):

            raise ValueError(
                "CLASSIFICATION_SCOPE_MISMATCH"
            )

        allowed_sections = ALLOWED_CLAIM_SECTIONS[
            claim.claim_type
        ]

        if claim.section not in allowed_sections:

            raise ValueError(
                "CLAIM_TYPE_SECTION_MISMATCH"
            )

        if not set(claim.evidence_refs).issubset(
            allowed_refs
        ):

            raise ValueError(
                "CLASSIFICATION_EVIDENCE_SCOPE_MISMATCH"
            )

        if claim.claim_type in (

            "numeric_fact",

            "observation",

            "actual_action",

            "conditional_change",

            "recommendation",

        ):

            if not claim.evidence_refs:

                raise ValueError(
                    "CLASSIFICATION_EVIDENCE_MISSING"
                )

        if claim.claim_type == "numeric_fact":

            expected_section = (

                "uncertainties"

                if claim.value is None

                else "observations"
            )

            if claim.section != expected_section:

                raise ValueError(
                    "NUMERIC_CLAIM_SECTION_MISMATCH"
                )

        if claim.section not in policy.included_sections:

            continue

        section_lines[
            claim.section
        ].append(
            claim.statement
        )

        selected_claims.append(claim)

    # Summary is descriptive only.
    # It does not introduce a new numerical claim.

    has_observations = any(

        claim.claim_type == "numeric_fact"

        and claim.value is not None

        for claim in selected_claims
    )

    if not has_observations:

        summary = (

            "확인 가능한 연습 근거가 부족하여 "

            "연주 수행에 대한 판단을 보류합니다."
        )

    elif (
        "SYNTHETIC_REPORT_ONLY"
        in explanations.caveats
    ):

        summary = (

            "합성 자료를 포함한 연습 분석 결과와 "

            "관측 및 평가의 제한 사항을 "

            "정리한 보고서입니다."
        )

    else:

        summary = (

            "확인된 연습 분석 근거와 "

            "관측 및 평가의 제한 사항을 "

            "정리한 보고서입니다."
        )

    selected_refs = {

        ref

        for claim in selected_claims

        for ref in claim.evidence_refs
    }

    return SeparatedReportExplanations(

        session_id=explanations.session_id,

        attempt_ids=explanations.attempt_ids,

        summary=summary,

        observations=tuple(
            section_lines["observations"]
        ),

        uncertainties=tuple(
            section_lines["uncertainties"]
        ),

        actual_actions=tuple(
            section_lines["actual_actions"]
        ),

        changes=tuple(
            section_lines["changes"]
        ),

        next_practice=tuple(
            section_lines["next_practice"]
        ),

        claims=tuple(selected_claims),

        caveats=explanations.caveats,

        evidence_refs=tuple(sorted(selected_refs)),
    )

# --------------------------------------------------
# 15. S-18 entry point
# --------------------------------------------------


def compose_grounded_report(
    request: ReportCompositionRequest,
    context: ReportContext,
    practice_store: PracticeStore,
    comparison_store: ComparisonStore | None = None,
    external_reader: ExternalEvidenceReader | None = None,
    evaluation_sources: EvaluationSources | None = None,
) -> NodeResult[ReportDraft]:
    """
    S-18 entry point.

    Compose a structured, template-based report draft
    using explicitly authorized original evidence.

    The draft is not a verified or delivered report.
    Final verification belongs to S-19.
    """

    steps = (
        "assemble_report_evidence",
        "render_numeric_facts",
        "generate_explanations",
        "separate_facts_and_hypotheses",
    )

    diagnostics = {
        step: Diagnostic(
            status="skipped",
            reason="NOT_EXECUTED",
        )
        for step in steps
    }

    current_step = steps[0]

    try:

        # Validate incoming contracts.

        request = ReportCompositionRequest.model_validate(
            request.model_dump()
        )

        context = ReportContext.model_validate(
            context.model_dump()
        )

        if (
            request.report_request.session_id
            != context.session_id
        ):

            raise ValueError(
                "REPORT_CONTEXT_SESSION_MISMATCH"
            )

        # Step 1. Resolve original evidence.

        evidence = assemble_report_evidence(
            request.report_request,
            request.evidence_bundle,
            practice_store,
            comparison_store,
            external_reader=external_reader,
            evaluation_sources=evaluation_sources,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(
                evidence.resolved_references
            ),
        )

        # Step 2. Extract previously computed values.

        current_step = steps[1]

        numeric_facts = render_numeric_facts(
            evidence,
            request.policy,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=(
                len(numeric_facts.practice_facts)
                + len(numeric_facts.comparison_facts)
            ),
        )

        # Step 3. Generate deterministic explanations.

        current_step = steps[2]

        explanations = generate_explanations(
            numeric_facts,
            evidence,
            request.policy,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(explanations.claims),
        )

        # Step 4. Classify report claims.

        current_step = steps[3]

        separated = separate_facts_and_hypotheses(
            explanations,
            request.policy,
        )

        draft = ReportDraft(
            report_id=(
                request.report_request.report_id
            ),

            session_id=(
                separated.session_id
            ),

            attempt_ids=(
                separated.attempt_ids
            ),

            policy_version=(
                request.policy.policy_version
            ),

            summary=separated.summary,

            observations=separated.observations,

            uncertainties=separated.uncertainties,

            actual_actions=separated.actual_actions,

            changes=separated.changes,

            next_practice=separated.next_practice,

            claims=separated.claims,

            evidence_refs=separated.evidence_refs,
        )

        diagnostics[current_step] = Diagnostic(
            status="success",
            count=len(draft.claims),
        )

        # Insufficient evidence is a business outcome,
        # not an execution failure.

        available_core_attempts = {
            fact.attempt_id

            for fact in numeric_facts.practice_facts

            if (
                fact.metric_name in (
                    "matched_note_ratio",
                    "timing_mae_ms",
                )

                and fact.value is not None
            )
        }

        requested_attempts = set(
            request.report_request.attempt_ids
        )

        has_missing_core_evidence = (
            not requested_attempts.issubset(
                available_core_attempts
            )
        )

        has_missing_requested_evidence = bool(
            evidence.unavailable_evidence
        )

        if (
            has_missing_core_evidence

            or has_missing_requested_evidence
        ):

            outcome = "limited_report"

        else:

            outcome = "draft_ready"

        return NodeResult[ReportDraft](
            status="success",
            data=draft,
            diagnostics=diagnostics,
            outcome=outcome,
        )

    except StorageError:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code="REPORT_EVIDENCE_STORAGE_FAILED",
            reason=(
                "Original report evidence could not "
                "be read or validated."
            ),
            retryable=False,
        )

        return NodeResult[ReportDraft](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome=None,
        )

    except ValueError as exc:

        message = str(exc)

        error_code = (
            message

            if (
                message.isupper()
                and len(message) <= 100
                and "\n" not in message
            )

            else "REPORT_COMPOSITION_VALIDATION_FAILED"
        )

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code=error_code,
            reason=(
                "Report input or evidence "
                "validation failed."
            ),
            retryable=False,
        )

        return NodeResult[ReportDraft](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome=None,
        )

    except Exception:

        diagnostics[current_step] = Diagnostic(
            status="failed",
            error_code="REPORT_COMPOSITION_INTERNAL_ERROR",
            reason=(
                "Unexpected report composition "
                "failure."
            ),
            retryable=False,
        )

        return NodeResult[ReportDraft](
            status="error",
            data=None,
            diagnostics=diagnostics,
            outcome=None,
        )
