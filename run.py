"""사례 하나를 정해진 순서대로 처리하고 runs/ 에 저장한다.

순서는 자료 읽기, 경로 나누기, 문장과 사건 정리, 확인 질문, 근거 찾기, 판정과 결과 글, 검증, 저장이다.
필수 단계가 실패하면 그 사례는 거기서 멈추고, 선택 단계는 실패해도 표시만 하고 계속 간다.

단계 함수가 result 를 통째로 새로 만들 수도 있어서 r = work.result 처럼 미리 잡아 두지 않고 매번 work.result 를 다시 읽는다.

담당자가 아직 함수를 안 만들었으면(NotImplementedError) steps/simple.py 의 임시 버전으로 대신 돌린다.
그래서 다른 사람 파일이 덜 됐어도 처음부터 끝까지 돌려 볼 수 있다. 어떤 단계가 임시였는지는 notes["임시버전"] 에 남는다.

쓰는 법:
    import core; core.MEMBER = "sieun"
    from run import run_case, waiting_question, answer_question
    run_case("ELEV-02")

    # 화면처럼 확인 질문에서 멈췄다가 답을 넣어 이어 가기
    w = run_case("ELEV-02", answer_mode="human")
    if waiting_question(w): w = answer_question(w, "아니요, 둘만 있었어요")
"""
import core
from core import load_case, safe_step, save_run, LAW_CHUNKS, ELEMENTS, CATEGORIES, OBJECT_TYPES
from common.schemas import (CaseWork, CaseInput, CaseResult, Statement, STOP_ROUTES, MAX_QUESTION_ROUNDS,
                            validate, final_status)

from steps import extract, triage, statements, events, ask, evidence, simple
from steps.write import step_write              # 판정을 하고 이어서 결과 글까지 쓴다
from steps.guard import check_injection         # 확인 질문 답에 섞인 조작 지시를 거른다
try:
    from steps.validate import step_validate
except ModuleNotFoundError as e:
    # validate.py 자체가 없을 때만 건너뛴다. 그 파일 안에서 다른 라이브러리를 못 찾은 거면 에러를 그대로 낸다
    if e.name != "steps.validate":
        raise
    step_validate = None

# 끄면 미구현 단계를 임시 버전으로 대신 돌리지 않고 "미구현"으로 남긴다
USE_SIMPLE = True


def _with_fallback(module, name, simple_fn):
    """담당자 함수를 부르고, 아직 미구현이면 임시 버전을 쓴다.
    함수를 부를 때마다 module 에서 새로 꺼내서, 모듈을 다시 불러오거나(reload) 함수를 바꿔 끼우면 바로 반영된다."""
    def step(work):
        try:
            return getattr(module, name)(work)
        except NotImplementedError:
            if not USE_SIMPLE:
                raise
            work.notes.setdefault("임시버전", []).append(name)
            return simple_fn(work)
    step.__name__ = name
    return step

step_extract    = _with_fallback(extract, "step_extract", simple.simple_extract)
step_triage     = _with_fallback(triage, "step_triage", simple.simple_triage)
step_statements = _with_fallback(statements, "step_statements", simple.simple_statements)
step_events     = _with_fallback(events, "step_events", simple.simple_events)
step_ask        = _with_fallback(ask, "step_ask", simple.simple_ask)
step_evidence   = _with_fallback(evidence, "step_evidence", simple.simple_evidence)


def run_events(work: CaseWork) -> CaseWork:
    """사건 정리를 돌리고, 이번 회차 요건 묶음 기록을 회차 목록에 붙인다."""
    work.notes.pop("events_groups", None)                    # 지난 회차 기록 지우기
    work = safe_step(step_events, work)                  # 사건 정리
    history = work.notes.setdefault("events_groups_history", [])     # 회차 목록 꺼내기 (없으면 새로)
    history.append({
        "round": work.question_round,                            # 몇 번째 회차인지
        "groups": work.notes.get("events_groups"),           # 묶음을 새로 만든 회차에만 있고, 답만 반영한 회차나 실패한 회차는 None
                "status": work.result.step_status.get("step_events"),   # 이번 회차 사건 정리 성공 · 실패
   
    })
    return work


def waiting_question(work: CaseWork):
    """답을 기다리는 질문(status 가 "대기")을 돌려준다. 없으면 None."""
    return next((q for q in work.result.qa if q.status == "대기"), None)


