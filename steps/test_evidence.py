"""근거 찾기(step_evidence) 빠른 시험 — AI 없이, API 키 없이.

하는 일: 문제(사건 요약)와 정답(조문 번호)을 넣고, 정답 조문이 상위 3개 안에 들어오는지 채점한다.
         evidence.py를 고친 뒤 이 파일을 돌려서 결과가 나빠지지 않았는지 확인한다.

VS Code: 이 파일을 열고 셀(# %%) 위의 "Run Cell"을 차례로 누른다.
터미널:  jinsang_boram 폴더에서  .venv/bin/python steps/test_evidence.py
"""

# %% 1. 불러오기
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core                                         # 조문(LAW_CHUNKS)·요건표·분류표
from common.schemas import CaseWork, CaseInput, CaseResult, Event, validate
from steps.evidence import step_evidence            # 시험할 함수


# %% 2. 시험표
# 한 줄 = (사건 요약, [정답 조문 번호들])
# 정답 조문 중 하나라도 상위 3개 안에 들어오면 맞음
TESTS = [
    ("이중주차한 차주에게 전화했더니 욕을 하고 \"차 긁어 버린다\"고 함", ["형법-283-1", "형법-311"]),
    ("단지 채팅방에 남의 차 사진과 번호판을 올리며 \"개념 없는 차주\"라고 씀", ["정통망법-70-1", "형법-307-1"]),
    ("소방차 전용구역에 계속 주차함", ["소방기본법-21의2-2"]),
    ("윗집 발소리와 쿵쿵 소리가 밤 11시 넘어서 계속됨", ["공주법-20-1", "층간소음규칙-3", "층간소음규칙-별표-표"]),
    ("밤에 이웃이 큰 소리로 노래를 불러 시끄러움", ["경범죄법-3-1-21"]),
    ("아래층 베란다 흡연 연기가 우리 집으로 올라옴", ["공주법-20의2-1", "규약-서울준칙-93"]),
    ("아파트 지하주차장(금연구역)에서 담배를 피움", ["건강증진법-9-5", "건강증진법시행령-별표5-표-바-2"]),
    ("복도 계단에 자전거와 박스를 쌓아 둠", ["소방시설법-16-1", "규약-서울준칙-83-0-1"]),
    ("이웃이 화가 나서 현관문을 발로 차 찌그러뜨림", ["형법-366"]),
    # 11/17 추가 — 엘리베이터 · 복도 도난 (dev 사례와 다른 말투로 새로 씀)
    ("복도에 둔 택배를 누가 들고 감", ["형법-329"]),
    ("엘리베이터에 큰 개를 목줄 없이 태움", ["동물보호법-16-2-1", "동물보호법시행규칙-11"]),
    ("이삿짐 옮긴다고 엘리베이터를 오래 잡아 둠", ["규약-서울준칙-83-0-1", "규약-서울준칙-23-2"]),
    ("엘베 안에서 강아지가 오줌을 쌌는데 주인이 안 치우고 감", ["동물보호법-16-2-3", "동물보호법-101-4-6"]),
    # 11/17 회귀 시험 — 총괄 숨긴 시험에서 알려 준 '틀린 모양'으로 새로 쓴 문장 (숨긴 문장 그대로 아님)
    ("엘리베이터 안에서 담배를 피워 냄새가 가득함", ["건강증진법-9-5", "건강증진법시행령-별표5-표-바-2"]),
    ("옆집 반려견이 밤새 짖어서 말했더니 주인이 욕을 퍼부음", ["형법-311"]),
]
N_OLD = 9     # 앞 9개 = 처음 시험표, 뒤 = 6개 11/17 추가


# %% 3. 사례 하나에 시험표 사건 15개를 모두 넣고 step_evidence 실행
def make_work() -> CaseWork:
    """시험용 사례: 사건마다 요약만 넣음.
    분류(category)는 모두 'OTHER' (처음 만들 때 분류표가 비어 있어서, C 담당이 쓰는 기본값으로 둠)
    → 분류로 주는 분야 보너스 없이, 사건 요약만으로 찾는지 시험하게 됨"""
    events = [Event(event_id=f"TEST-E{i}", category="OTHER", summary=s) for i, (s, _) in enumerate(TESTS, 1)]
    return CaseWork(case=CaseInput(case_id="TEST"),
                    result=CaseResult(case_id="TEST", member="boram", route="사건검토", events=events))

work = step_evidence(make_work())
picked = work.notes["evidence"]   # 사건마다 고른 조문과 점수 {사건 번호: [(조문 번호, 점수)]}


