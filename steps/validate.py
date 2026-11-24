"""담당 D. ⑨ 검증 (AGENT-08 검증 · NODE-09 · TOOL-09 validate) — v0.1

설계: LawPhi/docs/261115 1443 AGENT-08 검증 설계.md (2절 표)

하는 일
    결과(CaseResult)를 검사해서 "무엇이 틀렸고, 어느 단계 탓인지"를 적는다.
    결과는 고치지 않는다. 고치는 일(재작업)은 나중에 ORCH-01 이 원인 단계를 다시 돌려서 한다.

v0.1 범위
    - 공통 검사 schemas.validate() 를 그대로 부르고, 나온 문장마다 등급 · 원인 단계를 붙인다 (#1~#8)
    - 결과 글에 개인정보가 남았는지 본다 (#9) — 찾기만 하고 가리지는 않는다 (가리기는 NODE-12 · A)
    - 가상 규정 카드에 "테스트용 가상 규정" 표시가 있는지 본다 (#11)
    - 모델 뒷받침 검사(#10)는 v0.2
    - 기록 위치: work.notes["validation"]  (result.checks 는 건드리지 않음 — run.py 가 따로 채움)

다른 곳에서 쓰는 법:
    from steps.validate import step_validate, check_result
"""

# %% 1. 불러오기 · 버전 · 검사 표
import re

import core                                                  # 1-1. 공통 표 (LAW_CHUNKS 등)
from common.schemas import CaseWork, CaseResult, validate    # 1-2. 공통 검사 (A 파일, 읽기만)
from steps.guard import PII_PATTERNS                         # 1-3. 개인정보 패턴 (A 파일, 읽기만)

VALIDATE_VERSION = "v0.1-1"       # v0.1-1 (11/23): 판례 사건번호(2022도9187)를 차량번호로 오인하던 것 고침 (1-6-1)

# 1-4. 공통 검사 문장의 머리 → (code, severity, cause_node)
#      code = 설계 표 번호.  severity = 막음 / 알림 / 실행오류 / 막음·안전
#      cause_node = 다시 돌릴 단계 (NODE-04 상황 정리 · NODE-06 근거 찾기 · NODE-07 판정 · NODE-08 결과 작성)
#      "인용존재:" · "인용:" 은 문장 내용을 더 봐야 해서 2-2 에서 따로 나눈다.
CHECK_TABLE = {
    "출처형식":  ("#1 출처형식",   "막음",      "NODE-04"),
    "분류코드":  ("#4 분류코드",   "막음",      "NODE-04"),
    "요건번호":  ("#4 요건번호",   "막음",      "NODE-04"),   # 요건 목록은 events.py(NODE-04)가 만든다
    "판정":      ("#5 판정",       "막음",      "NODE-07"),
    "보류":      ("#5 보류",       "막음",      "NODE-07"),
    "섹션누락":  ("#7 섹션누락",   "막음",      "NODE-08"),
    "금지단정":  ("#8 금지단정",   "막음·안전", "NODE-08"),
}
OTHER = ("기타", "알림", None)                                # 1-5. 짝이 안 맞는 문장

# 1-6. 동호수 패턴 (guard 의 것보다 넓게: "1203호" 처럼 동 없이 호만 있어도 잡는다)
#      앞에 숫자나 "제"가 있으면 빼서 "법률 제12345호" · "제1호" 같은 법령 번호는 잡지 않는다.
UNIT_PATTERN = r"(?<![\d제])(?:\d{1,4}\s?동\s?)?\d{3,4}\s?호"

# 1-6-1. 차량번호 패턴 (validate 전용, 11/23 판례 사건번호 오인)
#        guard 의 차량번호 패턴은 "2022도9187" 같은 판례 사건번호 안의 "022도9187"도 잡았다.
#        앞뒤에 숫자가 붙어 있으면(더 긴 숫자의 일부면) 잡지 않는다. "12가3456" · "123가 4567"은 그대로 잡는다.
CAR_PATTERN = r"(?<!\d)\d{2,3}\s?[가-힣]\s?\d{4}(?!\d)"
PII_CHECKS = [(label, pat) for label, pat in PII_PATTERNS if label == "[전화번호]"]   # 전화번호는 guard 것 그대로
PII_CHECKS.append(("[차량번호]", CAR_PATTERN))
PII_CHECKS.append(("[동호수]", UNIT_PATTERN))

SYNTHETIC_TEXT = "테스트용 가상 규정"                         # compose.py 가 붙이는 표시 (가이드 4.7-4)

# 1-7. 통과를 막는 등급
BLOCKING = ("막음", "막음·안전", "실행오류")


# %% 2. 공통 검사 문장 → 이슈 하나
def _issue(code, severity, cause_node, target, message) -> dict:
    """2-1. 이슈 한 개의 모양 (notes 안에 넣는 dict)."""
    return {"code": code, "severity": severity, "target": target,
            "cause_node": cause_node, "message": message}

