# =====================================================================
# steps/test_c_v2.py - 담당 C · 2차 전 고침 점검 (모델 호출 없음)
#
# 1차 실험에서 찾은 문제를 고친 것이 동작하는지 본다.
#   S  statements: Qwen 이 문장 종류를 한자 · 영어로 쓴 것('主张' 등)을 받아 주기
#   J  judge: 이유 · 카드 칸이 null 이어도 받아 주기
#   U  값이 '확인되지 않음 · 모름'이면 관찰이 있어도 확인됨으로 올리지 않기 (events) · 질문 후보로 보기 (ask)
#   G  모델이 요건 묶음을 하나도 못 고르면 분류 코드의 묶음으로 채우기 · 일부라도 골랐으면 모델 선택 유지
#   P  events · statements · judge 프롬프트 글은 1차 그대로 (코드만 고침)
#   L  유도 질문 · 내용을 물어야 할 정보를 예/아니요로 묻는 질문은 검사에서 떨어뜨림
#   M  모의 사용자: 사실 카드를 본 모델이 질문 문장을 읽고 답함 · 기록(스위치 · 카드 버전 · 질문표로 넘어간 횟수 · 모의 사용자 몫 사용량)
#   K  질문 검사: 한국어가 아니면 다시 쓰게 함 (Qwen 이 질문에 영어 · 중국어를 섞은 일이 있음)
# 실행: python steps/test_c_v2.py
# =====================================================================

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import ValidationError

import core
from common.schemas import CaseInput, CaseResult, CaseWork, Event, Fact, Party, Requirement, Statement
from steps import ask, events, judge, statements
from steps.triage import not_korean, says_unknown, unknown_value

RESULTS = []


def check(code, title, expected, actual):
    ok = expected == actual
    RESULTS.append(ok)
    print(f"{'통과' if ok else '실패'}  {code}  {title}" + ("" if ok else f"\n      기대: {expected!r}\n      실제: {actual!r}"))


# ── S: 문장 종류 별칭 ───────────────────────────────────────────────
def item(kind):
    return statements._Item(source_id="TEXT-01", text="문장", kind=kind)

check("S1", "'主张' → 주장", "주장", item("主张").kind)
check("S2", "'观察' → 관찰", "관찰", item("观察").kind)
check("S3", "'感情' → 감정", "감정", item("感情").kind)
check("S4", "'推测' → 추정", "추정", item("推测").kind)
check("S5", "'Observation' (영어 · 대문자) → 관찰", "관찰", item("Observation").kind)
check("S6", "원래 값은 그대로", "주장", item("주장").kind)
try:
    item("其他")
    bad = "통과됨"
except ValidationError:
    bad = "형식 오류"
check("S7", "뜻을 모르는 값은 그대로 형식 오류 (다시 요청되게)", "형식 오류", bad)

# ── J: judge null 받아 주기 ─────────────────────────────────────────
v = judge._ReqVerdict(event_id="E1", req_id="DAMAGE-1", status="미확인", reason=None, card_ids=None)
check("J1", "요건 판단 reason null → 빈 글", "", v.reason)
check("J2", "요건 판단 card_ids null → 빈 목록", [], v.card_ids)
check("J3", "항목 단계 reason null → 빈 글", "", judge._Level(level=None, reason=None).reason)
check("J4", "정상 값은 그대로", "근거 있음", judge._Level(level=2, reason="근거 있음").reason)

# ── U: '모름' 값 ───────────────────────────────────────────────────
for code, value, expected in [("U1", "확인되지 않음", True), ("U2", "누가 했는지 알 수 없음", True), ("U3", "모름", True),
                              ("U4", "불명", True), ("U5", "", True), ("U6", None, True), ("U7", "unknown", True),
                              ("U8", "승강기 거울", False), ("U9", "옆집 남자", False), ("U10", "확인됨", False)]:
    check(code, f"says_unknown({value!r})", expected, says_unknown(value))

