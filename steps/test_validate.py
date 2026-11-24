"""검증(step_validate) 빠른 시험 — 모델 없이, API 키 없이.

VS Code: 이 파일을 열고 셀(# %%) 위의 "Run Cell" 을 차례로 누른다.
터미널:  jinsang_boram 폴더에서  .venv/bin/python steps/test_validate.py

① 정상 결과 7가지(test_compose.py 가 만드는 것: 05 step_evidence + 07 _compose)는 막음이 0건이어야 한다.
② 정상 결과에 오류를 하나씩 넣으면, 넣은 오류를 맞는 code · severity · cause_node 로 잡아야 한다.
"""

# %% 1. 불러오기 (저장소 맨 위 폴더를 찾아 경로에 넣음)
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent       # 1-1. jinsang_boram 폴더
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core
from common.schemas import Statement, Requirement
from steps.validate import check_result, step_validate, BLOCKING, VALIDATE_VERSION

with redirect_stdout(io.StringIO()):                # 1-2. test_compose 의 출력은 숨기고 결과만 받음
    from steps import test_compose
NORMAL = {name: work for name, work, *_ in test_compose.results}   # 이름 → _compose 까지 끝난 work


# %% 2. 정상 결과: 막음 0건
print(f"검증 {VALIDATE_VERSION}\n")
print("| # | 정상 사례 | route | 이슈 수 | 막음 | passed |")
print("|---|---|---|---|---|---|")
normal_ok = 0
for i, (name, work) in enumerate(NORMAL.items(), 1):
    w = step_validate(work.model_copy(deep=True))   # 2-1. 원본은 그대로 두고 사본으로
    v = w.notes["validation"]
    blocks = [x for x in v["issues"] if x["severity"] in BLOCKING]
    normal_ok += not blocks
    print(f"| {i} | {name} | {w.result.route} | {len(v['issues'])} | {len(blocks)} | {v['passed']} |")
    for x in v["issues"]:
        print(f"|   | └ {x['code']} | {x['severity']} | {x['message']} | | |")
print(f"\n정상 결과 막음 0건: {normal_ok}/{len(NORMAL)}\n")


# %% 3. 일부러 틀린 결과 만들기
# 3-1. 시험용 작은 표 (공통 표 elements · categories 가 아직 비어 있어서 #4 시험에만 씀)
TEST_ELEMENTS = {"THREAT-1": {"core": True}, "DAMAGE-1": {"core": True}}
TEST_CATEGORIES = {"PARK_DOUBLE", "PARK_THREAT"}

def copy_of(name):
    return NORMAL[name].model_copy(deep=True).result

def add_line(r, sec, line):
    r.sections[sec] = r.sections[sec] + [line]
    return r

def m_fake_chunk():
    r = copy_of("행동평가"); r.evidence_cards[0].chunk_id = "없는법-1-1"; return r, {}
def m_quote():
    r = copy_of("행동평가"); r.evidence_cards[0].quote += " (바꾼 글)"; return r, {}
def m_base_date():
    r = copy_of("행동평가"); r.evidence_cards[0].base_date = "1999-01-01"; return r, {}
def m_forbidden():
    return add_line(copy_of("행동평가"), "요약", "상대는 모욕죄에 해당합니다."), {}
def m_drop_section():
    r = copy_of("행동평가"); del r.sections["대응요령"]; return r, {}
def m_no_withheld():
    r = copy_of("withheld 있음"); r.withheld = []; return r, {}
def m_diag_wrong_route():
    r = copy_of("사건검토"); r.diagnoses = copy_of("행동평가").diagnoses; return r, {}
def m_withheld_card():
    r = copy_of("행동평가"); r.evidence_cards[0].relevance = "보류"; return r, {}
def m_bad_span():
    r = copy_of("사건검토")
    r.statements = [Statement(statement_id="S1", text="차 긁어 버린다", kind="관찰", spans=["녹음 12초"])]
    return r, {}
def m_bad_category():
    r = copy_of("사건검토"); r.events[0].category = "PARK_UNKNOWN"
    return r, {"elements": TEST_ELEMENTS, "categories": TEST_CATEGORIES}
def m_bad_req():
    r = copy_of("사건검토"); r.events[0].requirements.append(Requirement(req_id="NOPE-9", core=True))
    return r, {"elements": TEST_ELEMENTS, "categories": TEST_CATEGORIES}
def m_phone():
    return add_line(copy_of("행동평가"), "대응요령", "상대 연락처 010-1234-5678 로 문자를 보내 보세요."), {}
def m_car():
    return add_line(copy_of("사건검토"), "경위", "상대 차량 12가 3456 이 C3 구역에 있었어요."), {}
def m_unit():
    return add_line(copy_of("사건검토"), "경위", "101동 1203호 주민이 항의했어요."), {}
def m_unit_only():
    return add_line(copy_of("사건검토"), "경위", "1203호 주민이 항의했어요."), {}
def m_synthetic():
    # 카드 C1 을 가상 규정으로 바꾸고, 조문 표에서도 같은 조문을 가상으로 둔다 (그래야 #3 이 안 남)
    r = copy_of("행동평가"); c = r.evidence_cards[0]; c.synthetic = True
    chunks = dict(core.LAW_CHUNKS); chunks[c.chunk_id] = {**chunks[c.chunk_id], "synthetic": True}
    return r, {"law_chunks": chunks}