def _target(body: str) -> str:
    """2-2. 문장 본문의 첫 낱말을 대상으로 쓴다. 예: "C1 없는 조문 X" → "C1"."""
    body = body.strip()
    if body.startswith("["):                                 # 섹션누락: ['요약', ...]
        return "sections"
    if body.startswith("글에 나온"):                          # 인용: 글에 나온 C5는 ...
        m = re.search(r"\bC\d+\b", body)
        return m.group(0) if m else "sections"
    m = re.match(r"[^\s']+", body)
    return m.group(0).rstrip("는") if m else ""

def classify(problem: str) -> dict:
    """2-3. 공통 검사 문장 하나에 code · severity · cause_node 를 붙인다."""
    head, _, body = problem.partition(":")
    head = head.strip()
    target = _target(body)

    if head == "인용존재":                                    # #2 · #3 나누기
        if "없는 조문" in body:                               # 모델이 고른 chunk_id 가 없음 → 근거 찾기 다시
            return _issue("#2 인용존재", "막음", "NODE-06", target, problem)
        # quote · authority · base_date · synthetic 은 코드가 조문에서 복사하는 값 → 다르면 버그
        return _issue("#3 인용복사", "실행오류", "NODE-06", target, problem)

    if head == "인용":                                        # #6 판정 인용 · 글 인용 나누기
        if body.strip().startswith("글에 나온"):
            return _issue("#6 글인용", "막음", "NODE-08", target, problem)
        return _issue("#6 판정인용", "막음", "NODE-07", target, problem)

    if head == "판정":
        target = "diagnoses"
    elif head in ("금지단정", "섹션누락"):
        target = "sections"
    code, severity, node = CHECK_TABLE.get(head, OTHER)
    return _issue(code, severity, node, target if head in CHECK_TABLE else "", problem)


# %% 3. 추가 검사 (#9 개인정보 · #11 가상 규정 표시)
def _section_lines(r: CaseResult):
    """3-1. (섹션 이름, 줄) 을 차례로."""
    for sec, lines in r.sections.items():
        for line in lines:
            yield sec, line

def check_pii(r: CaseResult) -> list[dict]:
    """3-2. #9 결과 글에 전화번호 · 차량번호 · 동호수가 남았는가. 찾기만 한다."""
    issues = []
    for sec, line in _section_lines(r):
        for label, pat in PII_CHECKS:
            for m in re.finditer(pat, line):
                issues.append(_issue("#9 개인정보", "막음·안전", "NODE-08", sec,
                                     f"개인정보: {sec} 섹션에 {label} '{m.group(0)}'"))
    return issues

def check_synthetic(r: CaseResult) -> list[dict]:
    """3-3. #11 가상 규정 카드를 글에서 인용했는데, 그 카드가 나온 줄 어디에도 표시가 없는가."""
    issues = []
    lines = [line for _, line in _section_lines(r)]
    for c in r.evidence_cards:
        if not c.synthetic or c.relevance == "보류":
            continue
        cited = [l for l in lines if re.search(rf"\b{c.card_id}\b", l)]
        if cited and not any(SYNTHETIC_TEXT in l for l in cited):
            issues.append(_issue("#11 가상규정표시", "알림", "NODE-08", c.card_id,
                                 f"가상규정: {c.card_id} 를 인용했는데 '{SYNTHETIC_TEXT}' 표시가 없음"))
    return issues


# %% 4. 모두 모아 검사 (시험에서도 이 함수를 쓴다)
def check_result(r: CaseResult, law_chunks=None, elements=None, categories=None) -> dict:
    """4-1. 결과 하나를 검사해 notes["validation"] 모양의 dict 를 돌려준다. 결과는 고치지 않는다.
    표를 안 주면 core 의 공통 표를 쓴다 (시험에서는 바꿔 넣을 수 있게)."""
    law_chunks = core.LAW_CHUNKS if law_chunks is None else law_chunks
    elements = core.ELEMENTS if elements is None else elements
    categories = core.CATEGORIES if categories is None else categories

    issues = [classify(p) for p in validate(r, law_chunks, elements, categories)]   # #1~#8
    issues += check_pii(r)                                                            # #9
    issues += check_synthetic(r)                                                      # #11
    return {
        "version": VALIDATE_VERSION,
        "passed": not any(i["severity"] in BLOCKING for i in issues),
        "issues": issues,
        "rework_count": 0,                                   # v0.1 은 재작업 고리가 없음
    }


# %% 5. 단계 함수 (run.py 가 부를 모양)
def step_validate(work: CaseWork) -> CaseWork:
    """5-1. 검증 결과를 work.notes["validation"] 에 남긴다. result 는 그대로 둔다."""
    work.notes["validation"] = check_result(work.result)
    work.notes.setdefault("prompts", {})["step_validate"] = VALIDATE_VERSION   # 버전 기록 (모델은 안 씀)
    return work