LONG_QUOTE = '"남의 일에 참견하지 말고 신경 끄고 사세요." (녹음 속 SPK_B의 말이며 SPK_B가 P2인지는 확인되지 않음)'
LONG_ACTOR = "CCTV에 모자 · 마스크 차림의 사람이 벽을 차는 모습이 찍혔으나 얼굴이 가려져 신원 확인 불가"
check("U14", "긴 설명 속 단서로 '누가'가 아닌 정보(욕설 내용)를 모름으로 만들지 않음", False, unknown_value("insult_words", LONG_QUOTE, {"damage_actor"}))
check("U15", "긴 설명이라도 '누가' 정보에 신원 확인 불가면 모름", True, unknown_value("damage_actor", LONG_ACTOR, {"damage_actor"}))
check("U16", "짧은 값 전체가 모름이면 어느 키든 모름", True, unknown_value("posted_time", "언제 붙었는지 알 수 없음", set()))

# ── events 를 가짜 모델로 돌리기 ────────────────────────────────────
REPLY = {}


def fake_call_llm(prompt, *args, schema=None, use="main", **kwargs):
    REPLY["prompt"] = prompt
    REPLY["use"], REPLY["kwargs"] = use, kwargs
    return REPLY["value"]


core.call_llm = fake_call_llm


def work_with_statements():
    r = CaseResult(case_id="TEST-02", member="jeongbin", route="행동평가",
                   parties=[Party(party_id="P1", role="나"), Party(party_id="P2", role="상대방")],
                   statements=[Statement(statement_id="S1", text="승강기 거울이 깨져 있다.", kind="관찰", speaker=None, spans=["IMG-01:0"]),
                               Statement(statement_id="S2", text="옆집 사람이 그런 것 같다.", kind="추정", speaker="P1", spans=["TEXT-01:0-10"])])
    return CaseWork(case=CaseInput(case_id="TEST-02", question="이거 신고할 수 있나요?"), result=r, answer_mode="scripted")


def ev(category, groups, facts=None):
    return {"category": category, "summary": "요약", "statement_ids": ["S1", "S2"], "element_groups": groups,
            "facts": facts or {}}


# G1~G3: Qwen 처럼 묶음을 하나도 못 고른 경우 → 분류 코드 묶음
REPLY["value"] = {"events": [ev("ELEV_DAMAGE", []), ev("OTHER", ["없는 묶음"])]}
w = events.step_events(work_with_statements())
e1, e2 = w.result.events
check("G1", "묶음 0개 → ELEV_DAMAGE 사건에 재물손괴 · 관리규약 위반 요건이 붙음",
      True, any(r.req_id.startswith("DAMAGE-") for r in e1.requirements) and len(e1.requirements) > 0)
check("G2", "OTHER 사건은 여전히 요건 없음", [], e2.requirements)
check("G3", "notes 에 출처 · 모델 원문 기록",
      [("분류 코드", []), ("없음", ["없는 묶음"])], [(g["source"], g["model_groups"]) for g in w.notes["events_groups"]])

# G4~G5: Claude 처럼 일부 사건에 묶음을 고른 경우 → 모델 선택 유지 (비운 사건은 비운 채로)
REPLY["value"] = {"events": [ev("ELEV_DAMAGE", ["재물 손괴"]), ev("ELEV_MOVE", [])]}
w = events.step_events(work_with_statements())
e1, e2 = w.result.events
check("G4", "모델이 고른 묶음(띄어쓰기 달라도) 사용", True, all(r.req_id.startswith("DAMAGE-") for r in e1.requirements) and e1.requirements != [])
check("G5", "모델이 일부러 비운 사건은 채우지 않음", [], e2.requirements)
check("G6", "출처 기록", ["모델", "없음"], [g["source"] for g in w.notes["events_groups"]])

