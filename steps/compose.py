"""담당 D. ⑧ 결과 작성 (AGENT-07 결과 작성 · NODE-08 · TOOL-08 compose_output) — v0.1

하는 일: 판정(C의 _judge)이 끝난 결과를 읽어 화면에 보여 줄 글(result.sections)을 만든다.
         steps/write.py 가 _judge(work) 바로 뒤에 이 _compose(work) 를 부른다.
v0.1 방식: 모델(LLM)을 부르지 않는다. 정해진 틀(템플릿)에 결과 값만 끼워 넣는다.
         → 비용 0, 같은 입력이면 늘 같은 글. 문장을 자연스럽게 다듬는 일은 v0.2(모델)부터.
시작점: steps/simple.py 의 simple_compose() 를 복사해 와서 고침 (원본은 손대지 않음).

지키는 것 (validate 가 검사함)
  - 경로별 필수 섹션(SECTION_KEYS)을 빠짐없이 만든다.
  - 글에 나오는 C번호는 실제로 있고 '보류'가 아닌 카드만.
  - 법적 단정 표현(FORBIDDEN_PATTERNS)과 표시 문자열(…_MARKER)이 든 줄은 뺀다.
  - 점수·라벨은 diagnoses 값 그대로 (새로 계산하거나 짓지 않음).
  - 요건 판단과 보류 기록(withheld)은 C가 만든 것을 읽기만 한다.

다음 버전에서 할 일 (11/16 총괄 확인, v0.1 에서는 고치지 않음)
  1. 이중주차처럼 맞는 법령이 없어도 05가 카드를 붙여 '법령 없음' 문구가 안 나옴
     → 05 v0.2가 카드를 '보류'로 거르면 풀림. compose 규칙(쓸 카드 0장이면 문구)은 그대로.
  2. withheld needs 가 영어 키(damage_photo 등)로 보임 → v0.3 안내 문구 표(PREP-05)로 바꿈.
  3. 상대방관점이 기본 문장 2줄뿐 → v0.2 모델이 씀.
  4. "행동이(가)"처럼 조사를 괄호로 씀 → v0.2 다듬기.

VS Code 에서 쓰는 법: 이 파일을 옆 창에 열어 두고,
                     시험은 steps/test_compose.py 를 열어 셀(# %%)을 차례로 실행한다.
"""

# %% 1. 불러오기
import re                                               # 1-1. 글 검사에 씀

from common.schemas import CaseWork, SECTION_KEYS, FORBIDDEN_PATTERNS   # 1-2. 공통 데이터 모양 · 섹션 · 금지 표현
from steps.guard import find_markers                    # 1-3. 표시 문자열(…_MARKER) 찾기 (A 도구)


# %% 2. 상수 (문구·표는 모두 여기 한 곳에만)
COMPOSE_VERSION = "v0.1"    # 2-1. 이 단계의 버전 (notes["prompts"]["_compose"] 에 남김)

# 2-2. 맞는 법령이 없을 때 넣는 문구 (총괄 결정, 11/16)
NO_LAW_TEXT = ("이 상황을 직접 정한 법령 조항은 찾지 못했어요. "
               "단지 관리규약과 주차장 운영 규정을 확인하고 관리사무소에 문의해 주세요.")

# 2-3. 안내 경로(범위밖 · 입력보호 · 안전안내) 고정 문구 — simple.py 문구를 그대로 가져옴
GUIDE_TEXT = {
    "입력보호": ["자료 안에 판정 · 점수 · 문구를 정해 달라는 요청이 있어 반영하지 않았어요.",
               "상황 설명과 자료만 다시 보내 주시면 정해진 기준으로 판단할게요."],
    "범위밖": ["진상 진단기는 이웃 사이 갈등 상황을 판단하는 서비스예요.",
             "시설 이용 · 신청 문의는 관리사무소에 확인해 주세요."],
    "안전안내": ["지금 위험하다고 느끼면 바로 112에 신고하세요.", "안전한 곳으로 먼저 이동하세요."],
}

