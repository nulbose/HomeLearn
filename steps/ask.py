# =====================================================================
# steps/ask.py — 담당 C · ⑤ 확인 질문 (AGENT-04 · NODE-05 · TOOL-05)
#
# [이 파일이 하는 일]
#   판정에 꼭 필요한데 아직 모르는 정보 하나를 골라 사용자에게 묻고, 답을 받아 둔다.
#
# [어떤 정보를 묻나]
#   필수(core) 요건의 needs(= 아직 사실이 없는 정보 키) 중 아직 묻지 않은 것.
#   그리고 '누가 · 어디서' 정보가 사용자 짐작뿐이면 어떻게 확인했는지 한 번 묻는다.
#   순서는 판단에 가장 큰 영향을 주는 빈칸부터 (PRIORITY: 누가 · 어디서 → 규칙 · 표지 · 승인 → 일부러였나 → 나머지).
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

# 필요한 정보 키 → 사용자에게 물을 질문 (요건표 v0.2 의 needs 58개와 이름이 한 글자도 다르면 안 된다)
# 질문 문장은 보람님 README_tables.md 4절 초안을 다듬은 것. 판정 대상이 사용자일 수도 있어서 한쪽을 탓하지 않게 썼다.
QUESTIONS = {  # 질문 표 시작
    # ── 협박 ──
    "threat_content": "상대방이 정확히 어떤 말이나 행동으로 해를 끼치겠다고 했나요?",  # 협박 내용
    "threat_received": "그 말을 직접 듣거나 받으셨나요? (직접 들음 / 문자 / 다른 사람을 통해 등)",  # 협박을 알게 된 경로
    "threat_intent": "상대방이 그 말을 한 뒤 실제로 무언가를 하려는 모습이 있었나요?",  # 협박 의도
    # ── 모욕 · 명예훼손 ──
    "insult_words": "상대방이 실제로 한 말을 그대로 적어 주실 수 있나요?",  # 모욕 표현
    "witnesses": "그 말을 할 때 주변에 다른 사람이 있었나요? 있었다면 몇 명쯤이었나요?",  # 모욕 공연성
    "target_identified": "그 말이나 글이 누구를 가리키는지 다른 사람도 알 수 있었나요? (이름 · 동 · 호수 등)",  # 대상 특정
    "post_content": "어떤 내용을 말하거나 올렸는지 그대로 적어 주실 수 있나요?",  # 드러낸 내용
    "post_place": "그 내용을 어디에 올렸거나 말했나요? (단체 채팅방 · 게시판 · 여러 사람 앞 등)",  # 드러낸 곳
    "fact_checked": "그 내용이 사실인지 확인된 적이 있나요?",  # 사실 여부
    "post_purpose": "그 글을 올린 이유나 함께 쓴 말이 있었나요?",  # 올린 목적
    # ── 재물손괴 ──
    "damaged_item": "어떤 물건이 망가졌나요?",  # 손괴된 물건
    "item_owner": "그 물건은 누구의 것인가요?",  # 물건 주인
    "damage_detail": "물건이 어떻게, 얼마나 망가졌나요?",  # 손괴 정도
    "damage_actor": "누가 그렇게 했는지 알 수 있는 자료가 있나요? (블랙박스 · CCTV · 목격자 등)",  # 손괴 행위자
    "damage_intent": "상대방이 일부러 그랬다고 볼 만한 상황이 있었나요?",  # 손괴 고의
    # ── 절도 ──
    "stolen_item": "없어진 물건이 무엇이고, 누구 것인가요?",  # 없어진 물건
    "box_features": "없어진 물건(택배 상자 등)을 알아볼 수 있는 특징이 있나요? (송장 · 받는 사람 이름 · 크기 · 색 등)",  # 물건 특징
    "item_place": "물건이 놓여 있던 곳이 정확히 어디인가요? (문 앞 · 택배 보관함 · 복도 · 계단 등)",  # 물건 위치 (절도 · 공용부분 적재 같이 씀)
    "taken_time": "물건이 언제 놓였고, 언제 없어진 걸 알았나요?",  # 없어진 때
    "theft_actor": "물건을 가져간 사람이 누구인지 알 수 있는 자료가 있나요? (CCTV · 목격자 등)",  # 절도 행위자
    "theft_intent": "잘못 알고 가져간 게 아니라고 볼 만한 정황이 있나요? (돌려 달라고 해도 안 줌 등)",  # 불법영득 의사
    # ── 폭행 ──
    "physical_act": "상대방이 몸에 어떤 행동을 했나요? (밀침 · 때림 · 붙잡음 등)",  # 신체 접촉
    "act_intent": "그 행동이 일부러 한 것으로 보였나요, 지나가다 부딪힌 것으로 보였나요?",  # 폭행 고의
    "injury_detail": "다친 곳이 있나요? 진료를 받았거나 다친 곳 사진이 있나요?",  # 상해
    # ── 주거침입 · 스토킹 ──
    "entry_place": "상대방이 정확히 어디까지 들어왔나요? (현관문 밖 · 현관 안 · 집 안 등)",  # 들어온 곳
    "leave_request": "나가 달라고 말했나요? 그 뒤 상대방은 어떻게 했나요?",  # 퇴거 요구
    "visit_acts": "상대방이 어떤 행동을 했나요? (찾아옴 · 문 앞에서 기다림 · 연락 · 물건 두기 등)",  # 스토킹 행위
    "repeat_count": "그런 일이 몇 번, 어느 기간 동안 있었나요?",  # 반복 횟수
    "fear_felt": "그 일로 불안하거나 무서움을 느끼셨나요?",  # 불안감
    # ── 생활방해 · 층간소음 · 인근소란 ──
    "harm_detail": "어떤 소리 · 냄새 · 연기 때문에 생활이 어떻게 불편했나요?",  # 생활 방해 내용
    "occur_times": "언제(날짜 · 시간), 얼마나 자주 있었나요? 적어 둔 기록이 있나요?",  # 발생 시간 · 횟수 (여러 묶음 같이 씀)
    "source_identified": "어느 집이나 누구에게서 나오는 것인지 확인되었나요? 어떻게 확인했나요?",  # 원인 확인 (여러 묶음 같이 씀)
    "loss_detail": "그 일로 치료비나 다른 손해가 생겼나요?",  # 손해
    "noise_type": "어떤 소리였나요? (뛰는 소리 · 가구 끄는 소리 · 음악 · 고성 등)",  # 소음 종류
    "noise_level": "소음을 측정한 적이 있나요? 있다면 측정값을 알려 주세요.",  # 소음 측정값
    "management_report": "관리사무소에 알렸나요? 관리사무소는 어떻게 했나요?",  # 관리사무소 신고 (소음 · 흡연)
    # ── 주차 · 소방차 전용구역 · 통행 방해 ──
    "parking_rule": "아파트 관리규약이나 공지에 그 주차에 관한 규칙이 있나요?",  # 규약상 주차 규칙
    "parking_location": "차가 정확히 어디에 세워져 있었나요?",  # 주차 위치
    "parking_time": "차가 그 자리에 얼마나 오래 세워져 있었나요?",  # 주차 시간
    "contact_tries": "차주나 관리사무소에 몇 번, 어떤 방법으로 연락해 보셨나요?",  # 연락 시도
    "firelane_mark": "그 자리에 소방차 전용구역 노면 표시나 안내판이 있었나요?",  # 소방차 전용구역 표시
    "parking_spot_marked": "차가 주차구획선 안에 세워져 있었나요?",  # 주차구획선 안 여부
    "block_intent": "일부러 막았다고 볼 만한 말이나 행동이 있었나요?",  # 통행 방해 고의
    "blocked_impact": "막혀서 어떤 일이 생겼나요? (출근 · 업무를 못 함 · 다른 차도 못 지나감 등)",  # 통행 방해 영향
    # ── 흡연 ──
    "smoke_place": "담배를 피운 곳은 어디인가요? (세대 안 발코니 · 화장실 / 복도 · 계단 · 엘리베이터 · 지하주차장 등)",  # 흡연 장소
    "no_smoking_sign": "그곳에 금연구역 안내표지가 있었나요?",  # 금연구역 표지
    # ── 복도 · 계단 ──
    "item_detail": "어떤 물건이 얼마나, 얼마 동안 놓여 있었나요? 지나가기 어려웠나요?",  # 적재 물건 (공용부분 적재 · 공용복도 방치 같이 씀)
    "fire_facility": "그곳이 비상계단이나 방화문 앞인가요?",  # 피난 · 방화 시설
    "removal_request": "치워 달라고 요청한 적이 있나요? 관리사무소 동의를 받은 물건인가요?",  # 치움 요청 · 동의
    "frequency": "물건이나 쓰레기를 얼마나 자주, 얼마나 오래 두었나요?",  # 방치 빈도
    # ── 엘리베이터: 반려동물 · 이사 ──
    "pet_place": "반려동물과 함께 있던 곳이 어디였나요? (엘리베이터 · 복도 · 계단 등)",  # 반려동물 장소
    "leash_status": "그때 반려동물에게 목줄이나 가슴줄을 했나요? 개를 안거나 줄을 짧게 잡고 있었나요?",  # 목줄 · 안전조치
    "pet_waste": "공용공간에 배설물이 생겼을 때 바로 치웠나요?",  # 배설물 처리
    "reservation_confirmed": "이사로 승강기를 쓰기 전에 관리사무소에 예약하고 승인을 받았나요?",  # 이사 승강기 예약 · 승인
    "protection_measures": "이사할 때 승강기에 보호재를 댔나요? 다른 주민에게 사용 시간이나 다른 승강기를 안내했나요?",  # 보호 조치 · 안내
    # ── 관리규약 위반 ──
    "house_rule": "아파트 관리규약이나 공지에 이 일에 관한 규칙이 있나요?",  # 규약 규칙
    "rule_violation": "어떤 행동이 그 규칙에 어긋난다고 보시나요?",  # 규칙 위반 행동
    "management_action": "관리사무소가 경고문이나 시정 요청 같은 조치를 했나요?",  # 관리사무소 조치
}


