"""진상 진단기 화면. Streamlit 으로 띄운다.

띄우는 법:
    streamlit run app.py --server.address localhost

키는 환경 변수 ANTHROPIC_API_KEY 에서 읽고, 음성은 ELEVENLABS_API_KEY 를 쓴다. 키를 파일에 적지 않는다.
"""
import csv, json, os, re, textwrap, time
from datetime import datetime
from pathlib import Path

import streamlit as st

import core, run
from common.schemas import SECTION_KEYS, STEP_NAMES
from report import render_report
import theme as ui

from steps.guard import mask_pii          # 직접 입력 글의 전화번호·차량번호·동호수를 가린다
from steps.events import build_graph      # 판독 결과(work)로 관계 그래프(점·선)를 만든다 (C 정빈 파일, 읽기만)

THEME = os.environ.get("HOMELEARN_THEME", "office")   # "office" 는 관리사무소 서류 모양(기본), "clean" 은 깔끔한 앱 모양
RUNNER = os.environ.get("HOMELEARN_RUNNER", "graph")   # "graph"(기본, 3차 실험과 같음) 또는 "run"(옛 Run.py 방식)
if RUNNER == "graph":
    import graph as runner
else:
    runner = run

st.set_page_config(page_title="진상 진단기", page_icon="🏢", layout="wide")
ui.apply(THEME)

STEP_KO = {"step_extract": "자료 읽기", "step_triage": "경로 나누기", "step_statements": "상황 정리 — 문장",
           "step_events": "상황 정리 — 사건 · 사실", "step_ask": "확인 질문", "step_evidence": "근거 찾기",
           "step_write": "판정 · 결과 작성"}
STATUS_ICON = {"성공": "✅", "실패": "❌", "미구현": "⬜", "건너뜀": "➖"}

GRAPH_NODE = {"사람": 'shape=ellipse, fillcolor="#DCE8FB"',                     # 사람: 파란 타원
              "사물": 'shape=box, fillcolor="#FFF2C6"',                         # 사물: 노란 상자
              "사건": 'shape=box, style="rounded,filled", fillcolor="#DDF1E4"'}  # 사건: 초록 둥근 상자
GRAPH_EDGE = {"확인됨": 'style=solid, color="#333333"',                          # 확인됨: 검은 실선
              "미확인": 'style=dashed, color="#888888"',                         # 미확인: 회색 점선
              "충돌": 'style=bold, color="#C0392B", fontcolor="#C0392B"'}        # 충돌: 빨간 굵은 선
EDGE_LABEL = {"수행함": "행동", "대상으로함": "대상", "이전에발생": "이후"}   # 화살표 위에 보일 짧은 말 (데이터 이름은 그대로)
STATUS_KO = {"확인됨": "확인됨", "미확인": "아직 확인 안 됨", "충돌": "자료끼리 안 맞음"}

def load_object_labels() -> dict:
    """사물 명칭표의 code → 한글 label. 예: vehicle → 차량. 파일이 없으면 빈 표."""
    path = core.ME / "common" / "tables" / "object_types.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig") as f:
        return {row["code"]: row["label"] for row in csv.DictReader(f) if row.get("code")}

OBJECT_LABEL = load_object_labels()

def short_id(node_id) -> str:
    """'PARK-01-E1' → 'E1'. 'P2' 처럼 짧은 번호는 그대로."""
    return str(node_id).split("-")[-1]

def wrap(text, width=14, max_lines=3) -> str:
    """긴 글을 width 글자씩 줄을 나눈다. max_lines 를 넘으면 자르고 … 를 붙인다 (DOT 줄바꿈 \\n 으로)."""
    parts = textwrap.wrap(str(text), width) or [""]
    if len(parts) > max_lines:
        parts = parts[:max_lines]
        parts[-1] += "…"
    return "\\n".join(p.replace('"', "'") for p in parts)

def node_name(n) -> str:
    """점에 보일 이름. 사물은 코드를 한글로 바꾼다."""
    return OBJECT_LABEL.get(n["label"], n["label"]) if n["type"] == "사물" else n["label"]

