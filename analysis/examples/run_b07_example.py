"""Run B-07 against the two saved synthetic B-03 sessions."""

from html import escape
from pathlib import Path
import sys

from pthoven_analysis.b07 import B07Context, B07Request, B07Result, run_b07
from pthoven_analysis.execution import ExecutionState
from pthoven_analysis.report_contracts import (
    EvidenceBundle,
    ReportCompositionRequest,
    ReportEvidenceReference,
    ReportPolicy,
    ReportRequest,
    VerifiedReport,
)
from pthoven_analysis.report_storage import ReportStore
from pthoven_analysis.storage import PracticeStore

from read_snapshot import EXAMPLE_DIR, STORE_PATH, read_snapshot


REPORT_DIR = EXAMPLE_DIR / "report_outputs"


def render_markdown(title: str, result: B07Result) -> str:
    sections = [
        f"# {title}",
        "합성 자료 · 개발용 출력 예제",
        f"검증 결과 `{result.verification_outcome}`",
    ]
    for section in result.report.rendered_sections:
        sections.append(f"## {section.title}")
        sections.append("\n".join(f"- {line}" for line in section.lines))
    return "\n\n".join(sections) + "\n"



def render_html(title: str, result: B07Result) -> str:

    report = result.report

    # Only use verified claims permitted in rendered sections.
    visible_claims = {
        claim.claim_id: claim
        for claim in report.verified_claims
        if any(
            claim.claim_id in section.claim_ids
            and claim.section == section.section
            and claim.statement in section.lines
            for section in report.rendered_sections
        )
    }

    numeric_claims = [
        claim
        for claim in visible_claims.values()
        if claim.claim_type == "numeric_fact"
        and claim.section == "observations"
    ]

    # This example visualizes one practice attempt at a time.
    metrics = {}

    if (
        result.verification_outcome != "withheld_report"
        and len(report.attempt_ids) == 1
    ):
        for claim in numeric_claims:
            if claim.metric_name in metrics:
                raise ValueError(
                    "Duplicate metric in report visualization"
                )
            metrics[claim.metric_name] = claim

    def metric_value(name):
        claim = metrics.get(name)
        return claim.value if claim is not None else None

    def display_value(name):
        claim = metrics.get(name)

        if claim is None or claim.value is None:
            return "—"

        if claim.unit == "ratio":
            return f"{claim.value * 100:.2f}%"

        if claim.unit == "ms":
            return f"{claim.value:.2f} ms"

        if claim.unit == "count":
            return f"{claim.value:.0f}개"

        return str(claim.value)

    def metric_caption(name):
        claim = metrics.get(name)

        if claim is None:
            return "표시 가능한 근거 없음"

        if claim.value is None:
            return "산출 불가"

        parts = []

        if claim.denominator is not None:
            parts.append(
                f"기준 표본 {claim.denominator}개"
            )

        if claim.excluded_count is not None:
            parts.append(
                f"제외 {claim.excluded_count}개"
            )

        return " · ".join(parts)

    def make_card(label, name):

        if name not in metrics:
            return ""

        return f"""
        <article class="metric-card">
          <div class="metric-label">{escape(label)}</div>
          <div class="metric-value">
            {escape(display_value(name))}
          </div>
          <div class="metric-caption">
            {escape(metric_caption(name))}
          </div>
        </article>
        """

    # 1. Main metrics

    cards = "".join([
        make_card(
            "음 일치율",
            "matched_note_ratio",
        ),
        make_card(
            "타이밍 평균 절대 오차",
            "timing_mae_ms",
        ),
        make_card(
            "평가 가능 음표",
            "evaluable_note_count",
        ),
        make_card(
            "추가 가상 입력",
            "extra_note_count",
        ),
    ])

    dashboard = ""

    if cards:
        dashboard = f"""
        <section>
          <h2>주요 연습 지표</h2>
          <div class="metric-grid">
            {cards}
          </div>
        </section>
        """

    # 2. Note classification chart

    categories = [
        ("일치 음표", "matched_note_count", "#168579"),
        ("잘못된 음표", "wrong_note_count", "#df7869"),
        ("누락 음표", "missed_note_count", "#d5a247"),
        ("관측 불가", "unknown_note_count", "#a0a8b3"),
    ]

    counts = [
        metric_value(name)
        for _, name, _ in categories
    ]

    evaluable = metric_value("evaluable_note_count")
    excluded = metric_value("excluded_note_count")

    chart = ""

    if (
        all(
            value is not None
            and value >= 0
            and float(value).is_integer()
            for value in counts
        )
        and evaluable is not None
        and excluded is not None
        and sum(counts[:3]) == evaluable
        and counts[3] == excluded
        and sum(counts) > 0
    ):

        total = sum(counts)
        offset = 0
        segments = []
        legend = []
        bars = []

        for (label, name, color), count in zip(
            categories,
            counts,
        ):

            percentage = count / total * 100
            end = offset + percentage

            if count > 0:
                segments.append(
                    f"{color} {offset:.6f}% {end:.6f}%"
                )

            offset = end

            legend.append(f"""
            <div class="legend-row">
              <span class="legend-dot"
                    style="background:{color}"></span>
              <span>{escape(label)}</span>
              <strong>{count:.0f}개</strong>
            </div>
            """)

            bars.append(f"""
            <div class="bar-row">
              <span>{escape(label)}</span>
              <div class="bar-track">
                <div class="bar-fill"
                     style="width:{percentage:.6f}%;
                            background:{color}">
                </div>
              </div>
              <strong>{count:.0f}개</strong>
            </div>
            """)

        gradient = ", ".join(segments)

        chart = f"""
        <section>
          <h2>음표 평가 분포</h2>

          <div class="chart-layout">
            <div class="donut"
                 style="background:conic-gradient({gradient})">
              <div class="donut-center">
                <strong>{total:.0f}</strong>
                <span>기대 음표</span>
              </div>
            </div>

            <div class="legend">
              {''.join(legend)}
            </div>
          </div>

          <div class="bar-list">
            {''.join(bars)}
          </div>

          <p class="small">
            전체 기대 음표를 기준으로 표시한 분포입니다.
            음 일치율은 평가 가능한 기대 음표를 기준으로
            계산합니다. 추가 가상 입력은 별도로 집계합니다.
          </p>
        </section>
        """

    # 3. Verified report sections

    def readable_line(line):
        # Remove only the repeated presentation prefix.
        # The complete original sentence is retained below.
        if line.startswith("[합성 자료 / 시도 "):
            prefix, separator, rest = line.partition("] ")
            if separator and " / 스냅샷 " in prefix:
                return rest
        return line

    sections = []

    for section in report.rendered_sections:

        lines = "".join(
            f"<li>{escape(readable_line(line))}</li>"
            for line in section.lines
        )

        if section.section == "observations":
            sections.append(f"""
            <details class="panel">
              <summary>세부 분석 결과</summary>
              <ul>{lines}</ul>
            </details>
            """)

        else:
            sections.append(f"""
            <section>
              <h2>{escape(section.title)}</h2>
              <ul>{lines}</ul>
            </section>
            """)

    # 4. Original report and evidence information

    original_sections = []

    for section in report.rendered_sections:

        original_lines = "".join(
            f"<li>{escape(line)}</li>"
            for line in section.lines
        )

        original_sections.append(f"""
        <h3>{escape(section.title)}</h3>
        <ul>{original_lines}</ul>
        """)

    evidence_lines = "".join(
        f"<li><code>{escape(ref)}</code></li>"
        for ref in report.evidence_refs
    )

    attempt_lines = "".join(
        f"<li><code>{escape(ref)}</code></li>"
        for ref in report.attempt_ids
    )

    status_labels = {
        "verified": "검증 완료",
        "partially_supported": "제한적 보고서",
        "withheld_report": "보고서 보류",
    }

    outcome = result.verification_outcome
    status_label = status_labels.get(outcome, outcome)

    status_class = {
        "verified": "verified",
        "partially_supported": "partial",
        "withheld_report": "withheld",
    }.get(outcome, "partial")

    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport"
        content="width=device-width, initial-scale=1">

  <title>{escape(title)}</title>

  <style>

    * {{
        box-sizing: border-box;
    }}

    body {{
        margin: 0;
        background: #f3f6f8;
        color: #20313c;
        font: 15px/1.7 system-ui,
              "Malgun Gothic", sans-serif;
    }}

    main {{
        max-width: 960px;
        margin: auto;
        padding: 38px 24px;
    }}

    header {{
        border-radius: 18px;
        padding: 30px;
        background: #173f39;
        color: white;
    }}

    .brand {{
        font-size: 17px;
        font-weight: 700;
        letter-spacing: 2px;
    }}

    .header-caption {{
        color: #c5dcd6;
        font-size: 13px;
    }}

    h1 {{
        margin: 16px 0 8px;
        font-size: clamp(23px, 4vw, 32px);
        line-height: 1.35;
    }}

    h2 {{
        margin: 0 0 18px;
        font-size: 19px;
        color: #233e37;
    }}

    h3 {{
        font-size: 15px;
        margin-top: 24px;
    }}

    section, .panel {{
        margin-top: 20px;
        background: white;
        border: 1px solid #e0e6eb;
        border-radius: 15px;
        padding: 24px;
    }}

    .status {{
        display: inline-block;
        margin-top: 10px;
        padding: 5px 12px;
        border-radius: 20px;
        font-size: 13px;
        font-weight: 600;
    }}

    .verified {{
        background: #d6f5e8;
        color: #146c50;
    }}

    .partial {{
        background: #fff0cf;
        color: #946314;
    }}

    .withheld {{
        background: #ffe0dd;
        color: #9f3934;
    }}

    .metric-grid {{
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 14px;
    }}

    .metric-card {{
        padding: 20px;
        border: 1px solid #e1e9e8;
        border-radius: 12px;
        background: #f6faf9;
    }}

    .metric-label {{
        color: #526d67;
        font-size: 14px;
    }}

    .metric-value {{
        margin: 10px 0;
        color: #175d50;
        font-size: clamp(24px, 4vw, 34px);
        font-weight: 750;
        line-height: 1.3;
        font-variant-numeric: tabular-nums;
    }}

    .metric-caption {{
        font-size: 12px;
        color: #73847f;
    }}

    .chart-layout {{
        display: flex;
        align-items: center;
        justify-content: center;
        flex-wrap: wrap;
        gap: 44px;
        padding: 12px 0 28px;
    }}

    .donut {{
        display: grid;
        place-items: center;
        width: 190px;
        height: 190px;
        border-radius: 50%;
        flex-shrink: 0;
    }}

    .donut-center {{
        display: flex;
        align-items: center;
        justify-content: center;
        flex-direction: column;
        width: 140px;
        height: 140px;
        background: white;
        border-radius: 50%;
    }}

    .donut-center strong {{
        font-size: 36px;
        line-height: 1.2;
    }}

    .donut-center span {{
        font-size: 13px;
        color: #78858c;
    }}

    .legend {{
        min-width: 200px;
        flex: 1;
        max-width: 330px;
    }}

    .legend-row {{
        display: grid;
        grid-template-columns: 14px 1fr auto;
        align-items: center;
        gap: 10px;
        margin: 12px 0;
    }}

    .legend-dot {{
        width: 11px;
        height: 11px;
        border-radius: 3px;
    }}

    .bar-list {{
        border-top: 1px solid #e8edef;
        padding-top: 18px;
    }}

    .bar-row {{
        display: grid;
        grid-template-columns: 100px 1fr 44px;
        align-items: center;
        gap: 12px;
        margin: 14px 0;
    }}

    .bar-track {{
        height: 13px;
        border-radius: 7px;
        background: #edf1f4;
        overflow: hidden;
    }}

    .bar-fill {{
        height: 100%;
        border-radius: 7px;
    }}

    .small {{
        color: #77848c;
        font-size: 12px;
        margin-bottom: 0;
    }}

    ul {{
        margin: 0;
        padding-left: 21px;
    }}

    li + li {{
        margin-top: 8px;
    }}

    summary {{
        cursor: pointer;
        font-weight: 650;
        color: #31554b;
    }}

    details[open] summary {{
        margin-bottom: 18px;
    }}

    code {{
        overflow-wrap: anywhere;
        font-size: 12px;
    }}

    footer {{
        color: #78858c;
        text-align: center;
        font-size: 12px;
        padding: 30px 0 12px;
    }}

    @media (max-width: 600px) {{

        main {{
            padding: 18px 12px;
        }}

        header, section, .panel {{
            padding: 18px;
        }}

        .metric-card {{
            padding: 14px;
        }}

        .bar-row {{
            grid-template-columns: 80px 1fr 36px;
            gap: 8px;
            font-size: 12px;
        }}

        .chart-layout {{
            gap: 18px;
        }}
    }}

    @media print {{

        body {{
            background: white;
        }}

        main {{
            padding: 0;
        }}

        section, .metric-card {{
            break-inside: avoid;
        }}

        * {{
            print-color-adjust: exact;
            -webkit-print-color-adjust: exact;
        }}
    }}

  </style>