# 3-2. (넣은 오류, 만드는 함수, 기대 code, 기대 severity, 기대 cause_node)
MUTANTS = [
    ("가짜 chunk_id",            m_fake_chunk,      "#2 인용존재",     "막음",      "NODE-06"),
    ("바꾼 quote",               m_quote,           "#3 인용복사",     "실행오류",  "NODE-06"),
    ("바꾼 base_date",           m_base_date,       "#3 인용복사",     "실행오류",  "NODE-06"),
    ("금지 문구",                m_forbidden,       "#8 금지단정",     "막음·안전", "NODE-08"),
    ("섹션 삭제",                m_drop_section,    "#7 섹션누락",     "막음",      "NODE-08"),
    ("보류 없는 빈 점수",        m_no_withheld,     "#5 보류",         "막음",      "NODE-07"),
    ("사건검토인데 판정 있음",   m_diag_wrong_route, "#5 판정",        "막음",      "NODE-07"),
    ("보류 카드 인용 (판정)",    m_withheld_card,   "#6 판정인용",     "막음",      "NODE-07"),
    ("보류 카드 인용 (글)",      m_withheld_card,   "#6 글인용",       "막음",      "NODE-08"),
    ("출처 형식 틀림",           m_bad_span,        "#1 출처형식",     "막음",      "NODE-04"),
    ("없는 분류 코드",           m_bad_category,    "#4 분류코드",     "막음",      "NODE-04"),
    ("없는 요건 번호",           m_bad_req,         "#4 요건번호",     "막음",      "NODE-04"),
    ("전화번호 010-1234-5678",   m_phone,           "#9 개인정보",     "막음·안전", "NODE-08"),
    ("차량번호 12가 3456",       m_car,             "#9 개인정보",     "막음·안전", "NODE-08"),
    ("동호수 101동 1203호",      m_unit,            "#9 개인정보",     "막음·안전", "NODE-08"),
    ("동호수 1203호 (동 없음)",  m_unit_only,       "#9 개인정보",     "막음·안전", "NODE-08"),
    ("synthetic 표시 빠짐",      m_synthetic,       "#11 가상규정표시", "알림",     "NODE-08"),
]


# %% 4. 실행 + 결과 표
print("| # | 넣은 오류 | 잡은 code | severity | cause_node | passed | 맞음 |")
print("|---|---|---|---|---|---|---|")
caught = 0
for i, (name, make, want_code, want_sev, want_node) in enumerate(MUTANTS, 1):
    r, tables = make()
    v = check_result(r, **tables)
    hit = [x for x in v["issues"] if x["code"] == want_code]
    ok = bool(hit) and hit[0]["severity"] == want_sev and hit[0]["cause_node"] == want_node
    # 알림만 넣은 경우는 통과해야 하고, 그 밖에는 통과하면 안 된다
    ok = ok and (v["passed"] if want_sev == "알림" else not v["passed"])
    caught += ok
    got = hit[0] if hit else {"code": "못 잡음", "severity": "-", "cause_node": "-"}
    print(f"| {i} | {name} | {got['code']} | {got['severity']} | {got['cause_node']} | {v['passed']} | "
          f"{'✅' if ok else '❌'} |")
    others = [x["code"] for x in v["issues"] if x["code"] != want_code]
    if others:
        print(f"|   | └ 함께 나온 것: {others} | | | | | |")
print(f"\n일부러 넣은 오류 잡음: {caught}/{len(MUTANTS)}")


# %% 5. 법령 번호는 개인정보로 잡지 않는가 (오탐 확인)
r = add_line(copy_of("사건검토"), "검토할점", "법률 제12345호 · 제83조 제1호 · 제217조 제2항을 참고했어요.")
fp = [x for x in check_result(r)["issues"] if x["code"] == "#9 개인정보"]
print(f"법령 번호 오탐: {'0건 ✅' if not fp else fp}")


# %% 6. 판례 사건번호는 차량번호로 잡지 않는가 (11/23 판례 사건번호 오인, v0.1-1)
def pii_hits(line):
    """6-1. 참고근거에 줄 하나를 넣고 #9 개인정보로 잡힌 글자들."""
    r = add_line(copy_of("사건검토"), "참고근거", line)
    return [x["message"] for x in check_result(r)["issues"] if x["code"] == "#9 개인정보"]

PII_CASES = [  # (넣은 줄, 잡아야 하나)
    ("C4 판례-대법원-2022도9187-1 (판례, 2022-12-15) — 협박 관련 판단 참고", False),
    ("대법원 2020도5813 판결을 참고할 수 있어요.", False),
    ("서울중앙지방법원 2022가합21884 판결을 참고할 수 있어요.", False),
    ("상대 차량 12가3456 이 서 있었어요.", True),
    ("상대 차량 123가 4567 이 서 있었어요.", True),
]
print("\n| # | 넣은 줄 | 잡아야 함 | 잡힘 | 맞음 |")
print("|---|---|---|---|---|")
pii_ok = 0
for i, (line, want) in enumerate(PII_CASES, 1):
    got = pii_hits(line)
    ok = bool(got) == want
    pii_ok += ok
    print(f"| {i} | {line} | {'예' if want else '아니요'} | {got or '없음'} | {'✅' if ok else '❌'} |")
print(f"\n판례 사건번호 · 차량번호 구분: {pii_ok}/{len(PII_CASES)}")