# G7: 모델이 쓴 분류 원문 기록 (목록에 없는 코드 → OTHER 로 바뀐 것을 기록으로 알 수 있게)
REPLY["value"] = {"events": [ev(" PARK_DOUBLE", []), ev("ELEV_DAMAGE", [])]}
w = events.step_events(work_with_statements())
check("G7", "분류 원문 ' PARK_DOUBLE' 은 기록에 남고, 분류는 OTHER (이번 PR 은 기록만 · 고치지 않음)",
      [(" PARK_DOUBLE", "OTHER"), ("ELEV_DAMAGE", "ELEV_DAMAGE")],
      [(g["model_category"], g["category"]) for g in w.notes["events_groups"]])

# ST1~ST2: statements 가 출처를 하나도 못 찾으면 실패하되, 왜 버렸는지 오류 문장에 남긴다
from steps import statements as statements_step


def work_with_text():
    r = CaseResult(case_id="TEST-03", member="jeongbin", parties=[Party(party_id="P1", role="나")])
    return CaseWork(case=CaseInput(case_id="TEST-03", question="이거 진상인가요?"),
                    materials={"TEXT-01": "새벽에 전화가 와서 안 받았다."}, result=r, answer_mode="scripted")


REPLY["value"] = {"statements": [{"source_id": "TEXT-01", "quote": "새벽에 연락이 왔다", "text": "새벽에 연락이 왔다.", "kind": "주장", "speaker": "P1"}]}
w = work_with_text()
try:
    statements_step.step_statements(w)
    message = "실패 안 함"
except ValueError as error:
    message = str(error)
check("ST1", "오류 문장에 버린 이유(원문에 없는 인용)가 들어감", True, "1개 버림: TEXT-01 원문에 없는 인용: 새벽에 연락이 왔다" in message)
check("ST2", "실패해도 notes 에 버린 문장 기록", 1, len(w.notes.get("statements_unmatched", [])))

# U11~U13: 관찰이 있어도 값이 '모름'이면 미확인
REPLY["value"] = {"events": [ev("ELEV_DAMAGE", ["재물손괴"], facts={
    "damaged_item": {"value": "승강기 거울", "status": "확인됨", "statement_ids": ["S1"]},
    "damage_actor": {"value": "확인되지 않음", "status": "확인됨", "statement_ids": ["S1"]},
    "damage_intent": {"value": "알 수 없음", "status": "미확인", "statement_ids": ["S1", "S2"]}})]}
w = events.step_events(work_with_statements())
facts = w.result.events[0].facts
check("U11", "값이 있는 관찰 사실은 확인됨", "확인됨", facts["damaged_item"].status)
check("U12", "값이 '확인되지 않음'이면 관찰이 있어도 미확인", "미확인", facts["damage_actor"].status)
check("U13", "값이 '알 수 없음'도 미확인", "미확인", facts["damage_intent"].status)

# P: 프롬프트 글은 1차 그대로 (코드만 고침)
prompt = REPLY["prompt"]
check("P1", "events 프롬프트는 1차 그대로 (분류 코드는 이름만 · 한국어 줄 없음)", (True, False, False),
      ("분류 코드: " in prompt, "코드: 뜻" in prompt, "한국어로만" in prompt))
check("P2", "프롬프트 버전 그대로 (events_v3_3 · statements_v1_1 · judge_v4)", ("events_v3_3", "statements_v1_1", "judge_v4"),
      (w.notes["prompts"]["step_events"], statements.PROMPT_VERSION, judge.PROMPT_VERSION))

# ── ask: '모름' 값은 질문 후보 ──────────────────────────────────────
ask.ASK_MODE = "table"
ask_work = CaseWork(case=CaseInput(case_id="TEST-03", question="q"), answer_mode="scripted",
                    result=CaseResult(case_id="TEST-03", member="jeongbin", route="행동평가", events=[Event(
                        event_id="TEST-03-E1", category="ELEV_DAMAGE",
                        facts={"damage_actor": Fact(value="옆집 남자", status="확인됨", spans=["IMG-01:0"]),
                               "damage_intent": Fact(value="모름", status="미확인", spans=["IMG-01:0"])},
                        requirements=[Requirement(req_id="DAMAGE-3", core=True, needs=[])])]))