def event_kind(event) -> str:
    """사건의 요건들이 속한 분류(협박 · 모욕 등)를 겹치지 않게 이어 붙인다. 요건이 없으면 '기타'."""
    groups = [core.ELEMENTS.get(q.req_id, {}).get("group") for q in event.requirements]
    return " · ".join(dict.fromkeys(g for g in groups if g)) or "기타"

def case_ids():
    """고를 수 있는 사례: 시험 사례 + 이 화면에서 내가 올린 사례만.
    test 사례(SMOKE-*)는 평가용이라 화면에서 뺀다."""
    base = core.ME / "common" / "cases"
    ids = []
    if base.exists():
        ids = sorted(p.name for p in base.iterdir()
                     if (p / "input.json").exists() and not p.name.startswith("SMOKE"))
    my_uploads = st.session_state.get("my_uploads", [])
    return ids + my_uploads


def find_question(text: str) -> str:
    """사용자 글에서 ? 로 끝나는 문장만 골라 이어 붙인다. 없으면 빈 글.
    시험 사례와 모양을 맞추려는 것이다. 시험 사례도 TEXT-01.txt 는 글 전체, input.json 의 question 은 그중 질문 문장이다."""
    sentences = re.split(r"(?<=[.!?。…])\s+|\n+", text.strip())
    return " ".join(s.strip() for s in sentences if s.strip().endswith(("?", "？")))


def save_upload(text, images, audio) -> str:
    """직접 입력한 자료로 my_cases/UPLOAD-시각/ 사례 폴더를 만들고 사례 ID 를 돌려준다. 글 전체는 TEXT-01.txt 로 저장한다."""
    text = mask_pii(text)                 # 저장·전송 전에 가린다. 가린 글이 원본이 되니 출처 위치도 어긋나지 않는다
    question = find_question(text)
    stamp, n = datetime.now().strftime("%Y%m%d-%H%M%S"), 1
    while True:
        cid = stamp if n == 1 else f"{stamp}-{n}"
        folder = core.ME / "my_cases" / cid
        try:
            folder.mkdir(parents=True)
            break
        except FileExistsError:
            n += 1

    (folder / "TEXT-01.txt").write_text(text, encoding="utf-8")
    files = {"TEXT-01": "TEXT-01.txt"}
    for i, f in enumerate(images or [], 1):
        name = f"IMG-{i:02d}{Path(f.name).suffix.lower() or '.jpg'}"
        (folder / name).write_bytes(f.getvalue()); files[f"IMG-{i:02d}"] = name
    if audio is not None:
        name = f"AUDIO-01{Path(audio.name).suffix.lower() or '.mp3'}"
        (folder / name).write_bytes(audio.getvalue()); files["AUDIO-01"] = name
    (folder / "input.json").write_text(json.dumps({"case_id": cid, "question": question, "files": files},
                                                  ensure_ascii=False, indent=2), encoding="utf-8")
    return cid


def run_with_progress(job, label="판독 중…"):
    """job 을 돌리면서 단계가 끝날 때마다 화면에 한 줄씩 표시한다. job 은 run_case 나 answer_question 을 부르는 함수다.
    run.safe_step 을 잠깐 바꿔 끼워서 단계마다 끼어들고, 끝나면 finally 에서 원래대로 돌려놓는다."""
    box = st.status(label, expanded=True)
    slots = {}

    def show(step_name, status):
        name = STEP_KO.get(step_name, step_name)
        if status is None:
            slot = box.empty()
            slot.write(f"⏳ {name} …")
            slots[step_name] = (slot, time.time())
        else:
            slot, t0 = slots.pop(step_name)
            slot.write(f"{STATUS_ICON.get(status, '❓')} {name} — {status} ({time.time() - t0:.1f}초)")

    core.set_progress(show)
    try:
        w = job()
    finally:
        core.set_progress(None)

    q = run.waiting_question(w)
    if q:                                      # 확인 질문에서 멈췄으면 답을 기다린다고 표시하고 돌려준다
        box.write(f"❓ 확인 질문 {q.qa_id} — 답을 기다려요")
        box.update(label="확인 질문이 있어요", state="complete", expanded=False)
        return w
    box.write(f"{'✅' if not w.result.checks else '⚠️'} 검증 — 검사 {len(w.result.checks)}건 · 출력 — 저장 완료")
    box.update(label=f"판독 끝 — {w.result.status}", state="complete" if w.result.status != "실패" else "error", expanded=False)
    return w

