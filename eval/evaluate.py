"""DATA-05 채점 — runs/ 실행 결과를 정답과 비교해 사례별 · 전체 점수표를 만든다. 모델 호출 없음.

작업 지시: 2. 코드 작성/261116 0107 DATA-05 채점 작업 지시.md  ·  기준: 코딩 가이드 v0.4 5.1 · 5.2

터미널 (jinsang_boram 폴더에서):
    .venv/bin/python eval/evaluate.py                       # dev 묶음, 사례마다 가장 최근 실행
    .venv/bin/python eval/evaluate.py --split test          # test 묶음 (v0.2 최종 확인 때만)
    .venv/bin/python eval/evaluate.py --since 20261116-090000 --member boram
    .venv/bin/python eval/evaluate.py --compare 20261113-235959 now     # 두 시점 비교 (▲▼)
    .venv/bin/python eval/evaluate.py --compare runs_v01 runs_v02       # 두 폴더 비교
  v0.2 (11/23, Claude vs Qwen 비교용):
    .venv/bin/python eval/evaluate.py --split train --condition claude --repeat 3     # 한 구성 · 3회 평균과 가장 나쁜 값
    .venv/bin/python eval/evaluate.py --split train --compare-conditions claude qwen --repeat 3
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

EVAL_VERSION = "v0.3-2"                                                  # 12/31: 실행별 csv 맨 끝에 member(누가 돌렸는지) 칸 (보람) · 12/18: gold 정답 조문에 정답표 nice(추가 인정) 합침 (보람) · 11/23: 구성(condition) · 반복(repeat) · 구성 비교 추가 · 11/24: 실행별 csv(_runs.csv) · 11/25: 실행별 csv 에 rag(벡터 검색 켬/끔) 칸 · 11/26: commit · fallback · quant · gpu 칸 · 12/15: run_mode · answer_mode 거르기 · 칸 (시은)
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
                    "member": run.get("member") or result.get("member"), "result": result, "run": run,
                    "condition": run.get("condition") or "A", "run_mode": run.get("run_mode") or "python", "answer_mode": run.get("answer_mode") or "scripted"})          # 2-1-1. 구성 이름 (옛 기록에 없으면 "A")
    return out

def pick_recent(runs, since=None, until=None, member=None, condition=None, repeat=1,
                run_mode=None, answer_mode=None) -> dict:
    """2-2. 사례마다 최근 실행 repeat 개 (최신이 앞). since 이후 · until 이전 · member · condition · run_mode · answer_mode 로 거름."""
    by_case = {}
    for r in runs:
        if since and r["stamp"] < since:
            continue
        if until and r["stamp"] > until:
            continue
        if member and r["member"] != member:
            continue
        if condition and r["condition"] != condition:                    # 2-2-1. 구성 거르기 (v0.2)
            continue
        if run_mode and r["run_mode"] != run_mode:                       # 2-2-2. 구현 거르기 (v0.3)
            continue
        if answer_mode and r["answer_mode"] != answer_mode:              # 2-2-3. 답 방식 거르기 (v0.3)
            continue
        by_case.setdefault(r["case_id"], []).append(r)
    return {cid: sorted(rs, key=lambda r: r["dir"].name, reverse=True)[:max(1, repeat)]
            for cid, rs in by_case.items()}

def pick_latest(runs, since=None, until=None, member=None, condition=None,
                run_mode=None, answer_mode=None) -> dict:
    """2-3. 사례마다 가장 최근 실행 하나 (v0.1 과 같은 모양 — 사례 → 실행 하나)."""
    return {cid: rs[0] for cid, rs in pick_recent(runs, since, until, member, condition, 1,
                                                  run_mode=run_mode, answer_mode=answer_mode).items()}


# %% 3. 정답 읽기 (common/gold 먼저, 없으면 eval/expected_chunks.json)
def load_expected(path=EXPECTED_FILE) -> dict:
    """3-1. D 정답 조문 초안 전체 (없으면 빈 값)."""
    if not Path(path).exists():
        return {"_version": None, "cases": {}}
    return json.loads(Path(path).read_text(encoding="utf-8"))

def load_answer(case_id, expected: dict, gold_dir=GOLD_DIR) -> dict:
    """3-2. 사례 하나의 정답을 한 상자로 모은다.
    - route: gold.route → gold.label(LABEL_TO_ROUTE) → expected 파일
    - 조문: gold.expected_chunk_ids 가 있으면 그것(묶음마다 하나씩) + expected 파일의 nice(추가 인정), 없으면 expected 파일의 must · nice
      (12/18 보람: gold 가 있을 때 nice 를 버려서 추가 인정 카드가 오답으로 세어지던 것 고침)
    - split: gold.split → expected 파일 → common/cases 에 있으면 dev → 그 밖 'other'"""
    path = Path(gold_dir) / f"{case_id}.json"
    gold = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    exp = expected.get("cases", {}).get(case_id, {})
    route = gold.get("route") or LABEL_TO_ROUTE.get(gold.get("label", "")) or exp.get("route")
    if gold.get("expected_chunk_ids"):                     # 빈 목록 [] 은 "아직 안 채움"으로 보고 expected 파일을 씀 (11/17)
        must = [{"any_of": [c]} if isinstance(c, str) else c for c in gold["expected_chunk_ids"]]
        nice, chunk_src = list(exp.get("nice", [])), "gold"      # 12/18: 정답표의 추가 인정(nice)도 합침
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
    """6-3. 조문 정밀도: 나온 카드 중 꼭 나와야 할 목록이나 나와도 괜찮은 목록에 드는 비율. 카드가 없거나 정답이 없으면 None."""
    used = cards_used(res)
    if must is None or not used:
        return None
    ok = {c for g in must for c in g["any_of"]} | set(nice or [])
    return sum(c in ok for c in used) / len(used)

def stray_cards(res, must, nice) -> list[str]:
    """6-4. 엉뚱한 카드 (꼭 나와야 할 목록에도, 나와도 괜찮은 목록에도 없는 카드)."""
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
def run_number(run: dict, key: str):
    """7-0. run.json 에서 숫자 하나 찾기 (v0.2): total → 맨 위 → 단계(steps)들의 합 순서. 어디에도 없으면 None."""
    total = run.get("total", {}) or {}
    if total.get(key) is not None:
        return total[key]
    if run.get(key) is not None:
        return run[key]
    vals = [s[key] for s in run.get("steps", []) or [] if s.get(key) is not None]
    return sum(vals) if vals else None

def step_models(run: dict) -> dict:
    """7-0-1. 단계 → 모델 (run.json steps[] 에 model 이 있을 때만, 없으면 빈 dict)."""
    return {s["step"]: s["model"] for s in run.get("steps", []) or [] if s.get("model") and s.get("step")}

def rag_mode(run: dict) -> str:
    """7-0-2. 벡터 검색을 켰는지 (11/25 · 시은 님 요청, 대시보드에서 켬/끔 나누기).
    run.json 의 rag 칸: {"dense": "numpy"} 같은 표 또는 "numpy" 같은 글자. 비었거나 없으면 "off"
    (11/25 전 실행은 rag 칸이 비어 있고, 그때는 실제로 벡터 검색이 꺼져 있었음)"""
    rag = run.get("rag")
    if isinstance(rag, dict):
        rag = rag.get("dense") or rag.get("mode")                       # 1. 표 모양이면 dense(또는 mode) 값
    return str(rag).strip().lower() if rag else "off"                   # 2. 없으면 끔

def temp_steps(run: dict):
    """7-0-3. 임시버전으로 돈 단계 목록 (11/26). core 가 지금은 "fallback" 칸에 저장하고,
    옛 실행은 "임시버전" 칸에 있었음. 둘 다 없으면 None → 보고서에 "—"."""
    if "fallback" in run:                                               # 1. 새 칸 먼저
        return run["fallback"]
    return run.get("임시버전")                                            # 2. 없으면 옛 칸

def run_info(run: dict) -> dict:
    """7-0-4. 실행별 csv 에 넣을 실행 정보 4칸 (11/26 · 시은 님 요청, 같은 조건끼리 골라 보기).
    값은 모두 run.json 에 있음 (core.py save_run). 없으면 None → csv 빈칸, fallback 만 "[]"."""
    code = run.get("code") or {}
    qwen = run.get("qwen") or {}                                        # 1. Claude 실행이면 qwen 칸이 없음 → 빈칸
    return {
        "commit": code.get("commit"),                                   # 2. 어느 코드로 돌렸는지 (40자리 그대로)
        "fallback": run.get("fallback") or [],                          # 3. 임시버전으로 돈 단계 (없으면 빈 목록 → "[]")
        "quant": qwen.get("load_in_4bit"),                              # 4. Qwen 4비트로 줄여 올렸는지
        "gpu": qwen.get("gpu"),                                         # 5. Qwen 을 돌린 GPU 이름
    }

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
        "temp_steps": temp_steps(run),                                  # fallback → 없으면 임시버전 → 없으면 None "—" (11/26)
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
        "seconds_max": total.get("seconds"),                             # 요약에서 "최대"로 모음 (v0.2)
        "step_failed": any(v == "실패" for v in res.get("step_status", {}).values()),   # 단계 하나라도 "실패" (v0.2)
        "input_tokens": run_number(run, "input_tokens"), "output_tokens": run_number(run, "output_tokens"),
        "retries": run_number(run, "retries"),                           # 기록이 없으면 None → "—" (v0.2)
        "step_models": step_models(run),
        "model_analysis": (run.get("models") or {}).get("analysis"),     # 분석 4단계 모델 (11/24 · 시은 님 요청, 대시보드에서 Claude/Qwen 나누기)
        "model_extract": (run.get("models") or {}).get("extract"),       # 자료 읽기 모델
        "rag": rag_mode(run),                                            # 벡터 검색 켬/끔 (11/25)
        **run_info(run),                                                 # commit · fallback · quant · gpu (11/26)
        "model_llm": (run.get("models") or {}).get("analysis") or (run.get("models") or {}).get("llm"),   # 옛 기록은 models.llm
        "condition": r.get("condition") or run.get("condition") or "A", "stamp": r.get("stamp"),
        "member": r.get("member"),                                       # 누가 돌렸는지 (run.json member · 12/31)
        "run_mode": r.get("run_mode"),
        "answer_mode": r.get("answer_mode"),
        "n_runs": 1, "run_ids": [r["dir"].name], "worst": {},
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
    # ---- v0.2 (11/23): 비용 · 속도 · 실패 줄 ----
    ("사례당 모델 호출 수 (평균)", "llm_calls", "mean"),
    ("사례당 토큰 (평균)", "tokens", "mean"),
    ("사례당 시간 초 (평균)", "seconds", "mean"),
    ("사례당 시간 초 (최대)", "seconds_max", "max"),
    ("단계 실패 사례 수", "step_failed", "count"),
    ("사례당 입력 토큰 (평균)", "input_tokens", "mean"),
    ("사례당 출력 토큰 (평균)", "output_tokens", "mean"),
    ("사례당 다시 묻기 횟수 (평균)", "retries", "mean"),
]
PCT_HOWS = ("mean", "rate", "stable")
NOT_PCT_KEYS = {"cer", "llm_calls", "tokens", "seconds", "seconds_max", "input_tokens", "output_tokens", "retries"}
# 8-0. 낮을수록 좋은 지표 (비교의 ▲▼ 방향 · 반복의 "가장 나쁜 값" = 최댓값)
LOWER_BETTER = {"cer", "forbidden_8", "forbidden_claims", "llm_calls", "tokens", "seconds", "seconds_max",
                "temp_steps", "step_failed", "input_tokens", "output_tokens", "retries"}

def is_pct(key, how) -> bool:
    """8-0-1. 이 줄을 % 로 보여 주나 (비율 지표만. CER · 호출 수 · 토큰 · 시간은 숫자 그대로)."""
    return how in PCT_HOWS and key not in NOT_PCT_KEYS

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
        elif how == "max":
            out[name] = max(vals)
        elif how == "count":
            out[name] = sum(bool(v) for v in vals)
    return out

def worst_of(values: list, key: str):
    """8-1-1. 가장 나쁜 값: 높을수록 좋은 지표는 최솟값, 낮을수록 좋은 지표(LOWER_BETTER)는 최댓값."""
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return max(vals) if key in LOWER_BETTER else min(vals)

AVG_KEYS = ["route_ok", "chunk_recall", "chunk_precision", "cite_exist", "val_passed", "forbidden_8",
            "forbidden_claims", "sections_ok", "score_ok", "fact_recall", "kind_acc", "req_acc",
            "conflict_recall", "qa_coverage", "cer", "llm_calls", "tokens", "seconds", "seconds_max",
            "step_failed", "input_tokens", "output_tokens", "retries"]

def merge_case(run_rows: list[dict]) -> dict:
    """8-1-2. 한 사례의 여러 실행 → 한 줄 (v0.2). 숫자 칸은 평균, worst 에 가장 나쁜 값.
    O/X 칸(route_ok 등)은 맞은 비율이 됨. 목록 칸(놓친 조문 · 엉뚱한 카드 등)과 status 는 가장 최근 실행 것."""
    if len(run_rows) == 1:
        return run_rows[0]
    row = dict(run_rows[0])                                              # 최신 실행을 바탕으로
    row["worst"] = {}                                                    # 새 상자 (최신 실행 줄을 건드리지 않게)
    for k in AVG_KEYS:
        vals = [float(r[k]) for r in run_rows if r[k] is not None]
        row[k] = sum(vals) / len(vals) if vals else None
        row["worst"][k] = worst_of(vals, k) if vals else None
    if all(r["seconds_max"] is not None for r in run_rows):              # 시간 최대는 평균이 아니라 최댓값
        row["seconds_max"] = max(r["seconds_max"] for r in run_rows)
    row["n_runs"], row["run_ids"] = len(run_rows), [r["run_id"] for r in run_rows]
    return row

def evaluate(runs_dir=RUNS_DIR, since=None, until=None, member=None, split="dev",
             expected_path=EXPECTED_FILE, gold_dir=GOLD_DIR, condition=None, repeat=1, cases=None,
             run_mode=None, answer_mode=None) -> dict:
    """8-2. 고른 실행을 모두 채점. split: train | dev | test | all ('excluded' 는 언제나 뺌).
    split 은 정답표(common/gold)의 split 칸을 먼저 따름 — 11/17 시은: PARK·NOISE=train, ELEV·HALL=dev, SMOKE=test.
    v0.2: condition = 이 구성의 실행만 · repeat = 사례마다 최근 N회 (평균과 가장 나쁜 값) · cases = 이 사례들만."""
    expected = load_expected(expected_path)
    picked = pick_recent(read_runs(runs_dir), since, until, member, condition, repeat,
                         run_mode=run_mode, answer_mode=answer_mode)
    rows, run_rows, skipped, short = [], [], [], []
    for cid in sorted(picked):
        if cases is not None and cid not in cases:
            continue
        ans = load_answer(cid, expected, gold_dir)
        if ans["split"] == "excluded" or (split != "all" and ans["split"] != split):
            skipped.append((cid, ans["split"]))
            continue
        scored = []
        for r in picked[cid]:
            one = score_case(r, ans)
            one["worst"] = {}
            scored.append(one)
        run_rows.append(scored)
        rows.append(merge_case(scored))
        if len(scored) < repeat:
            short.append(f"{cid}: {len(scored)}/{repeat}회")                # 실행이 모자란 사례
    # 8-2-1. 전체 요약. 반복이면 회차마다 요약을 낸 뒤(1회차 = 사례마다 가장 최근 실행) 평균과 가장 나쁜 회차
    if repeat <= 1:
        summary, worst = summarize(rows), {}
    else:
        reps = [summarize([sr[k] for sr in run_rows if len(sr) > k])       # k 회차 = 사례마다 k번째로 최근 실행
                for k in range(repeat) if any(len(sr) > k for sr in run_rows)]
        summary, worst = {}, {}
        for name, key, how in SUMMARY:
            vals = [s[name] for s in reps if s[name] is not None]
            summary[name] = sum(vals) / len(vals) if vals else None
            worst[name] = worst_of(vals, key)
    all_runs = [x for sr in run_rows for x in sr]
    versions = sorted({r["versions"] for r in all_runs}, key=str)
    stamps = sorted(r["stamp"] for r in all_runs if r.get("stamp"))
    return {"rows": rows, "run_rows": run_rows, "summary": summary, "summary_worst": worst,
            "skipped": skipped, "split": split, "condition": condition,
            "run_mode": run_mode, "answer_mode": answer_mode,
            "repeat": repeat, "short": short,
            "expected_version": expected.get("_version"), "versions": versions,
            "models": sorted({r["model_llm"] for r in all_runs if r.get("model_llm")}),
            "step_models": merged_step_models(all_runs),
            "stamp_range": (stamps[0], stamps[-1]) if stamps else None,
            "warning": len(versions) > 1}

def merged_step_models(rows) -> dict:
    """8-3. 단계 → 쓰인 모델 목록 (기록이 있는 실행에서만 모음)."""
    out = {}
    for r in rows:
        for step, model in (r.get("step_models") or {}).items():
            out.setdefault(step, [])
            if model not in out[step]:
                out[step].append(model)
    return out


# %% 9. 보여 주기 · 저장 (터미널 표 · md · csv)
def fmt(v, pct=True) -> str:
    if v is None:
        return NA
    if isinstance(v, bool):
        return "O" if v else "X"
    if isinstance(v, float):
        return f"{v:.3f}" if not pct else f"{v * 100:.1f}%"
    return str(v)

# 9-0. 지표별 숫자 모양 (11/23 보람 결정) — 보고서 md · 터미널 표에만 씀. csv 는 숫자 그대로
TIME_KEYS = {"seconds", "seconds_max"}                   # 시간(초): 소수 한 자리 (예: 33.5)
CALL_MEAN_KEYS = {"llm_calls", "retries"}                # 호출 수 평균: 소수 한 자리 (예: 5.3) — 1보다 작은 단위가 의미 있음

def round_half_up(x, places=0):
    """9-0-a. 반올림 (0.5 는 언제나 올림). 파이썬 round() 는 0.5 를 짝수 쪽으로 보내고,
    33.45 같은 소수는 컴퓨터 안에서 33.4499… 로 저장되기도 해서, 글자로 바꾼 뒤 십진수로 반올림한다."""
    from decimal import Decimal, ROUND_HALF_UP
    return Decimal(str(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)

def show(v, key, how) -> str:
    """9-0-b. 지표 값 하나를 그 지표에 맞는 모양으로.
    - 비율: 87.5%  · CER: 0.123 (지금 그대로)
    - 시간(초): 33.5 · 1,234.5   - 호출 수 평균: 5.3
    - 그 밖의 개수(토큰 · 호출 수 합 · 금지 단정 수 등): 반올림한 정수 + 천 단위 쉼표 (213,459)"""
    if v is None or isinstance(v, bool):
        return fmt(v)
    if is_pct(key, how):
        return fmt(v, pct=True)
    if key == "cer":
        return fmt(float(v), pct=False)
    if key in TIME_KEYS or (key in CALL_MEAN_KEYS and how == "mean"):
        return f"{round_half_up(v, 1):,}"                # 소수 한 자리 + 쉼표 (1,234.5)
    return f"{round_half_up(v):,}"                        # 정수 + 쉼표 (213,459)

def cell(v, worst=None, pct=True, key=None, how=None) -> str:
    """9-0-1. 표 칸 하나. 반복 채점이면 "평균 (가장 나쁨 …)" 모양 (v0.2).
    가장 나쁜 값: 높을수록 좋은 지표는 최솟값, 낮을수록 좋은 지표(토큰 · 시간 등)는 최댓값 (11/23 보람 결정).
    key 를 주면 그 지표의 숫자 모양(show)으로, 안 주면 v0.1 모양(fmt)으로."""
    one = (lambda x: show(x, key, how)) if key is not None else (lambda x: fmt(x, pct))
    if worst is None or v is None:
        return one(v)
    return f"{one(v)} (가장 나쁨 {one(worst)})"

def summary_lines(ev: dict) -> list[str]:
    head = "| 지표 | 값 (반복이면 평균, 괄호는 가장 나쁜 회차) |" if ev.get("repeat", 1) > 1 else "| 지표 | 값 |"
    lines = [head, "|---|---|"]
    worst = ev.get("summary_worst") or {}
    for name, key, how in SUMMARY:
        lines.append(f"| {name} | {cell(ev['summary'][name], worst.get(name), key=key, how=how)} |")
    return lines

def condition_lines(ev: dict) -> list[str]:
    """9-0-2. 보고서 맨 위 평가 조건 칸 (v0.2): 구성 · 반복 · 모델 · 실행 시각 범위 · 정답 판 · 채점기 버전."""
    rng = ev.get("stamp_range")
    return ["## 평가 조건", "",
            "| 항목 | 값 |", "|---|---|",
            f"| 구성 (condition) | {ev.get('condition') or '전체 (거르지 않음)'} |",
            f"| 구현 (run_mode) | {ev.get('run_mode') or '전체 (거르지 않음)'} |",
            f"| 답 (answer_mode) | {ev.get('answer_mode') or '전체 (거르지 않음)'} |",
            f"| 반복 횟수 | 사례마다 최근 {ev.get('repeat', 1)}회 |",
            f"| 모델 (run.json models.llm) | {', '.join(ev.get('models') or []) or NA} |",
            f"| 실행 시각 범위 | {f'{rng[0]} ~ {rng[1]}' if rng else NA} |",
            f"| 정답 판 | {answer_notice(ev)} |",
            f"| 채점기 버전 | {EVAL_VERSION} |", ""]

def step_model_lines(ev: dict) -> list[str]:
    """9-0-3. 단계 → 모델 표. 기록이 없으면 models.llm 한 줄만 (v0.2)."""
    sm = ev.get("step_models") or {}
    if not sm:
        return [f"- 단계별 모델 기록 없음 — models.llm: {', '.join(ev.get('models') or []) or NA}"]
    return ["| 단계 | 모델 |", "|---|---|"] + [f"| {s} | {', '.join(m)} |" for s, m in sm.items()]

def answer_notice(ev: dict) -> str:
    """9-0. 정답 조문 판 한 줄. 잠정 · draft 판이면 '(검수 전)'을 붙임."""
    ver = ev["expected_version"] or "없음"
    unchecked = any(w in ver for w in ("잠정", "draft"))
    return f"{'⚠ ' if unchecked else ''}정답 조문 {ver}{'(검수 전)' if unchecked else ''}"

def report_md(ev: dict) -> str:
    """9-1. 보고서 md: 버전 경고 → 전체 요약 → 사례별 표 → 놓친 조문 → 엉뚱한 카드."""
    now = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
    title = f" · 구성 {ev['condition']}" if ev.get("condition") else ""
    title += f" · 구현 {ev['run_mode']}" if ev.get("run_mode") else ""
    title += f" · 답 {ev['answer_mode']}" if ev.get("answer_mode") else ""
    out = [f"# 채점 보고서 ({EVAL_VERSION}){title} — {now}", "", f"> {answer_notice(ev)}", ""]
    out += condition_lines(ev)
    if ev["warning"]:
        out += [f"> ⚠ **버전이 섞였어요**: (schema_version, common_version) = {ev['versions']}. 같은 판으로 다시 돌린 뒤 비교하세요.", ""]
    out += [f"- 묶음: **{ev['split']}** · 채점한 사례 {len(ev['rows'])}개 · 정답 조문 파일 {ev['expected_version']}",
            f"- 뺀 사례: {', '.join(f'{c}({s})' for c, s in ev['skipped']) or '없음'}"]
    if ev.get("repeat", 1) > 1:
        out.append(f"- 실행이 모자란 사례: {', '.join(ev['short']) or '없음'}")
    out += ["- \"—\" = 정답이 아직 없거나 계산할 수 없음", "", "## 전체 요약", ""]
    out += summary_lines(ev)
    out += ["", "## 단계별 모델", ""] + step_model_lines(ev)
    rep = ev.get("repeat", 1) > 1
    out += ["", "## 사례별" + (" (숫자는 평균, 괄호는 가장 나쁜 실행)" if rep else ""), "",
            "| 사례 | 실행 | route (정답) | status | 조문 재현율 | 정밀도 | 인용 존재 | 검증 | 검증 문제 코드 | 섹션 | CER | 토큰 |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in ev["rows"]:
        w = r.get("worst") or {}
        codes = ", ".join(f"{k}×{v}" for k, v in (r["val_codes"] or {}).items()) or (NA if r["val_codes"] is None else "없음")
        route = f"{r['route'] or NA} ({r['route_gold'] or NA}) {fmt(r['route_ok'])}"   # 반복이면 맞은 비율(%)
        out.append(f"| {r['case_id']} | {r.get('n_runs', 1)}/{ev.get('repeat', 1)}회 | {route} | {r['status']} | "
                   f"{cell(r['chunk_recall'], w.get('chunk_recall'))} | {cell(r['chunk_precision'], w.get('chunk_precision'))} | "
                   f"{cell(r['cite_exist'], w.get('cite_exist'))} | {fmt(r['val_passed'])} | {codes} | {fmt(r['sections_ok'])} | "
                   f"{cell(r['cer'], w.get('cer'), key='cer')} | {cell(r['tokens'], w.get('tokens'), key='tokens', how='sum')} |")
    out += ["", "## 조문을 놓친 사례 (정답 must 묶음 vs 나온 카드)", ""]
    miss = [r for r in ev["rows"] if r["missed"]]
    out += [f"- {r['case_id']}: 놓침 {r['missed']} · 나온 카드 {r['cards'] or '없음'}" for r in miss] or ["- 없음"]
    out += ["", "## 엉뚱한 카드 (꼭 나와야 할 목록에도, 나와도 괜찮은 목록에도 없는 카드)", ""]
    stray = [r for r in ev["rows"] if r["stray"]]
    out += [f"- {r['case_id']}: {r['stray']}" for r in stray] or ["- 없음"]
    errs = [r for r in ev["rows"] if r["step_errors"] or r["step_fail"]]
    out += ["", "## 실패 · 미구현 단계", ""]
    out += [f"- {r['case_id']}: {r['step_fail']} {r['step_errors']}" for r in errs] or ["- 없음"]
    return "\n".join(out) + "\n"

CSV_KEYS = ["case_id", "split", "condition", "n_runs", "run_id", "status", "route", "route_gold", "route_ok", "chunk_src",
            "chunk_recall", "chunk_precision", "cite_exist", "val_passed", "val_codes", "forbidden_8",
            "forbidden_claims", "sections_ok", "score_ok", "fact_recall", "kind_acc", "req_acc",
            "conflict_recall", "qa_coverage", "cer", "llm_calls", "tokens", "seconds", "seconds_max",
            "step_failed", "input_tokens", "output_tokens", "retries", "missed", "stray"]

# 9-1-1. 실행마다 한 줄 csv (11/24 시은 님 요청: 대시보드에서 회차별 흔들림 보기) — 평균 없이 실행 그대로
#        rep = 회차 (1 = 그 사례의 가장 최근 실행), model_analysis · model_extract = run.json models 칸
#        rag = 벡터 검색 켬/끔 (11/25 시은 님 요청, run.json rag 칸 · 비었으면 off)
#        11/26 시은 님 요청 (값은 run.json, 옛 실행처럼 없으면 빈칸):
#        commit = 돌린 코드 커밋 40자리 (code.commit) · fallback = 임시버전으로 돈 단계 목록 (없으면 "[]")
#        quant = Qwen 4비트 여부 (qwen.load_in_4bit) · gpu = Qwen GPU (qwen.gpu) — Claude 실행이면 둘 다 빈칸
#        12/31 (보람): member = 누가 돌렸는지 (run.json member, 없으면 빈칸) — 앞 칸 순서가 안 바뀌게 맨 끝에 붙임
RUN_CSV_KEYS = ["case_id", "rep", "run_id", "stamp", "split", "condition", "run_mode", "answer_mode", "model_analysis", "model_extract", "rag",
                "commit", "fallback", "quant", "gpu"] + \
               [k for k in CSV_KEYS if k not in ("case_id", "split", "condition", "n_runs", "run_id", "member")] + ["member"]

def save_runs_csv(ev: dict, path: Path) -> Path:
    """9-1-2. ev["run_rows"](사례마다 실행 목록, 최신이 앞)를 실행마다 한 줄로 저장. 숫자는 그대로(쉼표 없음)."""
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:  # 엑셀에서 한글 깨지지 않게 BOM
        w = csv.writer(f)
        w.writerow(RUN_CSV_KEYS)
        for runs in ev["run_rows"]:
            for i, r in enumerate(runs, 1):
                r = {**r, "rep": i}
                w.writerow(["" if r.get(k) is None else (json.dumps(r[k], ensure_ascii=False) if isinstance(r[k], (list, dict)) else r[k])
                            for k in RUN_CSV_KEYS])
    return Path(path)

def save_report(ev: dict, report_dir=REPORT_DIR) -> tuple[Path, Path]:
    """9-2. eval/reports/YYMMDD_HHMM[_구성]_report.md · _scores.csv (구성을 골랐으면 파일 이름에 붙임, v0.2)
    + _runs.csv (실행마다 한 줄, 11/24). 경로는 ev["runs_csv"] 에도 넣어 둠."""
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%y%m%d_%H%M")
    tag = f"_{ev['condition']}" if ev.get("condition") else ""
    tag += f"_{ev['run_mode']}" if ev.get("run_mode") else ""
    tag += f"_{ev['answer_mode']}" if ev.get("answer_mode") else ""
    md, cs = report_dir / f"{stamp}{tag}_report.md", report_dir / f"{stamp}{tag}_scores.csv"
    md.write_text(report_md(ev), encoding="utf-8")
    with cs.open("w", encoding="utf-8-sig", newline="") as f:              # 엑셀에서 한글 깨지지 않게 BOM
        w = csv.writer(f)
        w.writerow(CSV_KEYS)
        for r in ev["rows"]:
            w.writerow(["" if r[k] is None else (json.dumps(r[k], ensure_ascii=False) if isinstance(r[k], (list, dict)) else r[k])
                        for k in CSV_KEYS])
    ev["runs_csv"] = save_runs_csv(ev, report_dir / f"{stamp}{tag}_runs.csv")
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
    lines = [f"| 지표 | {sa['label']} | {sb['label']} | 차이 |", "|---|---|---|---|"]
    for name, key, how in SUMMARY:
        va, vb = ea["summary"][name], eb["summary"][name]
        lines.append(f"| {name} | {show(va, key, how)} | {show(vb, key, how)} | {diff_text(va, vb, key, how)} |")
    return "\n".join(lines)

def diff_text(va, vb, key, how) -> str:
    """10-3. 차이 표시: ▲ 좋아짐 / ▼ 나빠짐. 낮을수록 좋은 지표(LOWER_BETTER)는 줄어야 ▲. 같거나 비면 빈칸.
    차이 숫자도 그 지표의 숫자 모양(show)으로 (예: ▲ -200 · ▼ -50.0% · ▲ -1,234)."""
    if va is None or vb is None or va == vb:
        return ""
    better = (vb < va) if key in LOWER_BETTER else (vb > va)
    return f"{'▲' if better else '▼'} {show(vb - va, key, how)}"


# %% 10-1. 구성 나란히 비교 (--compare-conditions claude mixed qwen) — v0.2
def compare_conditions(conditions, runs_dir=RUNS_DIR, split="dev", member=None, since=None, until=None,
                       repeat=1, expected_path=EXPECTED_FILE, gold_dir=GOLD_DIR) -> dict:
    """10-4. 2~3개 구성을 나란히. 모든 구성에 실행이 있는 사례끼리만 비교하고, 빠진 사례는 목록으로 남김.
    열: | 지표 | 구성1 | 구성2 | (구성3) | 구성1 대비 차이 |"""
    if not 2 <= len(conditions) <= 3:
        raise ValueError(f"--compare-conditions 는 구성 2~3개: {conditions}")
    expected, runs = load_expected(expected_path), read_runs(runs_dir)
    have = {}                                                            # 10-4-1. 구성마다 채점할 수 있는 사례
    for c in conditions:
        ids = set()
        for cid in pick_recent(runs, since, until, member, c, repeat):
            sp = load_answer(cid, expected, gold_dir)["split"]
            if sp != "excluded" and (split == "all" or sp == split):
                ids.add(cid)
        have[c] = ids
    common = set.intersection(*have.values())
    missing = sorted((cid, [c for c in conditions if cid in have[c]]) for cid in set.union(*have.values()) - common)
    evs = {c: evaluate(runs_dir, since, until, member, split, expected_path, gold_dir,
                       condition=c, repeat=repeat, cases=common) for c in conditions}
    base = conditions[0]
    lines = [f"| 지표 | {' | '.join(conditions)} | {base} 대비 차이 |", "|" + "---|" * (len(conditions) + 2)]
    for name, key, how in SUMMARY:
        cells = [cell(evs[c]["summary"][name], (evs[c]["summary_worst"] or {}).get(name), key=key, how=how)
                 for c in conditions]
        diffs = [f"{c} {diff_text(evs[base]['summary'][name], evs[c]['summary'][name], key, how)}"
                 for c in conditions[1:] if diff_text(evs[base]["summary"][name], evs[c]["summary"][name], key, how)]
        lines.append(f"| {name} | {' | '.join(cells)} | {' · '.join(diffs)} |")
    return {"conditions": list(conditions), "common": sorted(common), "missing": missing,
            "table": "\n".join(lines), "evs": evs, "repeat": repeat, "split": split}

def compare_conditions_md(cc: dict) -> str:
    """10-5. 구성 비교 보고서 md: 평가 조건 → 나란히 표 → 비교에서 뺀 사례 → 구성별 단계 모델 · 모자란 실행."""
    now = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
    first = cc["evs"][cc["conditions"][0]]
    out = [f"# 구성 비교 보고서 ({EVAL_VERSION}) — {' vs '.join(cc['conditions'])} — {now}", "",
           f"> {answer_notice(first)}", "", "## 평가 조건", "", "| 구성 | 반복 | 모델 (models.llm) | 실행 시각 범위 |", "|---|---|---|---|"]
    for c, ev in cc["evs"].items():
        rng = ev.get("stamp_range")
        out.append(f"| {c} | 최근 {cc['repeat']}회 | {', '.join(ev['models']) or NA} | {f'{rng[0]} ~ {rng[1]}' if rng else NA} |")
    out += ["", f"- 묶음: **{cc['split']}** · 정답 판 {first['expected_version']} · 채점기 {EVAL_VERSION}",
            f"- 비교한 사례 (모든 구성에 실행 있음) {len(cc['common'])}개: {', '.join(cc['common']) or '없음'}",
            "- ▲ 좋아짐 / ▼ 나빠짐 (호출 수 · 토큰 · 시간 · CER · 실패 수는 낮을수록 좋음)", "", "## 나란히 비교", "",
            cc["table"], "", "## 비교에서 뺀 사례 (어느 구성에 실행이 없음)", ""]
    out += [f"- {cid}: 실행 있는 구성 {have or '없음'}" for cid, have in cc["missing"]] or ["- 없음"]
    for c, ev in cc["evs"].items():
        out += ["", f"## {c} — 단계별 모델", ""] + step_model_lines(ev)
        if cc["repeat"] > 1:
            out.append(f"- 실행이 모자란 사례: {', '.join(ev['short']) or '없음'}")
    return "\n".join(out) + "\n"

def save_compare(cc: dict, report_dir=REPORT_DIR) -> Path:
    """10-6. eval/reports/YYMMDD_HHMM_compare_claude_mixed_qwen.md"""
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%y%m%d_%H%M")
    md = report_dir / f"{stamp}_compare_{'_'.join(cc['conditions'])}.md"
    md.write_text(compare_conditions_md(cc), encoding="utf-8")
    return md


# %% 11. 실행 (터미널은 인자, VS Code 셀은 기본값 dev)
def main(argv=None):
    ap = argparse.ArgumentParser(description="DATA-05 채점")
    ap.add_argument("--runs-dir", default=str(RUNS_DIR))
    ap.add_argument("--since", help="이 시각 이후 실행만 (YYYYMMDD-HHMMSS)")
    ap.add_argument("--member", help="이 사람 실행만 (예: boram)")
    ap.add_argument("--split", default="dev", choices=["train", "dev", "test", "all"],
                    help="train = 고칠 때 보는 묶음(PARK·NOISE) · dev = 고친 뒤 확인(ELEV·HALL) · test = 마지막 한 번(SMOKE). 기본 dev")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"), help="두 시점 · 두 폴더 비교")
    ap.add_argument("--condition", help="이 구성의 실행만 (run.json condition, 예: claude · qwen · mixed). 기록이 없으면 'A'")
    ap.add_argument("--run-mode", choices=["python", "py_fixed", "graph_fixed"], help="이 구현의 실행만 (run.json run_mode). 기록이 없는 옛 실행은 python. 안 주면 거르지 않음")
    ap.add_argument("--answer-mode", choices=["scripted", "human"], help="이 답 방식의 실행만 (run.json answer_mode). 기록이 없으면 scripted. 안 주면 거르지 않음")
    ap.add_argument("--repeat", type=int, default=1, help="사례마다 최근 N회를 채점해 평균과 가장 나쁜 값 (기본 1)")
    ap.add_argument("--compare-conditions", nargs="+", metavar="구성", help="2~3개 구성을 나란히 (예: claude qwen)")
    ap.add_argument("--no-save", action="store_true", help="보고서 파일을 만들지 않음")
    args = ap.parse_args(argv)
    if args.compare:
        print(compare(*args.compare, split=args.split, member=args.member))
        return None
    if args.compare_conditions:                                          # 11-1. 구성 나란히 비교 (v0.2)
        cc = compare_conditions(args.compare_conditions, args.runs_dir, split=args.split, member=args.member,
                                since=args.since, repeat=args.repeat)
        print(f"묶음 {cc['split']} · 비교한 사례 {len(cc['common'])}개 · 반복 {cc['repeat']}회\n")
        print(cc["table"])
        if cc["missing"]:
            print("\n비교에서 뺀 사례: " + ", ".join(f"{cid}({'·'.join(h) or '없음'})" for cid, h in cc["missing"]))
        if not args.no_save:
            print(f"\n보고서: {save_compare(cc)}")
        return cc
    ev = evaluate(args.runs_dir, since=args.since, member=args.member, split=args.split,
                  condition=args.condition, repeat=args.repeat, run_mode=args.run_mode, answer_mode=args.answer_mode)
    if ev["warning"]:
        print(f"⚠ 버전이 섞였어요: {ev['versions']}")
    print(f"{answer_notice(ev)}\n묶음 {ev['split']} · 구성 {ev['condition'] or '전체'} · 구현 {ev['run_mode'] or '전체'} · 답 {ev['answer_mode'] or '전체'} · 반복 {ev['repeat']}회 · 사례 {len(ev['rows'])}개")
    if ev["short"]:
        print("실행이 모자란 사례: " + ", ".join(ev["short"]))
    print()
    print("\n".join(summary_lines(ev)))
    if not args.no_save and ev["rows"]:
        md, cs = save_report(ev)
        print(f"\n보고서: {md}\n점수표: {cs}\n실행별 점수표: {ev['runs_csv']}")
    return ev

if __name__ == "__main__":
    INTERACTIVE = "__file__" not in globals() or "ipykernel" in sys.modules
    main([] if INTERACTIVE else None)
