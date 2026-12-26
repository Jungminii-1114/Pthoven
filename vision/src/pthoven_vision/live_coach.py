"""Local coordinator from a persisted DH score through SE's tool loop and back."""

from contextlib import closing
from functools import partial
import json
import logging
import time
from uuid import uuid4

from pthoven_analysis.b06 import B06Request, B06Context, B06ExecutionState, run_b06
from pthoven_analysis.b07 import B07Request, B07Context, run_b07
from pthoven_analysis.comparison_storage import ComparisonStore
from pthoven_analysis.report_storage import ReportStore
from pthoven_analysis.storage import PracticeStore

from .analysis_adapter import adapt_analysis_input
from .coaching import CoachRuntime, ToolRegistry, dump, run_b04
from .coaching_contracts import ActionPolicy, LiveControlState, RunPolicy
from .gemini import GeminiError
from .practice_commands import CommandJournal, CommandContext, run_b05, reconcile_intervention
from .reassessment import ReviewInbox, receive_reassessment
from .snapshot_store import JsonlSnapshotStore
from .tools import SnapshotTools

log = logging.getLogger(__name__)
TEMPOS = (50, 60, 66, 72)
TTL = 90000
TIMING_MS = 150
gemini = None  # run_pthoven.py --gemini sets this. None keeps every result on this machine.


def tempo_moves(bpm, reviewed):
    """The tempo each move leads to. Never speed up again right after a change."""
    moves = dict(
        keep=bpm,
        slower=max((b for b in TEMPOS if bpm - 10 <= b < bpm), default=None),
        faster=None if reviewed else min((b for b in TEMPOS if bpm < b <= bpm + 10), default=None),
    )
    return {k: v for k, v in moves.items() if v is not None}


def local_policy(payload, choice=None, **_):
    """Model adapter. Ask for actual segment evidence before proposing a change.

    choice is Gemini's answer from Coach.choose. Without it the local rules decide.
    """
    s = payload["context"]["snapshot"]
    cfg = s["actual_config"]
    results = payload["tool_results"]
    if not results:
        return dict(
            tokens_used=0,
            tool_calls=[
                dict(
                    tool_call_id="segment",
                    name="get_segment_evidence",
                    arguments=dict(
                        attempt_id=s["attempt_id"],
                        start_index=cfg["start_index"],
                        end_index=cfg["end_index"],
                    ),
                )
            ],
        )
    segment = results[0]["result"]["data"]
    m = s["metrics"]
    bpm = cfg["bpm"]
    target = bpm
    unknown = s["observation_status"] == "hold_required" or m["unknown_note_count"] > 0
    reviewed = any(e["kind"] == "reassessment_event" for e in payload["context"]["evidence"])
    moves = tempo_moves(bpm, reviewed)
    if choice:
        target, reason = choice["bpm"], choice["message"]
    elif unknown:
        reason = "판정이 어려운 구간이 있어요. 손 전체가 보이게 하고 같은 속도로 다시 해보세요."
    elif m["wrong_note_count"] + m["missed_note_count"] + m["extra_note_count"]:
        target = moves.get("slower", bpm)
        reason = "놓친 음이나 다른 입력이 있었어요. 한 음씩 제자리로 돌아오는 데 집중해 보세요."
    elif m["timing_mae_ms"] is not None and m["timing_mae_ms"] > TIMING_MS:
        reason = "음은 맞았지만 박자와 차이가 있었어요. 같은 속도로 타이밍을 맞춰 보세요."
    elif reviewed:
        reason = "이번에는 기대 음을 모두 찾았어요. 바꾼 템포에서 한 번 더 연습해 보세요."
    else:
        target = moves.get("faster", bpm)
        reason = "기대 음을 모두 찾았어요. 다음에도 일정한 간격을 유지해 보세요."
    if target != bpm and len(results) == 1:
        return dict(
            tokens_used=0,
            tool_calls=[
                dict(tool_call_id="tempo", name="set_tempo", arguments=dict(bpm=target, reason=reason))
            ],
        )
    proposals = [
        r["result"]["data"]["proposal_id"] for r in results if r["result"]["outcome"] == "action_staged"
    ]
    ref = segment["evidence_ref"]
    return dict(
        tokens_used=choice["tokens"] if choice else 0,
        plan=dict(
            decision_id="plan-" + s["attempt_id"],
            snapshot_ref=s["snapshot_id"],
            evidence_refs=[s["snapshot_id"], ref],
            action="intervene" if proposals else "observe_more" if unknown else "keep_current",
            proposal_refs=proposals,
            rationale=dict(observation=reason, hypothesis="", reason=reason),
            review_criteria=[dict(metric="matched_note_ratio", next_attempt=True)],
            user_message=reason,
            claims=[
                dict(evidence_ref=ref, field="matched_count", value=m["matched_note_count"], unit=None)
            ],
        ),
    )