# 먼저 물을 정보 (판단에 가장 큰 영향을 주는 빈칸부터 — 11/17 팀 논의)
#   1순위 누가 · 어디서: 행동한 사람 · 원인이 특정되지 않으면 요건도 판정 대상도 정할 수 없다
#   2순위 규칙 · 표지 · 승인이 있었나: 있느냐 없느냐로 위반 여부가 갈린다
#   3순위 일부러였나: 고의는 필수 요건이지만 사람 · 규칙이 정해진 뒤에 의미가 있다
#   나머지는 요건표 순서대로
PRIORITY = {  # 정보 키 → 순위 (작을수록 먼저)
    "damage_actor": 1, "theft_actor": 1, "source_identified": 1, "target_identified": 1,  # 누가 · 어디서
    "parking_rule": 2, "house_rule": 2, "no_smoking_sign": 2, "firelane_mark": 2, "reservation_confirmed": 2,  # 규칙 · 표지 · 승인
    "damage_intent": 3, "theft_intent": 3, "act_intent": 3, "block_intent": 3, "threat_intent": 3,  # 일부러였나
}
VERIFY = {k for k, rank in PRIORITY.items() if rank == 1}  # 사용자 짐작뿐이면 '어떻게 확인했는지' 한 번 묻는 정보 (누가 · 어디서)


