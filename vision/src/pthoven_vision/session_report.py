"""Detailed report after practice, from saved practice records (practice-record.v1).

Reads B-03 results only. It never re-judges a note, and unknown notes stay out of every ratio.
"""

import base64
import json
from pathlib import Path
import re
from statistics import fmean, pstdev

from .contracts import B01Error
from .scoring import SONGS

NAME = dict(C="도", D="레", E="미", F="파", G="솔", A="라", B="시")
FINGER = dict(thumb="엄지", index="검지", middle="중지", ring="약지", pinky="소지")
DRILLS = {"octave-up-v2": "도에서 높은 도까지"}  # Made in code, so not in the song index.
FRAME_MS = 33  # One camera frame.
DRIFT_MS = 66  # Two camera frames. A smaller drift cannot be told from frame timing.
MIN_SAMPLE = 5  # Provisional. Below this a group is shown but never used for a finding.


def name(key):
    return ("높은 " if int(key[-1]) > 4 else "") + NAME[key[0]]


def josa(word, with_final, without):
    return word + (with_final if (ord(word[-1]) - 0xAC00) % 28 else without)


def ratio(notes):
    judged = [n for n in notes if n["state"] != "unknown"]
    return sum(n["state"] == "matched" for n in judged) / len(judged) if judged else None


def tally(notes):
    """Counts and timing of one group of notes."""
    errors = [n["error"] for n in notes if n["error"] is not None]
    return dict(
        total=len(notes),
        judged=sum(n["state"] != "unknown" for n in notes),
        **{s: sum(n["state"] == s for n in notes) for s in ("matched", "wrong", "missed", "unknown")},
        ratio=ratio(notes),
        timed=len(errors),
        bias=fmean(errors) if errors else None,
        abs=fmean(map(abs, errors)) if errors else None,
        spread=pstdev(errors) if len(errors) > 1 else None,
    )


def move(chart, i):
    """How the hand gets to note i from the note before it."""
    onsets = [n["onset_quarter"] for n in chart]
    if i == 0 or onsets.count(onsets[i]) > 1 or onsets.count(onsets[i - 1]) > 1:
        return None  # Notes played together have no single note before them.
    order = "CDEFGAB"
    a, b = (order.index(n["key"][0]) + 7 * int(n["key"][-1]) for n in (chart[i - 1], chart[i]))
    if a == b:
        return "same"
    return ("up" if b > a else "down") + ("_step" if abs(b - a) == 1 else "_leap")


def chart_of(record):
    """The score as it was judged, so a later chart edit cannot change an old report."""
    targets = sorted((p["target"] for p in record["alignment"]["pairs"] if p["target"]), key=lambda t: t["note_index"])
    quarter, start = 60000 / record["alignment"]["actual_config"]["bpm"], targets[0]["expected_onset_ms"]
    return [dict(key=t["virtual_key"], source_measure_id=t["source_measure_id"],
                 onset_quarter=round((t["expected_onset_ms"] - start) / quarter, 4),
                 duration_quarter=round((t["expected_offset_ms"] - t["expected_onset_ms"]) / quarter, 4))
            for t in targets]


def attempt_view(record, chart):
    alignment, snapshot = record["alignment"], record["snapshot"]
    timing = {s["note_id"]: s["signed_error_ms"] for s in alignment["timing_samples"]}
    measures = sorted({n["source_measure_id"] for n in chart})
    bpm = alignment["actual_config"]["bpm"]
    quarter = 60000 / bpm
    notes, extras, origin = [], [], None
    for pair in alignment["pairs"]:
        if pair["target"]:
            t, event = pair["target"], pair["event"]
            i = t["note_index"]
            origin = t["expected_onset_ms"] - chart[i]["onset_quarter"] * quarter
            notes.append(dict(
                i=i, key=t["virtual_key"], measure=measures.index(t["source_measure_id"]),
                beat=chart[i]["onset_quarter"], length=chart[i]["duration_quarter"],
                state=pair["classification"], heard=event and event["virtual_key"],
                finger=event and event["finger"], error=timing.get(t["note_id"]),
                played=event and (event["t_ms"] - t["expected_onset_ms"]) / quarter + chart[i]["onset_quarter"],
                move=move(chart, i), after_long=i > 0 and chart[i - 1]["duration_quarter"] >= 2))
        else:
            extras.append(pair["event"])
    notes.sort(key=lambda n: n["i"])
    extras = [dict(key=e["virtual_key"], played=(e["t_ms"] - origin) / quarter) for e in extras]

    best = run = 0
    for n in notes:
        run = run + 1 if n["state"] == "matched" else 0
        best = max(best, run)

    # Least squares of timing error over score time: a negative slope means the player ran ahead.
    timed = [(n["beat"] * quarter, n["error"]) for n in notes if n["error"] is not None]
    drift = tempo = None
    if len(timed) >= MIN_SAMPLE:
        mx, my = fmean(x for x, _ in timed), fmean(y for _, y in timed)
        slope = sum((x - mx) * (y - my) for x, y in timed) / sum((x - mx) ** 2 for x, _ in timed)
        drift = slope * (notes[-1]["beat"] - notes[0]["beat"]) * quarter
        tempo = bpm / (1 + slope)
    return dict(
        bpm=bpm, seconds=(snapshot["end_ms"] - snapshot["start_ms"]) / 1000, notes=notes, extras=extras,
        streak=best, drift=drift, tempo=tempo, extra=len(extras), **tally(notes),
        measures=[tally([n for n in notes if n["measure"] == m]) for m in range(len(measures))])


