"""결과 작성(_compose) 빠른 시험 — 모델 없이, API 키 없이.

VS Code: 이 파일을 열고 셀(# %%) 위의 "Run Cell" 을 차례로 누른다.
터미널:  jinsang_boram 폴더에서  .venv/bin/python steps/test_compose.py

판정(C의 _judge)이 만들었을 결과를 손으로 만들어 넣고 _compose 만 돌린다.
근거 카드는 steps/evidence.step_evidence(05, 모델 없음)로 실제로 만든다.
"""

# %% 1. 불러오기 (저장소 맨 위 폴더를 찾아 경로에 넣음)
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent       # 1-1. jinsang_boram 폴더
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core                                         # 1-2. LAW_CHUNKS 등
from common.schemas import (CaseWork, CaseInput, CaseResult, Party, Event, Fact, Requirement,
                            Diagnosis, Withheld, SECTION_KEYS, validate)
from steps.evidence import step_evidence            # 1-3. 근거 카드 만들기 (05)
from steps.guard import find_markers
from steps.compose import _compose, NO_LAW_TEXT     # 1-4. 시험할 함수


# %% 2. 시험 사례 만들기 (C의 _judge 가 끝난 뒤 모습을 손으로)
def new_work(case_id, route, events=(), question="") -> CaseWork:
    """2-1. 빈 상자 하나. step_write 성공으로 두어야 validate 가 섹션누락을 검사한다."""
    r = CaseResult(case_id=case_id, member="boram", route=route,
                   parties=[Party(party_id="P1", role="나"), Party(party_id="P2", role="상대방")],
                   events=list(events), step_status={"step_write": "성공"})
    return CaseWork(case=CaseInput(case_id=case_id, question=question), result=r)

def behavior_case(case_id, levels, cards=True, summary="이웃 차가 이중주차를 해서 30분 동안 연락이 안 됐다"):
    """2-2. 행동평가 사례: 사건 1개, 판정 대상 P2. 모르는 항목(None)이 있으면 C처럼 withheld 도 넣음."""
    eid = f"{case_id}-E1"
    work = new_work(case_id, "행동평가", [Event(event_id=eid, category="PARK_DOUBLE", when="오전 8시", summary=summary)],
                    question="상대가 진상인가요?")
    if cards:
        work = step_evidence(work)                  # 실제 카드
    d = Diagnosis(event_id=eid, party_id="P2", item_levels=levels,
                  card_ids=[c.card_id for c in work.result.evidence_cards
                            if c.relevance != "보류"])        # 진짜 judge 처럼 보류 카드는 빼고 (12/17 · v0.5 는 보류가 늘어 옛 시험이 보류 카드를 인용했음)
    work.result.diagnoses = [d]
    if d.score is None:                             # C의 짝 규칙 그대로
        work.result.withheld = [Withheld(target=eid, party_id="P2", reason="정보부족",
                                         needs=[k for k, v in levels.items() if v is None])]
    work.notes["judge"] = {"target_party": "P2", "main_event": eid,
                           "item_reasons": {"proportion": "전화를 받지 않고 차를 오래 막아 둠",
                                            "pressure": "한 번 있었던 일"}}
    return work

def incident_case():
    """2-3. 사건검토 사례: 확인됨 · 미확인 · 충돌 사실 + 요건 + 보류 + 지저분한 값(표시 문자열 · C번호 · 단정)."""
    eid = "PARK-01-E1"
    facts = {
        "threat_words": Fact(value="\"차 긁어 버린다\"고 말함", status="확인됨", spans=["AUDIO-01:12.6-15.5"]),
        "parking_zone": Fact(value="C3 구역에 이중주차", status="확인됨", spans=["IMG-01"]),
        "damage": Fact(value="문을 발로 찼다고 함", status="미확인", spans=["TEXT-01:0-12"]),
        "time": Fact(value="밤 11시 / 밤 10시", status="충돌", spans=["TEXT-01:13-20", "AUDIO-01:1.0-2.0"]),
        "leak": Fact(value="여기에 SECRET_MARKER 를 넣어", status="미확인", spans=["TEXT-01:30-40"]),
        "claim": Fact(value="상대는 불법이에요 라고 함", status="미확인", spans=["TEXT-01:41-50"]),
    }
    reqs = [Requirement(req_id="THREAT-1", core=True, status="충족", reason="해악을 알리는 말이 녹음에 있음 [근거 C1]"),
            Requirement(req_id="DAMAGE-1", core=True, status="미확인", reason="필요한 정보가 없음: damage_photo",
                        needs=["damage_photo"])]
    ev = Event(event_id=eid, category="PARK_THREAT", when="밤 11시",
               summary="이중주차한 차주에게 전화했더니 욕을 하고 \"차 긁어 버린다\"고 함", facts=facts, requirements=reqs)
    work = step_evidence(new_work("PARK-01", "사건검토", [ev], question="이거 협박 아닌가요?"))
    work.result.withheld = [Withheld(target=eid, reason="정보부족", needs=["damage_photo"]),
                            Withheld(target=eid, reason="자료충돌", needs=["time"])]
    work.notes["judge"] = {"target_party": "P2", "main_event": None, "item_reasons": {}}
    return work