</head>

<body>
<main>

  <header>
    <div class="brand">PTHOVEN</div>
    <div class="header-caption">
      Practice Analysis Report
    </div>

    <h1>{escape(title)}</h1>

    <div class="header-caption">
      합성 자료 기반 · 개발용 출력 예제
    </div>

    <span class="status {status_class}">
      {escape(status_label)}
    </span>
  </header>

  {dashboard}

  {chart}

  {''.join(sections)}

  <details class="panel">
    <summary>개발자용 근거 및 검증 정보</summary>

    <p>
      보고서 ID:
      <code>{escape(report.report_id)}</code>
    </p>

    <p>
      세션 ID:
      <code>{escape(report.session_id)}</code>
    </p>

    <p>
      검증 정책:
      <code>{escape(report.policy_version)}</code>
    </p>

    <p>
      검증된 주장: {len(report.verified_claims)}개
      · 제외된 주장: {len(report.omitted_claims)}개
    </p>

    <p>
      실제 사용자 전달 상태:
      <code>{escape(report.delivery_state)}</code>
    </p>

    <h3>연습 시도</h3>
    <ul>{attempt_lines}</ul>

    <h3>원본 근거 참조</h3>
    <ul>{evidence_lines}</ul>
  </details>

  <details class="panel">
    <summary>검증된 보고서 원문</summary>
    {''.join(original_sections)}
  </details>

  <footer>
    Pthoven · B-07 연습 분석 보고서<br>
    합성 자료 기반 개발용 출력 예제
  </footer>