def graph_dot(graph, roles=None, kinds=None) -> str:
    """build_graph 결과(점·선)를 graphviz 가 그릴 수 있는 DOT 글로 바꾼다."""
    roles = roles or {}                                   # 사람 번호 → 역할 (나 · 상대방)
    kinds = kinds or {}                                   # 사건 번호 → 종류 (협박 · 모욕 등)    
    q = lambda s: str(s).replace('"', "'")
    used = {e["from"] for e in graph["edges"]} | {e["to"] for e in graph["edges"]}   # ① 선이 닿은 점 번호만
    lines = ['digraph {', 'rankdir=LR;',                                              # ② 그래프 이름(G)을 빼서 화면에 안 보이게
             'node [style=filled, fontname="sans-serif", fontsize=11];',
             'edge [fontname="sans-serif", fontsize=10];']
    for n in graph["nodes"]:
        if n["id"] not in used:                                                       # ① 혼자 떠 있는 점은 건너뛴다
            continue
        if n["type"] == "사람":
            name = roles.get(n["id"], node_name(n))        # 사람: 역할 (나 · 상대방)
        elif n["type"] == "사건":
            name = kinds.get(n["id"], node_name(n))        # 사건: 종류 (협박 · 모욕) — 전체 문장은 사건 목록 표에
        else:
            name = node_name(n)                            # 사물: 한글 이름 (차량)
        label = f'{short_id(n["id"])}\\n{wrap(name)}'        # 번호 + 줄바꿈 + 이름 (for 안, if 밖)
        lines.append(f'"{n["id"]}" [label="{label}", {GRAPH_NODE.get(n["type"], "shape=box")}];')
    for e in graph["edges"]:
        lines.append(f'"{e["from"]}" -> "{e["to"]}" '
                     f'[label="{EDGE_LABEL.get(e["relation"], q(e["relation"]))}", {GRAPH_EDGE.get(e["status"], "style=dotted")}];')
    lines.append("}")
    return "\n".join(lines)

def edge_sentence(e, nodes, roles) -> str:
    """선 하나를 사람이 읽는 문장으로. 사람은 역할(나·상대방), 사물은 한글 이름, 사건은 번호로 부른다."""
    def who(node_id):
        n = nodes.get(node_id)
        if n is None:
            return str(node_id)
        if n["type"] == "사람":
            return f'{roles.get(node_id, n["label"])}({short_id(node_id)})'     # 상대방(P2)
        if n["type"] == "사물":
            return f'{node_name(n)}({short_id(node_id)})'                       # 차량(O1)
        return f"사건 {short_id(node_id)}"                                       # 사건 E1
    a, b = who(e["from"]), who(e["to"])
    return {"수행함": f"{a}이(가) {b}을(를) 했음",
            "대상으로함": f"{a}은(는) {b}을(를) 향한 일임",
            "이전에발생": f"{a} 다음에 {b}이(가) 일어남"}.get(e["relation"], f"{a} → {b}")