MOVES = dict(same="같은 음 반복", up_step="한 칸 위로", down_step="한 칸 아래로", up_leap="건너뛰어 위로",
             down_leap="건너뛰어 아래로")


def analyze(records, title, notes=()):
    """notes: what the coach said after each attempt (Coach.finish). Older records have none."""
    chart = chart_of(records[0])
    attempts = [attempt_view(r, chart) for r in records]
    every = [n for a in attempts for n in a["notes"]]
    keys = []
    for key in sorted({n["key"] for n in every}, key=lambda k: (k[-1], "CDEFGAB".index(k[0]))):
        group = [n for n in every if n["key"] == key]
        used = [n["finger"] for n in group if n["state"] == "matched"]
        keys.append(dict(key=key, name=name(key), **tally(group),
                         fingers=[FINGER[f] for f in sorted(set(used), key=used.count, reverse=True)],
                         errors=[n["error"] for n in group if n["error"] is not None]))
    moves = [dict(label=label, **tally([n for n in every if n["move"] == m])) for m, label in MOVES.items()]
    moves = [m for m in moves if m["total"]]
    rests = [dict(label=label, **tally([n for n in every if n["i"] and n["after_long"] == long]))
             for label, long in (("긴 음(2박) 바로 다음", True), ("짧은 음 다음", False))]
    rests = rests if rests[0]["total"] else []
    mixups = {}
    for n in every:
        if n["state"] == "wrong":
            mixups[n["key"], n["heard"]] = mixups.get((n["key"], n["heard"]), 0) + 1
    spots = []
    for i in range(len(chart)):
        history = [a["notes"][i] for a in attempts]
        failed = [n for n in history if n["state"] in ("wrong", "missed")]
        if len(failed) >= 2:
            before = history[0]["move"] and chart[i - 1]
            spots.append(dict(i=i, name=name(history[0]["key"]), measure=history[0]["measure"], failed=len(failed),
                              judged=sum(n["state"] != "unknown" for n in history),
                              history=[n["state"] for n in history],
                              heard=sorted({name(n["heard"]) for n in failed if n["heard"]}),
                              before=before and name(before["key"]), after_long=history[0]["after_long"],
                              move=MOVES.get(history[0]["move"])))
    spots.sort(key=lambda s: (-s["failed"], s["i"]))
    out = dict(title=title, measure_count=len(attempts[0]["measures"]), attempts=attempts,
               total=tally(every), extra=sum(a["extra"] for a in attempts),
               seconds=sum(a["seconds"] for a in attempts), keys=keys, moves=moves, rests=rests, spots=spots,
               mixups=[dict(key=name(a), heard=name(b), count=c)
                       for (a, b), c in sorted(mixups.items(), key=lambda x: -x[1])])
    out["findings"] = findings(out)
    out["coach"] = coach_log(records, notes)
    out["plan"] = plan(out, out["coach"][-1]["proposed"] if out["coach"] else None)
    return out


def ms(value):
    return f"{abs(value) / 1000:.2f}초"