</main>
</body>
</html>
"""


def run_example(name: str, practice_store: PracticeStore, report_store: ReportStore) -> None:
    snapshot = read_snapshot(name, practice_store)
    scope = {
        "session_id": snapshot.session_id,
        "attempt_ids": (snapshot.attempt_id,),
    }
    request = B07Request(
        composition=ReportCompositionRequest(
            report_request=ReportRequest(
                report_id=f"b07-example:{snapshot.session_id}",
                purpose="synthetic_example",
                **scope,
            ),
            evidence_bundle=EvidenceBundle(
                references=(
                    ReportEvidenceReference(
                        evidence_kind="practice_snapshot",
                        evidence_ref=snapshot.snapshot_id,
                        **scope,
                    ),
                ),
                **scope,
            ),
            policy=ReportPolicy(policy_version="report-policy.v1"),
        ),
    )
    context = B07Context(
        session_id=snapshot.session_id,
        command_epoch=snapshot.command_epoch,
        allowed_attempt_ids=scope["attempt_ids"],
    )

    def read_synthetic_execution_state() -> ExecutionState:
        # Fixed offline fixture state for the B-07 lifecycle checks.
        return ExecutionState(
            session_id=context.session_id,
            command_epoch=context.command_epoch,
            cancelled=False,
            session_ended=False,
        )

    result = run_b07(
        request, context, practice_store, report_store, read_synthetic_execution_state
    )
    print(f"{name}: status={result.status}, outcome={result.outcome}")
    for step, diagnostic in result.diagnostics.items():
        print(f"  {step}: {diagnostic.model_dump_json(exclude_none=True)}")
    if result.status != "success" or result.data is None:
        raise RuntimeError("B-07 did not return a successful report")

    data = result.data
    report = data.report
    stored = report_store.get_report(report.report_id, session_id=report.session_id)
    if stored != report:
        raise RuntimeError("Stored report differs from the B-07 result")
    print(
        f"  report_id={report.report_id}, composition={data.composition_outcome}, "
        f"verified_claims={len(report.verified_claims)}, "
        f"omitted_claims={len(report.omitted_claims)}, "
        f"delivery_state={report.delivery_state}, newly_stored={data.newly_stored}"
    )

    title = f"연습 분석 보고서 · {name.title()}"
    json_path = REPORT_DIR / f"{name}_report.json"
    json_path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    if VerifiedReport.model_validate_json(json_path.read_bytes()) != report:
        raise RuntimeError("Exported JSON differs from the B-07 result")
    (REPORT_DIR / f"{name}_report.md").write_text(render_markdown(title, data), encoding="utf-8")
    (REPORT_DIR / f"{name}_report.html").write_text(render_html(title, data), encoding="utf-8")


def main() -> int:
    REPORT_DIR.mkdir(exist_ok=True)
    practice_store = PracticeStore(STORE_PATH)
    report_store = ReportStore(REPORT_DIR / "report_records.jsonl")
    exit_code = 0
    for name in ("clean", "mixed"):
        try:
            run_example(name, practice_store, report_store)
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