keys = [k for k, _ in ask._candidates(ask_work)]
check("A1", "사실 칸이 있어도 값이 '모름'·미확인이면 질문 후보 (damage_intent)", True, "damage_intent" in keys)
ask_work.result.events[0].facts["damage_intent"] = Fact(value="일부러 깨뜨림", status="미확인", spans=["TEXT-01:0-5"])
keys = [k for k, _ in ask._candidates(ask_work)]
check("A2", "값이 있는 미확인(VERIFY 아님)은 후보 아님 (기존 규칙 그대로)", False, "damage_intent" in keys)
ask_work.result.events[0].facts["damage_intent"] = Fact(value="모름", status="미확인", spans=["Q1"])
keys = [k for k, _ in ask._candidates(ask_work)]
check("A3", "질문 답(Q)으로 '모름'을 받은 건 다시 묻지 않음", False, "damage_intent" in keys)

# ── K: 한국어로만 ──────────────────────────────────────────────────
check("K1", "질문에 영어 소문자 낱말 → 한국어 아님", True, not_korean("상대방이 일부러 차를 막았다고 생각 yourselves, 아니면 실수였나요?"))
check("K2", "질문에 한자 → 한국어 아님", True, not_korean("另一辆车前面에 세웠나요?"))
check("K3", "CCTV · MP3 같은 대문자 약어는 괜찮음", False, not_korean("CCTV나 MP3 녹음 파일이 있나요?"))
check("K4", "질문 검사에서 '한국어 아님'으로 걸림 → 다시 쓰기 · 질문표로 대신",
      "한국어 아님", ask._question_problem("상대방이 일부러 막았다고 생각 yourselves?"))

# ── L: 질문 검사 (유도 · 예/아니요) ─────────────────────────────────
P = ask._question_problem
check("L1", "누가 했나를 '자료가 있나요?'로 물음 → 예/아니요 질문", True,
      P("누가 그렇게 했는지 알 수 있는 자료가 있나요?", "damage_actor").startswith("예/아니요"))
check("L2", "'일부러 ~보였나요?' → 유도 질문", True, P("상대방이 일부러 차를 밀어 놓았다고 보였나요?", "act_intent").startswith("유도"))
check("L3", "'~가 맞나요?' → 유도 질문", True, P("깨진 거울은 관리사무소 물건이 맞나요?", "item_owner").startswith("유도"))
check("L4", "열린 질문 · 둘 중 고르기 · 규칙 있나요 · '알려 주세요'는 통과", ["", "", "", "", ""],
      [P("누가 차를 밀어 놓았나요?", "damage_actor"), P("그때 상대방이 무슨 말을 했나요?", "act_intent"),
       P("그 행동이 일부러 한 것으로 보였나요, 지나가다 부딪힌 것으로 보였나요?", "act_intent"),
       P("아파트 관리규약에 이중주차 규칙이 있나요?", "parking_rule"), P("몇 번 연락했는지 알려 주시겠어요?", "contact_tries")])
check("L6", "내용을 물을 정보라도 둘 중 고르게 하면 통과 (1건 시험: item_owner 가 잘못 걸림)", "",
      P("거울과 층 버튼 덮개가 망가진 승강기는 아파트 공용시설인가요, 아니면 누군가 따로 소유한 것인가요?", "item_owner"))
check("L5", "ask 프롬프트: 한국어 줄 없음 · 유도 · 예/아니요 규칙 있음 · 버전 ask_v6_2",
      (False, True, True, "ask_v6_2"), ("한국어로만" in ask._COMMON, "답을 미리 정해 놓고" in ask._COMMON,
                                        "예/아니요로 끝나게" in ask._COMMON, ask.PROMPT_VERSION))

# ── M: 모의 사용자 ──────────────────────────────────────────────
import json, tempfile
card_file = Path(tempfile.mkdtemp()) / "fact_cards_test.json"
card_file.write_text(json.dumps({"card_version": "v0", "cases": {"TEST-03": [
    {"id": "TEST-03-F01", "text": "승강기 거울이 깨져 있었다", "status": "knows"},
    {"id": "TEST-03-F02", "text": "누가 깼는지는 모른다", "status": "unknown"}]}}, ensure_ascii=False), encoding="utf-8")