# 왼쪽 사이드바: 입력
with st.sidebar:
    st.markdown(ui.brand(THEME), unsafe_allow_html=True)
    core.set_member(st.text_input("실행한 사람", value=core.MEMBER if core.MEMBER != "team" else "guest"))
    qwen_ok = bool(core.QWEN_SERVER_URL)
    models = ["claude", "qwen"] if qwen_ok else ["claude"]
    default = core.ANALYSIS_LLM if core.ANALYSIS_LLM in models else "claude"
    core.set_analysis_llm(st.radio("분석 모델", models, index=models.index(default), 
                                   format_func={"claude": "Claude", "qwen": "Qwen"}.get,
                                   horizontal=True))
    if not qwen_ok:
        st.warning("Qwen 서버 주소가 설정되지 않아 Qwen 모델을 쓸 수 없어요. 환경 변수 QWEN_SERVER_URL 에 서버 주소를 넣고 다시 실행하세요.") 
    mode = st.radio("입력 방법", ["시험 사례 고르기", "직접 입력"])
    if mode == "시험 사례 고르기":
        ids = case_ids()
        cid = st.selectbox("사례", ids) if ids else None
        if not ids:
            st.warning("common/cases 나 my_cases 에 사례 폴더가 없어요.")
        go = st.button("판독하기", type="primary", disabled=cid is None, width="stretch")
    else:
        text = st.text_area("무슨 일이 있었나요?", height=220,
                            placeholder="무슨 일이 있었고, 무엇이 궁금한지 한 번에 적어 주세요.\n"
                                        "예: 아이랑 승강기를 탔는데 이웃이 큰 개를 목줄 없이 데리고 탔어요. … 이 사람 진상 맞죠?")
        images = st.file_uploader("사진 (여러 장 가능)", type=["jpg", "jpeg", "png"], accept_multiple_files=True)
        audio = st.file_uploader("음성 (1개)", type=["mp3", "wav", "m4a"])
        go = st.button("판독하기", type="primary", disabled=not text.strip(), width="stretch")
        cid = None
    ask_me = st.checkbox("확인 질문에 직접 답하기", value=True,
                         help="끄면 시험 사례 정답표의 준비된 답을 자동으로 넣어요.")
    st.caption("이 결과는 법률 자문이 아니며 참고용입니다.")