def execution(s):
    return B06ExecutionState(
        session_id=s.session_id, command_epoch=s.command_epoch, cancelled=False, session_ended=False
    )


def report(root, store, s):
    scope = dict(session_id=s.session_id, attempt_ids=(s.attempt_id,))
    req = B07Request(
        composition=dict(
            report_request=dict(report_id="report-" + s.attempt_id, purpose="practice_review", **scope),
            evidence_bundle=dict(
                references=(
                    dict(evidence_kind="practice_snapshot", evidence_ref=s.snapshot_id, **scope),
                ),
                **scope,
            ),
            policy=dict(policy_version="report-policy.v1"),
        )
    )
    ctx = B07Context(
        session_id=s.session_id, command_epoch=s.command_epoch, allowed_attempt_ids=scope["attempt_ids"]
    )
    result = run_b07(req, ctx, store, ReportStore(root / "reports.jsonl"), lambda: execution(s))
    if not result.data:
        raise ValueError(result.diagnostics)
    return result.data.report.model_dump(mode="json")


def compare(root, store, s, applied):
    r, before, review = applied
    req = B06Request(
        comparison_id="compare-" + s.attempt_id,
        review_event_id="review-" + s.attempt_id,
        before_snapshot_ref=before.snapshot_id,
        after_snapshot_ref=s.snapshot_id,
        intervention=dict(
            intervention_id=r["intervention_id"],
            command_ref=r["command_ref"],
            session_id=s.session_id,
            baseline_snapshot_ref=before.snapshot_id,
            lifecycle=r["lifecycle"],
            effective_attempt_ref=r["effective_attempt_ref"],
            actual_config={k: val for k, val in r["actual_values"].items() if k != "phase"},
            actual_config_ref="config:" + r["effective_attempt_ref"],
            applied_at_ms=r["applied_at_ms"],
            applied_clock_id=before.clock_id,
            evidence_refs=(r["command_ref"], r["intervention_id"]),
            review_declaration_ref=review["declaration_ref"],
            reconciliation_reason=None,
        ),
        review=review,
        policy=dict(
            policy_version="coach-pilot.v1",
            min_evaluable_notes=3,
            min_timing_samples=2,
            max_excluded_note_ratio=0.25,
            max_timing_excluded_ratio=0.75,
        ),
    )
    result = run_b06(
        req,
        B06Context(session_id=s.session_id, command_epoch=s.command_epoch),
        store,
        lambda: execution(s),
        ComparisonStore(root / "comparisons.jsonl"),
    )
    if not result.data:
        raise ValueError(result.diagnostics)
    return result.data.model_dump(mode="json")