ask.SIM_USER, ask.SIM_CARDS = True, str(card_file)
ask._CARDS_CACHE.clear()


def sim_work(case_id="TEST-03"):
    return CaseWork(case=CaseInput(case_id=case_id, question="q"), answer_mode="scripted",
                    result=CaseResult(case_id=case_id, member="jeongbin", route="사건검토", events=[Event(
                        event_id=f"{case_id}-E1", category="ELEV_DAMAGE", facts={},
                        requirements=[Requirement(req_id="DAMAGE-3", core=True, needs=[])])]))


ask.ASK_MODE = "table"
REPLY["value"] = {"answer": "잘 모르겠어요.", "fact_ids": ["TEST-03-F02", "TEST-03-F99"], "partial_ids": ["TEST-03-F01"]}
w = ask.step_ask(sim_work())
rec = w.notes["ask"]
check("M1", "질문표 질문에도 모의 사용자가 답함 · 답 문장 추가", ("답함", "잘 모르겠어요.", "Q1"),
      (w.result.qa[0].status, w.result.qa[0].answer, w.result.statements[-1].spans[0]))
check("M2", "카드에 없는 사실 id 는 버리고 따로 기록 · 일부만 말한 사실은 partial_ids", (["TEST-03-F02"], ["TEST-03-F01"], ["TEST-03-F99"]),
      (rec["sim_answers"][0]["fact_ids"], rec["sim_answers"][0]["partial_ids"], rec["sim_answers"][0]["bad_ids"]))
check("M9", "예/아니요 질문엔 물은 것까지만 (예시 · partial_ids 규칙이 프롬프트에)", (True, True),
      ("네, CCTV 영상이 있어요." in REPLY["prompt"], "partial_ids" in REPLY["prompt"]))
check("M3", "모의 사용자에게는 카드 사실 · (모름) · 질문만 보임 (채점 정보 없음)", (True, True, False),
      ("승강기 거울이 깨져 있었다" in REPLY["prompt"], "누가 깼는지는 모른다 (모름)" in REPLY["prompt"], "info_key" in REPLY["prompt"]))
check("M4", "모의 사용자 모델 고정 (분석 모델 스위치와 무관 · use 없음)", ("main", "claude-sonnet-5-5"),
      (REPLY["use"], REPLY["kwargs"].get("model")))
check("M5", "기록: 스위치 · 카드 버전 · 프롬프트 버전 · 질문표로 넘어간 횟수", (True, "v0", "sim_user_v2", 0),
      (rec["sim_user"], rec["sim_cards"], rec["sim_prompt_version"], rec["table_fallbacks"]))
w = ask.step_ask(sim_work("NO-CARD"))
check("M6", "카드가 없는 사례 → 답 없이 건너뜀 · '카드 없음' 기록 (정답표 답으로 섞지 않음)", ("건너뜀", "카드 없음"),
      (w.result.qa[0].status, w.notes["ask"]["rounds"][0]["answer_status"]))
REPLY["value"] = {"answer": "", "fact_ids": []}
w = ask.step_ask(sim_work())
check("M7", "모의 사용자가 빈 답 → 건너뜀 · '모의 답 실패'", ("건너뜀", "모의 답 실패"),
      (w.result.qa[0].status, w.notes["ask"]["rounds"][0]["answer_status"]))
# 질문표로 넘어간 횟수: AI 질문이 두 번 다 검사에 걸리면 llm_fallback
ask.ASK_MODE, ask.EVAL_AI = "llm", True
REPLY["value"] = {"need_more": True, "missing_field": "damage_actor", "question": "누가 했는지 알 수 있는 자료가 있나요?"}
w = ask.step_ask(sim_work())
check("M8", "AI 질문이 검사에 두 번 걸려 질문표로 → table_fallbacks 1", ("llm_fallback", 1),
      (w.notes["ask"]["rounds"][0]["source"], w.notes["ask"]["table_fallbacks"]))