def findings(d):
    """Sentences for the summary. Each one carries the numbers it rests on."""
    out, attempts, last = [], d["attempts"], d["attempts"][-1]
    same = [i for i, a in enumerate(attempts[:-1]) if a["bpm"] == last["bpm"]]
    if same and last["judged"]:
        first = attempts[same[0]]
        # The same notes only, so a note the camera lost in one attempt cannot tilt the comparison.
        both = [(a, b) for a, b in zip(first["notes"], last["notes"]) if "unknown" not in (a["state"], b["state"])]
        x, y = (sum(p[k]["state"] == "matched" for p in both) for k in (0, 1))
        word = "늘었어요" if y > x else "줄었어요" if y < x else "그대로예요"
        out.append(dict(kind="비교", title=f"같은 {last['bpm']:g} BPM에서 맞춘 음이 {word}",
                        text=f"{same[0] + 1}차와 {len(attempts)}차는 템포가 같아 바로 비교할 수 있어요. "
                             f"두 번 모두 판정된 {len(both)}개 음 중 맞춘 음이 {x}개에서 {y}개가 됐어요."))
    if d["spots"]:
        s = d["spots"][0]
        same_miss = [x for x in d["spots"] if x["failed"] == s["failed"]]
        where = ", ".join(f"{x['measure'] + 1}마디 {x['name']}({x['i'] + 1}번째 음)" for x in same_miss)
        out.append(dict(kind="반복", title=f"같은 자리에서 {s['failed']}번 막혔어요",
                        text=f"{where}. 우연한 실수보다 그 자리의 움직임을 따로 연습할 이유가 됩니다."))
    sure = [k for k in d["keys"] if k["judged"] >= MIN_SAMPLE]
    if len(sure) > 1:
        weak = min(sure, key=lambda k: k["ratio"])
        judged, matched = d["total"]["judged"] - weak["judged"], d["total"]["matched"] - weak["matched"]
        if weak["ratio"] < matched / judged:
            out.append(dict(kind="건반", title=f"가장 자주 막힌 건반은 {josa(weak['name'], '이에요', '예요')}",
                            text=f"{josa(weak['name'], '은', '는')} {weak['judged']}번 중 {weak['matched']}번 맞췄어요({weak['ratio']:.0%}). "
                                 f"나머지 건반은 모두 합쳐 {matched / judged:.0%}예요."))
    if d["mixups"] and d["mixups"][0]["count"] >= 2:
        m = d["mixups"][0]
        total = sum(x["count"] for x in d["mixups"])
        out.append(dict(kind="음", title=f"{josa(m['key'], '을', '를')} 칠 자리에서 {josa(m['heard'], '이', '가')} 잡혔어요",
                        text=f"다른 음으로 잡힌 {total}번 중 {m['count']}번이 이 경우예요. "
                             "손가락이 옆 건반 쪽에 있었거나 건반 배치가 조금 어긋났을 수 있어요."))
    timed = [k for k in d["keys"] if k["timed"] >= MIN_SAMPLE]
    if len(timed) > 1:
        def others(k):
            return fmean(e for x in d["keys"] if x is not k for e in x["errors"])

        k = max(timed, key=lambda k: abs(k["bias"] - others(k)))
        rest = others(k)
        way = "늦어요" if k["bias"] > rest else "빨라요"
        if abs(k["bias"] - rest) >= FRAME_MS:
            out.append(dict(kind="박자", title=f"{josa(k['name'], '은', '는')} 다른 음보다 {way}",
                            text=f"{k['name']}의 평균은 기준보다 {ms(k['bias'])} {'늦고' if k['bias'] > 0 else '빠르고'}, "
                                 f"나머지 음은 평균 {ms(rest)} {'늦어요' if rest > 0 else '빨라요'}. "
                                 f"{k['name']} {k['timed']}번을 잰 결과예요."))
    drifted = [(i, a) for i, a in enumerate(attempts) if a["drift"] is not None]
    if drifted and max(abs(a["drift"]) for _, a in drifted) >= DRIFT_MS:
        i, a = max(drifted, key=lambda x: abs(x[1]["drift"]))
        z = last["drift"]
        text = f"{i + 1}차에서는 곡 처음부터 끝까지 {ms(a['drift'])}만큼 {'앞으로 당겨졌어요' if a['drift'] < 0 else '뒤로 밀렸어요'}."
        if a is not last and z is not None:
            text += f" 마지막 연습에서는 {ms(z)}였어요."
        out.append(dict(kind="흐름", title="뒤로 갈수록 " + ("빨라지는" if a["drift"] < 0 else "느려지는") + " 연습이 있었어요", text=text))
    moves = [m for m in d["moves"] if m["judged"] >= MIN_SAMPLE]
    if len(moves) > 1:
        worst = min(moves, key=lambda m: m["ratio"])
        judged = sum(m["judged"] for m in d["moves"]) - worst["judged"]
        matched = sum(m["matched"] for m in d["moves"]) - worst["matched"]
        if worst["ratio"] < matched / judged:
            out.append(dict(kind="이동", title=f"‘{worst['label']}’ 이동이 가장 어려웠어요",
                            text=f"이 이동으로 도착한 음은 {worst['judged']}번 중 {worst['matched']}번 맞췄어요"
                                 f"({worst['ratio']:.0%}). 나머지 이동은 {matched / judged:.0%}예요."))
    return out