class Coach:
    """One coordinator per input run. Access under the owning session lock."""

    def __init__(self, records, sid):
        self.root = records / sid
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = records / (sid + ".jsonl")
        self.store = PracticeStore(self.path)
        self.reader = JsonlSnapshotStore(self.path)
        self.pending = None

    def commands(self, journal):
        return CommandContext(
            journal, self.ctx.action_policy, lambda: self.ctx.live, lambda _: None, lambda _: None
        )

    def apply(self, ack, attempt):
        """Only a matching browser ACK can link the next attempt and change its version."""
        c = attempt["context"]
        if not ack:
            with closing(CommandJournal(self.root / "commands.sqlite")) as journal:
                journal.retire_unclaimed(c.session_id)
            self.pending = None
            return
        ticket = self.pending
        if (
            not isinstance(ack, dict)
            or not ticket
            or ticket["command_id"] != ack.get("command_id")
            or ticket["exercise_ref"] != c.exercise_ref
        ):
            raise ValueError("다음 연습에 적용할 수 없는 명령입니다.")
        s = self.ctx.snapshot
        if (
            type(ack.get("applied_at_ms")) not in (int, float)
            or ticket["expires_at"] <= time.monotonic() * 1000
            or ack.get("effective_attempt_ref") != self.next_id
            or not self.end <= ack.get("applied_at_ms", -1) <= c.start_ms
            or c.actual_config.bpm != ticket["change_set"][0]["arguments"]["bpm"]
            or c.command_epoch != s.command_epoch
            or c.clock_id != s.clock_id
            or c.calibration_version != s.calibration_version
            or c.geometry_version != s.geometry_version
        ):
            raise ValueError("적용 시간이 지났거나 연주 설정이 바뀌었어요. 직접 템포를 선택해 주세요.")
        with closing(CommandJournal(self.root / "commands.sqlite")) as journal:
            response = reconcile_intervention(
                dict(command_id=ticket["command_id"], observation=ack), self.commands(journal)
            )
        if response["outcome"] != "intervention_confirmed":
            raise ValueError("템포 변경을 확인할 수 없어요.")
        record = response["data"]
        iid = record["intervention_id"]
        review = dict(
            review_id="review-" + iid,
            intervention_id=iid,
            baseline_snapshot_ref=s.snapshot_id,
            declared_state_version=s.state_version,
            declaration_ref="criterion-" + iid,
            criteria=(
                dict(
                    criterion_id="match",
                    metric_name="matched_note_ratio",
                    operator="after_at_least",
                    threshold=0.8,
                    required=True,
                ),
            ),
        )
        attempt["applied"] = (record, s, review)
        c.attempt_id = self.next_id
        c.actual_config.config_version = record["actual_versions"]["config_version"]
        self.pending = None

    def choose(self, attempt, score):
        """Ask Gemini. Call without the session lock: waiting under it stalls the camera watchdog."""
        # Unknown notes are not mistakes. The local rule already asks for a better view of the hand.
        if gemini is None or score["counts"]["unknown"]:
            return None
        reviewed = bool(attempt.get("applied"))
        moves = tempo_moves(score["bpm"], reviewed)
        # Send the judgment, not the ms: given -35 ms, Gemini called a clean attempt too fast.
        ms = score["mean_signed_error_ms"]
        timing = None if ms is None else "on_time" if abs(ms) <= TIMING_MS else "early" if ms < 0 else "late"
        facts = dict(
            bpm=score["bpm"],
            counts=score["counts"],
            timing=timing,
            mistakes=[
                dict(position=i, **{k: n[k] for k in ("expected_key", "observed_key", "classification")})
                for i, n in enumerate(score["notes"], 1)
                if n["classification"] != "matched"
            ],
            after_tempo_change=reviewed,
        )
        try:
            move, message, tokens = gemini(facts, moves)
        except GeminiError as exc:
            log.warning("Gemini, using local rules: %s", exc)
            return dict(failed=True)
        return dict(bpm=moves[move], message=message, tokens=tokens, model=gemini.model)

    def finish(self, attempt, choice=None):
        c = attempt["context"]
        s = self.store.get_snapshot("snapshot:" + c.attempt_id, session_id=c.session_id)
        self.pending = None
        out = dict(errors=[])
        if attempt.get("applied"):
            try:
                out["comparison"] = compare(self.root, self.store, s, attempt["applied"])
            except Exception:
                log.exception("B-06")
                out["errors"].append("이전 시도 비교 보류")
        try:
            out["report"] = report(self.root, self.store, s)
        except Exception:
            log.exception("B-07")
            out["errors"].append("보고서 생성 보류")
        try:
            out.update(self.plan(s, out.get("comparison"), choice))
        except Exception:
            log.exception("B-04/B-05")
            out["errors"].append("코칭 보류 · 템포를 직접 선택하세요.")
        out["detail_url"] = f"/report/{c.session_id}/{c.attempt_id}"
        try:
            self.remember(c.attempt_id, out)
        except Exception:
            log.exception("coach log")
        return out

    def remember(self, attempt_id, out):
        """Keep what the player was told. The practice record holds the score only."""
        command, after = out.get("command"), out.get("comparison")
        compared = (after or {}).get("intervention_comparison") or {}
        line = dict(
            attempt_id=attempt_id,
            message=out.get("message"),
            proposed_bpm=command["ticket"]["change_set"][0]["arguments"]["bpm"] if command else None,
            deltas={
                d["metric_name"]: [d["before_value"], d["after_value"], d["after_sample_count"]]
                for d in compared.get("metric_deltas", ())
                if d["before_value"] is not None and d["after_value"] is not None
            },
        )
        with (self.root / "coach.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")

    def plan(self, source, comparison, choice=None):
        self.end = source.end_ms
        raw = source.model_dump(mode="json")
        data = adapt_analysis_input(
            raw,
            dict(
                schema_version="practice-record.v1",
                snapshot=raw,
                alignment=self.reader.get_alignment(source.alignment_ref, session_id=source.session_id),
                quality=self.reader.get_quality(source.quality_ref, session_id=source.session_id),
            ),
        )
        s = data.snapshot
        live = LiveControlState(
            session_id=s.session_id,
            attempt_id=s.attempt_id,
            exercise_ref=s.exercise_ref,
            clock_id=s.clock_id,
            phase="running",
            actual_config=s.actual_config,
            versions=s.versions(),
            observation_status=s.observation_status,
            calibration_valid=True,
            user_resume_requested=False,
            finish_authorized=False,
        )
        profile = {"model_id": "local-policy", "revision": "v1"}
        if choice and choice.get("failed"):
            profile["fallback_from"] = gemini.model
        elif choice and s.observation_status != "hold_required":
            profile = {"model_id": choice["model"], "revision": "v1"}
        if profile["model_id"] == "local-policy":
            choice = None
        tools = SnapshotTools(self.reader, lambda: live).tools()
        self.ctx = ctx = CoachRuntime(
            snapshot=s,
            live=live,
            evidence=data.evidence,
            history=[],
            registry=ToolRegistry.with_stage_tools(tools),
            model=partial(local_policy, choice=choice),
            model_profile=profile,
            current_state=lambda: live,
            quality_hold=lambda: setattr(live, "calibration_valid", False),
            run_policy=RunPolicy(
                policy_version="local.v1",
                cooldown_ms=0,
                max_runs=1,
                max_model_calls=3,
                max_tool_calls=4,
                max_tokens=10000,
                max_context_bytes=250000,
                max_tool_result_bytes=50000,
                total_time_ms=5000,
                max_revisions=0,
            ),
            action_policy=ActionPolicy(
                policy_version="local.v1",
                allowed_tools=[t.tool_id for t in tools] + ["set_tempo"],
                min_bpm=30,
                max_bpm=90,
                max_bpm_delta=10,
                note_count=s.actual_config.end_index + 1,
                hint_levels=[0],
                command_ttl_ms=TTL,
                ack_timeout_ms=TTL,
                apply_at="next_segment",
            ),
        )
        if comparison:
            with closing(ReviewInbox(self.root / "reviews.sqlite")) as inbox:
                result = receive_reassessment(comparison["reassessment_event"], ctx, inbox, self.reader)
        else:
            result = run_b04(
                dict(
                    trigger_id=s.snapshot_id + ":end",
                    kind="segment_end",
                    session_id=s.session_id,
                    attempt_id=s.attempt_id,
                    clock_id=s.clock_id,
                    t_ms=self.end,
                ),
                ctx,
            )
        if result["outcome"] != "validated":
            raise ValueError(result)
        plan = next(t["result"]["data"] for t in ctx.trace if t["node"] == "S-11")
        response = dict(
            message=plan["user_message"],
            action=plan["action"],
            profile=ctx.model_profile,
            tools=[t["tool_call"]["name"] for t in ctx.trace if t["node"] == "S-11/tool"],
        )
        if result["data"]["change_set"]:
            with closing(CommandJournal(self.root / "commands.sqlite")) as journal:
                issued = run_b05(result["data"], self.commands(journal))
            if issued["outcome"] != "queued":
                raise ValueError(issued)
            self.pending = issued["data"]
            self.next_id = "attempt-" + uuid4().hex
            response["command"] = dict(
                ticket=self.pending,
                state=dump(live),
                policy=dump(ctx.action_policy),
                next_id=self.next_id,
                ttl=max(0, self.pending["expires_at"] - time.monotonic() * 1000),
            )
        return response
