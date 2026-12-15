"""단계(에이전트)별 실행 현황. tools/steps_csv.py 가 만든 eval/reports/*_steps.csv 를 읽는다.
'성공'은 그 단계가 오류 없이 끝났다는 뜻이다. 결과가 맞았는지는 채점 대시보드에서 본다."""
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="단계별 실행", page_icon="🧩", layout="wide")
st.title("단계별 실행 현황")

STEP_KO = {"step_extract": "자료 읽기", "step_triage": "경로 나누기", "step_statements": "문장 정리",
           "step_events": "사건 정리", "step_ask": "확인 질문", "step_evidence": "근거 찾기",
           "step_write": "판정 · 작성", "step_validate": "검증"}      # 실행 순서대로 적어 둠 (이 순서로 정렬)

REPORT_DIR = Path(__file__).resolve().parent.parent / "eval" / "reports"
found = sorted(REPORT_DIR.glob("*_steps.csv"), reverse=True)              # 최근 파일부터
if not found:
    st.info("단계별 기록이 없어요. `python tools/steps_csv.py <runs 폴더> --write` 로 만들어 주세요.")
    st.stop()
path = st.sidebar.selectbox("단계별 기록 파일", found, format_func=lambda p: p.name)
df = pd.read_csv(path, encoding="utf-8-sig")
AXES = {"condition": "모델", "run_mode": "구현", "answer_mode": "답 방식"}          # 비교 축 (채점 대시보드와 같음 · 12/15)
for col, default in {"run_mode": "python", "answer_mode": "scripted"}.items():   # 옛 steps.csv 에 칸이 없거나 비면 기본값
    df[col] = df[col].fillna(default) if col in df.columns else default
AXIS = st.sidebar.selectbox("비교 축", list(AXES), format_func=AXES.get)

from eval.evaluate import load_expected, load_answer                                    # 채점기의 정답 읽기 (D 보람 파일, 불러 쓰기만)
GUIDE = {"범위밖", "입력보호", "안전안내"}                                               # 분석 단계를 건너뛰는 경로
expected = load_expected()
gold_route = {c: load_answer(c, expected)["route"] for c in df["case_id"].unique()}      # 사례 → 정답 경로

per_run = df.groupby([AXIS, "run_id", "step"]).agg(
    failed=("status", lambda s: (s == "실패").any()), seconds=("seconds", "sum")).reset_index()
total = df.groupby(AXIS)["run_id"].nunique()

# 도달률의 분모 = 그 단계까지 "가야 했던" 실행 수. 정답 경로가 안내 경로인 사례는 분석 단계가 필요 없어서 뺀다
ANALYSIS = {"step_statements", "step_events", "step_ask", "step_evidence"}               # 분석 경로에서만 가는 단계
runs = df[["run_id", "case_id", AXIS]].drop_duplicates()                           # 실행마다 한 줄
need = pd.DataFrame([{AXIS: getattr(r, AXIS), "run_id": r.run_id, "step": s}
                     for r in runs.itertuples() for s in STEP_KO
                     if not (s in ANALYSIS and gold_route.get(r.case_id) in GUIDE)])      # 실행 × 가야 하는 단계
need = need.merge(per_run, on=[AXIS, "run_id", "step"], how="left")                # 실제 기록 붙이기 (안 갔으면 빈 칸)
table = need.groupby([AXIS, "step"]).agg(
    필요=("run_id", "nunique"), 도달=("seconds", "count"),                                # count 는 빈 칸을 안 셈 = 실제로 간 실행 수
    실패=("failed", lambda s: (s == True).sum()), 평균시간=("seconds", "mean")).reset_index()
table["성공"] = table["도달"] - table["실패"]
table["도달률"] = table["도달"] / table["필요"] * 100
table["단계"] = table["step"].map(STEP_KO)
table["순서"] = table["step"].map(list(STEP_KO).index)
table = table.sort_values([AXIS, "순서"])

st.caption(f"{path.name} · " + " · ".join(f"{m} {n}회 실행" for m, n in total.items()))
st.subheader("단계마다 가야 할 실행 중 실제로 간 비율")
st.bar_chart(table, x="단계", y="도달률", color=AXIS, stack=False, sort=False, x_label="", y_label="도달률(%)")
st.dataframe(table[[AXIS, "단계", "필요", "도달", "성공", "실패", "도달률", "평균시간"]]
             .rename(columns={AXIS: AXES[AXIS], "평균시간": "평균 시간(초)"}).round(1),
             hide_index=True, width="stretch",
             column_config={"도달률": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f%%")})
st.caption("필요 = 정답 경로로 보면 그 단계까지 가야 하는 실행 수 (정답이 범위밖 · 입력보호 · 안전안내인 사례는 문장 정리 ~ 근거 찾기가 필요 없어 뺌) · "
           "도달 = 그중 실제로 간 실행 수 · 도달률 = 도달 ÷ 필요 · 성공 = 오류 없이 끝난 실행 수 (같은 단계가 여러 번 돌면 한 번이라도 실패하면 실패). "
           "결과가 맞았는지는 채점 대시보드에서 봐요.")

# 사례마다 어느 단계까지 갔나: 사례 × 비교 축 값 한 줄, 단계마다 그 단계까지 간 횟수
# 안 간 단계는 정답 경로로 나눔: 원래 안 가는 경로면 "필요 없음", 가야 했는데 못 갔으면 "⚠ 못 감"

st.subheader("사례마다 어느 단계까지 갔나")
cases = per_run.merge(df[["run_id", "case_id"]].drop_duplicates(), on="run_id")        # 실행 → 사례 이름 붙이기
cell = cases.groupby(["case_id", AXIS, "step"])["run_id"].nunique().reset_index(name="도달")
grid = cell.pivot(index=["case_id", AXIS], columns="step", values="도달")
grid = grid.reindex(columns=[s for s in STEP_KO if s in grid.columns]).rename(columns=STEP_KO)

def show(v, case):
    """칸 하나: 간 횟수, 또는 안 간 이유"""
    if pd.notna(v):
        return f"{int(v)}회"
    return "필요 없음" if gold_route.get(case) in GUIDE else "⚠ 못 감"

grid = grid.astype(object).apply(lambda row: [show(v, row.name[0]) for v in row], axis=1, result_type="broadcast")   # 숫자 칸을 글 칸으로 바꾼 뒤 줄마다 채움
grid.insert(0, "정답 경로", [gold_route.get(c, "") for c, _ in grid.index])            # 맨 앞에 정답 경로 칸
grid.index.names = ["사례", AXES[AXIS]]
st.dataframe(grid, width="stretch")
st.caption("칸 = 그 사례를 돌린 실행 중 그 단계까지 간 횟수 · 필요 없음 = 정답 경로가 범위밖 · 입력보호 · 안전안내라 원래 안 가는 단계 · "
           "⚠ 못 감 = 정답은 분석 경로인데 경로를 잘못 나눠 가지 못한 단계")