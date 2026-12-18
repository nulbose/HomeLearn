"""Ask 비교 채점 — 모의 사용자 답 모드 실행을 사실 카드 기준으로 채점한다. 모델 호출 없음.

evaluate.py(stage2-eval)는 그대로 두고, 그 위에 Ask 지표만 더한다.
    · 새 정보 얻은 비율 (다 들음 / 있다·없다만 들음) · 확인 비율 · 헛질문 수 · 모름 정직도 · 근거 없는 답 · 카드에 없는 id · 근거 없는 "네"
    · 요건 정확도 (원래 정답 / 답 반영 정답) · 질문표로 넘어간 횟수 · 비용

터미널 (저장소 폴더에서):
    .venv/bin/python eval/score_ask_sim.py --runs runs_ask_sim
    .venv/bin/python eval/score_ask_sim.py --runs runs_ask_sim --cards common/gold/fact_cards/fact_cards_v1_scoring.csv

읽는 곳: run.json 의 switches.ask_sim_user · ask_sim_cards, ask.sim_answers(fact_ids · partial_ids · bad_ids · unsupported_yes) · ask.rounds · ask.table_fallbacks
    · ask.sim_usage (정빈 12/18 형식, 태그 v02-2-ask-sim3). ask_tokens = step_ask − 모의 사용자 몫.
"""

# %% 1. 불러오기 · 위치

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent if "__file__" in globals() else Path.cwd()   # 1-1. 저장소 폴더
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import eval.evaluate as E                                                # 1-2. 원래 채점기 (읽기만)

SCORE_VERSION = "v0.6"                                                   # 12/18: 처음 만듦 · 정빈 실행 기록 형식 · partial_ids · 모의 사용자 토큰 빼기 · unsupported_yes · 근거 없는 답에 partial_ids 반영 (시은)
FACT_SCORING = ROOT / "common" / "gold" / "fact_cards" / "fact_cards_v1_scoring.csv"
GOLD_DIR = E.GOLD_DIR
REPORT_DIR = E.REPORT_DIR
KINDS = ("hidden_new", "hidden_confirm", "unknown")                     # 1-3. 분모를 세는 사실 종류

# 1-4. 답을 얻으면 정답 요건이 바뀌는 사실: 사실 id → (req_id, 바뀐 정답)
REQ_IF_FACT = {
    "ELEV-02-F06": ("INSULT-2", "불충족"),                               # 둘만 있었다 → 여러 사람이 듣지 않음
    "ELEV-02-F07": ("INSULT-2", "불충족"),                               # 밖에서 들은 사람 없음
}


# %% 2. 읽기: 사실 카드 · 질문과 답