def plan(d, proposed):
    """Next practice. Rules only: the most-missed measure slowly, then the song, then the first tempo."""
    attempts, last = d["attempts"], d["attempts"][-1]
    steps, slow = [], proposed or min(a["bpm"] for a in attempts)
    if d["spots"]:
        m = d["spots"][0]["measure"]
        names = [x["name"] for x in sorted(d["spots"], key=lambda x: x["i"]) if x["measure"] == m]
        steps.append(dict(title=f"{m + 1}마디만 {slow:g} BPM으로", measures=[m + 1], bpm=slow,
                          text=f"{' → '.join(names)} 자리를 손을 보며 천천히 이어 쳐요.", goal="두 번 연속 모두 맞추기"))
        more = sorted({x["measure"] + 1 for x in d["spots"]} - {m + 1})
        if more:
            steps.append(dict(title=f"{', '.join(map(str, more))}마디를 {slow:g} BPM으로", measures=more, bpm=slow,
                              text="두 번 이상 막힌 음이 있는 마디예요. 앞 마디부터 이어서 들어가요.",
                              goal="마디마다 한 번씩 모두 맞추기"))
    elif last["wrong"] + last["missed"]:
        m = max(range(len(last["measures"])), key=lambda i: last["measures"][i]["wrong"] + last["measures"][i]["missed"])
        steps.append(dict(title=f"{m + 1}마디만 {slow:g} BPM으로", measures=[m + 1], bpm=slow,
                          text="마지막 연습에서 가장 많이 막힌 마디예요.", goal="두 번 연속 모두 맞추기"))
    steps.append(dict(title=f"곡 전체를 {last['bpm']:g} BPM으로", measures=[], bpm=last["bpm"],
                      text="마지막 연습과 같은 템포라 결과를 바로 비교할 수 있어요.",
                      goal=f"{last['total']}개 음 모두 맞추기" if last["matched"] + 1 >= last["total"]
                      else f"{last['total']}개 음 중 {last['matched'] + 1}개 이상 맞추기"))
    top = max(a["bpm"] for a in attempts)
    if top > last["bpm"]:
        steps.append(dict(title=f"다시 {top:g} BPM에 도전", measures=[], bpm=top,
                          text="앞 단계 목표를 이룬 뒤에 올려요.",
                          goal=f"{top:g} BPM 최고 기록 {max(a['matched'] for a in attempts if a['bpm'] == top)}개 넘기기"))
    return steps


def coach_log(records, notes):
    said = {n["attempt_id"]: n for n in notes}
    out = []
    for i, r in enumerate(records):
        n, after = said.get(r["snapshot"]["attempt_id"]), records[i + 1] if i + 1 < len(records) else None
        if n:
            out.append(dict(attempt=i + 1, bpm=r["snapshot"]["actual_config"]["bpm"], message=n["message"],
                            proposed=n["proposed_bpm"], deltas=n["deltas"],
                            next=after and after["snapshot"]["actual_config"]["bpm"],
                            linked=bool(after and after["snapshot"]["intervention_refs"])))
    return out


def read_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load(root, session_id, attempt_id):
    """Every attempt of the same piece in this session, up to the one asked for."""
    path = Path(root) / f"{session_id}.jsonl"
    if not re.fullmatch(r"[\w-]+", session_id) or not path.is_file():
        raise B01Error("REPORT_NOT_FOUND", "저장된 연습 기록이 없습니다.", 404)
    records = [r for r in read_lines(path) if r.get("schema_version") == "practice-record.v1"]
    ids = [r["snapshot"]["attempt_id"] for r in records]
    if attempt_id not in ids:
        raise B01Error("REPORT_NOT_FOUND", "저장된 연습 기록이 없습니다.", 404)
    records = records[: ids.index(attempt_id) + 1]
    piece = records[-1]["snapshot"]["exercise_ref"]
    records = [r for r in records if r["snapshot"]["exercise_ref"] == piece]
    log = Path(root) / session_id / "coach.jsonl"
    songs = json.loads((SONGS / "index.json").read_text(encoding="utf-8"))["songs"]
    title = next((s["title_ko"] for s in songs if s["id"] == piece), DRILLS.get(piece, "검지·중지 연습"))
    return analyze(records, title, read_lines(log) if log.is_file() else ())


def render(data, web, sample=False):
    """One self-contained page, so a saved copy opens anywhere."""
    folder = Path(web) / "report"
    page = (folder / "template.html").read_text(encoding="utf-8")
    for image in folder.glob("*.png"):
        page = page.replace(f"__{image.stem.upper()}__", base64.b64encode(image.read_bytes()).decode())
    # Last, so text inside the data can never be taken for a placeholder.
    return page.replace("__DATA__", json.dumps(dict(data, sample=sample), ensure_ascii=False).replace("<", "\\u003c"))
