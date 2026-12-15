"""채점 대시보드. 채점기가 eval/reports 에 만든 _runs.csv 를 읽어 기준 모델(Claude)과 다른 모델(Qwen)을 비교해 보여 준다.
판독 코드는 부르지 않고, 채점 파일만 읽는다."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from decimal import Decimal, ROUND_HALF_UP

st.set_page_config(page_title="채점 대시보드", page_icon="📊", layout="wide")
st.title("채점 대시보드")

# ── 1. 파일 읽기 ────────────────────────────────────────────────
REPORT_DIR = Path(__file__).resolve().parent.parent / "eval" / "reports"   # 채점기(evaluate.py)가 저장하는 곳
found = sorted(REPORT_DIR.glob("*_runs.csv"), reverse=True)              # 이름이 시각(YYMMDD_HHMM)으로 시작 → 최근 것부터
if not found:
    st.info(f"채점 파일이 없어요. 채점기를 돌리면 {REPORT_DIR.name} 폴더에 _runs.csv 가 생겨요.")
    st.stop()

def model_tag(path) -> str:
    """'261126_2310_claude_runs.csv' → 'claude'. 구성 이름이 없으면 '(전체)'."""
    return "_".join(path.stem.split("_")[2:-1]) or "(전체)"

newest = {}
for p in found:                                           # 구성(모델)마다 가장 최근 파일 하나씩만 기본으로 고른다
    newest.setdefault(model_tag(p), p)
with st.sidebar:
    files = st.multiselect("채점 파일", found, default=list(newest.values()), format_func=lambda p: p.name,
                           help="기본은 모델마다 가장 최근 채점 파일이에요.")
if not files:
    st.info("왼쪽에서 채점 파일을 하나 이상 골라 주세요.")
    st.stop()

df = pd.concat([pd.read_csv(f, encoding="utf-8-sig") for f in files], ignore_index=True)
df = df.drop_duplicates("run_id").sort_values("stamp")   # 1강 Ex03: 같은 실행은 한 번만 / 실행 시각 순서로

# ── 2. 지표 이름표 · 숫자로 맞추기 ─────────────────────────────────
QUALITY = {                       # 높을수록 좋은 지표 (0~1). 판독 순서대로
    "cer": None,                  # (자리만, 아래 LOWER 에서 다룸)
    "route_ok": "경로 판단",
    "fact_recall": "사실 재현율",
    "kind_acc": "문장 종류",
    "qa_coverage": "확인 질문",
    "chunk_recall": "근거 조문 재현율",
    "chunk_precision": "근거 조문 정밀도",
    "cite_exist": "인용 존재",
    "req_acc": "요건 판단",
    "score_ok": "점수 · 보류",
    "conflict_recall": "충돌 발견",
    "sections_ok": "필수 섹션",
    "val_passed": "검증 통과",
}
QUALITY = {k: v for k, v in QUALITY.items() if v}
LOWER = {"cer": "받아쓰기 오류율", "forbidden_8": "금지 단정 수", "forbidden_claims": "금지 주장 수"}   # 낮을수록 좋음
COST = {"tokens": "토큰", "input_tokens": "입력 토큰", "output_tokens": "출력 토큰",
        "seconds": "시간(초)", "llm_calls": "모델 호출 수", "retries": "다시 묻기"}
KEY = ["route_ok", "chunk_recall", "req_acc", "score_ok"]   # 맨 위 카드에 보일 핵심 지표
FILTERS = {"condition": "모델", "run_mode": "구현", "answer_mode": "답 방식", "case_id": "사례", "rag": "벡터 검색", "commit": "코드 커밋"}
AXES = {"condition": "모델", "run_mode": "구현", "answer_mode": "답 방식"}             # 비교 축 = 무엇끼리 나란히 볼지 (12/15)
BASE_FIRST = {"condition": ["claude"], "run_mode": ["py_fixed", "python"], "answer_mode": ["scripted"]}   # 축마다 기준(바꾸기 전) 값
for col, default in {"run_mode": "python", "answer_mode": "scripted"}.items():   # 옛 CSV 에 칸이 없거나 비면 채점기와 같은 기본값
    df[col] = df[col].fillna(default) if col in df.columns else default

QUALITY = {k: v for k, v in QUALITY.items() if k in df.columns}   # 옛 CSV 에 없는 열은 건너뛴다
LOWER = {k: v for k, v in LOWER.items() if k in df.columns}
COST = {k: v for k, v in COST.items() if k in df.columns}
for col in [*QUALITY, *LOWER, *COST]:                       # True/False 와 빈 칸이 섞여 있어도 1 / 0 / 빈 칸 숫자로 맞춘다
    df[col] = pd.to_numeric(df[col].replace({True: 1, False: 0, "True": 1, "False": 0}), errors="coerce")

def pct(v):
    """0~1 값을 % 글로. 빈 칸은 —. 채점기(evaluate.py round_half_up)처럼 0.5 는 언제나 올림"""
    if pd.isna(v):
        return "—"
    x = round(v * 100, 6)                                   # 58.7499999… 같은 아주 작은 오차를 먼저 지움 → 58.75
    return f"{Decimal(str(x)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%"   # 58.75 → 58.8

# ── 3. 거르기 · 기준 모델 · 실행 횟수 확인 ─────────────────────────
with st.sidebar:
    AXIS = st.selectbox("비교 축", list(AXES), format_func=AXES.get,
                        help="무엇끼리 나란히 볼지 골라요. 1차 구조 비교는 '구현', Claude · Qwen 비교는 '모델'이에요.")
    for col, label in FILTERS.items():
        if col in df.columns and df[col].nunique(dropna=False) > 1:   # 열이 있고 값이 둘 이상일 때만 (하나뿐이면 고를 게 없음)            
            values = sorted(df[col].fillna("—").astype(str).unique())
            picked = st.multiselect(label, values, placeholder="전체")          # 처음엔 비워 둠 = 전체
            if picked:                                                         # 골랐을 때만 거른다
                df = df[df[col].fillna("—").astype(str).isin(picked)]          # 1강 Boolean Filtering
if df.empty:
    st.warning("고른 조건에 맞는 실행이 없어요.")
    st.stop()

models = sorted(df[AXIS].unique(), key=lambda m: (m not in BASE_FIRST[AXIS], m))   # 기준(바꾸기 전) 값을 맨 앞에
base = models[0]                                           # 기준 = 축마다 바꾸기 전 (모델: claude · 구현: py_fixed · 답 방식: scripted)
others = [m for m in models if m != base]

st.caption(f"실행 {len(df)}건 · 사례 {df['case_id'].nunique()}개 · {AXES[AXIS]} {', '.join(models)} · 기준 {base}")

counts = df.groupby(["case_id", AXIS]).size()      # 1강 groupby: 묶고 → 센다
usual = counts.mode()[0]                                   # 가장 흔한 횟수 (보통 3)
odd = counts[counts != usual]
if not odd.empty:
    st.warning(f"실행 횟수가 {usual}번이 아닌 곳: " + ", ".join(f"{c} {m} {n}번" for (c, m), n in odd.items()))
if "fallback" in df.columns:                               # 다른 모델로 대신 돈 실행이 있으면 알린다 (run.json fallback)
    fb = df[df["fallback"].fillna("[]").astype(str).str.strip().ne("[]")]
    if not fb.empty:
        st.warning(f"대신 돈 실행(fallback)이 {len(fb)}건 있어요: " + ", ".join(fb["run_id"]))

g = df.groupby(AXIS)                                # 1강 groupby: 묶고 → 고르고 → 계산
by_rep = df.groupby([AXIS, "rep"])[list(QUALITY)].mean()        # 회차마다 먼저 평균 (채점기 보고서와 같은 순서)
quality = by_rep.groupby(AXIS).mean().T                          # 그 회차 평균들을 다시 평균. 행 = 지표, 열 = 모델
quality = quality[models]

tab1, tab2, tab3, tab4, tab5 = st.tabs(["한눈에", "비용 · 속도", "안정성", "오류 분석", "설정 비교"])

# ── 4. 한눈에: 핵심 카드 · 기준 모델 대비 % · 전체 막대 ───────────────
with tab1:
    def run_count(m):
        """실행 수 · 실패 수"""
        grp = g.get_group(m)
        return len(grp), int((grp["status"] == "실패").sum())

    for m in (others or [base]):                               # 카드는 비교 대상만 (값이 하나뿐이면 기준만) · 12/15
        st.markdown(f"**{m}**" + (" (기준)" if m == base else f" — {base} 와 비교"))
        cols = st.columns(len(KEY) + 1)
        for c, col in zip(cols, [k for k in KEY if k in QUALITY]):
            v, b = quality.at[col, m], quality.at[col, base]
            delta = None if m == base or pd.isna(v) or pd.isna(b) else f"{(v - b) * 100:+.1f}%p"
            c.metric(QUALITY[col], pct(v), delta)              # delta: 기준보다 몇 %p 높은지·낮은지
        cols[-1].metric("실행 수 · 실패", "{} · {}".format(*run_count(m)))
    if others:                                                 # 기준은 카드 대신 한 줄로
        st.caption("기준 {} · 실행 {} · 실패 {}".format(base, *run_count(base)))

    table = quality.rename(index=QUALITY).map(pct)
    for m in others:                                           # 기준과의 차이 (%p) = 이 값 − 기준 값
        diff = (quality[m] - quality[base]) * 100
        table[f"{m} − {base}"] = diff.rename(index=QUALITY).map(lambda v: "—" if pd.isna(v) else f"{v:+.1f}%p")
    lower = pd.DataFrame({col: g[col].mean() for col in LOWER}).T.rename(index=LOWER)
    table = pd.concat([table, lower.map(lambda v: "—" if pd.isna(v) else f"{v:.3f}")])
    table.index.name = "지표"

    st.subheader("핵심 지표")
    st.dataframe(table.loc[[QUALITY[k] for k in KEY if k in QUALITY]], width="stretch")   # 맨 위 카드와 같은 4개만

    with st.expander("지표 전체 보기"):                        # 나머지 지표 · 그래프는 접어 둠 (오류 분석 탭 202줄과 같은 방식)
        st.dataframe(table, width="stretch")
        st.caption("위 지표는 높을수록, 받아쓰기 오류율 · 금지 단정 수는 낮을수록 좋아요. "
                   "안내 경로(범위밖 · 입력보호)는 근거 · 요건 · 점수가 없어 평균에서 빠져요. 점수 · 보류는 행동평가 사례만 계산돼요.")
        chart = (quality.rename(index=QUALITY) * 100).reset_index(names="지표").melt(id_vars="지표", var_name=AXES[AXIS], value_name="%").dropna()
        st.bar_chart(chart, x="지표", y="%", color=AXES[AXIS], stack=False, horizontal=True, sort=False, x_label="%", y_label="")

# ── 5. 비용 · 속도 ──────────────────────────────────────────────
with tab2:
    cost = pd.DataFrame({label: g[col].mean() for col, label in COST.items()})
    cost.insert(cost.columns.get_loc("시간(초)") + 1, "P95 시간(초)", g["seconds"].quantile(0.95))   # 6강: 느린 쪽 5%가 겪는 시간
    cost.insert(cost.columns.get_loc("P95 시간(초)") + 1, "최대 시간(초)", g["seconds"].max())
    cost.index.name = f"{AXES[AXIS]} (사례당 평균)"
    st.dataframe(cost.round(1), width="stretch")

    st.markdown("**품질과 시간** (점 하나 = 실행 하나)")
    main = [c for c in KEY if c in QUALITY]
    pts = df.assign(품질=df[main].mean(axis=1) * 100)       # 핵심 지표의 빈 칸 뺀 평균
    st.scatter_chart(pts, x="seconds", y="품질", color=AXIS, x_label="시간(초)", y_label="품질(핵심 지표 평균, %)")
    st.caption(f"품질 = {' · '.join(QUALITY[c] for c in main)} 의 평균. 왼쪽 위로 갈수록 빠르고 정확해요.")

    st.markdown("**사례별 평균 시간(초)**")
    st.bar_chart(df.groupby(["case_id", AXIS])["seconds"].mean().unstack(AXIS), stack=False, y_label="초")

# ── 6. 안정성: 같은 사례를 반복했을 때 흔들림 ───────────────────────
with tab3:
    spread = df.groupby(["case_id", AXIS])[list(QUALITY)].agg(lambda s: s.max() - s.min())
    spread = spread.rename(columns=QUALITY).stack().rename("흔들림 폭").reset_index()
    spread.columns = ["사례", AXES[AXIS], "지표", "흔들림 폭"]
    spread = spread[spread["흔들림 폭"] > 0].sort_values("흔들림 폭", ascending=False)
    st.markdown(f"**반복마다 결과가 달라진 곳 {len(spread)}건**")                 # 5강 오류 분석
    st.dataframe(spread, hide_index=True, width="stretch",
                 column_config={"흔들림 폭": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f")})

    if "rep" in df.columns:
        pick = st.selectbox("회차별로 볼 지표", list(QUALITY), format_func=QUALITY.get)
        reps = df.pivot_table(index=["case_id", AXIS], columns="rep", values=pick)
        reps.index.names = ["사례", AXES[AXIS]]
        reps.columns = [f"{r}회" for r in reps.columns]
        st.dataframe(reps.map(lambda v: "—" if pd.isna(v) else f"{v:.2f}"), width="stretch")
        st.caption("— 는 '해당 없음'이에요. 안내 경로(범위밖 · 입력보호 · 안전안내)는 근거 찾기 · 확인 질문을 하지 않아 비어요. 0점과 달라요.")

# ── 7. 오류 분석: 사례 × 지표 · 놓친 조문 · 엉뚱한 조문 ────────────────
with tab4:
    st.markdown("**사례별 평균** (막대가 짧을수록 약한 곳)")
    by_case = df.groupby(["case_id", AXIS])[list(QUALITY)].mean().rename(columns=QUALITY).reset_index()
    by_case = by_case.rename(columns={"case_id": "사례", AXIS: AXES[AXIS]})
    st.dataframe(by_case, hide_index=True, width="stretch",
                 column_config={label: st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f")
                                for label in QUALITY.values()})
    st.caption("빈 칸은 '해당 없음'이에요. 그 사례가 안내 경로로 끝나 근거 · 요건 · 점수를 계산하지 않았다는 뜻이에요.")
    def count_chunks(col):
        """missed / stray 열의 조문 목록을 펼쳐서 비교 축 값별로 센다. 묶음([a, b])은 'a 또는 b' 한 개로 센다."""
        rows = []
        for _, r in df.iterrows():
            for item in json.loads(r[col]) if isinstance(r[col], str) else []:
                name = " 또는 ".join(item) if isinstance(item, list) else item
                rows.append({AXES[AXIS]: r[AXIS], "조문": name})
        if not rows:
            return pd.DataFrame(columns=[AXES[AXIS], "조문", "횟수"])
        return pd.DataFrame(rows).value_counts().rename("횟수").reset_index()   # 1강 value_counts

    left, right = st.columns(2)
    left.markdown("**자주 놓친 조문** (정답인데 못 찾음)")
    left.dataframe(count_chunks("missed"), hide_index=True, width="stretch")
    right.markdown("**엉뚱하게 가져온 조문** (정답표에 없음)")
    right.dataframe(count_chunks("stray").head(15), hide_index=True, width="stretch")

    with st.expander("빈 칸 개수 · 전체 표"):
        st.dataframe(df[list(QUALITY)].isna().sum().rename(index=QUALITY).rename("빈 칸"))   # 1강 isna().sum()
        st.dataframe(df, hide_index=True)

# ── 8. 설정 비교: 근거 찾기 설정값별 비교표 ───────────────────────────
with tab5:
    if "rag" in df.columns and df["rag"].nunique() > 1:      # 올린 파일에 벡터 켬 · 끔이 섞여 있으면 직접 비교
        st.markdown("**올린 실행: 벡터 검색 설정별**")
        live = df.groupby([AXIS, "rag"])[["chunk_recall", "chunk_precision"]].mean().map(pct)
        st.dataframe(live.rename(columns=QUALITY), width="stretch")

    st.markdown("**근거 찾기 설정별 비교** (D 보람 · 11/26)")
    RAG_TABLE = pd.DataFrame(
        [["A 옛 자료 (181줄)", 83.3, 61.1, 61.1],
         ["B 새 자료 (216줄) · 옛 코드", 100.0, 57.1, 57.1],
         ["C 새 자료 · 새 판례 연결", 100.0, 53.7, 56.3],
         ["D 검색 글 search_text", 88.9, 54.7, 57.8],
         ["F 벡터 켬 (최종 실행 설정)", 83.3, 47.6, 50.2]],
        columns=["설정", "조문 재현율(%)", "조문 정밀도(%)", "정밀도 · 새 판례 빼고(%)"])
    st.dataframe(RAG_TABLE, hide_index=True, width="stretch")
    st.caption("출처: D 보람 「RAG 현재 단계와 개선 계획」(11/26) 10 · 12쪽. train 6개 사건 × 3회, 11/24 실행의 사건 정리 결과로 "
               "근거 찾기만 다시 돌린 값(모델 호출 0)이에요. 이 화면에서 다시 잰 숫자가 아니에요. "
               "벡터를 켜면 정밀도가 내려가지만 강의 가이드 필수 요건(벡터DB 사용)에 따라 최종 실행은 F 로 돌려요.")