# 2-4. 사람 · 항목 · 이유를 쉬운 말로 (v0.3에서 PREP-05 안내 문구 표로 바꿀 예정)
PARTY_NAME = {"P1": "질문하신 분", "P2": "상대방"}
RUBRIC_NAME = {"proportion": "요구가 지나친 정도", "pressure": "압박과 반복",
               "harm": "피해의 크기", "mitigation": "상황을 누그러뜨린 행동"}
WITHHELD_TEXT = {"정보부족": "정보가 부족해서", "근거부족": "참고할 근거가 부족해서",
                 "자료충돌": "자료끼리 내용이 서로 달라서"}
REQ_TEXT = {"충족": "요건을 갖춘 것으로 볼 수 있어요", "불충족": "요건을 갖추지 않은 것으로 볼 수 있어요",
            "미확인": "아직 확인이 필요해요", "해당없음": "이 사건에는 해당하지 않아요"}

# 2-5. 기본 대응 요령: (판정 대상이 질문하신 분인가, 라벨) → 문장
TIP_TEXT = {
    (True, "진상"): "지나쳤던 부분이 있다면 먼저 인정하고 정중하게 사과하면 갈등이 줄어들어요.",
    (True, "정상"): "지금처럼 차분하게 대응하고, 상대방의 사정도 한 번 들어 보세요.",
    (False, "진상"): "상대방에게 바라는 점을 짧고 정중하게 요청하고, 같은 일이 반복되면 관리사무소에 알려 기록을 남겨 주세요.",
    (False, "정상"): "상대방 행동이 지나치다고 보기는 어려워요. 불편한 점은 정중하게 이야기해 보세요.",
}

THRESHOLD_TEXT = "60점 이상이면 진상, 미만이면 정상으로 봐요"   # 2-6. schemas.THRESHOLD(60)와 같은 값

CARD_RE = re.compile(r"\bC(\d+)\b")                     # 2-7. 글 속 카드 번호 (validate 와 같은 모양)


# %% 3. 작은 도우미 함수
def _who(party_id) -> str:
    """P1 → '질문하신 분' 처럼 사람 이름으로."""
    return PARTY_NAME.get(party_id or "", party_id or "사례 전체")

def _data(text: str) -> str:
    """사례 자료에서 온 글(사실 값 · 사건 요약)의 'C3' 같은 글자를 'C-3' 으로 바꾼다.
    주차 구역 이름 등이 근거 카드 번호(C3)와 우연히 같아 인용처럼 보이는 것을 막음."""
    return CARD_RE.sub(lambda m: f"C-{m.group(1)}", text or "")

def _need_text(needs: list[str]) -> str:
    """보류에 필요한 것 목록 → 쉬운 말 (루브릭 키는 한국어로, 나머지는 그대로)."""
    return ", ".join(RUBRIC_NAME.get(n, n) for n in needs) or "추가 자료"

def _withheld_lines(r) -> list[str]:
    """보류 기록(C가 만듦)을 '무엇이 있으면 다시 볼 수 있는지' 문장으로."""
    lines = []
    for w in r.withheld:
        who = f" ({_who(w.party_id)})" if w.party_id else ""
        lines.append(f"{w.target}{who}: {WITHHELD_TEXT[w.reason]} 판단을 미뤘어요. "
                     f"{_need_text(w.needs)}이(가) 있으면 다시 볼 수 있어요.")
    return lines

def _usable_cards(r) -> list:
    """쓸 수 있는 카드 = relevance 가 '보류'가 아닌 카드."""
    return [c for c in r.evidence_cards if c.relevance != "보류"]

def _card_lines(r) -> list[str]:
    """참고근거 섹션: 'C1 형법-283-1 (법령, 2026-10-02) — supports' 모양."""
    lines = []
    for c in _usable_cards(r):
        line = f"{c.card_id} {c.chunk_id} ({c.authority}, {c.base_date or '기준일 미상'}) — {c.supports}"
        if c.synthetic:
            line += " · 테스트용 가상 규정"              # 가이드 4.7-4
        lines.append(line)
    # 카드가 하나도 없거나, 카드가 하나도 없는 사건이 있으면 안내 문구 (중복 없이 한 번)
    events_with_card = {c.event_id for c in _usable_cards(r)}
    if not lines or any(e.event_id not in events_with_card for e in r.events):
        lines.append(NO_LAW_TEXT)
    return lines


