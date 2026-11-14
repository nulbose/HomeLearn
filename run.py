"""실행 순서 (담당 A) — 사례 하나를 정해진 순서로 처리하고 저장한다.

가이드 v0.4 9번 셀을 저장소 구조에 맞게 옮긴 것.
바뀐 점: ① 단계 함수를 steps/ 파일에서 불러옴
         ② r = work.result 를 미리 잡아 두지 않고 매번 work.result 를 읽음
            (단계 안에서 result 객체를 새로 만들어도 상태를 놓치지 않게)
         ③ 담당자 함수가 아직 없으면 임시 단순 버전(steps/simple.py)으로 대신 실행 (USE_SIMPLE)
            → 담당자 파일을 고치지 않고도 처음부터 끝까지 돈다. 어떤 단계가 임시였는지는 notes["임시버전"]

노트북에서 쓰는 법:
    import core; core.MEMBER = "sieun"
    from run import run_case, run_all
    run_case("ELEV-02")
"""
import core
from core import load_case, safe_step, save_run, LAW_CHUNKS, ELEMENTS, CATEGORIES
from common.schemas import (CaseWork, CaseInput, CaseResult, STOP_ROUTES, MAX_QUESTION_ROUNDS,
                            validate, final_status)

from steps import extract, triage, statements, events, ask, evidence, simple
from steps.write import step_write              # C(_judge) + D(_compose), 없으면 임시 버전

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


def run_case(case_id: str, answer_mode: str = "scripted") -> CaseWork:
    """사례 하나를 정해진 순서로 처리하고 저장한다. 필수 단계가 실패하면 그 사례는 거기서 끝낸다."""
    try:
        case = load_case(case_id)
    except Exception as e:                                   # 입력부터 못 읽으면 실패로 저장
        result = CaseResult(case_id=case_id, member=core.MEMBER, status="실패",
                            errors=[f"load_case: {type(e).__name__}: {e}"])
        work = CaseWork(case=CaseInput(case_id=case_id), result=result, answer_mode=answer_mode)
        save_run(work)
        return work

    work = CaseWork(case=case, result=CaseResult(case_id=case_id, member=core.MEMBER), answer_mode=answer_mode)
    ok = lambda name: work.result.step_status.get(name) == "성공"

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
                for _ in range(MAX_QUESTION_ROUNDS):         # 질문 라운드 (라운드당 질문 1개)
                    asked_before = len(work.result.qa)
                    work = safe_step(step_ask, work)         # 선택: 질문 1개 + 답을 문장으로 추가
                    if not ok("step_ask") or len(work.result.qa) == asked_before:
                        break                                # 물을 것이 없거나 실패 → 질문 끝
                    work.question_round += 1
                    work = safe_step(step_events, work)      # 답을 사실 · 요건에 반영 (다시 실행)
                work = safe_step(step_evidence, work)        # 선택
                work = safe_step(step_write, work)           # 필수

    work.result.checks = validate(work.result, LAW_CHUNKS, ELEMENTS, CATEGORIES)  # 공통 검증 (기록만)
    work.result.status = final_status(work.result)
    save_run(work)
    return work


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
