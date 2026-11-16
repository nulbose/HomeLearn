"""실행 순서 (담당 A) — 사례 하나를 정해진 순서로 처리하고 저장한다.

가이드 v0.4 9번 셀을 저장소 구조에 맞게 옮긴 것.
바뀐 점: ① 단계 함수를 steps/ 파일에서 불러옴
         ② r = work.result 를 미리 잡아 두지 않고 매번 work.result 를 읽음
            (단계 안에서 result 객체를 새로 만들어도 상태를 놓치지 않게)
         ④ human 모드: 확인 질문에서 멈추고 answer_question 으로 이어서 실행 (화면에서 사용)
         ③ 담당자 함수가 아직 없으면 임시 단순 버전(steps/simple.py)으로 대신 실행 (USE_SIMPLE)
            → 담당자 파일을 고치지 않고도 처음부터 끝까지 돈다. 어떤 단계가 임시였는지는 notes["임시버전"]

노트북에서 쓰는 법:
    import core; core.MEMBER = "sieun"
    from run import run_case, run_all
    run_case("ELEV-02")
    w = run_case("ELEV-02", answer_mode="human")   # 화면용: 확인 질문에서 멈춤
    if waiting_question(w): w = answer_question(w, "아니요, 둘만 있었어요")
"""
import core
from core import load_case, safe_step, save_run, LAW_CHUNKS, ELEMENTS, CATEGORIES, OBJECT_TYPES
from common.schemas import (CaseWork, CaseInput, CaseResult, Statement, STOP_ROUTES, MAX_QUESTION_ROUNDS,
                            validate, final_status)

from steps import extract, triage, statements, events, ask, evidence, simple
from steps.write import step_write              # C(_judge) + D(_compose), 없으면 임시 버전
from steps.guard import check_injection         # 사용자 답의 조작 지시 검사
try:
    from steps.validate import step_validate    # D: ⑨ 검증. 파일이 아직 없으면 건너뜀
except ModuleNotFoundError as e:
    if e.name != "steps.validate":              # D 파일 안에서 다른 라이브러리가 없으면 그대로 알림
        raise
    step_validate = None

USE_SIMPLE = True   # 담당자 함수가 아직 없으면(NotImplementedError) 임시 단순 버전으로 대신 실행


def _with_fallback(module, name, simple_fn):
    """담당자 함수를 실행하고, 아직 미구현이면 임시 단순 버전을 쓴다.
    매번 module 에서 함수를 다시 꺼내므로, 담당자가 파일을 고치면 바로 반영된다."""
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

step_extract    = _with_fallback(extract, "step_extract", simple.simple_extract)          # B
step_triage     = _with_fallback(triage, "step_triage", simple.simple_triage)             # C
step_statements = _with_fallback(statements, "step_statements", simple.simple_statements) # C
step_events     = _with_fallback(events, "step_events", simple.simple_events)             # C
step_ask        = _with_fallback(ask, "step_ask", simple.simple_ask)                      # C
step_evidence   = _with_fallback(evidence, "step_evidence", simple.simple_evidence)       # D


def waiting_question(work: CaseWork):
    """사용자 답을 기다리는 질문(status="대기")이 있으면 돌려준다. 없으면 None."""
    return next((q for q in work.result.qa if q.status == "대기"), None)


def _start(case_id: str, answer_mode: str) -> CaseWork:
    """① 읽기 → ② 자료 읽기 → ③ 경로 → ④ 상황 정리 까지. notes["_stage"] 에 다음 할 일을 적는다."""
    try:
        case = load_case(case_id)
    except Exception as e:                                   # 입력부터 못 읽으면 실패로 저장
        result = CaseResult(case_id=case_id, member=core.MEMBER, status="실패",
                            errors=[f"load_case: {type(e).__name__}: {e}"])
        work = CaseWork(case=CaseInput(case_id=case_id), result=result, answer_mode=answer_mode)
        work.notes["_stage"] = "load_fail"
        return work

    work = CaseWork(case=case, result=CaseResult(case_id=case_id, member=core.MEMBER), answer_mode=answer_mode)
    ok = lambda name: work.result.step_status.get(name) == "성공"
    work.notes["_stage"] = "finish"

    work = safe_step(step_extract, work)                     # 필수
    if ok("step_extract"):
        work = safe_step(step_triage, work)                  # 필수
        if ok("step_triage") and work.result.route is None:  # 성공했는데 경로를 못 정함 = 분기 실패
            work.result.step_status["step_triage"] = "실패"
            work.result.errors.append("step_triage: route 미정")

    if ok("step_extract") and ok("step_triage"):
        if work.result.route in STOP_ROUTES:                 # 범위밖 · 입력보호 · 안전안내
            for name in ("step_statements", "step_events", "step_ask", "step_evidence"):
                work.result.step_status[name] = "건너뜀"
            work = safe_step(step_write, work)               # 안내 글만
        else:
            work = safe_step(step_statements, work)          # 필수
            if ok("step_statements"):
                work = safe_step(step_events, work)          # 선택
                work.notes["_stage"] = "ask"
    return work