def _start(case_id: str, answer_mode: str) -> CaseWork:
    """입력 읽기부터 문장과 사건 정리까지 한다.
    다음에 할 일은 notes["_stage"] 에 적어 둔다. load_fail 은 입력부터 못 읽은 경우,
    finish 는 질문 없이 바로 마무리, ask 는 확인 질문부터 이어 간다는 뜻이다."""
    try:
        case = load_case(case_id)
    except Exception as e:                                   # 입력부터 못 읽으면 실패로 남긴다
        result = CaseResult(case_id=case_id, member=core.member(), status="실패",
                            errors=[f"load_case: {type(e).__name__}: {e}"])
        work = CaseWork(case=CaseInput(case_id=case_id), result=result, answer_mode=answer_mode)
        work.notes["_stage"] = "load_fail"
        work.notes["run_mode"] = "py_fixed"
        return work

    work = CaseWork(case=case, result=CaseResult(case_id=case_id, member=core.member()), answer_mode=answer_mode)
    ok = lambda name: work.result.step_status.get(name) == "성공"
    work.notes["_stage"] = "finish"
    work.notes["run_mode"] = "py_fixed"

    # 자료 읽기, 경로 나누기, 문장 정리는 필수라 실패하면 여기서 멈춘다. 사건 정리는 실패해도 계속 간다
    work = safe_step(step_extract, work)
    if ok("step_extract"):
        work = safe_step(step_triage, work)
        # 에러 없이 끝났어도 경로를 못 정했으면 다음으로 갈 수 없으니 실패로 친다
        if ok("step_triage") and work.result.route is None:
            work.result.step_status["step_triage"] = "실패"
            work.result.errors.append("step_triage: route 미정")

    if ok("step_extract") and ok("step_triage"):
        # 범위밖, 입력보호, 안전안내는 분석 없이 안내 글만 쓴다
        if work.result.route in STOP_ROUTES:
            for name in ("step_statements", "step_events", "step_ask", "step_evidence"):
                work.result.step_status[name] = "건너뜀"
            work = safe_step(step_write, work)
        else:
            work = safe_step(step_statements, work)
            if ok("step_statements"):
                work = run_events(work)
                work.notes["_stage"] = "ask"
    return work


def _ask_loop(work: CaseWork) -> CaseWork:
    """확인 질문을 한 번에 하나씩, 최대 MAX_QUESTION_ROUNDS 번 묻는다.
    human 모드에서 사용자 답을 기다려야 하면 거기서 멈추고 돌려준다. 이어서 하는 건 answer_question 이다."""
    while work.question_round < MAX_QUESTION_ROUNDS:
        asked_before = len(work.result.qa)
        work = safe_step(step_ask, work)                     # scripted 모드면 정답표의 준비된 답까지 넣는다
        if work.result.step_status.get("step_ask") != "성공" or len(work.result.qa) == asked_before:
            break                                            # 더 물을 게 없거나 실패하면 질문을 끝낸다
        if waiting_question(work):
            return work
        work.question_round += 1
        # 받은 답을 사실과 요건에 반영하려고 사건 정리를 한 번 더 돌린다
        work = run_events(work)
    work.notes["_stage"] = "evidence"
    return work


def _finish(work: CaseWork) -> CaseWork:
    """근거 찾기, 판정과 결과 글, 검증을 하고 runs/ 에 저장한다.
    입력부터 못 읽은 사례는 검증 없이 저장만 한다."""
    # 근거 찾기는 실패해도 되지만 판정과 결과 글은 필수다
    if work.notes.get("_stage") == "evidence":
        work = safe_step(step_evidence, work)
        work = safe_step(step_write, work)
    if work.notes.get("_stage") != "load_fail":
        # 검증은 문제를 checks 에 적기만 하고 결과는 고치지 않는다.
        # 공통 검증 결과를 앞에 두고, validate.py 가 찾은 것 중 겹치지 않는 것을 뒤에 붙인다
        if step_validate is not None:
            work = safe_step(step_validate, work)
        common = validate(work.result, LAW_CHUNKS, ELEMENTS, CATEGORIES, OBJECT_TYPES)
        work.result.checks = common + [c for c in work.result.checks if c not in common]
        work.result.status = final_status(work.result)
    save_run(work)
    work.notes["_stage"] = "done"
    return work


def run_case(case_id: str, answer_mode: str = "scripted") -> CaseWork:
    """사례 하나를 처음부터 끝까지 돌리고 work 를 돌려준다.
    scripted 는 정답표의 준비된 답으로 끝까지 간다.
    human 은 확인 질문에서 멈춘 채로 돌려준다. waiting_question(work) 로 질문을 꺼내고 answer_question(work, 답) 으로 이어 간다."""
    work = _start(case_id, answer_mode)
    if work.notes.get("_stage") == "ask":
        work = _ask_loop(work)
        if waiting_question(work):
            return work
    return _finish(work)


def answer_question(work: CaseWork, answer: str = None) -> CaseWork:
    """기다리던 질문에 사용자 답을 넣고 이어서 실행한다.
    답이 비었거나 조작 지시가 섞여 있으면 그 질문은 건너뜀으로 처리한다.
    답은 사용자가 한 말이라 kind 는 "주장", 출처는 질문 번호(Q1 등)로 해서 문장 목록에 넣는다."""
    q = waiting_question(work)
    if q is None:
        return work
    text = (answer or "").strip()
    hits = check_injection({q.qa_id: text}) if text else []
    # 판정이나 점수를 정하라는 말이 섞인 답은 쓰지 않는다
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
    work = run_events(work)                    # 받은 답을 사실과 요건에 반영한다
    work = _ask_loop(work)
    if waiting_question(work):
        return work
    return _finish(work)


def run_all(case_ids, answer_mode: str = "scripted"):
    """여러 사례를 차례로 돌리고 사례마다 한 줄씩 요약을 출력한다.
    한 사례가 어떻게 끝나든 다음 사례로 넘어간다."""
    rows = []
    for cid in case_ids:
        try:
            w = run_case(cid, answer_mode)
            rows.append({"case_id": cid, "status": w.result.status, "route": w.result.route,
                         "errors": len(w.result.errors), "checks": len(w.result.checks),
                         "임시버전": sorted(set(w.notes.get("임시버전", [])))})
        except Exception as e:                               # 저장하다 난 오류처럼 safe_step 이 못 잡는 문제
            rows.append({"case_id": cid, "status": "실패", "route": None, "errors": f"run_case: {e}"})
    for row in rows:
        print(row)
    return rows
