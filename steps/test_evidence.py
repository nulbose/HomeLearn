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
    ("복도 계단에 자전거와 박스를 쌓아 둠", ["소방시설법-16-1", "규약-서울준칙-83-0-1-머리말", "규약-서울준칙-83-0-1-다-2"]),   # 12/17 새 판: 83-0-1 → 머리말 · 다목 2
    ("이웃이 화가 나서 현관문을 발로 차 찌그러뜨림", ["형법-366"]),
    # 11/17 추가 — 엘리베이터 · 복도 도난 (dev 사례와 다른 말투로 새로 씀)
    ("복도에 둔 택배를 누가 들고 감", ["형법-329"]),
    ("엘리베이터에 큰 개를 목줄 없이 태움", ["동물보호법-16-2-1", "동물보호법시행규칙-11"]),
    ("이삿짐 옮긴다고 엘리베이터를 오래 잡아 둠", ["규약-서울준칙-83-0-1-머리말", "규약-서울준칙-23-2"]),   # 12/17 새 판: 83-0-1 → 머리말 (요건표 v0.2.1 RULE-MOVE-1)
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

# %% 9. 새 근거 자료 연결 시험 (v0.4, 11/26) — 색인 글 · Chroma 대신 쓰기 · 판례 주제 표 (모델 · 벡터 없이)
import steps.evidence as EV
v4 = []                                                              # (시험 이름, 통과)

# 9-1. 색인 글: search_text 가 있으면 그것만, 없거나 끄면 옛 방식 (카드 글 text 는 상관없음)
row = {"chunk_id": "형법-283-1", "doc_id": "형법", "title": "협박", "section": "제283조 제1항", "text": "① 사람을 협박한 자는",
       "search_text": "형법 협박, 존속협박\n① 사람을 협박한 자는"}
old_row = {k: v for k, v in row.items() if k != "search_text"}
v4.append(("색인 글 = search_text", EV._doc_text(row) == row["search_text"]))
v4.append(("search_text 없는 옛 자료 = 옛 방식", EV._doc_text(old_row) == "형법 협박 제283조 제1항 ① 사람을 협박한 자는"))
EV.USE_SEARCH_TEXT = False
v4.append(("끄면 옛 방식 (청킹 비교용)", EV._doc_text(row) == EV._doc_text(old_row)))
EV.USE_SEARCH_TEXT = True
has_st = all(c.get("search_text") for c in core.LAW_CHUNKS.values())
NEW_DATA = has_st                                                    # 새 자료(216줄 · search_text 있음)인지. 옛 자료(181줄)면 새 자료 전용 확인은 건너뜀
v4.append((f"지금 자료 {len(core.LAW_CHUNKS)}줄: " + ("모두 search_text 있음" if NEW_DATA else "옛 자료 → 옛 방식으로 돎 (건너뜀)"),
           has_st or not any(c.get("search_text") for c in core.LAW_CHUNKS.values())))

# 9-2. Chroma 를 못 쓰면 오류 없이 None (→ numpy 로) · 같은 알림은 한 번만
chunks_now = list(core.LAW_CHUNKS.values())
_dir, _col = EV.CHROMA_DIR, EV._CHROMA["col"]
EV.CHROMA_DIR, EV._CHROMA["col"] = Path("/없는/폴더/chroma"), None
v4.append(("Chroma 폴더 · 프로그램 없음 → None", EV._chroma_ranks("윗집 발소리", chunks_now) is None))
class _FakeCol:                                                      # 개수가 자료와 다른 가짜 모음
    metadata = {}
    def count(self): return 1
EV._CHROMA["col"] = _FakeCol()
v4.append(("모음 개수 ≠ 자료 줄 수 → None", EV._chroma_collection(chunks_now) is None))
EV.CHROMA_DIR, EV._CHROMA["col"] = _dir, _col
_old_dense = getattr(core, "DENSE", None)
core.DENSE = "off"
v4.append(("끔이면 벡터 순위 안 구함", EV._dense_ranks("윗집 발소리", chunks_now) is None))
core.DENSE = _old_dense

# 9-3. 판례 주제 표: 표의 번호가 모두 자료에 있음 · 빠진 2016도12563 없음 · 고른 요지 줄만 · 조건대로
ids = list(core.LAW_CHUNKS)
v4.append(("표의 판례 번호가 모두 자료에 있음" + ("" if NEW_DATA else " (옛 자료라 건너뜀)"),
           not NEW_DATA or all(any(EV._has_prefix(i, [p]) for i in ids) for t in EV.PRECEDENT_TOPICS for p in t["prefixes"])))
v4.append(("2016도12563 줄 지움", not any("2016도12563" in p for t in EV.PRECEDENT_TOPICS for p in t["prefixes"])))
prec_ids = [i for i in ids if core.LAW_CHUNKS[i].get("authority") == "판례"]
in_table = [i for i in prec_ids if any(EV._has_prefix(i, t["prefixes"]) for t in EV.PRECEDENT_TOPICS)]
v4.append((f"판례 {len(prec_ids)}줄 중 표에 있는 줄 {len(in_table)}", len(in_table) > 0))
ok = EV._precedent_ok
v4.append(("보복 소음 스토킹: 스토킹 조문 있으면 붙음 · 없으면 안 붙음",
           ok("판례-대법원-2023도10313-2", "아래층이 천장을 두드림", "소음", ["스토킹처벌법-18-1"])
           and not ok("판례-대법원-2023도10313-2", "아래층이 천장을 두드림", "소음", ["공주법-20-1"])))