def _ask_loop(work: CaseWork) -> CaseWork:
    """⑤ 질문 라운드 (라운드당 질문 1개). human 모드에서 답을 기다리는 질문이 생기면 거기서 멈춘다."""
    while work.question_round < MAX_QUESTION_ROUNDS:
        asked_before = len(work.result.qa)
        work = safe_step(step_ask, work)                     # 선택: 질문 1개 (+ scripted 면 답도)
        if work.result.step_status.get("step_ask") != "성공" or len(work.result.qa) == asked_before:
            break                                            # 물을 것이 없거나 실패 → 질문 끝
        if waiting_question(work):
            return work                                      # 사용자 답을 기다림 → answer_question 으로 이어감
        work.question_round += 1
        work = safe_step(step_events, work)                  # 답을 사실 · 요건에 반영 (다시 실행)
    work.notes["_stage"] = "evidence"
    return work


def _finish(work: CaseWork) -> CaseWork:
    """⑥ 근거 → ⑦⑧ 판정 · 결과 작성 → ⑨ 검증 → ⑩ 저장."""
    if work.notes.get("_stage") == "evidence":
        work = safe_step(step_evidence, work)                # 선택
        work = safe_step(step_write, work)                   # 필수
    if work.notes.get("_stage") != "load_fail":
        if step_validate is not None:
            work = safe_step(step_validate, work)            # D 검증: 찾은 문제를 result.checks 에 더함 (기록만)
        common = validate(work.result, LAW_CHUNKS, ELEMENTS, CATEGORIES, OBJECT_TYPES)   # 공통 검증 (기록만)
        work.result.checks = common + [c for c in work.result.checks if c not in common]  # D 검증 결과도 남김
        work.result.status = final_status(work.result)
    save_run(work)
    work.notes["_stage"] = "done"
    return work


def run_case(case_id: str, answer_mode: str = "scripted") -> CaseWork:
    """사례 하나를 정해진 순서로 처리하고 저장한다. 필수 단계가 실패하면 그 사례는 거기서 끝낸다.
    answer_mode="human" 이면 확인 질문에서 멈춘 채로 돌려준다 (waiting_question(work) 로 확인,
    answer_question(work, 답) 으로 이어서 실행). "scripted" 는 정답표의 준비된 답으로 끝까지 실행."""
    work = _start(case_id, answer_mode)
    if work.notes.get("_stage") == "ask":
        work = _ask_loop(work)
        if waiting_question(work):
            return work
    return _finish(work)


def answer_question(work: CaseWork, answer: str = None) -> CaseWork:
    """기다리던 질문에 사용자 답을 넣고 이어서 실행한다. 답이 비어 있거나 조작 지시가 섞여 있으면 '건너뜀'.
    답은 사용자 말이므로 kind="주장", 출처는 질문 번호(Q1 …)로 문장 목록에 더한다."""
    q = waiting_question(work)
    if q is None:
        return work
    text = (answer or "").strip()
    hits = check_injection({q.qa_id: text}) if text else []
    if hits:                                                 # 답 안에 판정 · 점수를 정하라는 지시 → 쓰지 않음
        work.notes.setdefault("답_조작시도", []).append({"qa_id": q.qa_id, "types": [h["type"] for h in hits]})
        text = ""
    if text:
        q.answer, q.status = text, "답함"
        work.result.statements.append(Statement(statement_id=f"S{len(work.result.statements) + 1}", text=text,
                                                kind="주장", speaker="P1", spans=[q.qa_id]))
    else:
        q.status = "건너뜀"
    work.question_round += 1
    work = safe_step(step_events, work)                      # 답을 사실 · 요건에 반영
    work = _ask_loop(work)
    if waiting_question(work):
        return work
    return _finish(work)


def run_all(case_ids, answer_mode: str = "scripted"):
    """여러 사례를 차례로 실행한다. 한 사례가 어떻게 끝나든 다음 사례로 넘어간다."""
    rows = []
    for cid in case_ids:
        try:
            w = run_case(cid, answer_mode)
            rows.append({"case_id": cid, "status": w.result.status, "route": w.result.route,
                         "errors": len(w.result.errors), "checks": len(w.result.checks),
                         "임시버전": sorted(set(w.notes.get("임시버전", [])))})
        except Exception as e:                               # 저장 중 오류 등 예상 밖의 문제
            rows.append({"case_id": cid, "status": "실패", "route": None, "errors": f"run_case: {e}"})
    for row in rows:
        print(row)
    return rows
