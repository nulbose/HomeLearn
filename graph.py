from typing import Literal, TypedDict
from datetime import datetime

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from common.schemas import (CaseInput, CaseResult, CaseWork, MAX_QUESTION_ROUNDS, STOP_ROUTES,
                            Statement, final_status, validate)
from core import (CATEGORIES, ELEMENTS, LAW_CHUNKS, OBJECT_TYPES, load_case, member, safe_step,
                  save_run)
from run import (step_ask, step_events, step_evidence, step_extract, step_statements, step_triage,
                 step_validate, step_write, waiting_question)
from steps.guard import check_injection

class GraphState(TypedDict, total=False):
    case_id: str
    answer_mode: str
    work: CaseWork
    ask_result: Literal["none", "wait", "answered"] # 질문 결과가 어땠는지. 판단 함수는 상태를 읽기만 하니까, 노드가 결과를 여기에 적어 두고 판단 함수가 그걸 보고 길을 고른다.



def ok(work: CaseWork, name: str) -> bool:
    """각 단계들이 성공인지 확인한다."""
    return work.result.step_status.get(name) == "성공"

def load_node(state: GraphState, config) -> dict:
    """사례 읽기. 못 읽으면 실패 상자를 만든다"""
    case_id, answer_mode = state["case_id"], state["answer_mode"]
    try:
        case = load_case(case_id)
    except Exception as e:
        result = CaseResult(case_id=case_id, member=member(), status="실패",
                            errors=[f"load_case: {type(e).__name__}: {e}"])
        work = CaseWork(case=CaseInput(case_id=case_id), result=result, answer_mode=answer_mode)
        work.notes["thread_id"] = config["configurable"]["thread_id"]
        work.notes["run_mode"] = "graph_fixed"
        return {"work": work}
    work = CaseWork(case=case, result=CaseResult(case_id=case_id, member=member()),
                    answer_mode=answer_mode)    
    work.notes["thread_id"] = config["configurable"]["thread_id"]
    work.notes["run_mode"] = "graph_fixed"
    return {"work": work}

def extract_node(state: GraphState) -> dict:
    return {"work": safe_step(step_extract, state["work"])}

def triage_node(state: GraphState) -> dict:
    """경로 나누기. 에러 없이 끝나도 경로를 못 정하면 실패로 끝난다"""
    work = safe_step(step_triage, state["work"])
    if ok(work, "step_triage") and work.result.route is None:
        work.result.step_status["step_triage"] = "실패"
        work.result.errors.append("step_triage: route 미정")
    return {"work": work}

def stop_write_node(state: GraphState) -> dict:
    """범위밖, 입력보호, 안전안내: 분석 없이 안내 글만 쓴다."""
    work = state["work"]
    for name in ("step_statements", "step_events", "step_ask", "step_evidence"):
        work.result.step_status[name] = "건너뜀"

    return {"work": safe_step(step_write, work)}

def statements_node(state: GraphState) -> dict:
    return {"work": safe_step(step_statements, state["work"])}

def events_node(state: GraphState) -> dict:
    """사건 정리. 실패해도 계속 가고, 다음은 질문 단계"""
    work = safe_step(step_events, state["work"])
    return {"work": work}

def ask_node(state: GraphState) -> dict:
    """확인 질문을 한 번 하고 결과를 ask_result에 넘긴다."""
    work = state["work"]
    asked_before = len(work.result.qa)
    work = safe_step(step_ask, work)
    if not ok(work, "step_ask") or len(work.result.qa) == asked_before:
        return {"work": work, "ask_result": "none"}
    if waiting_question(work):
        return {"work": work, "ask_result": "wait"}
    work.question_round += 1
    return {"work": work, "ask_result": "answered"}

def evidence_node(state: GraphState) -> dict:
    return {"work": safe_step(step_evidence, state["work"])}

def write_node(state: GraphState) -> dict:
    return {"work": safe_step(step_write, state["work"])}

def save_node(state: GraphState) -> dict:
    """runs/에 결과 저장"""
    work = state["work"]
    save_run(work)
    return {"work": work}

def validate_node(state: GraphState) -> dict:
    work = state["work"]
    if step_validate is not None:
        work = safe_step(step_validate, work)
    common = validate(work.result, LAW_CHUNKS, ELEMENTS, CATEGORIES, OBJECT_TYPES)
    work.result.checks = common + [c for c in work.result.checks if c not in common]
    work.result.status = final_status(work.result)
    return {"work": work}

