"""DATA-05 채점 — runs/ 실행 결과를 정답과 비교해 사례별 · 전체 점수표를 만든다. 모델 호출 없음.

작업 지시: 2. 코드 작성/261116 0107 DATA-05 채점 작업 지시.md  ·  기준: 코딩 가이드 v0.4 5.1 · 5.2

터미널 (jinsang_boram 폴더에서):
    .venv/bin/python eval/evaluate.py                       # dev 묶음, 사례마다 가장 최근 실행
    .venv/bin/python eval/evaluate.py --split test          # test 묶음 (v0.2 최종 확인 때만)
    .venv/bin/python eval/evaluate.py --since 20261116-090000 --member boram
    .venv/bin/python eval/evaluate.py --compare 20261113-235959 now     # 두 시점 비교 (▲▼)
    .venv/bin/python eval/evaluate.py --compare runs_v01 runs_v02       # 두 폴더 비교
VS Code: 셀(# %%)을 차례로 "Run Cell" — 맨 아래 셀이 기본 설정(dev)으로 채점한다.

정답이 비어 있는 지표는 "—"(정답 없음)로 둔다. 정답이 채워지면 코드를 고치지 않아도 점수가 나온다.
"""

# %% 1. 불러오기 · 버전 · 위치
import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent if "__file__" in globals() else Path.cwd()   # 1-1. jinsang_boram 폴더
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.schemas import CaseResult, LABEL_TO_ROUTE, SECTION_KEYS     # 1-2. 공통 규격 (읽기만)
from steps.validate import check_result                                 # 1-3. D 검증 (결과에 저장 안 되므로 다시 계산)

EVAL_VERSION = "v0.1"
RUNS_DIR = ROOT / "runs"
GOLD_DIR = ROOT / "common" / "gold"
EXPECTED_FILE = ROOT / "eval" / "expected_chunks.json"
REPORT_DIR = ROOT / "eval" / "reports"
NA = "—"                                                                 # 1-4. 정답 없음 표시


# %% 2. 실행 결과 읽기 · 고르기
def read_runs(runs_dir=RUNS_DIR) -> list[dict]:
    """2-1. runs/ 아래 폴더마다 result.json · run.json 을 읽는다. _cache 처럼 _ 로 시작하는 폴더는 건너뜀."""
    out = []
    for d in sorted(Path(runs_dir).iterdir()) if Path(runs_dir).exists() else []:
        if not d.is_dir() or d.name.startswith("_") or not (d / "result.json").exists():
            continue
        result = json.loads((d / "result.json").read_text(encoding="utf-8"))
        run = json.loads((d / "run.json").read_text(encoding="utf-8")) if (d / "run.json").exists() else {}
        stamp = d.name.split("_", 1)[0]                                  # "20261113-145107"
        out.append({"dir": d, "stamp": stamp, "case_id": result.get("case_id") or run.get("case_id"),
                    "member": run.get("member") or result.get("member"), "result": result, "run": run})
    return out

def pick_latest(runs, since=None, until=None, member=None) -> dict:
    """2-2. 사례마다 가장 최근 실행 하나. since 이후 · until 이전 · member 로 거를 수 있음."""
    latest = {}
    for r in runs:
        if since and r["stamp"] < since:
            continue
        if until and r["stamp"] > until:
            continue
        if member and r["member"] != member:
            continue
        if r["case_id"] not in latest or r["stamp"] >= latest[r["case_id"]]["stamp"]:
            latest[r["case_id"]] = r
    return latest


# %% 3. 정답 읽기 (common/gold 먼저, 없으면 eval/expected_chunks.json)
def load_expected(path=EXPECTED_FILE) -> dict:
    """3-1. D 정답 조문 초안 전체 (없으면 빈 값)."""
    if not Path(path).exists():
        return {"_version": None, "cases": {}}
    return json.loads(Path(path).read_text(encoding="utf-8"))

