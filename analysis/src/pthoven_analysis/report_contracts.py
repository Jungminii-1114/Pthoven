"""Internal report contracts for B-07, S-18 and S-19."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .contracts import (
    Counter,
    FrozenContract,
    Text,
)


# --------------------------------------------------
# 1. Shared report types
# --------------------------------------------------


FiniteNumber = Annotated[
    float,
    Field(
        strict=True,
        allow_inf_nan=False,
    ),
]


ReportSectionName = Literal[
    "summary",
    "observations",
    "uncertainties",
    "actual_actions",
    "changes",
    "next_practice",
]


ClaimType = Literal[
    "numeric_fact",
    "observation",
    "uncertainty",
    "actual_action",
    "conditional_change",
    "hypothesis",
    "recommendation",
]


ClaimUnit = Literal[
    "count",
    "ratio",
    "ms",
    "bpm",
]


EvidenceKind = Literal[
    "hand_evaluation",
    "tempo_evaluation",
    "evaluation_comparison",
    "target_review",
    "coach_plan",
    "validated_plan",
    "command_ticket",
    "execution_context",
    "evidence_index",
    "practice_snapshot",
    "alignment_result",
    "quality_assessment",
    "comparability_report",
    "intervention_comparison",
    "intervention_record",
    "application_ack",
    "execution_failure",
    "recommendation",
]


VerificationStatus = Literal[
    "supported",
    "unsupported",
    "unverifiable",
]


DeliveryState = Literal[
    "not_attempted",
    "pending",
    "delivered",
    "failed",
]


# --------------------------------------------------
# 2. Report request and policy
# --------------------------------------------------


class ReportRequest(FrozenContract):

    report_id: Text

    session_id: Text

    attempt_ids: tuple[Text, ...]

    purpose: Text

    @model_validator(mode="after")
    def validate_request(self):

        if not self.attempt_ids:

            raise ValueError(
                "EMPTY_REPORT_ATTEMPT_SCOPE"
            )

        if len(set(self.attempt_ids)) != len(
            self.attempt_ids
        ):

            raise ValueError(
                "DUPLICATE_REPORT_ATTEMPT"
            )

        return self


class ReportPolicy(FrozenContract):

    policy_version: Text

    included_sections: tuple[
        ReportSectionName, ...
    ] = (
        "summary",
        "observations",
        "uncertainties",
        "actual_actions",
        "changes",
        "next_practice",
    )

    language: Literal["ko"] = "ko"

    generation_mode: Literal[
        "template"
    ] = "template"

    require_evidence_refs: Literal[True] = True

    allow_unverified_contact_claims: Literal[
        False
    ] = False

    allow_unverified_ability_claims: Literal[
        False
    ] = False

    allow_unverified_causal_claims: Literal[
        False
    ] = False

    @model_validator(mode="after")
    def validate_policy(self):

        sections = self.included_sections

        if len(set(sections)) != len(sections):

            raise ValueError(
                "DUPLICATE_REPORT_SECTION"
            )

        required = {
            "summary",
            "observations",
            "uncertainties",
        }

        if not required.issubset(sections):

            raise ValueError(
                "MISSING_REQUIRED_REPORT_SECTION"
            )

        return self


# --------------------------------------------------
# 3. Evidence references
# --------------------------------------------------


class ReportEvidenceReference(FrozenContract):

    evidence_ref: Text

    evidence_kind: EvidenceKind

    session_id: Text

    attempt_ids: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_reference(self):

        if len(set(self.attempt_ids)) != len(
            self.attempt_ids
        ):

            raise ValueError(
                "DUPLICATE_EVIDENCE_ATTEMPT"
            )

        return self


class EvidenceBundle(FrozenContract):

    schema_version: Literal[
        "report-evidence-bundle.v1"
    ] = "report-evidence-bundle.v1"

    session_id: Text

    attempt_ids: tuple[Text, ...]

    references: tuple[
        ReportEvidenceReference, ...
    ]

    @model_validator(mode="after")
    def validate_bundle(self):

        if len(set(self.attempt_ids)) != len(
            self.attempt_ids
        ):

            raise ValueError(
                "DUPLICATE_BUNDLE_ATTEMPT"
            )

        allowed_attempts = set(self.attempt_ids)

        reference_keys = set()

        for reference in self.references:

            if reference.session_id != self.session_id:

                raise ValueError(
                    "EVIDENCE_SESSION_MISMATCH"
                )

            if not set(
                reference.attempt_ids
            ).issubset(allowed_attempts):

                raise ValueError(
                    "EVIDENCE_OUTSIDE_REPORT_SCOPE"
                )

            key = (
                reference.evidence_kind,
                reference.evidence_ref,
            )

            if key in reference_keys:

                raise ValueError(
                    "DUPLICATE_REPORT_EVIDENCE"
                )

            reference_keys.add(key)

        return self


# --------------------------------------------------
# 4. Structured report claims
# --------------------------------------------------


class ReportClaim(FrozenContract):

    claim_id: Text

    claim_type: ClaimType

    section: ReportSectionName

    statement: Text

    session_id: Text

    attempt_ids: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]

    metric_name: Text | None = None

    value: FiniteNumber | None = None

    unit: ClaimUnit | None = None

    denominator: Counter | None = None

    excluded_count: Counter | None = None

    unavailable_reason: Text | None = None

    @model_validator(mode="after")
    def validate_claim(self):

        if len(set(self.attempt_ids)) != len(
            self.attempt_ids
        ):

            raise ValueError(
                "DUPLICATE_CLAIM_ATTEMPT"
            )

        if len(set(self.evidence_refs)) != len(
            self.evidence_refs
        ):

            raise ValueError(
                "DUPLICATE_CLAIM_EVIDENCE"
            )

        if self.claim_type == "numeric_fact":

            if self.metric_name is None:

                raise ValueError(
                    "MISSING_CLAIM_METRIC"
                )

            if self.unit is None:

                raise ValueError(
                    "MISSING_CLAIM_UNIT"
                )

            if self.value is None:

                if self.unavailable_reason is None:

                    raise ValueError(
                        "MISSING_UNAVAILABLE_REASON"
                    )

            elif self.unavailable_reason is not None:

                raise ValueError(
                    "AVAILABLE_VALUE_HAS_UNAVAILABLE_REASON"
                )

        return self


# --------------------------------------------------
# 5. Report draft
# --------------------------------------------------


class ReportDraft(FrozenContract):

    schema_version: Literal[
        "report-draft.v1"
    ] = "report-draft.v1"

    report_id: Text

    session_id: Text

    attempt_ids: tuple[Text, ...]

    policy_version: Text

    summary: Text

    observations: tuple[Text, ...]

    uncertainties: tuple[Text, ...]

    actual_actions: tuple[Text, ...]

    changes: tuple[Text, ...]

    next_practice: tuple[Text, ...]

    claims: tuple[ReportClaim, ...]

    evidence_refs: tuple[Text, ...]

    @model_validator(mode="after")
    def validate_draft(self):

        allowed_attempts = set(self.attempt_ids)

        if len(allowed_attempts) != len(
            self.attempt_ids
        ):

            raise ValueError(
                "DUPLICATE_DRAFT_ATTEMPT"
            )

        claim_ids = set()

        for claim in self.claims:

            if claim.claim_id in claim_ids:

                raise ValueError(
                    "DUPLICATE_CLAIM_ID"
                )

            claim_ids.add(claim.claim_id)

            if claim.session_id != self.session_id:

                raise ValueError(
                    "CLAIM_SESSION_MISMATCH"
                )

            if not set(
                claim.attempt_ids
            ).issubset(allowed_attempts):

                raise ValueError(
                    "CLAIM_OUTSIDE_REPORT_SCOPE"
                )

        return self


# --------------------------------------------------
# 6. Verification contracts
# --------------------------------------------------


class VerificationFinding(FrozenContract):

    claim_id: Text

    status: VerificationStatus

    reason_codes: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


class OmittedClaim(FrozenContract):

    claim: ReportClaim

    reason_codes: tuple[Text, ...]


class RenderedSection(FrozenContract):

    section: ReportSectionName

    title: Text

    lines: tuple[Text, ...]

    claim_ids: tuple[Text, ...]

    evidence_refs: tuple[Text, ...]


class VerifiedReport(FrozenContract):

    schema_version: Literal[
        "verified-report.v1"
    ] = "verified-report.v1"

    report_id: Text

    session_id: Text

    attempt_ids: tuple[Text, ...]

    policy_version: Text

    verified_claims: tuple[ReportClaim, ...]

    omitted_claims: tuple[OmittedClaim, ...]

    verification_findings: tuple[
        VerificationFinding, ...
    ]

    rendered_sections: tuple[
        RenderedSection, ...
    ]

    evidence_refs: tuple[Text, ...]

    delivery_state: DeliveryState

    @model_validator(mode="after")
    def validate_report(self):

        verified_ids = {
            claim.claim_id
            for claim in self.verified_claims
        }

        omitted_ids = {
            omitted.claim.claim_id
            for omitted in self.omitted_claims
        }

        if len(verified_ids) != len(
            self.verified_claims
        ):

            raise ValueError(
                "DUPLICATE_VERIFIED_CLAIM"
            )

        if len(omitted_ids) != len(
            self.omitted_claims
        ):

            raise ValueError(
                "DUPLICATE_OMITTED_CLAIM"
            )

        if verified_ids.intersection(omitted_ids):

            raise ValueError(
                "CLAIM_BOTH_VERIFIED_AND_OMITTED"
            )

        allowed_attempts = set(self.attempt_ids)

        all_claims = (
            *self.verified_claims,
            *(
                item.claim
                for item in self.omitted_claims
            ),
        )

        for claim in all_claims:

            if claim.session_id != self.session_id:

                raise ValueError(
                    "VERIFIED_CLAIM_SESSION_MISMATCH"
                )

            if not set(
                claim.attempt_ids
            ).issubset(allowed_attempts):

                raise ValueError(
                    "VERIFIED_CLAIM_SCOPE_MISMATCH"
                )

        findings = {}

        for finding in self.verification_findings:

            if finding.claim_id in findings:

                raise ValueError(
                    "DUPLICATE_VERIFICATION_FINDING"
                )

            findings[finding.claim_id] = finding

        if set(findings) != (
            verified_ids | omitted_ids
        ):

            raise ValueError(
                "VERIFICATION_FINDING_COVERAGE_MISMATCH"
            )

        for claim_id in verified_ids:

            if findings[claim_id].status != "supported":

                raise ValueError(
                    "INVALID_VERIFIED_CLAIM_STATUS"
                )

        for claim_id in omitted_ids:

            if findings[claim_id].status == "supported":

                raise ValueError(
                    "INVALID_OMITTED_CLAIM_STATUS"
                )

        section_names = set()

        for section in self.rendered_sections:

            if section.section in section_names:

                raise ValueError(
                    "DUPLICATE_RENDERED_SECTION"
                )

            section_names.add(section.section)

            if not set(
                section.claim_ids
            ).issubset(verified_ids):

                raise ValueError(
                    "UNVERIFIED_CLAIM_IN_RENDERED_SECTION"
                )

        return self


# --------------------------------------------------
# 7. Node input contracts
# --------------------------------------------------


class ReportCompositionRequest(FrozenContract):

    report_request: ReportRequest

    evidence_bundle: EvidenceBundle

    policy: ReportPolicy

    @model_validator(mode="after")
    def validate_scope(self):

        if (
            self.report_request.session_id
            != self.evidence_bundle.session_id
        ):

            raise ValueError(
                "REPORT_BUNDLE_SESSION_MISMATCH"
            )

        if set(
            self.report_request.attempt_ids
        ) != set(
            self.evidence_bundle.attempt_ids
        ):

            raise ValueError(
                "REPORT_BUNDLE_SCOPE_MISMATCH"
            )

        return self


class ReportContext(FrozenContract):

    session_id: Text

    command_epoch: Counter


class DeliveryContext(FrozenContract):

    session_id: Text

    command_epoch: Counter

    allowed_attempt_ids: tuple[Text, ...]

    rendering_target: Literal[
        "structured_report"
    ] = "structured_report"


class ReportVerificationRequest(FrozenContract):

    draft: ReportDraft

    evidence_bundle: EvidenceBundle

    policy: ReportPolicy

    @model_validator(mode="after")
    def validate_scope(self):

        if (
            self.draft.session_id
            != self.evidence_bundle.session_id
        ):

            raise ValueError(
                "DRAFT_BUNDLE_SESSION_MISMATCH"
            )

        if set(self.draft.attempt_ids) != set(
            self.evidence_bundle.attempt_ids
        ):

            raise ValueError(
                "DRAFT_BUNDLE_SCOPE_MISMATCH"
            )

        if (
            self.draft.policy_version
            != self.policy.policy_version
        ):

            raise ValueError(
                "REPORT_POLICY_VERSION_MISMATCH"
            )

        return self