def wait_answer_node(state: GraphState) -> dict:
    """사용자 답을 기다렸다가 받은 답을 work에 넣는다."""
    work = state["work"]
    q = waiting_question(work)
    answer = interrupt(q.question)
    text = (answer or "").strip()
    hits = check_injection({q.qa_id: text}) if text else []
    if hits:
        work.notes.setdefault("답_조작시도", []).append({"qa_id": q.qa_id, "types": [h["type"] for h in hits]})
        text = ""

    if text:
        q.answer, q.status = text, "답함"
        work.result.statements.append(Statement(statement_id=f"S{len(work.result.statements) + 1}", text=text,
                                                kind="주장", speaker="P1", spans=[q.qa_id]))

    else: 
        q.status = "건너뜀"
    work.question_round += 1
    return {"work": work}

def after_load(state: GraphState) -> str:
    """읽기 실패면 save로. 저장만 한다."""
    if state["work"].result.status == "실패":
        return "save"
    return "extract"

def after_extract(state: GraphState) -> str:
    """자료 추출 성공 여부. 실패 시 validate로"""
    if ok(state["work"], "step_extract"):
        return "triage"
    return "validate"

def after_triage(state: GraphState) -> str:
    """분석 단계. 실패면 validate, 멈춤 경로면 안내 글만 작성"""
    work = state["work"]
    if not ok(work, "step_triage"):
        return "validate"
    if work.result.route in STOP_ROUTES:
        return "stop_write"
    return "statements"

def after_statements(state: GraphState) -> str:
    """문장 쪼개기 단계. """
    if ok(state["work"], "step_statements"):
        return "events"
    return "validate"

def after_events(state: GraphState) -> str:
    """질문을 아직 다 안 했으면 질문, 다 했으면 evidence로"""
    if state["work"].question_round < MAX_QUESTION_ROUNDS:
        return "ask"
    return "evidence"

def after_ask(state: GraphState) -> str:
    """답 받음 -> 사건 정리 다시. 답 기다림 -> 멈춤, 질문 안 나옴 -> evidence """
    result = state["ask_result"]
    if result == "answered":
        return "events"
    if result == "wait":
        return "wait_answer"
    return "evidence"

g = StateGraph(GraphState)

g.add_node("load", load_node)
g.add_node("extract", extract_node)
g.add_node("triage", triage_node)
g.add_node("stop_write", stop_write_node)
g.add_node("statements", statements_node)
g.add_node("events", events_node)
g.add_node("ask", ask_node)
g.add_node("evidence", evidence_node)
g.add_node("write", write_node)
g.add_node("validate", validate_node)
g.add_node("wait_answer", wait_answer_node)
g.add_node("save", save_node)

g.add_edge(START, "load")
g.add_conditional_edges("load", after_load, ["extract", "save"])
g.add_conditional_edges("extract", after_extract, ["triage", "validate"])
g.add_conditional_edges("triage", after_triage, ["stop_write", "statements", "validate"])
g.add_conditional_edges("statements", after_statements, ["events", "validate"])
g.add_edge("stop_write", "validate")
g.add_conditional_edges("events", after_events, ["ask", "evidence"])
g.add_conditional_edges("ask", after_ask, ["events", "wait_answer", "evidence"])
g.add_edge("wait_answer", "events")
g.add_edge("evidence", "write")
g.add_edge("write", "validate")
g.add_edge("validate", "save")
g.add_edge("save", END)

checkpointer = InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=[("common.schemas", "CaseWork")]))
app = g.compile(checkpointer=checkpointer)

def run_case(case_id: str, answer_mode: str = "scripted") -> CaseWork:
    """사례 하나를 그래프로 돌린다. human 모드면 질문에서 멈춘 채로 돌려준다."""
    thread_id = f"{case_id}_{datetime.now():%Y%m%d-%H%M%S-%f}"
    config = {"configurable": {"thread_id": thread_id}}
    out = app.invoke({"case_id": case_id, "answer_mode": answer_mode}, config)
    return out["work"]


def answer_question(work: CaseWork, answer: str = None) -> CaseWork:
    """멈춘 질문에 답을 넣고 이어서 돌린다. 기다리는 질문이 없으면 그대로 돌려준다."""
    if not waiting_question(work):
        return work
    thread_id = work.notes.get("thread_id")
    config = {"configurable": {"thread_id": thread_id}}
    if thread_id is None or not app.get_state(config).next:
        raise RuntimeError("이어 갈 세이브가 없어요. 파이썬이나 앱을 다시 켰다면 사례를 처음부터 다시 돌려 주세요.")
    out = app.invoke(Command(resume=answer), config)
    return out["work"]