# %% 4. 채점표: 사건마다 상위 3개와 O/X, 마지막에 맞은 개수
# 재현율@3 = 정답 조문이 상위 3개 안에 들어온 사건 수 ÷ 전체 사건 수
hits = []     # 사건마다 맞음(True) / 틀림(False)
print("| # | 사건 요약 | 상위 3개 (점수) | 맞음 |")
print("|---|---|---|---|")
for i, (summary, expected) in enumerate(TESTS, 1):
    top = picked.get(f"TEST-E{i}", [])
    ok = any(cid in expected for cid, _ in top)   # 정답 중 하나라도 상위 3개에 있으면 맞음
    hits.append(ok)
    top_txt = " · ".join(f"{cid} ({sc})" for cid, sc in top) or "(없음)"
    print(f"| {i} | {summary} | {top_txt} | {'O' if ok else 'X'} |")
print(f"\n재현율@3: 처음 {sum(hits[:N_OLD])}/{N_OLD} (목표 8 이상) · "
      f"추가 {sum(hits[N_OLD:])}/{len(TESTS) - N_OLD} · 전체 {sum(hits)}/{len(TESTS)}")


# %% 5. 인용 검사: 카드에 넣은 조문 원문이 진짜 조문과 똑같은지
# validate가 찾은 문제 중 "인용"으로 시작하는 것("인용존재"·"인용")이 0개여야 함
problems = validate(work.result, core.LAW_CHUNKS, core.ELEMENTS, core.CATEGORIES)
cite = [p for p in problems if p.startswith("인용")]
print(f"카드 {len(work.result.evidence_cards)}장 · 인용 문제 {len(cite)}개", cite[:5])


# %% 6. 그 밖의 확인
# same  : 같은 입력을 두 번 넣으면 같은 카드가 나오는지 (True여야 함)
# empty : 사건이 하나도 없어도 오류 없이 빈 카드 [] 인지
# no_law: 조문이 하나도 없어도 오류 없이 빈 카드 [] 인지
same = step_evidence(make_work()).result.evidence_cards == work.result.evidence_cards
empty = step_evidence(CaseWork(case=CaseInput(case_id="EMPTY"),
                               result=CaseResult(case_id="EMPTY", member="boram"))).result.evidence_cards
saved = core.LAW_CHUNKS.copy(); core.LAW_CHUNKS.clear()  # 조문을 잠깐 따로 보관하고 비움
no_law = step_evidence(make_work()).result.evidence_cards
core.LAW_CHUNKS.update(saved)  # 보관해 둔 조문을 다시 채움
print(f"결정적: {same} · 사건 없음 → {empty} · 조문 없음 → {no_law}")


# %% 7. 판례 시험 (v0.3, 11/24) — 판례가 조문 자리를 뺏지 않는지, 엉뚱한 사건에 붙지 않는지
# 문장은 주차·소음(train 분야)만, train 사례 글과 다른 말투로 새로 씀. 분류(category)도 실제처럼 넣음.
# 사건마다 사례를 따로 만들어 돌림 (다른 사건의 분야가 섞이지 않게)
NOISE_PREC = ("판례-서울북부지법-2022가합21884", "판례-대법원-2008다57975")   # 소음 · 수인한도 판례
PUBLIC_PREC = ("판례-대법원-2020도5813", "판례-대법원-2020도8336")             # 공연성 판례

def run_one(summary: str, category: str) -> list:
    """사건 하나만 넣고 돌려서 근거 카드 목록을 돌려준다."""
    w = CaseWork(case=CaseInput(case_id="P"),
                 result=CaseResult(case_id="P", member="boram", route="사건검토",
                                   events=[Event(event_id="P-E1", category=category, summary=summary)]))
    return step_evidence(w).result.evidence_cards

def laws(cards) -> list:
    """판례를 뺀 조문 카드 번호 (보류 제외)."""
    return [c.chunk_id for c in cards if c.authority != "판례" and c.relevance != "보류"]

def precs(cards) -> list:
    """판례 카드 번호."""
    return [c.chunk_id for c in cards if c.authority == "판례"]