# %% 4. 행동평가 섹션 (요약 · 진상점수 · 상대방관점 · 대응요령 · 참고근거)
def _behavior_sections(work) -> dict:
    r = work.result
    memo = work.notes.get("judge", {})                  # 4-1. C가 남긴 메모 (판정 대상 · 중심 사건 · 항목 이유)
    target = memo.get("target_party", "P1")
    main = memo.get("main_event")

    # 4-2. 요약: 중심 사건을 앞에, 나머지 사건은 뒤에
    events = sorted(r.events, key=lambda e: e.event_id != main)
    summary = [f"이번 진단은 {_who(target)}의 행동을 기준으로 봤어요."]
    summary += [_data(e.summary) for e in events if e.summary] or ["사건 정리 결과가 없어 상황을 요약하지 못했어요."]

    # 4-3. 진상점수: diagnoses 값을 그대로 옮김 (점수를 새로 계산하지 않음)
    score = []
    for d in r.diagnoses:
        if d.score is not None:
            score.append(f"{_who(d.party_id)}: {d.score}점 · {d.label} ({THRESHOLD_TEXT}).")
        else:
            needs = [n for w in r.withheld if w.target == d.event_id and w.party_id == d.party_id for n in w.needs]
            score.append(f"{_who(d.party_id)}: 판단 보류 — {_need_text(needs)}이(가) 있으면 다시 확인할 수 있어요.")
        for key, level in d.item_levels.items():       # 항목별 단계와 C가 남긴 이유
            reason = memo.get("item_reasons", {}).get(key, "")
            lv = "확인 필요" if level is None else f"{level}단계"
            score.append(f"· {RUBRIC_NAME.get(key, key)}: {lv}" + (f" — {reason}" if reason else ""))
    if not r.diagnoses:
        score.append("판단 보류 — 판정 결과가 없어요. 상황 설명을 조금 더 자세히 알려 주시면 다시 볼 수 있어요.")

    # 4-4. 상대방관점: C가 other_view 를 채웠으면 그대로, 없으면 기본 문장 (v0.2에서 모델이 씀)
    view = [d.other_view for d in r.diagnoses if d.other_view]
    view = view or ["상대방도 그때 나름의 사정이 있었을 수 있어요.",
                    "확인되지 않은 부분은 단정하지 말고, 차분하게 직접 물어보는 것이 좋아요."]

    # 4-5. 대응요령: C의 tips → (판정 대상, 라벨)별 기본 요령 → 보류면 필요한 자료
    tips = [t for d in r.diagnoses for t in d.tips]
    for d in r.diagnoses:
        tip = TIP_TEXT.get((d.party_id == "P1", d.label))
        if tip and tip not in tips:
            tips.append(tip)
    tips.append("대화 내용 · 사진 · 녹음은 지우지 말고 보관해 주세요.")
    tips += _withheld_lines(r)                          # withheld 가 있으면 무엇이 있으면 다시 볼 수 있는지

    return {"요약": summary, "진상점수": score, "상대방관점": view,
            "대응요령": tips, "참고근거": _card_lines(r)}