def load_answer(case_id, expected: dict, gold_dir=GOLD_DIR) -> dict:
    """3-2. 사례 하나의 정답을 한 상자로 모은다.
    - route: gold.route → gold.label(LABEL_TO_ROUTE) → expected 파일
    - 조문: gold.expected_chunk_ids 가 있으면 그것(묶음마다 하나씩), 없으면 expected 파일의 must · nice
    - split: gold.split → expected 파일 → common/cases 에 있으면 dev → 그 밖 'other'"""
    path = Path(gold_dir) / f"{case_id}.json"
    gold = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    exp = expected.get("cases", {}).get(case_id, {})
    route = gold.get("route") or LABEL_TO_ROUTE.get(gold.get("label", "")) or exp.get("route")
    if gold.get("expected_chunk_ids"):                     # 빈 목록 [] 은 "아직 안 채움"으로 보고 expected 파일을 씀 (11/17)
        must = [{"any_of": [c]} if isinstance(c, str) else c for c in gold["expected_chunk_ids"]]
        nice, chunk_src = [], "gold"
    elif exp:
        must, nice, chunk_src = exp.get("must", []), exp.get("nice", []), "eval"
    else:
        must, nice, chunk_src = None, None, None
    split = gold.get("split") or exp.get("split") or \
        ("dev" if (ROOT / "common" / "cases" / case_id).exists() else "other")
    return {"gold": gold, "route": route, "label": gold.get("label") or exp.get("label"),
            "must": must, "nice": nice, "chunk_src": chunk_src, "split": split,
            "script": Path(gold_dir) / f"{case_id}_AUDIO-01_script.txt"}


# %% 4. 출처 위치(spans) 짝짓기 — 가이드 5.2 규칙 1~4
SPAN_PARTS = re.compile(r"^(?P<src>(?:TEXT|AUDIO|IMG)-\d{2}|Q\d+)(?::(?P<a>[\d.]+)-(?P<b>[\d.]+))?")

def parse_span(sp: str):
    """4-1. "TEXT-01:0-12" → ("TEXT-01", 0, 12). 음성은 0.1초 단위 정수로 바꿈. 사진 · Q 는 구간 없음."""
    m = SPAN_PARTS.match(sp or "")
    if not m:
        return None
    src, a, b = m["src"], m["a"], m["b"]
    if src.startswith("TEXT") and a is not None:
        return src, int(float(a)), int(float(b))
    if src.startswith("AUDIO") and a is not None:
        return src, round(float(a) * 10), round(float(b) * 10)          # 0.1초 = 1
    return src, None, None                                               # IMG-01 · Q1 (· 사진 상자 좌표는 무시)

def overlap(sp1: str, sp2: str) -> int:
    """4-2. 두 위치가 겹치는 양. 글 = 글자 수, 음성 = 0.1초 수, 사진 · 답변 = 같은 자료면 1. 안 겹치면 0."""
    p, q = parse_span(sp1), parse_span(sp2)
    if not p or not q or p[0] != q[0]:
        return 0
    if p[1] is None or q[1] is None:                                     # 규칙 4: 사진(· 답변)은 같은 자료 ID면 겹침
        return 1
    return max(0, min(p[2], q[2]) - max(p[1], q[1]))                      # 규칙 1: 글 1자 이상 · 음성 0.1초 이상

def best_overlap(spans_a, spans_b) -> int:
    return max((overlap(x, y) for x in spans_a for y in spans_b), default=0)

def match_statements(gold_stmts, res_stmts) -> list[tuple[int, int]]:
    """4-3. 정답 문장 하나에 결과 문장 하나 (규칙 2). 겹침이 큰 짝부터 차례로 정한다."""
    pairs = []
    for gi, g in enumerate(gold_stmts):
        for ri, r in enumerate(res_stmts):
            ov = best_overlap(g.get("spans", []), r.get("spans", []))
            if ov > 0:
                pairs.append((ov, gi, ri))
    used_g, used_r, out = set(), set(), []
    for ov, gi, ri in sorted(pairs, key=lambda t: (-t[0], t[1], t[2])):
        if gi not in used_g and ri not in used_r:
            used_g.add(gi); used_r.add(ri); out.append((gi, ri))
    return out


# %% 5. 받아쓰기 오류율 (CER)
def clean_text(s: str) -> str:
    """5-1. 공백 · 문장부호를 빼고 한글 · 영문 · 숫자만 남김."""
    return re.sub(r"[^0-9A-Za-z가-힣]", "", s or "")