v4.append(("2020마7677: -4 는 붙고 -3(간접강제 절차)은 안 붙음",
           ok("판례-대법원-2020마7677-4", "항의 전화", "소음", ["민법-750-1"])
           and not ok("판례-대법원-2020마7677-3", "항의 전화", "소음", ["민법-750-1"])))
v4.append(("2019도13764: 주차 사건 재물손괴면 -2 만",
           ok("판례-대법원-2019도13764-2", "차를 못 빼게 막음", "주차", ["형법-366"])
           and not ok("판례-대법원-2019도13764-1", "차를 못 빼게 막음", "주차", ["형법-366"])
           and not ok("판례-대법원-2019도13764-2", "현관문을 찌그러뜨림", "소음", ["형법-366"])))
v4.append(("게시문 문서손괴: 게시 낱말 있을 때만",
           ok("판례-대법원-2014도13083-1", "엘리베이터 안내문을 뗌", "엘리베이터", ["형법-366"])
           and not ok("판례-대법원-2014도13083-1", "차를 긁음", "주차", ["형법-366"])))
v4.append(("육로: 2001도6903 · 2009도13376-2 는 붙고 -1(질문 모양)은 안 붙음",
           ok("판례-대법원-2001도6903-1", "통로를 막음", "주차", ["형법-185"])
           and ok("판례-대법원-2009도13376-2", "통로를 막음", "주차", ["형법-185"])
           and not ok("판례-대법원-2009도13376-1", "통로를 막음", "주차", ["형법-185"])))

print("\n| v0.4 시험 | 통과 |")
print("|---|---|")
for name, passed in v4:
    print(f"| {name} | {'O' if passed else 'X'} |")
print(f"\nv0.4 시험: {sum(p for _, p in v4)}/{len(v4)}")

# %% 10. 벡터 검색 실패 알림 시험 (v0.4-1, 11/26) — 못 쓸 때 한 번 알리고, 낱말 검색 결과는 그대로
# 실제 모델 · 색인을 쓰지 않고, 벡터 검색 함수(search_dense)를 가짜로 바꿔서 실패하는 척함
import contextlib, io, warnings
import common.laws.dense_search as DS
v41 = []                                                             # (시험 이름, 통과)
_real_search, _old_dense = DS.search_dense, getattr(core, "DENSE", None)

def _fake_no_package(query, k=10, **kw):                             # 10-1. 설치가 없는 척
    raise ImportError("No module named 'sentence_transformers'", name="sentence_transformers")

def _fake_no_index(query, k=10, **kw):                               # 10-2. 색인이 없는 척 (dense_search 가 하는 대로 경고 + None)
    warnings.warn("search_dense: 색인 없음 (index/) — build_index.py 를 먼저 돌리세요")
    return None

def _fake_broken(query, k=10, **kw):                                 # 10-3. 그 밖의 오류인 척
    raise RuntimeError("색인 파일이 깨짐")

def _said(fake, calls=2):
    """가짜 검색으로 _numpy_ranks 를 calls 번 불러서 (돌려준 값들, 찍힌 알림 줄들)"""
    DS.search_dense = fake
    for key in ("numpy-import", "numpy-error", "numpy-empty"):
        EV._WARNED.discard(key)                                      # 앞 시험의 '이미 알림' 표시 지움
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        got = [EV._numpy_ranks("윗집 발소리", chunks_now) for _ in range(calls)]
    return got, [l for l in buf.getvalue().splitlines() if l.startswith("[근거 찾기]")]

for name, fake, word in [("설치 없는 척", _fake_no_package, "프로그램 설치가 빠짐: ImportError (sentence_transformers)"),
                         ("색인 없는 척", _fake_no_index, "색인 없음"),
                         ("그 밖의 오류", _fake_broken, "오류: RuntimeError")]:
    got, said = _said(fake)
    v41.append((f"{name}: 두 번 불러도 알림은 한 번 · 낱말 검색만으로 찾는다고 알림",
                got == [None, None] and len(said) == 1 and "낱말 검색만으로" in said[0] and word in said[0]))

# 10-4. 사건 15개를 통째로 돌려도 알림은 한 번, 카드는 벡터 끔일 때와 같음
core.DENSE = "off"
cards_off = step_evidence(make_work()).result.evidence_cards
DS.search_dense = _fake_no_package
EV._WARNED.discard("numpy-import")
core.DENSE = "numpy"
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    cards_fail = step_evidence(make_work()).result.evidence_cards
n_said = sum(l.startswith("[근거 찾기] ⚠") for l in buf.getvalue().splitlines())
v41.append(("켬인데 벡터 실패: 사건 15개에 알림 한 번", n_said == 1))
v41.append(("켬인데 벡터 실패: 카드가 벡터 끔과 같음 (낱말 검색 결과 그대로)", cards_fail == cards_off))

# 10-5. 끔이면 알림 없음 (벡터 검색을 부르지도 않음)
EV._WARNED.discard("numpy-import")
core.DENSE = "off"
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    step_evidence(make_work())
v41.append(("끔이면 알림 없음", buf.getvalue() == ""))

DS.search_dense, core.DENSE = _real_search, _old_dense               # 시험 전으로 되돌림
for key in ("numpy-import", "numpy-error", "numpy-empty"):
    EV._WARNED.discard(key)
print("\n| v0.4-1 시험 | 통과 |")
print("|---|---|")
for name, passed in v41:
    print(f"| {name} | {'O' if passed else 'X'} |")
print(f"\nv0.4-1 시험: {sum(p for _, p in v41)}/{len(v41)}")

# %%
