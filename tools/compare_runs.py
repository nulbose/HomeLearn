"""1차 비교 예비 실행: 같은 사례를 Python(run.py)과 LangGraph(graph.py)로 번갈아 돌리고,
실행마다 한 줄씩 CSV 로 남긴다. 채점은 하지 않는다 (채점은 eval/evaluate.py).

사용법 (HomeLearn 폴더에서):
    python tools/compare_runs.py
"""
import csv
import sys
from datetime import datetime
from pathlib import Path

ME = Path(__file__).resolve().parent.parent
if str(ME) not in sys.path:
    sys.path.insert(0, str(ME))

import graph
import run
import core
from steps import evidence

CASES = ["PARK-01", "HALL-01", "PARK-02", "NOISE-02", "PARK-04", "ELEV-04", "PARK-05", "ELEV-05"]
REPS = 3
MODELS = ["claude", "qwen"]
RUNNERS = {"py_fixed": run.run_case, "graph_fixed": graph.run_case}
OUT_DIR = ME / "runs" / "_compare"

def check_dense() -> str:
    """돌리기 전에 근거 찾기가 실제로 쓸 벡터 검색 방식을 확인한다"""
    mode = evidence._dense_mode()
    if mode != "chroma":
        return mode
    col = evidence._chroma_collection(list(core.LAW_CHUNKS.values()))
    if col is None:
        return "chroma 안 됨"
    return "chroma"


def check_rerank() -> str:
    """돌리기 전에 근거 찾기가 재정렬 모델을 쓸 수 있는지 확인한다"""
    if not getattr(evidence, "RERANK_N", 0):
        return "안 씀"
    evidence._rerank("확인", [0, 1], [{"text": "가"}, {"text": "나"}], [1.0, 0.5])
    if evidence._RR["fail"]:
        return "안 됨"
    return "씀"

def prepare_qwen():
    """목록에 qwen 이 있으면 반복문 전에 Qwen 을 GPU 에 한 번 올려 둔다"""
    if "qwen" not in MODELS or core.QWEN_SERVER_URL:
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
    return row


COLS = ["case_id", "rep", "model", "run_mode", "dense", "rerank", "status", "route", "question_round", "qa",
        "steps", "tokens", "seconds", "errors", "run_id"]


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dense = check_dense()
    print("벡터 검색:", dense)
    if dense != "chroma":
        print("⚠ chroma 가 아니에요. 조문 점수는 chroma 실험과 비교하면 안 돼요")
    rerank = check_rerank()
    print("재정렬:", rerank)
    if rerank == "안 됨":
        sys.exit("⚠ 재정렬 모델을 못 불러와서 돌리지 않고 멈춰요")
    out = OUT_DIR / f"{datetime.now():%Y%m%d-%H%M%S}_{'-'.join(MODELS)}.csv"
    total = REPS * len(CASES) * len(MODELS) * len(RUNNERS)
    n = 0
    prepare_qwen()
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=COLS)
        writer.writeheader()
        for rep in range(1, REPS + 1):
            for case_id in CASES:
                for model in MODELS:
                    core.set_analysis_llm(model)
                    for run_mode, runner in RUNNERS.items():
                        n += 1
                        row = run_one(run_mode, runner, case_id, rep)
                        row["model"] = model
                        row["dense"] = dense
                        row["rerank"] = rerank
                        writer.writerow(row)
                        f.flush()
                        print(f"[{n}/{total}] {rep}회 {case_id} {model} {run_mode}: {row.get('status')} {row.get('route')} 질문 {row.get('question_round')}")
    print("저장:", out)


if __name__ == "__main__":
    main()