def edit_distance(a: str, b: str) -> int:
    """5-2. 글자 편집 거리 (넣기 · 빼기 · 바꾸기 각 1)."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]

def cer(reference: str, hypothesis: str):
    """5-3. 편집 거리 ÷ 정답 길이 (정리한 글 기준). 정답이 비면 None."""
    ref, hyp = clean_text(reference), clean_text(hypothesis)
    return edit_distance(ref, hyp) / len(ref) if ref else None

def script_text(path: Path) -> str:
    """5-4. 대본 파일에서 "SPK_A:" 같은 말한 사람 표시를 뗀 말만 이어 붙임."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return " ".join(re.sub(r"^\s*SPK_[A-Z]+\s*:\s*", "", l) for l in lines if l.strip())


# %% 6. 지표 함수 — 정답이 없으면 None (표에는 "—")
def cards_used(res: dict) -> list[str]:
    """6-1. 결과에서 쓰인 카드의 chunk_id (relevance 가 '보류'가 아닌 것)."""
    return [c.get("chunk_id") for c in res.get("evidence_cards", []) if c.get("relevance") != "보류"]

def chunk_recall(res, must):
    """6-2. 조문 재현율: must 묶음 중 카드로 나온 묶음의 비율. must 가 비었으면 None."""
    if not must:
        return None
    got = set(cards_used(res))
    return sum(any(c in got for c in g["any_of"]) for g in must) / len(must)

def chunk_precision(res, must, nice):
    """6-3. 조문 정밀도: 나온 카드 중 must ∪ nice 에 드는 비율. 카드가 없거나 정답이 없으면 None."""
    used = cards_used(res)
    if must is None or not used:
        return None
    ok = {c for g in must for c in g["any_of"]} | set(nice or [])
    return sum(c in ok for c in used) / len(used)

def stray_cards(res, must, nice) -> list[str]:
    """6-4. 엉뚱한 카드 (must ∪ nice 밖)."""
    if must is None:
        return []
    ok = {c for g in must for c in g["any_of"]} | set(nice or [])
    return [c for c in cards_used(res) if c not in ok]

def missed_groups(res, must) -> list[list[str]]:
    """6-5. 놓친 must 묶음."""
    got = set(cards_used(res))
    return [g["any_of"] for g in (must or []) if not any(c in got for c in g["any_of"])]

def run_validation(res: dict):
    """6-6. D 검증 다시 계산. 옛 결과처럼 지금 규격으로 못 읽으면 None."""
    try:
        return check_result(CaseResult.model_validate(res))
    except Exception:
        return None

def cite_exist(res, val):
    """6-7. 인용 존재: 카드 중 #2 · #3 문제가 없는 비율. 카드가 없거나 검증을 못 하면 None."""
    cards = [c.get("card_id") for c in res.get("evidence_cards", [])]
    if val is None or not cards:
        return None
    bad = {i["target"] for i in val["issues"] if i["code"] in ("#2 인용존재", "#3 인용복사")}
    return sum(c not in bad for c in cards) / len(cards)

def section_text(res) -> str:
    return "\n".join(l for ls in res.get("sections", {}).values() for l in ls)

def forbidden(res, gold, val):
    """6-8. 금지 단정: (#8 개수, forbidden_claims 가 결과 글에 그대로 있는 수 또는 None)."""
    n8 = None if val is None else sum(i["code"] == "#8 금지단정" for i in val["issues"])
    claims = gold.get("forbidden_claims")
    if not claims:
        return n8, None
    text = section_text(res)
    return n8, sum(c in text for c in claims)

def sections_ok(res):
    """6-9. 필수 섹션이 다 있는가. route 가 없으면 None."""
    keys = SECTION_KEYS.get(res.get("route"))
    if not keys:
        return None
    return all(k in res.get("sections", {}) for k in keys)

def route_ok(res, route):
    return None if route is None else res.get("route") == route

def score_check(res, gold):
    """6-10. 점수 · 보류: 정답 diagnoses 마다 맞은 비율. 보류가 정답(label None)이면 점수가 없어야 맞음."""
    want = gold.get("diagnoses")
    if not want:
        return None
    got = {d.get("party_id"): d for d in res.get("diagnoses", [])}
    ok = 0
    for w in want:
        d = got.get(w.get("party_id"))
        if d is None:
            continue
        if w.get("label") is None:
            ok += d.get("score") is None
        elif d.get("score") is not None:
            ok += w.get("score_min", 0) <= d["score"] <= w.get("score_max", 100)
    return ok / len(want)