# 한 줄 = (시험 이름, 사건 요약, 분류, 확인 함수)
PREC_TESTS = [
    ("① 협박 조문 남음 (주차)", "주차 문제로 말다툼하던 이웃이 \"차를 다 긁어 버리겠다\"고 함", "PARK_THREAT",
     lambda cs: "형법-283-1" in laws(cs)),
    ("① 협박 조문 남음 (소음)", "층간소음으로 항의했더니 윗집 사람이 \"가만두지 않겠다\"고 함", "DISPUTE_SPEECH",
     lambda cs: "형법-283-1" in laws(cs)),
    ("② 판례는 사건당 1장 이하", "윗집 발소리가 밤마다 계속되어 항의하자 욕을 하고 해코지하겠다고 함", "NOISE_FLOOR",
     lambda cs: len(precs(cs)) <= 1),
    ("③ 소음 판례가 주차에 안 붙음", "아파트 주차장에 이중주차한 차 때문에 아침에 차를 못 뺌", "PARK_DOUBLE",
     lambda cs: not any(p.startswith(NOISE_PREC) for p in precs(cs))),
    ("③ 소음 판례가 주차에 안 붙음 (연락)", "이중주차한 차주에게 전화했더니 금방 내려와 차를 빼 줌", "PARK_DOUBLE",
     lambda cs: not any(p.startswith(NOISE_PREC) for p in precs(cs))),
    ("④ 공연성 판례가 1:1 문자에 안 붙음", "이웃이 밤에 나에게만 문자로 욕을 보냄", "DISPUTE_SPEECH",
     lambda cs: not any(p.startswith(PUBLIC_PREC) for p in precs(cs))),
    ("④ 공연성 판례가 집 앞 협박에 안 붙음", "윗집 사람이 우리 집 현관 앞에 와서 욕하며 가만두지 않겠다고 함", "DISPUTE_SPEECH",
     lambda cs: not any(p.startswith(PUBLIC_PREC) for p in precs(cs))),
    ("⑤ 소방 조문이 그냥 이중주차에 안 붙음", "지하주차장에 이중주차해 놓고 연락을 안 받음", "PARK_DOUBLE",
     lambda cs: not any(c.chunk_id.startswith("소방기본법") for c in cs)),
]

prec_ok = []
print("\n| 판례 시험 | 조문 카드 | 판례 카드 | 통과 |")
print("|---|---|---|---|")
for name, summary, category, check in PREC_TESTS:
    cards = run_one(summary, category)
    ok = check(cards)
    prec_ok.append(ok)
    print(f"| {name} | {' · '.join(laws(cards)) or '(없음)'} | {' · '.join(precs(cards)) or '(없음)'} | {'O' if ok else 'X'} |")
# 판례 1장 이하는 위 시험표 15개 사건에서도 모두 확인
per_event = {}
for c in work.result.evidence_cards:
    if c.authority == "판례":
        per_event[c.event_id] = per_event.get(c.event_id, 0) + 1
table_ok = all(n <= 1 for n in per_event.values())

# ⑥ 사건 두 개짜리 사례: 소음 사건 + '공통' 분류(DISPUTE_SPEECH) 협박 사건
#    협박 사건이 사례 분야 '소음'을 빌려 층간소음 판례·조문을 받지 않는지, 협박 조문이 남는지 (v0.3)
mixed = CaseWork(case=CaseInput(case_id="M"), result=CaseResult(case_id="M", member="boram", route="사건검토", events=[
    Event(event_id="M-E1", category="NOISE_FLOOR", summary="윗집에서 밤마다 쿵쿵 소리가 나서 관리사무소에 알림"),
    Event(event_id="M-E2", category="DISPUTE_SPEECH", summary="윗집 사람이 문을 두드리며 또 신고하면 가만두지 않겠다고 하고 나는 녹음함"),
]))
e2 = [c for c in step_evidence(mixed).result.evidence_cards if c.event_id == "M-E2"]
mixed_ok = "형법-283-1" in laws(e2) and not any(p.startswith(NOISE_PREC) for p in precs(e2))
prec_ok.append(mixed_ok)
print(f"| ⑥ 공통 분류 협박이 소음 분야를 안 빌림 | {' · '.join(laws(e2)) or '(없음)'} | "
      f"{' · '.join(precs(e2)) or '(없음)'} | {'O' if mixed_ok else 'X'} |")
print(f"\n판례 시험: {sum(prec_ok)}/{len(prec_ok)} · 시험표 15개 사건 판례 1장 이하: {table_ok}")

# %% 8. 벡터 검색 스위치 시험 (v0.3-1, 11/25) — core.DENSE 값으로 켜고 끔, 기본 끔
import core as _core
import evidence as _ev
_had = hasattr(_core, "DENSE"); _old = getattr(_core, "DENSE", None)
switch_ok = []
for value, want in [(None, False), ("off", False), (" OFF ", False), ("numpy", True), ("chroma", True), ("이상한값", False)]:
    if value is None:
        if hasattr(_core, "DENSE"):
            delattr(_core, "DENSE")                                  # core 에 값이 없을 때 → USE_DENSE(False) 를 씀
    else:
        _core.DENSE = value
    got = _ev._dense_on()
    switch_ok.append(got == want)
    print(f"| 스위치 {value!r} | 기대 {'켬' if want else '끔'} | 실제 {'켬' if got else '끔'} | {'O' if got == want else 'X'} |")
if _had:
    _core.DENSE = _old                                               # 시험 전 값으로 되돌림
elif hasattr(_core, "DENSE"):
    delattr(_core, "DENSE")
print(f"\n스위치 시험: {sum(switch_ok)}/{len(switch_ok)}")

# %%