def _next_question(work: CaseWork) -> Optional[tuple[str, str]]:  # 함수: 물을 정보 고르기
    """물어볼 정보 하나를 고른다.
    후보: ① 필수(core) 요건의 needs 중 아직 사실에 없는 것
          ② '누가 · 어디서'(VERIFY) 정보인데 사실이 사용자 짐작뿐(미확인 · 질문 답 아님)인 것 — 어떻게 확인했는지 묻는다
    아직 묻지 않은 후보 중 PRIORITY 순위가 가장 높은 것 (같으면 사건 · 요건 순서).
    돌려주는 것: (정보 키, 요건 이름) 또는 물을 게 없으면 None"""
    asked = {qa.missing_field for qa in work.result.qa}  # 이미 물어본 정보 키들
    candidates = []  # (순위, 나온 순서, 정보 키, 요건 이름)
    for event in work.result.events:  # 사건 순서대로
        for requirement in event.requirements:  # 요건 순서대로 (요건표 순서)
            if not requirement.core:  # 필수 요건이 아니면
                continue  # 묻지 않는다
            label = core.ELEMENTS.get(requirement.req_id, {}).get("label", requirement.req_id)  # 요건 이름
            for key in core.ELEMENTS.get(requirement.req_id, {}).get("needs", requirement.needs):  # 이 요건이 필요로 하는 정보마다
                if key in asked:  # 이미 물었으면
                    continue  # 건너뛴다
                fact = event.facts.get(key)  # 이미 있는 사실
                missing = fact is None  # ① 아예 없음
                guess_only = (fact is not None and key in VERIFY and fact.status == "미확인"  # ② 누가 · 어디서가 짐작뿐
                              and not any(sp.startswith("Q") for sp in fact.spans))  # (질문 답으로 받은 건 다시 묻지 않음)
                if missing or guess_only:  # 후보면
                    candidates.append((PRIORITY.get(key, 9), len(candidates), key, label))  # 순위와 나온 순서를 함께 담는다
    if not candidates:  # 물을 게 없으면
        return None  # 끝
    _, _, key, label = min(candidates)  # 순위가 가장 높은 것 (같으면 먼저 나온 것)
    return key, label  # 이걸 묻는다 (하나만)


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