def fact_scores(res, gold):
    """6-11. (사실 재현율, kind 정확도). 정답 statements 가 없으면 (None, None)."""
    want = gold.get("statements")
    if not want:
        return None, None
    got = res.get("statements", [])
    pairs = match_statements(want, got)
    recall = len(pairs) / len(want)
    if not pairs:
        return recall, None
    same = sum(want[g].get("kind") == got[r].get("kind") and want[g].get("speaker") == got[r].get("speaker")
               for g, r in pairs)
    return recall, same / len(pairs)

def req_accuracy(res, gold):
    """6-12. 요건 상태 정확도: 정답 req_id 마다 결과 status 가 같은 비율."""
    want = gold.get("expected_requirements")
    if not want:
        return None
    got = {r.get("req_id"): r.get("status") for e in res.get("events", []) for r in e.get("requirements", [])}
    return sum(got.get(w["req_id"]) == w["status"] for w in want) / len(want)

def conflict_recall(res, gold):
    """6-13. 충돌 발견율: 그 키의 사실이 '충돌'이고, 정답 spans 하나하나가 결과 spans 와 겹치면 찾음."""
    want = gold.get("expected_conflicts")
    if not want:
        return None
    found = 0
    for w in want:
        for e in res.get("events", []):
            f = e.get("facts", {}).get(w["about"])
            if f and f.get("status") == "충돌" and all(best_overlap([s], f.get("spans", [])) > 0 for s in w["spans"]):
                found += 1
                break
    return found / len(want)

def qa_coverage(res, gold):
    """6-14. 질문 커버리지: expected_qa 중 실제로 물은(missing_field) 비율."""
    want = gold.get("expected_qa")
    if not want:
        return None
    asked = {q.get("missing_field") for q in res.get("qa", [])}
    return sum(w in asked for w in want) / len(want)

def transcript_cer(res, script_path: Path):
    """6-15. 받아쓰기 CER: 대본이 있고 받아쓰기가 있을 때만."""
    if not script_path.exists() or not res.get("transcripts"):
        return None
    hyp = " ".join(u.get("text", "") for u in sorted(res["transcripts"], key=lambda u: u.get("start", 0)))
    return cer(script_text(script_path), hyp)


# %% 7. 사례 하나 채점 → 한 줄
def score_case(r: dict, ans: dict) -> dict:
    """7-1. 실행 하나 + 정답 하나 → 지표 한 줄 (None = 정답 없음)."""
    res, run, gold = r["result"], r["run"], ans["gold"]
    val = run_validation(res)
    n8, claim_hits = forbidden(res, gold, val)
    fact_rec, kind_acc = fact_scores(res, gold)
    total = run.get("total", {})
    return {
        "case_id": r["case_id"], "split": ans["split"], "run_id": r["dir"].name,
        "status": res.get("status"), "route": res.get("route"), "route_gold": ans["route"],
        "step_fail": [s for s, v in res.get("step_status", {}).items() if v in ("실패", "미구현")],
        "step_errors": [f"{s['step']}: {s['error']}" for s in run.get("steps", []) if s.get("error") not in (None, "미구현")],
        "temp_steps": run.get("임시버전"),                                # run.json 에 없으면 None → "—"
        "route_ok": route_ok(res, ans["route"]),
        "chunk_src": ans["chunk_src"],
        "chunk_recall": chunk_recall(res, ans["must"]),
        "chunk_precision": chunk_precision(res, ans["must"], ans["nice"]),
        "missed": missed_groups(res, ans["must"]), "stray": stray_cards(res, ans["must"], ans["nice"]),
        "cards": cards_used(res),
        "cite_exist": cite_exist(res, val),
        "val_passed": None if val is None else val["passed"],
        "val_codes": None if val is None else dict(Counter(i["code"] for i in val["issues"])),
        "forbidden_8": n8, "forbidden_claims": claim_hits,
        "sections_ok": sections_ok(res),
        "score_ok": score_check(res, gold),
        "fact_recall": fact_rec, "kind_acc": kind_acc,
        "req_acc": req_accuracy(res, gold), "conflict_recall": conflict_recall(res, gold),
        "qa_coverage": qa_coverage(res, gold),
        "cer": transcript_cer(res, ans["script"]),
        "llm_calls": total.get("llm_calls"), "tokens": total.get("tokens"), "seconds": total.get("seconds"),
        "versions": (run.get("schema_version") or res.get("schema_version"), run.get("common_version")),
    }