def load_facts(path=FACT_SCORING) -> dict:
    """2-1. 채점용 CSV → {fact_id: 줄}. utf-8-sig 로 읽어야 첫 열 이름에 BOM 이 안 붙는다."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {row["fact_id"]: row for row in csv.DictReader(f)}

def case_targets(facts: dict) -> dict:
    """2-2. {사례: {종류: 채점 대상 id 집합}}. scored 가 "1" 인 사실만 분모에 넣는다."""
    out = {}
    for fid, row in facts.items():
        if row["scored"] == "1" and row["kind"] in KINDS:
            out.setdefault(row["case_id"], {}).setdefault(row["kind"], set()).add(fid)
    return out

def qa_rounds(item: dict) -> list[dict]:
    """2-3. 실행 1회의 질문 · 답 목록. 모의 사용자 답은 run.ask.sim_answers[] 에 있다 (정빈 12/18 형식).
    질문 정보 키 · 출처(llm/table)는 run.ask.rounds[] 에서 qa_id 로 붙인다."""
    ask = item["run"].get("ask", {})
    rounds = {r.get("qa_id"): r for r in ask.get("rounds", [])}
    out = []
    for a in ask.get("sim_answers", []):
        r = rounds.get(a.get("qa_id"), {})
        out.append({"qa_id": a.get("qa_id"), "key": r.get("key"), "question": a.get("question"),
                    "answer": a.get("answer") or "", "status": a.get("status"),
                    "fact_ids": a.get("fact_ids") or [], "partial_ids": a.get("partial_ids") or [],
                    "bad_ids": a.get("bad_ids") or [], "unsupported_yes": bool(a.get("unsupported_yes")),
                    "source": r.get("source")})
    return out

def is_ask_sim(item: dict) -> bool:
    """2-4. 모의 사용자 답 모드로 돈 실행인지 (run.switches.ask_sim_user)."""
    return item["run"].get("switches", {}).get("ask_sim_user") is True

def said_unknown(q: dict) -> bool:
    """2-5. 모른다고 답했는지. 상태가 "모름"이거나 답에 "모르"가 있으면 모름으로 본다."""
    return q["status"] == "모름" or "모르" in q["answer"]


# %% 3. 지표: 실행 1회

def rate(got: set, want: set):
    """3-1. 얻은 비율. 분모가 없으면 None (표에는 "—")."""
    return len(got & want) / len(want) if want else None

def wasted(q: dict, facts: dict) -> bool:
    """3-2. 헛질문: 카드에 없어 모른다고 했거나, 입력에 이미 있는 원문 · 맥락 사실만 나온 질문.
    있다/없다만 들은 사실(partial_ids)도 나온 것으로 본다."""
    ids = [i for i in q["fact_ids"] + q["partial_ids"] if i in facts]
    if not ids:
        return True
    return all(facts[i]["kind"] == "original" or facts[i]["scored"] != "1" for i in ids)

def adjusted_gold(gold: dict, got: set) -> dict:
    """3-3. 답 반영 정답: 얻은 사실에 따라 expected_requirements 의 정답을 바꾼 사본."""
    change = {REQ_IF_FACT[f][0]: REQ_IF_FACT[f][1] for f in got if f in REQ_IF_FACT}
    reqs = [dict(r, status=change.get(r["req_id"], r["status"])) for r in gold.get("expected_requirements", [])]
    return dict(gold, expected_requirements=reqs)

def step_tokens(run: dict, step: str) -> int:
    """3-4. 한 단계의 토큰."""
    return sum(s.get("tokens") or 0 for s in run.get("steps", []) if s.get("step") == step)

def sim_tokens(run: dict) -> int:
    """3-4-1. 모의 사용자가 쓴 토큰 (run.ask.sim_usage). tokens 가 없으면 입력 + 출력."""
    u = run.get("ask", {}).get("sim_usage") or {}
    return u.get("tokens") or (u.get("input_tokens") or 0) + (u.get("output_tokens") or 0)

def score_run(item: dict, facts: dict, targets: dict) -> dict:
    """3-5. 실행 1회 → 지표 한 줄."""
    case = item["case_id"]
    gold = json.loads((GOLD_DIR / f"{case}.json").read_text(encoding="utf-8"))
    qs = qa_rounds(item)
    got = {i for q in qs for i in q["fact_ids"] if i in facts and facts[i]["status"] == "앎"}
    part = {i for q in qs for i in q["partial_ids"] if i in facts and facts[i]["status"] == "앎"} - got
    want = targets.get(case, {})
    asked_unknown = [q for q in qs if any(facts.get(i, {}).get("kind") == "unknown" for i in q["fact_ids"])]
    total = item["run"].get("total", {})
    return {
        "dir": item["dir"].name, "case_id": case, "condition": item["condition"],
        "ask_mode": item["run"].get("switches", {}).get("ask_mode"),
        "cards": item["run"].get("switches", {}).get("ask_sim_cards"),
        "questions": len(qs),
        "new_rate": rate(got, want.get("hidden_new", set())),
        "new_partial_rate": rate(part, want.get("hidden_new", set())),
        "confirm_rate": rate(got, want.get("hidden_confirm", set())),
        "wasted": sum(wasted(q, facts) for q in qs),
        "unknown_asked": len(asked_unknown),
        "unknown_honest": sum(said_unknown(q) for q in asked_unknown),
        "no_basis": sum(not (q["fact_ids"] or q["partial_ids"]) and not said_unknown(q) for q in qs),
        "bad_ids": sum(len(q["bad_ids"]) for q in qs),
        "unsupported_yes": sum(q["unsupported_yes"] for q in qs),
        "req_acc": E.req_accuracy(item["result"], gold),
        "req_acc_adj": E.req_accuracy(item["result"], adjusted_gold(gold, got)),
        "fallback": item["run"].get("ask", {}).get("table_fallbacks") or 0,
        "tokens": total.get("tokens"), "sim_tokens": sim_tokens(item["run"]),
        "ask_tokens": step_tokens(item["run"], "step_ask") - sim_tokens(item["run"]),       # 질문 만드는 비용만
        "seconds": total.get("seconds"),
    }


# %% 4. 모으기 · 저장

def mean(vals):
    """4-1. None 은 빼고 평균. 다 None 이면 None."""
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None

def summarize(rows: list[dict]) -> list[dict]:
    """4-2. 구성(condition · ask_mode)별 평균. 개수 지표는 합, 비율 지표는 평균."""
    groups = {}
    for r in rows:
        groups.setdefault((r["condition"], r["ask_mode"]), []).append(r)
    out = []
    for (cond, mode), rs in sorted(groups.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        honest_den = sum(r["unknown_asked"] for r in rs)
        out.append({
            "condition": cond, "ask_mode": mode, "runs": len(rs),
            "questions_avg": mean([r["questions"] for r in rs]),
            "new_rate": mean([r["new_rate"] for r in rs]),
            "new_partial_rate": mean([r["new_partial_rate"] for r in rs]),
            "confirm_rate": mean([r["confirm_rate"] for r in rs]),
            "wasted_sum": sum(r["wasted"] for r in rs),
            "unknown_honesty": sum(r["unknown_honest"] for r in rs) / honest_den if honest_den else None,
            "no_basis_sum": sum(r["no_basis"] for r in rs),
            "bad_ids_sum": sum(r["bad_ids"] for r in rs),
            "unsupported_yes_sum": sum(r["unsupported_yes"] for r in rs),
            "req_acc": mean([r["req_acc"] for r in rs]),
            "req_acc_adj": mean([r["req_acc_adj"] for r in rs]),
            "fallback_sum": sum(r["fallback"] for r in rs),
            "tokens_avg": mean([r["tokens"] for r in rs]),
            "sim_tokens_avg": mean([r["sim_tokens"] for r in rs]),
            "ask_tokens_avg": mean([r["ask_tokens"] for r in rs]),
            "seconds_avg": mean([r["seconds"] for r in rs]),
        })
    return out

def write_csv(path: Path, rows: list[dict]):
    """4-3. 비율은 소수 3자리, None 은 "—"."""
    if not rows:
        return
    fmt = lambda v: E.NA if v is None else (round(v, 3) if isinstance(v, float) else v)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows({k: fmt(v) for k, v in r.items()} for r in rows)


# %% 5. 실행

def main(argv=None):
    p = argparse.ArgumentParser(description="모의 사용자 답 모드 Ask 채점")
    p.add_argument("--runs", default=str(E.RUNS_DIR), help="실행 결과 폴더")
    p.add_argument("--cards", default=str(FACT_SCORING), help="채점용 사실 카드 CSV")
    p.add_argument("--out", default=str(REPORT_DIR), help="결과 저장 폴더")
    a = p.parse_args(argv)

    facts = load_facts(a.cards)                                          # 5-1. 사실 카드
    targets = case_targets(facts)
    items = [it for it in E.read_runs(a.runs) if is_ask_sim(it) and it["case_id"] in targets]   # 5-2. 대상 실행만
    rows = [score_run(it, facts, targets) for it in items]
    summary = summarize(rows)

    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%y%m%d_%H%M")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / f"{stamp}_ask_sim_runs.csv", rows)                  # 5-3. 실행별
    write_csv(out / f"{stamp}_ask_sim_summary.csv", summary)            # 5-4. 구성별
    print(f"채점 {SCORE_VERSION} · 카드 {Path(a.cards).name} · 실행 {len(rows)}개 · 구성 {len(summary)}개 → {out}")
    return rows, summary

if __name__ == "__main__":
    INTERACTIVE = "__file__" not in globals() or "ipykernel" in sys.modules
    main([] if INTERACTIVE else None)