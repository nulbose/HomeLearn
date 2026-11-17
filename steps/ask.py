# =====================================================================
# steps/ask.py — 담당 C · ⑤ 확인 질문 (AGENT-04 · NODE-05 · TOOL-05)
#
# [이 파일이 하는 일]
#   판정에 꼭 필요한데 아직 모르는 정보 하나를 골라 사용자에게 묻고, 답을 받아 둔다.
#
# [어떤 정보를 묻나]
#   필수(core) 요건의 needs(= 아직 사실이 없는 정보 키) 중에서
#   아직 사실에도 없고, 아직 물어보지도 않은 것을 사건 · 요건 순서대로 찾아 첫 번째 하나.
#
# [한 번에 하나만 묻는 이유]
#   한 번 불릴 때 질문은 최대 1개다. 반복(최대 2라운드)은 A의 run_case 가 한다:
#     step_ask → (질문이 생겼으면) step_events 다시 → step_ask → … (최대 2번)
#   물을 게 없으면 아무것도 안 하고 돌려주고, run_case 는 그걸 보고 반복을 끝낸다.
#
# [답은 어디서 오나]
#   answer_mode == "scripted": 평가 실행. 사람에게 묻지 않고 정답표의 scripted_answers 에서 꺼낸다.
#   answer_mode == "human":    화면 실행. 여기서 답을 받지 않는다. 질문만 "대기" 상태로 남기고 바로 돌려준다.
#                              run.py 가 "대기" 질문을 보고 멈추고, 사용자가 화면에서 답하면
#                              A의 answer_question() 이 답 넣기 · 답 문장 추가 · 건너뜀 처리를 한다.
#   답이 없으면 질문 상태는 '건너뜀'이고, 그 정보는 끝까지 미확인 → judge.py 가 보류로 남긴다.
#
# [코드로 만드는 이유]
#   고르기와 질문 글 모두 코드라서 같은 상황이면 항상 같은 질문이 나간다 (모델 호출 0번).
#   답 안에 조작 지시가 섞여 있으면 그 답은 쓰지 않는다 (워크플로우 NODE-13 '입력 검사').
#
# [채우는 칸] result.qa (질문 1개), 답이 있으면 result.statements 에 답 문장 1개
#   답 문장은 kind="주장", speaker="P1", spans=["Q번호"] — 사용자가 말한 것이므로 주장이다.
# =====================================================================

from typing import Optional  # 타입 표시용

import core  # A의 공통 도구 (저장소 맨 위 core.py): call_llm · load_gold · ELEMENTS · CATEGORIES
from common.schemas import QA, CaseWork, Statement  # 팀 공통 스키마
from steps.triage import find_injection  # 답에 조작 지시가 섞였는지 검사 (C 공통 도우미)

# 필요한 정보 키 → 사용자에게 물을 질문 (elements.json 의 needs 이름과 맞춘다)
QUESTIONS = {  # 질문 표 시작
    "threat_content": "상대방이 정확히 어떤 말이나 행동으로 해를 끼치겠다고 했나요?",  # 협박 내용
    "threat_received": "그 말을 직접 듣거나 받으셨나요? (직접 들음 / 문자 / 다른 사람을 통해 등)",  # 협박을 알게 된 경로
    "threat_intent": "상대방이 그 말을 한 뒤 실제로 무언가를 하려는 모습이 있었나요?",  # 협박 의도
    "damaged_item": "어떤 물건이 망가졌나요?",  # 손괴된 물건
    "item_owner": "그 물건은 누구의 것인가요?",  # 물건 주인
    "damage_detail": "물건이 어떻게, 얼마나 망가졌나요?",  # 손괴 정도
    "damage_intent": "상대방이 일부러 그랬다고 볼 만한 상황이 있었나요?",  # 손괴 고의
    "witnesses": "그 말을 할 때 주변에 다른 사람이 있었나요? 있었다면 몇 명쯤이었나요?",  # 모욕 공연성
    "insult_words": "상대방이 실제로 한 말을 그대로 적어 주실 수 있나요?",  # 모욕 표현
    "parking_rule": "아파트 관리규약이나 공지에 그 주차에 관한 규칙이 있나요?",  # 규약상 주차 규칙
    "parking_location": "차가 정확히 어디에 세워져 있었나요?",  # 주차 위치
    "parking_time": "차가 그 자리에 얼마나 오래 세워져 있었나요?",  # 주차 시간
    "contact_tries": "차주나 관리사무소에 몇 번, 어떤 방법으로 연락해 보셨나요?",  # 연락 시도
}