# %% 8. 묶음 채점 + 전체 요약
SUMMARY = [  # (표 이름, 줄 칸, 모으는 법)  mean = None 을 뺀 평균, rate = True 비율, sum = 합
    ("실행 안정성 (완료+부분완료 / 전체)", "status", "stable"),
    ("route 정확도", "route_ok", "rate"),
    ("조문 재현율 (D)", "chunk_recall", "mean"),
    ("조문 정밀도 (D)", "chunk_precision", "mean"),
    ("인용 존재 (D)", "cite_exist", "mean"),
    ("검증 통과 (D)", "val_passed", "rate"),
    ("금지 단정 #8 개수 (D, 0이어야 함)", "forbidden_8", "sum"),
    ("금지 단정 forbidden_claims 일치 수", "forbidden_claims", "sum"),
    ("필수 섹션 (D)", "sections_ok", "rate"),
    ("점수 · 보류", "score_ok", "mean"),
    ("사실 재현율", "fact_recall", "mean"),
    ("kind 정확도", "kind_acc", "mean"),
    ("요건 상태 정확도", "req_acc", "mean"),
    ("충돌 발견율", "conflict_recall", "mean"),
    ("질문 커버리지", "qa_coverage", "mean"),
    ("받아쓰기 CER (낮을수록 좋음)", "cer", "mean"),
    ("임시버전 사용 (참고)", "temp_steps", "count"),
    ("LLM 호출 수 (합)", "llm_calls", "sum"),
    ("토큰 (합)", "tokens", "sum"),
    ("시간 초 (합)", "seconds", "sum"),
]

def summarize(rows: list[dict]) -> dict:
    """8-1. 지표마다 전체 값. 모을 값이 하나도 없으면 None ("—")."""
    out = {}
    for name, key, how in SUMMARY:
        vals = [r[key] for r in rows if r[key] is not None]
        if how == "stable":
            out[name] = (sum(v in ("완료", "부분완료") for v in vals) / len(vals)) if vals else None
        elif not vals:
            out[name] = None
        elif how == "mean":
            out[name] = sum(vals) / len(vals)
        elif how == "rate":
            out[name] = sum(bool(v) for v in vals) / len(vals)
        elif how == "sum":
            out[name] = sum(vals)
        elif how == "count":
            out[name] = sum(bool(v) for v in vals)
    return out

def evaluate(runs_dir=RUNS_DIR, since=None, until=None, member=None, split="dev",
             expected_path=EXPECTED_FILE, gold_dir=GOLD_DIR) -> dict:
    """8-2. 고른 실행을 모두 채점. split: train | dev | test | all ('excluded' 는 언제나 뺌).
    split 은 정답표(common/gold)의 split 칸을 먼저 따름 — 11/17 시은: PARK·NOISE=train, ELEV·HALL=dev, SMOKE=test."""
    expected = load_expected(expected_path)
    picked = pick_latest(read_runs(runs_dir), since, until, member)
    rows, skipped = [], []
    for cid in sorted(picked):
        ans = load_answer(cid, expected, gold_dir)
        if ans["split"] == "excluded" or (split != "all" and ans["split"] != split):
            skipped.append((cid, ans["split"]))
            continue
        rows.append(score_case(picked[cid], ans))
    versions = sorted({r["versions"] for r in rows}, key=str)
    return {"rows": rows, "summary": summarize(rows), "skipped": skipped, "split": split,
            "expected_version": expected.get("_version"), "versions": versions,
            "warning": len(versions) > 1}


# %% 9. 보여 주기 · 저장 (터미널 표 · md · csv)
def fmt(v, pct=True) -> str:
    if v is None:
        return NA
    if isinstance(v, bool):
        return "O" if v else "X"
    if isinstance(v, float):
        return f"{v:.3f}" if not pct else f"{v * 100:.1f}%"
    return str(v)

def summary_lines(ev: dict) -> list[str]:
    lines = ["| 지표 | 값 |", "|---|---|"]
    for name, key, how in SUMMARY:
        v = ev["summary"][name]
        lines.append(f"| {name} | {fmt(v, pct=how in ('mean', 'rate', 'stable') and key != 'cer')} |")
    return lines

