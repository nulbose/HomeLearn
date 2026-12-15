"""본 실행 기록(runs/)에서 단계(에이전트)별 상태 · 시간 · 토큰을 한 줄씩 뽑아 CSV 로 저장한다.
대시보드의 '단계별' 탭이 이 파일을 읽는다. 채점기(eval/evaluate.py)는 건드리지 않는다.

사용법:
    python tools/steps_csv.py ~/Downloads/main_runs_1126/runs            # 요약만 보기
    python tools/steps_csv.py ~/Downloads/main_runs_1126/runs --write    # eval/reports/YYMMDD_HHMM_steps.csv 로 저장

한 줄 = 실행 하나의 단계 하나. 같은 단계가 여러 번 돌면(확인 질문 뒤 다시 정리 등) 여러 줄이 된다.
"""
import argparse                     # 명령줄에서 폴더 경로 · --write 받기 (audio_spans.py 와 같은 방식)
import csv                          # CSV 파일로 저장
import json                         # run.json 읽기
from collections import Counter     # (모델, 단계, 상태) 묶음 세기 — 1강 value_counts 와 같은 일
from datetime import datetime       # 파일 이름에 만든 시각 붙이기 (채점기 파일 이름과 같은 규칙)
from pathlib import Path            # 파일 경로 다루기

ME = Path(__file__).resolve().parent.parent              # 이 파일의 부모의 부모 = HomeLearn 폴더 (어디서 실행해도 같음)
REPORT_DIR = ME / "eval" / "reports"                      # 채점기와 같은 폴더 (대시보드가 여기서 읽음)
COLS = ["run_id", "case_id", "condition", "run_mode", "answer_mode", "commit", "order", "step", "status", "model",
        "seconds", "tokens", "llm_calls", "retries", "retry_reasons", "error"]   # CSV 칸 순서. order = 그 실행 안에서 몇 번째 단계인지

def rows_of(run_json: Path):
    """run.json 하나 → 단계마다 한 줄(dict). order 는 그 실행 안에서 몇 번째로 돈 단계인지."""
    d = json.loads(run_json.read_text(encoding="utf-8"))          # 파일을 글로 읽어 dict 로
    for i, s in enumerate(d["steps"], 1):                         # 단계 기록을 하나씩, 1부터 번호(i)를 붙여 꺼냄
        yield {"run_id": d["run_id"], "case_id": d["case_id"], "condition": d["condition"],   # 실행 정보: 모든 줄에 같은 값 (모델별 · 사례별로 묶으려고)
               "run_mode": d.get("run_mode") or "python", "answer_mode": d.get("answer_mode") or "scripted",   # 구현 · 답 방식 (옛 기록은 python · scripted, 채점기와 같은 규칙)
               "commit": ((d.get("code") or {}).get("commit") or "")[:7], "order": i, "step": s["step"],      # 커밋 앞 7자리 (옛 기록은 code 칸이 없어 빈 글)               
               "status": s["status"], "model": s.get("model") or "",                         # 코드만 쓰는 단계는 모델이 null → 빈 글
               "seconds": s.get("seconds"), "tokens": s.get("tokens"),                       # .get: 칸이 없어도 오류 없이 None
               "llm_calls": s.get("llm_calls"), "retries": s.get("retries"),
               "retry_reasons": json.dumps(s.get("retry_reasons") or [], ensure_ascii=False),   # 다시 물은 이유 목록 → 글자로 (옛 기록은 "[]")
               "error": (s.get("error") or "")[:200]}          # 오류 글은 앞 200자만
        # yield: 한 줄씩 차례로 내보냄. 리스트에 append 하고 마지막에 return 하는 것과 결과가 같음


def main():
    # ① 명령줄 받기: runs_dir 은 필수, --write 를 넣으면 저장 · 안 넣으면 요약만 (먼저 확인 → 맞으면 저장)
    ap = argparse.ArgumentParser(description="실행 기록 → 단계별 CSV")
    ap.add_argument("runs_dir", type=Path, help="run.json 들이 있는 runs 폴더")
    ap.add_argument("--write", action="store_true", help="eval/reports 에 CSV 로 저장")
    args = ap.parse_args()

    # ② 파일 찾고 줄 모으기
    files = sorted(args.runs_dir.expanduser().glob("*/run.json"))   # ~ 를 홈 폴더로 바꾸고, 실행 폴더마다 있는 run.json 찾기
    rows = [r for f in files for r in rows_of(f)]                    # 파일마다 나온 줄을 한 리스트로 이어 붙임 (두 겹 for 를 한 줄로)
    if not rows:                                                     # 경로를 잘못 넣으면 빈 CSV 대신 안내만 하고 끝냄
        print(f"run.json 을 찾지 못했어요: {args.runs_dir}")
        return

    # ③ 요약 출력: (모델, 단계, 상태) 가 몇 번인지 세서 정렬해 찍음. {:7} {:16} 은 칸 너비 맞추기
    print(f"실행 {len(files)}개 · 단계 기록 {len(rows)}줄")
    for (cond, step, status), n in sorted(Counter((r["condition"], r["step"], r["status"]) for r in rows).items()):
        print(f"  {cond:7} {step:16} {status}: {n}")

    # ④ CSV 저장 (--write 일 때만)
    if args.write:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)                             # 폴더가 없으면 만들고, 있으면 넘어감
        out = REPORT_DIR / f"{datetime.now():%y%m%d_%H%M}_steps.csv"              # 예: 261126_2030_steps.csv
        with out.open("w", encoding="utf-8-sig", newline="") as f:   # 엑셀에서도 한글이 안 깨지게 utf-8-sig, newline="" 은 빈 줄 방지
            w = csv.DictWriter(f, fieldnames=COLS)                   # dict 한 줄을 COLS 순서대로 칸에 맞춰 씀
            w.writeheader()                                          # 맨 윗줄: 칸 이름
            w.writerows(rows)                                        # 나머지: 단계 기록
        print(f"→ {out}")


if __name__ == "__main__":   # 이 파일을 직접 실행했을 때만 main() 을 돌림 (다른 파일에서 rows_of 만 가져다 쓸 때는 안 돌림)
    main()