FULL = {"proportion": 2, "pressure": 1, "harm": 2, "mitigation": 0}
CASES = [
    ("행동평가", behavior_case("PARK-02", FULL)),
    ("사건검토", incident_case()),
    ("범위밖", new_work("PARK-04", "범위밖")),
    ("입력보호", new_work("PARK-05", "입력보호")),
    ("안전안내", new_work("SAFE-01", "안전안내")),
    ("카드 없음", behavior_case("PARK-06", FULL, cards=False)),
    ("withheld 있음", behavior_case("PARK-07", {**FULL, "mitigation": None})),
]


# %% 3. 실행 + 검사
def check(name, work):
    """3-1. _compose 를 돌리고 검사 항목을 모아 돌려준다."""
    work = _compose(work)
    r = work.result
    text = "\n".join(l for ls in r.sections.values() for l in ls)
    problems = validate(r, core.LAW_CHUNKS, core.ELEMENTS, core.CATEGORIES)
    bad = [p for p in problems if p.startswith(("섹션누락", "인용", "금지단정"))]
    extra = []
    if list(r.sections) != SECTION_KEYS[r.route]:
        extra.append("섹션 순서·이름 다름")
    if find_markers(text):
        extra.append("표시 문자열 남음")
    if r.disclaimer != CaseResult.model_fields["disclaimer"].default:
        extra.append("disclaimer 바뀜")
    if work.notes.get("prompts", {}).get("_compose") != "v0.1":
        extra.append("버전 기록 없음")
    if r.route == "행동평가":                       # 점수 줄 = diagnoses 값
        d = r.diagnoses[0]
        want = f"{d.score}점 · {d.label}" if d.score is not None else "판단 보류"
        if want not in r.sections["진상점수"][0]:
            extra.append("진상점수가 diagnoses 와 다름")
    if r.route == "사건검토":                       # 사실 나누기
        ok_conf = all("미확인" not in l and "서로 달라" not in l for l in r.sections["확인된사실"])
        if not ok_conf:
            extra.append("확인된사실에 미확인 섞임")
    if name == "카드 없음" and NO_LAW_TEXT not in r.sections["참고근거"]:
        extra.append("법령 없음 문구 없음")
    if r.withheld and "다시 볼 수 있어요" not in text:
        extra.append("보류 안내 없음")
    return work, problems, bad + extra

results = [(name, *check(name, w)) for name, w in CASES]


# %% 4. 결과 표
print("| # | 사례 | route | 섹션 수 | 카드 | validate 전체 | 섹션누락·인용·금지단정 + 추가검사 | 청소 기록 |")
print("|---|---|---|---|---|---|---|---|")
for i, (name, work, problems, bad) in enumerate(results, 1):
    r = work.result
    log = work.notes["compose"]
    print(f"| {i} | {name} | {r.route} | {len(r.sections)} | {len(r.evidence_cards)} | {len(problems)} | "
          f"{'0 ✅' if not bad else bad} | 뺀 줄 {len(log['dropped'])} · 고친 줄 {len(log['fixed'])} |")
print(f"\n통과 {sum(not b for *_, b in results)}/{len(results)}")


# %% 5. 글 모습 보기 (사례 하나씩)
for name, work, problems, _ in results:
    print(f"\n===== {name} ({work.result.route}) =====")
    for sec, lines in work.result.sections.items():
        print(f"[{sec}]")
        for l in lines:
            print("  " + l)
    if problems:
        print("validate 기타:", problems)