def _next_question(work: CaseWork) -> Optional[tuple[str, str]]:  # 함수: 물을 정보 고르기
    """물어볼 정보 하나를 고른다: 필수(core) 요건의 needs 중 아직 사실에 없고 아직 묻지 않은 것.
    돌려주는 것: (정보 키, 요건 이름) 또는 물을 게 없으면 None"""
    asked = {qa.missing_field for qa in work.result.qa}  # 이미 물어본 정보 키들
    for event in work.result.events:  # 사건 순서대로
        for requirement in event.requirements:  # 요건 순서대로 (요건표 순서)
            if not requirement.core:  # 필수 요건이 아니면
                continue  # 묻지 않는다
            for key in requirement.needs:  # 이 요건에 아직 없는 정보마다
                if key not in event.facts and key not in asked:  # 사실에도 없고 아직 안 물었으면
                    label = core.ELEMENTS.get(requirement.req_id, {}).get("label", requirement.req_id)  # 요건 이름
                    return key, label  # 이걸 묻는다 (하나만)
    return None  # 물을 게 없다


def _get_answer(work: CaseWork, key: str, question: str) -> Optional[str]:  # 함수: 답 받기 (scripted 전용)
    """평가 실행(scripted)에서 정답표의 준비된 답을 꺼낸다. human 모드는 step_ask 에서 먼저 돌려주므로 여기 오지 않는다."""
    if work.answer_mode == "scripted":  # 평가 실행이면 사람에게 묻지 않고
        answers = core.load_gold(work.case.case_id).get("scripted_answers", {})  # 정답표의 준비된 답들 중
        return answers.get(key)  # 이 정보 키의 답을 꺼낸다 (없으면 None)
    return None  # 그 밖의 모드에서는 답이 없다 (input() 은 쓰지 않는다)


def step_ask(work: CaseWork) -> CaseWork:  # 단계 함수 ⑤ (이름·입출력 고정)
    """확인 질문을 최대 1개 만든다. scripted 는 준비된 답까지 넣고, human 은 질문만 '대기'로 남긴다.
    받는 것: result.events · result.qa
    돌려주는 것: qa 1개 (+ 답이 있으면 답 문장 1개) 가 추가된 work. 물을 게 없으면 그대로."""
    picked = _next_question(work)  # 물을 정보를 고른다
    if picked is None:  # 물을 게 없으면
        return work  # 아무것도 안 하고 돌려준다 → A의 run_case 가 질문 반복을 끝낸다
    key, label = picked  # 정보 키와 요건 이름

    question = QUESTIONS.get(key) or f"'{label}'을(를) 판단하려면 정보가 더 필요합니다. 관련 내용을 알려 주실 수 있나요?"  # 질문 글
    qa_id = f"Q{len(work.result.qa) + 1}"  # 질문 번호 (Q1, Q2 …)

    if work.answer_mode == "human":  # 화면 실행이면 여기서 답을 받지 않는다 (A 요청)
        work.result.qa.append(QA(  # 질문만 남긴다
            qa_id=qa_id,  # 질문 번호
            missing_field=key,  # 어떤 정보를 묻는지
            question=question,  # 질문 글
            answer=None,  # 답은 아직 없음
            status="대기",  # 대기 → run.py 가 보고 멈춘다
        ))
        return work  # 답 넣기 · 답 문장 추가 · 건너뜀 처리는 run.py 의 answer_question() 이 한다

    answer = _get_answer(work, key, question)  # 평가 실행(scripted): 정답표의 준비된 답을 꺼낸다

    if answer and find_injection(answer):  # 답 안에 조작 지시가 섞여 있으면 (NODE-13 입력 검사)
        work.notes.setdefault("ask_blocked", []).append(qa_id)  # 막았다는 기록을 남기고
        answer = None  # 답을 쓰지 않는다

    qa = QA(  # 공통 스키마의 질문 모양
        qa_id=qa_id,  # 번호
        missing_field=key,  # 어떤 정보를 물었는지
        question=question,  # 질문 글
        answer=answer,  # 답 (없으면 None)
        status="답함" if answer else "건너뜀",  # 답이 있으면 답함, 없으면 건너뜀
    )
    new_statement = None  # 답 문장 (답이 있을 때만 만듦)
    if answer:  # 답이 있으면
        new_statement = Statement(  # 공통 스키마의 문장 모양으로
            statement_id=f"S{len(work.result.statements) + 1}",  # 이어지는 문장 번호
            text=answer,  # 답 내용
            kind="주장",  # 사용자가 말한 것이므로 주장 (가이드 4.6)
            speaker="P1",  # 말한 사람은 사용자
            spans=[qa_id],  # 출처는 질문 번호
        )

    work.result.qa.append(qa)  # 질문을 넣고
    if new_statement:  # 답 문장이 있으면
        work.result.statements.append(new_statement)  # 문장도 넣는다
    return work  # 상자를 돌려준다 → A가 이어서 step_events 를 다시 불러 답을 사실에 반영한다
