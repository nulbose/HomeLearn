"""1·2차 비교 실행: 같은 사례를 Python(run.py)과 LangGraph(graph.py)로 번갈아 돌리고,
실행마다 한 줄씩 CSV 로 남긴다. 채점은 하지 않는다 (채점은 eval/evaluate.py).
RAG · Ask 스위치는 import 때 환경 변수로 정해지므로, 켬 · 끔은 따로 두 번 실행한다.

사용법 (HomeLearn 폴더에서):
    python tools/compare_runs.py                                  # 기본: dev · 3회 · claude qwen · py graph
    HOMELEARN_DENSE=numpy HOMELEARN_ASK_MODE=llm HOMELEARN_ASK_EVAL_AI=1 python tools/compare_runs.py
    HOMELEARN_DENSE=numpy HOMELEARN_RAG=v0.4 python tools/compare_runs.py --runners py_fixed
"""

import csv
import sys
import argparse
import json
from datetime import datetime
from pathlib import Path

ME = Path(__file__).resolve().parent.parent
if str(ME) not in sys.path:
    sys.path.insert(0, str(ME))

import graph
import run
import core
from steps import evidence

REPS = 3
MODELS = ["claude", "qwen"]
RUNNERS = {"py_fixed": run.run_case, "graph_fixed": graph.run_case}
OUT_DIR = ME / "runs" / "_compare"


def parse_args():
    """실행할 때 고르는 값. 아무것도 안 쓰면 기본값 (dev · 3회 · claude qwen · py graph). 이렇게 받으면 실행한 명령 자체가 기록이 됨."""
    p = argparse.ArgumentParser(description="1·2차 비교 실행")
    p.add_argument("--split", default="dev", help="gold 의 split 이 이 값인 사례만 돌림 (dev · train)")
    p.add_argument("--reps", type=int, default=REPS, help="사례마다 몇 번 돌릴지")
    p.add_argument("--models", nargs="+", default=MODELS, choices=MODELS, help="분석 모델")
    p.add_argument("--runners", nargs="+", default=list(RUNNERS), choices=list(RUNNERS), help="실행 구조")
    return p.parse_args()


def pick_cases(split: str) -> list:
    """common/gold 에서 split 칸이 이 값인 사례 이름만 고른다 (실행 쪽에는 이름만 넘어감)"""
    names = []
    for path in sorted((ME / "common" / "gold").glob("*.json")):
        if json.loads(path.read_text(encoding="utf-8")).get("split") == split:
            names.append(path.stem)
    return names


def check_dense() -> str:
    """돌리기 전에 근거 찾기가 실제로 쓸 벡터 검색 방식을 확인한다 (켜져 있으면 한 번 찾아 봄)"""
    if evidence._dense_mode() == "off":
        return "off"
    evidence._dense_ranks("확인", list(core.LAW_CHUNKS.values()))
    return evidence._USED["dense"]


def check_rerank() -> str:
    """돌리기 전에 근거 찾기가 재정렬 모델을 쓸 수 있는지 확인한다"""
    if not getattr(evidence, "RERANK_N", 0):
        return "안 씀"
    evidence._rerank("확인", [0, 1], [{"text": "가"}, {"text": "나"}], [1.0, 0.5])
    if evidence._RR["fail"]:
        return "안 됨"
    return "씀"


def prepare_qwen(models: list):
    """목록에 qwen 이 있으면 반복문 전에 Qwen 을 GPU 에 한 번 올려 둔다"""
    if "qwen" not in models or core.QWEN_SERVER_URL:
        return
    import qwen_local
    qwen_local.load()
    print("Qwen 올림:", qwen_local.gpu())


def saved_dirs(case_id: str) -> set:
    """runs/ 에서 이 사례로 저장된 폴더 이름 모음"""
    return {d.name for d in (ME / "runs").glob(f"*_{case_id}*")}


def run_one(run_mode: str, runner, case_id: str, rep: int) -> dict:
    """한 구조로 사례를 한 번 돌리고 CSV 한 줄을 만든다. 에러가 나도 멈추지 않는다."""
    row = {"case_id": case_id, "rep": rep, "run_mode": run_mode}
    before = saved_dirs(case_id)                                         # (가) 실행 전 폴더 모음
    try:
        work = runner(case_id)
    except Exception as e:
        row["status"] = "실패"
        row["errors"] = f"{type(e).__name__}: {e}"
        work = None
    new = sorted(saved_dirs(case_id) - before)                                      # (나) 새로 생긴 폴더들
    row["run_id"] = new[-1] if new else ""
    if work is not None:
        row["status"] = work.result.status
        row["route"] = work.result.route
        row["question_round"] = work.question_round
        row["qa"] = len(work.result.qa)
        row["steps"] = ">".join(s["step"].replace("step_", "") for s in work.log)
        row["tokens"] = sum(s["tokens"] for s in work.log)
        row["seconds"] = round(sum(s["seconds"] for s in work.log), 1)
        row["errors"] = len(work.result.errors)
        rag = work.notes.get("rag", {})
        row["dense_used"] = rag.get("dense_used")
        row["rerank_used"] = rag.get("rerank_used")
    return row


COLS = ["case_id", "rep", "model", "run_mode", "dense", "rerank", "rag_preset", "ask_mode", "ask_eval_ai",
        "status", "route", "question_round", "qa", "dense_used", "rerank_used",
        "steps", "tokens", "seconds", "errors", "run_id"]


def main():
    args = parse_args()
    cases = pick_cases(args.split)
    runners = {name: RUNNERS[name] for name in args.runners}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tag = f"{args.split}_rag-{evidence.RAG_PRESET}_ask-{core.SWITCHES.get('ask_mode')}"
    out = OUT_DIR / f"{datetime.now():%Y%m%d-%H%M%S}_{tag}_{'-'.join(args.models)}_{'-'.join(runners)}.csv"
    want = evidence._dense_mode()
    dense = check_dense()
    print("벡터 검색:", want, "-> 실제", dense)
    if dense != want:
        sys.exit("벡터 검색이 설정과 달라서 돌리지 않고 멈춰요")
    rerank = check_rerank()
    print("재정렬:", rerank)
    if rerank == "안 됨":
        sys.exit("⚠ 재정렬 모델을 못 불러와서 돌리지 않고 멈춰요")
    total = args.reps * len(cases) * len(args.models) * len(runners)
    n = 0
    prepare_qwen(args.models)
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=COLS)
        writer.writeheader()
        for rep in range(1, args.reps + 1):
            for case_id in cases:
                for model in args.models:
                    core.set_analysis_llm(model)
                    for run_mode, runner in runners.items():
                        n += 1
                        row = run_one(run_mode, runner, case_id, rep)
                        row["model"] = model
                        row["dense"] = dense
                        row["rerank"] = rerank
                        row["rag_preset"] = evidence.RAG_PRESET
                        row["ask_mode"] = core.SWITCHES.get("ask_mode")
                        row["ask_eval_ai"] = core.SWITCHES.get("ask_eval_ai")
                        writer.writerow(row)
                        f.flush()
                        print(f"[{n}/{total}] {rep}회 {case_id} {model} {run_mode}: {row.get('status')} {row.get('route')} 질문 {row.get('question_round')}")
    print("저장:", out)


if __name__ == "__main__":
    main()