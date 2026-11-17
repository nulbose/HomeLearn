"""근거 찾기(step_evidence) 빠른 시험 — 모델 없이, API 키 없이.

VS Code: 이 파일을 열고 셀(# %%) 위의 "Run Cell" 을 차례로 누른다.
터미널:  jinsang_boram 폴더에서  .venv/bin/python steps/test_evidence.py
"""

# %% 1. 불러오기 (저장소 맨 위 폴더를 찾아 경로에 넣음)
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent       # 1-1. jinsang_boram 폴더
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core                                         # 1-2. LAW_CHUNKS 등
from common.schemas import CaseWork, CaseInput, CaseResult, Event, validate
from steps.evidence import step_evidence            # 1-3. 시험할 함수


# %% 2. 시험표 (작업 지시 5-1) — 사건 요약 · 기대 조문 (하나 이상 상위 3개에 들어오면 맞음)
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
N_OLD = 9                                           # 2-1. 앞 9개 = 처음 시험표, 뒤 = 11/17 추가


# %% 3. 사례 하나에 사건 9개를 넣고 step_evidence 실행
def make_work() -> CaseWork:
    """시험용 CaseWork: 사건마다 요약만 넣음 (category 는 표가 비어 있어 C 가 쓰는 'OTHER')."""
    events = [Event(event_id=f"TEST-E{i}", category="OTHER", summary=s) for i, (s, _) in enumerate(TESTS, 1)]
    return CaseWork(case=CaseInput(case_id="TEST"),
                    result=CaseResult(case_id="TEST", member="boram", route="사건검토", events=events))

work = step_evidence(make_work())
picked = work.notes["evidence"]


# %% 4. 결과 표 (재현율@3)
hits = []                                           # 4-1. 사건마다 맞음(True)/틀림(False)
print("| # | 사건 요약 | 상위 3개 (점수) | 맞음 |")
print("|---|---|---|---|")
for i, (summary, expected) in enumerate(TESTS, 1):
    top = picked.get(f"TEST-E{i}", [])
    ok = any(cid in expected for cid, _ in top)
    hits.append(ok)
    top_txt = " · ".join(f"{cid} ({sc})" for cid, sc in top) or "(없음)"
    print(f"| {i} | {summary} | {top_txt} | {'O' if ok else 'X'} |")
print(f"\n재현율@3: 처음 {sum(hits[:N_OLD])}/{N_OLD} (목표 8 이상) · "
      f"추가 {sum(hits[N_OLD:])}/{len(TESTS) - N_OLD} · 전체 {sum(hits)}/{len(TESTS)}")


# %% 5. validate — "인용존재" · "인용" 문제가 0개여야 함
problems = validate(work.result, core.LAW_CHUNKS, core.ELEMENTS, core.CATEGORIES)
cite = [p for p in problems if p.startswith("인용")]
print(f"카드 {len(work.result.evidence_cards)}장 · 인용 문제 {len(cite)}개", cite[:5])


# %% 6. 그 밖의 확인: 같은 입력이면 같은 카드 · 빈 입력에서도 오류 없음
same = step_evidence(make_work()).result.evidence_cards == work.result.evidence_cards
empty = step_evidence(CaseWork(case=CaseInput(case_id="EMPTY"),
                               result=CaseResult(case_id="EMPTY", member="boram"))).result.evidence_cards
saved = core.LAW_CHUNKS.copy(); core.LAW_CHUNKS.clear()          # 조문이 비어 있을 때
no_law = step_evidence(make_work()).result.evidence_cards
core.LAW_CHUNKS.update(saved)
print(f"결정적: {same} · 사건 없음 → {empty} · 조문 없음 → {no_law}")