def answer_notice(ev: dict) -> str:
    """9-0. 정답 조문 판 한 줄. 잠정 · draft 판이면 '(검수 전)'을 붙임."""
    ver = ev["expected_version"] or "없음"
    unchecked = any(w in ver for w in ("잠정", "draft"))
    return f"{'⚠ ' if unchecked else ''}정답 조문 {ver}{'(검수 전)' if unchecked else ''}"

def report_md(ev: dict) -> str:
    """9-1. 보고서 md: 버전 경고 → 전체 요약 → 사례별 표 → 놓친 조문 → 엉뚱한 카드."""
    now = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
    out = [f"# 채점 보고서 ({EVAL_VERSION}) — {now}", "", f"> {answer_notice(ev)}", ""]
    if ev["warning"]:
        out += [f"> ⚠ **버전이 섞였어요**: (schema_version, common_version) = {ev['versions']}. 같은 판으로 다시 돌린 뒤 비교하세요.", ""]
    out += [f"- 묶음: **{ev['split']}** · 채점한 사례 {len(ev['rows'])}개 · 정답 조문 파일 {ev['expected_version']}",
            f"- 뺀 사례: {', '.join(f'{c}({s})' for c, s in ev['skipped']) or '없음'}",
            "- \"—\" = 정답이 아직 없거나 계산할 수 없음", "", "## 전체 요약", ""]
    out += summary_lines(ev)
    out += ["", "## 사례별", "",
            "| 사례 | route (정답) | status | 조문 재현율 | 정밀도 | 인용 존재 | 검증 | 검증 문제 코드 | 섹션 | CER | 토큰 |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in ev["rows"]:
        codes = ", ".join(f"{k}×{v}" for k, v in (r["val_codes"] or {}).items()) or (NA if r["val_codes"] is None else "없음")
        route = f"{r['route'] or NA} ({r['route_gold'] or NA}) {fmt(r['route_ok'])}"
        out.append(f"| {r['case_id']} | {route} | {r['status']} | {fmt(r['chunk_recall'])} | {fmt(r['chunk_precision'])} | "
                   f"{fmt(r['cite_exist'])} | {fmt(r['val_passed'])} | {codes} | {fmt(r['sections_ok'])} | "
                   f"{fmt(r['cer'], pct=False)} | {fmt(r['tokens'])} |")
    out += ["", "## 조문을 놓친 사례 (정답 must 묶음 vs 나온 카드)", ""]
    miss = [r for r in ev["rows"] if r["missed"]]
    out += [f"- {r['case_id']}: 놓침 {r['missed']} · 나온 카드 {r['cards'] or '없음'}" for r in miss] or ["- 없음"]
    out += ["", "## 엉뚱한 카드 (must ∪ nice 밖)", ""]
    stray = [r for r in ev["rows"] if r["stray"]]
    out += [f"- {r['case_id']}: {r['stray']}" for r in stray] or ["- 없음"]
    errs = [r for r in ev["rows"] if r["step_errors"] or r["step_fail"]]
    out += ["", "## 실패 · 미구현 단계", ""]
    out += [f"- {r['case_id']}: {r['step_fail']} {r['step_errors']}" for r in errs] or ["- 없음"]
    return "\n".join(out) + "\n"

CSV_KEYS = ["case_id", "split", "run_id", "status", "route", "route_gold", "route_ok", "chunk_src",
            "chunk_recall", "chunk_precision", "cite_exist", "val_passed", "val_codes", "forbidden_8",
            "forbidden_claims", "sections_ok", "score_ok", "fact_recall", "kind_acc", "req_acc",
            "conflict_recall", "qa_coverage", "cer", "llm_calls", "tokens", "seconds", "missed", "stray"]

def save_report(ev: dict, report_dir=REPORT_DIR) -> tuple[Path, Path]:
    """9-2. eval/reports/YYMMDD_HHMM_report.md · _scores.csv"""
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%y%m%d_%H%M")
    md, cs = report_dir / f"{stamp}_report.md", report_dir / f"{stamp}_scores.csv"
    md.write_text(report_md(ev), encoding="utf-8")
    with cs.open("w", encoding="utf-8-sig", newline="") as f:              # 엑셀에서 한글 깨지지 않게 BOM
        w = csv.writer(f)
        w.writerow(CSV_KEYS)
        for r in ev["rows"]:
            w.writerow(["" if r[k] is None else (json.dumps(r[k], ensure_ascii=False) if isinstance(r[k], (list, dict)) else r[k])
                        for k in CSV_KEYS])
    return md, cs


# %% 10. 비교 모드 (--compare A B)
def resolve_side(arg: str) -> dict:
    """10-1. 폴더면 그 폴더의 실행들, 'now' 면 지금까지, 'YYYYMMDD-HHMMSS' 면 그 시각까지의 최신 실행."""
    p = Path(arg)
    if p.is_dir() or (ROOT / arg).is_dir():
        return {"runs_dir": p if p.is_dir() else ROOT / arg, "until": None, "label": arg}
    if arg == "now":
        return {"runs_dir": RUNS_DIR, "until": None, "label": "now"}
    if re.fullmatch(r"\d{8}-\d{6}", arg):
        return {"runs_dir": RUNS_DIR, "until": arg, "label": arg}
    raise ValueError(f"--compare 값은 폴더 · now · YYYYMMDD-HHMMSS 중 하나: {arg}")

def compare(a: str, b: str, split="dev", member=None) -> str:
    """10-2. 두 쪽의 전체 요약을 나란히 + 차이(▲ 좋아짐 / ▼ 나빠짐). CER · 개수 · 비용은 낮을수록 좋음."""
    sa, sb = resolve_side(a), resolve_side(b)
    ea = evaluate(sa["runs_dir"], until=sa["until"], member=member, split=split)
    eb = evaluate(sb["runs_dir"], until=sb["until"], member=member, split=split)
    lower_better = {"cer", "forbidden_8", "forbidden_claims", "llm_calls", "tokens", "seconds", "temp_steps"}
    lines = [f"| 지표 | {sa['label']} | {sb['label']} | 차이 |", "|---|---|---|---|"]
    for name, key, how in SUMMARY:
        va, vb = ea["summary"][name], eb["summary"][name]
        pct = how in ("mean", "rate", "stable") and key != "cer"
        diff = ""
        if va is not None and vb is not None and va != vb:
            better = (vb < va) if key in lower_better else (vb > va)
            diff = f"{'▲' if better else '▼'} {fmt(vb - va, pct) if isinstance(vb - va, float) else vb - va}"
        lines.append(f"| {name} | {fmt(va, pct)} | {fmt(vb, pct)} | {diff} |")
    return "\n".join(lines)


# %% 11. 실행 (터미널은 인자, VS Code 셀은 기본값 dev)
def main(argv=None):
    ap = argparse.ArgumentParser(description="DATA-05 채점")
    ap.add_argument("--runs-dir", default=str(RUNS_DIR))
    ap.add_argument("--since", help="이 시각 이후 실행만 (YYYYMMDD-HHMMSS)")
    ap.add_argument("--member", help="이 사람 실행만 (예: boram)")
    ap.add_argument("--split", default="dev", choices=["train", "dev", "test", "all"],
                    help="train = 고칠 때 보는 묶음(PARK·NOISE) · dev = 고친 뒤 확인(ELEV·HALL) · test = 마지막 한 번(SMOKE). 기본 dev")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"), help="두 시점 · 두 폴더 비교")
    ap.add_argument("--no-save", action="store_true", help="보고서 파일을 만들지 않음")
    args = ap.parse_args(argv)
    if args.compare:
        print(compare(*args.compare, split=args.split, member=args.member))
        return None
    ev = evaluate(args.runs_dir, since=args.since, member=args.member, split=args.split)
    if ev["warning"]:
        print(f"⚠ 버전이 섞였어요: {ev['versions']}")
    print(f"{answer_notice(ev)}\n묶음 {ev['split']} · 사례 {len(ev['rows'])}개\n")
    print("\n".join(summary_lines(ev)))
    if not args.no_save and ev["rows"]:
        md, cs = save_report(ev)
        print(f"\n보고서: {md}\n점수표: {cs}")
    return ev

if __name__ == "__main__":
    INTERACTIVE = "__file__" not in globals() or "ipykernel" in sys.modules
    main([] if INTERACTIVE else None)