# 근거 없는 "네": 판단 질문에 카드 근거 없이 "네, 있어요" → unsupported_yes
ask.ASK_MODE, ask.EVAL_AI = "table", False
REPLY["value"] = {"answer": "네, 있어요.", "fact_ids": [], "partial_ids": []}
w = ask.step_ask(sim_work())
check("M11", "'네'인데 근거 사실 id 없음 → unsupported_yes 기록 · 합계", (True, 1),
      (w.notes["ask"]["sim_answers"][0]["unsupported_yes"], w.notes["ask"]["sim_unsupported_yes"]))
REPLY["value"] = {"answer": "네, 있어요.", "fact_ids": ["TEST-03-F02"], "partial_ids": []}
w = ask.step_ask(sim_work())
check("M12", "'네'의 근거가 (모름) 사실뿐이어도 근거 없음 · '잘 모르겠어요'는 해당 없음", True,
      w.notes["ask"]["sim_answers"][0]["unsupported_yes"])
REPLY["value"] = {"answer": "네, 깨져 있었어요.", "fact_ids": ["TEST-03-F01"], "partial_ids": []}
w = ask.step_ask(sim_work())
check("M13", "카드 사실로 '네' → 근거 있음 · 프롬프트에 판단 질문 규칙", (False, True),
      (w.notes["ask"]["sim_answers"][0]["unsupported_yes"], "판단을 묻는 질문" in REPLY["prompt"]))

# 모의 사용자 몫 사용량: 부르기 전후 차이를 따로 기록
ask.ASK_MODE, ask.EVAL_AI = "table", False
real_fake = core.call_llm


def counting_fake(prompt, *args, **kwargs):  # 실제 core.call_llm 처럼 사용량을 올리는 가짜
    core.USAGE["llm_calls"] += 1
    core.USAGE["input_tokens"] += 100
    core.USAGE["output_tokens"] += 20
    core.USAGE["tokens"] += 120
    return real_fake(prompt, *args, **kwargs)


core.call_llm = counting_fake
REPLY["value"] = {"answer": "네, 깨져 있었어요.", "fact_ids": ["TEST-03-F01"]}
w = ask.step_ask(sim_work())
w = ask.step_ask(w)
rec = w.notes["ask"]
check("M10", "모의 사용자 사용량: 질문마다 · 합계 (질문 2개 → 호출 2 · 토큰 240)",
      ({"llm_calls": 1, "tokens": 120, "input_tokens": 100, "output_tokens": 20, "retries": 0}, 2, 240),
      (rec["sim_answers"][0]["usage"], rec["sim_usage"]["llm_calls"], rec["sim_usage"]["tokens"]))
core.call_llm = real_fake
ask.ASK_MODE, ask.EVAL_AI, ask.SIM_USER = "table", False, False

# ── T: triage 경로 값 빈칸 (Qwen 3차 train PARK-02: ' 행동평가' 로 형식 실패) ──────────
from steps.triage import _TriageAnswer


def route_of(value):
    try:
        return _TriageAnswer(route=value, reason="이유").route
    except ValidationError:
        return "형식 오류"

check("T1", "앞 빈칸 ' 행동평가' → 행동평가", "행동평가", route_of(" 행동평가"))
check("T2", "뒤 줄바꿈 · 전각 빈칸도 지움", ("사건검토", "입력보호"), (route_of("사건검토\n"), route_of("\u3000입력보호 ")))
check("T3", "가운데 빈칸 '행동 평가'는 고치지 않음 → 형식 오류", "형식 오류", route_of("행동 평가"))
check("T4", "다섯 경로가 아닌 말 · 빈 값은 그대로 형식 오류", ("형식 오류", "형식 오류", "형식 오류"),
      (route_of("평가"), route_of("   "), route_of(None)))

print(f"\n전체: {sum(RESULTS)}/{len(RESULTS)} 통과, {len(RESULTS) - sum(RESULTS)}개 실패")