if go:
    if mode == "직접 입력":
        cid = save_upload(text, images, audio)
        if "my_uploads" not in st.session_state:
            st.session_state["my_uploads"] = []
        st.session_state["my_uploads"].append(cid)
    try:
        answer_mode = "human" if ask_me else "scripted"
        st.session_state["run_llm"] = core.analysis_llm()   # 이 판독을 시작한 모델을 기억해 둔다
        st.session_state["work"] = run_with_progress(lambda: runner.run_case(cid, answer_mode))
        st.session_state["when"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    except Exception as e:
        st.error(f"실행 중 오류: {type(e).__name__}: {e}")

work = st.session_state.get("work")
if work is None:
    ui.html(ui.empty(THEME))
    st.stop()

r = work.result
when = st.session_state.get("when", "")

# 확인 질문 화면: 판독을 멈추고 사용자에게 묻는다
q = run.waiting_question(work)
if q:
    answered = [a for a in r.qa if a.status != "대기"]
    top = [ui.hero(r, THEME, when, heading="확인 질문"), ui.steps(r, waiting=True),
           ui.question(q, work.question_round + 1, run.MAX_QUESTION_ROUNDS, answered)]
    ui.html(("<div class='jd-doc'>" if THEME == "office" else "<div>") + "".join(top) + "</div>")
    with st.form("answer_form", clear_on_submit=True, border=False):
        ans = st.text_area("답", height=90, label_visibility="collapsed")
        b1, b2, _ = st.columns([1, 1, 2])
        send = b1.form_submit_button("답하기", type="primary", width="stretch")
        skip = b2.form_submit_button("모르겠어요 · 건너뛰기", width="stretch")
    if send or skip:
        core.set_analysis_llm(st.session_state.get("run_llm", core.analysis_llm()))   # 시작한 모델로 이어서 판독
        try:
            st.session_state["work"] = run_with_progress(lambda: runner.answer_question(work, None if skip else ans),
                                                 "답을 반영해서 이어서 판독 중…")
        except RuntimeError as e:
            st.error(str(e))
            st.session_state.pop("work", None)   # 이어 갈 수 없는 work 는 지워서 처음 화면으로
            st.stop()
        st.rerun()
    ui.html(ui.facts(r.events))             # 참고로 지금까지 정리된 사실도 보여 준다
    st.stop()
keys = SECTION_KEYS.get(r.route, list(r.sections))
# 진상 점수는 위 점수 카드에서 보여 주니 결과 글에서는 뺀다
sec_keys = [k for k in keys + [k for k in r.sections if k not in keys] if k in r.sections and not (k == "진상점수" and r.diagnoses)]
temp = sorted(set(work.notes.get("임시버전", [])))

# 결과 화면. 위에서부터 요약, 진상 점수, 사실, 결과 글 순서로 그린다
parts = [ui.hero(r, THEME, when), ui.steps(r)]
if r.status == "실패":
    parts.append(ui.failed(r))
if r.injection:
    parts.append(ui.alert("자료 안에서 판정 · 점수 · 문구를 정하라는 지시가 발견되어 반영하지 않았어요."))
parts += [ui.score(d, r.events) for d in r.diagnoses]
parts.append(ui.hold(r.withheld))
parts += [ui.facts(r.events), ui.qa(r.qa), ui.evidence(r.evidence_cards)]

if THEME == "office":                       # 관리사무소 모양은 서류 한 장처럼 전부 한 덩어리로 그린다
    if sec_keys:
        parts.append(ui.sections_doc(r, sec_keys))
    parts.append(ui.sign(THEME, when, r.disclaimer))
    ui.html("<div class='jd-doc'>" + "".join(parts) + "</div>")
else:                                       # 앱 모양은 카드 아래에 결과 글을 탭으로 나눈다
    ui.html("".join(parts))
    if sec_keys:
        for tab, k in zip(st.tabs(sec_keys), sec_keys):
            with tab:
                for line in r.sections[k]:
                    st.markdown(f"- {line}")
if temp:
    st.caption("임시 버전으로 실행한 단계: " + ", ".join(temp))

# 관계 그래프. 안내 경로(안전안내 · 입력보호 · 범위밖)는 관계가 없어서 그리지 않는다
graph = build_graph(work)
if r.route not in ("안전안내", "입력보호", "범위밖") and graph["edges"]:
    roles = {p.party_id: p.role for p in r.parties}           # P1 → 나, P2 → 상대방 (그래프와 표에 같이 쓴다)
    kinds = {e.event_id: event_kind(e) for e in r.events}      # E1 → 주차 방해 · 통행 방해 (그래프와 표에 같이 쓴다)
    st.subheader("관계 그래프")
    st.graphviz_chart(graph_dot(graph, roles, kinds))
    st.caption("점: 사람(파란 타원) · 사물(노란 상자) · 사건(초록 둥근 상자)  |  "
               "화살표: 행동(누가 했나) · 대상(누구·무엇에게) · 이후(먼저 → 나중)  |  "
               "선: 확인됨(실선) · 미확인(회색 점선) · 충돌(빨간 굵은 선)")
    nodes = {n["id"]: n for n in graph["nodes"]}
    st.markdown("**사건 목록**")
    st.dataframe([{"사건": short_id(n["id"]), "종류": kinds.get(n["id"], ""), "내용": n["label"]}
                  for n in graph["nodes"] if n["type"] == "사건"], width="stretch", hide_index=True)
    st.markdown("**관계**")
    st.dataframe([{"관계 설명": edge_sentence(e, nodes, roles), "확인 상태": STATUS_KO.get(e["status"], e["status"])}
                  for e in graph["edges"]], width="stretch", hide_index=True)

# 자세히 보기
if r.statements:
    with st.expander("문장 정리 (관찰 · 주장 · 감정 · 추정)"):
        st.dataframe([{"ID": s.statement_id, "종류": s.kind, "말한 사람": s.speaker or "-", "문장": s.text, "출처": ", ".join(s.spans)}
                      for s in r.statements], width="stretch", hide_index=True)
if r.transcripts:
    with st.expander("음성 받아쓰기"):
        for u in r.transcripts:
            st.markdown(f"- `{u.speaker}` {u.start:.1f}~{u.end:.1f}초: {u.text}")
with st.expander("입력 자료"):
    for sid, path in work.case.files.items():
        if sid.startswith("IMG"):
            st.image(path, caption=sid, width="stretch")
        elif sid.startswith("AUDIO"):
            st.audio(path)
        else:
            st.text(work.materials.get(sid, ""))
if r.checks or r.errors:
    with st.expander(f"검사 {len(r.checks)} · 오류 {len(r.errors)}"):
        for x in r.checks: st.markdown(f"- 검사: {x}")
        for x in r.errors: st.markdown(f"- 오류: {x}")

st.download_button("📄 결과 문서 내려받기 (HTML → 브라우저에서 PDF로 인쇄 가능)",
                   render_report(r).encode("utf-8"), file_name=f"{r.case_id}_결과.html", mime="text/html")
if THEME != "office":
    ui.html(ui.sign(THEME, when, r.disclaimer))

result_text = r.model_dump_json(indent=2)              # result.json 과 같은 내용 (save_run 도 이 함수로 저장한다)
run_text, run_dir = None, None                                               # run_dir: 방금 실행의 폴더 (이번 실행 요약에 씀)
for d in sorted((core.ME / "runs").glob(f"*_{r.case_id}*"), reverse=True):   # 이 사례의 실행 폴더, 최근 것부터
    # 방금과 같은 실행을 한 폴더 찾기
    saved = d / "result.json"
    if saved.exists() and saved.read_text(encoding="utf-8") == result_text:  # 내용이 똑같은 폴더 = 방금 내 실행
        run_text, run_dir = (d / "run.json").read_text(encoding="utf-8"), d
        break

c1, c2 = st.columns(2)
c1.download_button("🗂 result.json 내려받기", result_text.encode("utf-8"),
                   file_name=f"{r.case_id}_result.json", mime="application/json")
if run_text:
    c2.download_button("🗂 run.json 내려받기", run_text.encode("utf-8"),
                       file_name=f"{r.case_id}_run.json", mime="application/json")
with st.expander("실행 기록 원본 (result.json · run.json)"):
    st.markdown("**result.json**")
    st.json(json.loads(result_text), expanded=False)
    st.markdown("**run.json**")
    if run_text:
        st.json(json.loads(run_text), expanded=False)
    else:
        st.caption("저장된 run.json 을 찾지 못했어요. 확인 질문에서 멈춘 상태면 아직 저장 전이에요.")

# 이번 실행 요약 (시연용): 방금 실행의 단계별 기록 + 시험 사례면 정답과 비교. 파일로 저장하지 않고 화면에만
if run_text:
    run_rec = json.loads(run_text)                                       # run.json 글 → dict
    st.subheader("이번 실행 요약")
    total = run_rec.get("total", {})                                     # 실행 전체 합계 (시간 · 호출 · 토큰)
    m1, m2, m3 = st.columns(3)
    m1.metric("전체 시간", f"{total.get('seconds', 0):.1f}초")
    m2.metric("모델 호출", f"{total.get('llm_calls', 0)}회")
    m3.metric("토큰", f"{total.get('tokens', 0):,}")
    st.dataframe([{"단계": STEP_KO.get(s["step"], "검증" if s["step"] == "step_validate" else s["step"]),
                   "모델": s.get("model") or "코드",                        # 모델이 없으면 코드만 쓰는 단계
                   "상태": s["status"],                   
                   "시간(초)": s.get("seconds"), "토큰": s.get("tokens"), "다시 묻기": s.get("retries")}
                  for s in run_rec.get("steps", [])], hide_index=True, width="stretch")

    # ② 정답과 비교: 정답표가 있는 시험 사례만. 채점기와 같은 함수로 계산 (D 보람 파일, 불러 쓰기만)
    from eval.evaluate import load_expected, load_answer, score_case
    try:
        ans = load_answer(r.case_id, load_expected())                    # 이 사례의 정답 (경로 · 조문 · 요건 …)
    except Exception:
        ans = None                                                       # 직접 입력한 글처럼 정답이 없으면 비교하지 않음
    if ans and ans.get("route"):
        row = score_case({"dir": run_dir, "case_id": r.case_id,
                          "result": json.loads(result_text), "run": run_rec}, ans)   # 채점기가 실행 하나를 읽는 모양 그대로
        st.markdown("**정답과 비교** (이번 1회 · 참고용)")
        SHOW = {"route_ok": "경로 판단", "chunk_recall": "근거 조문 재현율", "chunk_precision": "근거 조문 정밀도",
                "req_acc": "요건 판단", "score_ok": "점수 · 보류", "fact_recall": "사실 재현율", "qa_coverage": "확인 질문"}
        for col, (key, label) in zip(st.columns(len(SHOW)), SHOW.items()):
            v = row.get(key)
            col.metric(label, "—" if v is None else f"{float(v):.0%}")   # 정답이 없는 지표는 —
        st.caption(f"정답 경로 {row['route_gold']} · 이번 경로 {row['route']} · "
                   "한 번 실행한 결과라 흔들릴 수 있어요. 공식 점수는 dashboard (본 실행 3회 평균).")