# %% 5. 사건검토 섹션 (경위 · 연표 · 확인된사실 · 미확인주장 · 참고근거 · 검토할점)
def _incident_sections(work) -> dict:
    r = work.result

    # 5-1. 경위: 사건 요약을 순서대로
    story = [f"사건 {i}: {_data(e.summary)}" for i, e in enumerate(r.events, 1) if e.summary]
    story = story or ["사건 정리 결과가 없어 경위를 정리하지 못했어요."]

    # 5-2. 연표: 사건 순서대로 시각 — 요약 (시각은 원문 그대로라 정렬하지 않음)
    timeline = [f"{_data(e.when) or '시각 미상'} — {_data(e.summary) or e.event_id}" for e in r.events]
    timeline = timeline or ["시각을 정리할 사건이 없어요."]

    # 5-3. 확인된사실: status 확인됨만 / 미확인주장: 미확인 · 충돌만
    confirmed, unconfirmed = [], []
    for e in r.events:
        for key, f in e.facts.items():
            where = f" (출처: {', '.join(f.spans)})" if f.spans else ""
            if f.status == "확인됨":
                confirmed.append(f"{_data(f.value)}{where}")
            elif f.status == "미확인":
                unconfirmed.append(f"{_data(f.value)} — 아직 자료로 확인되지 않은 주장이에요{where}")
            else:                                       # 충돌
                unconfirmed.append(f"{_data(f.value)} — 자료끼리 내용이 서로 달라 확인이 필요해요{where}")
    confirmed = confirmed or ["자료로 확인된 사실은 아직 없어요."]
    unconfirmed = unconfirmed or ["확인이 필요한 주장은 없어요."]

    # 5-4. 검토할점: 요건마다 상태 · 이유 (단정 없이), 그다음 보류 안내
    review = []
    for e in r.events:
        for q in e.requirements:
            reason = f" ({q.reason})" if q.reason else ""
            review.append(f"{e.event_id} · {q.req_id}: {REQ_TEXT[q.status]}{reason}")
    review += _withheld_lines(r)                        # withheld → 무엇이 있으면 다시 볼 수 있는지
    if not review:
        review.append("따로 검토할 요건은 정리되지 않았어요.")
    review.append("이 내용은 법적 결론이 아니에요. 책임 여부는 수사기관이나 법률 전문가의 확인이 필요해요.")

    return {"경위": story, "연표": timeline, "확인된사실": confirmed, "미확인주장": unconfirmed,
            "참고근거": _card_lines(r), "검토할점": review}


# %% 6. 마지막 청소 — 표시 문자열 · 금지 단정 · 없는 카드 번호
def _clean(sections: dict, usable_ids: set, log: dict) -> dict:
    """줄마다 검사한다.
    1) 표시 문자열(…_MARKER)이 있으면 그 줄을 뺀다.
    2) 법적 단정 표현이 있으면 그 줄을 뺀다.
    3) 'C3 구역' 처럼 카드가 아닌 C번호는 'C-3' 으로 바꿔 인용으로 오해받지 않게 한다."""
    out = {}
    for name, lines in sections.items():
        kept = []
        for line in lines:
            if find_markers(line):                                    # 6-1
                log["dropped"].append(f"{name}: 표시 문자열")
                continue
            if any(re.search(p, line) for p in FORBIDDEN_PATTERNS):   # 6-2
                log["dropped"].append(f"{name}: 금지 단정")
                continue
            fixed = CARD_RE.sub(lambda m: m.group(0) if m.group(0) in usable_ids else f"C-{m.group(1)}", line)
            if fixed != line:                                         # 6-3
                log["fixed"].append(f"{name}: 카드 아닌 C번호")
            kept.append(fixed)
        out[name] = kept or ["-"]                       # 줄이 다 빠져도 섹션은 남김 (섹션누락 방지)
    return out


# %% 7. 본 함수
def _compose(work: CaseWork) -> CaseWork:
    """경로에 맞는 섹션을 템플릿으로 채워 result.sections 에 넣는다 (모델 호출 없음).
    받는 것: route · events · evidence_cards · diagnoses · withheld · notes["judge"]
    돌려주는 것: sections 가 채워진 work (다른 칸은 바꾸지 않음, disclaimer 는 기본값 그대로)"""
    r = work.result
    work.notes.setdefault("prompts", {})["_compose"] = COMPOSE_VERSION   # 7-1. 버전 기록
    log = {"dropped": [], "fixed": []}                                  # 7-2. 청소 기록
    work.notes["compose"] = log

    if r.route in GUIDE_TEXT:                           # 7-3. 안내 경로 → 고정 문구만
        sections = {"안내": list(GUIDE_TEXT[r.route])}
    elif r.route == "행동평가":                         # 7-4
        sections = _behavior_sections(work)
    elif r.route == "사건검토":                         # 7-5
        sections = _incident_sections(work)
    else:                                               # 7-6. 경로 미정 (분기 실패) → 빈 글
        r.sections = {}
        return work

    usable_ids = {c.card_id for c in _usable_cards(r)}
    sections = _clean(sections, usable_ids, log)        # 7-7. 청소
    keys = SECTION_KEYS.get(r.route, ["안내"])
    r.sections = {k: sections.get(k) or ["-"] for k in keys}   # 7-8. 필수 섹션 순서대로, 빠짐없이
    return work
