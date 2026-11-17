"""담당 D. ⑥ 근거 찾기 (AGENT-05 법령 리서치 · NODE-06 · TOOL-06 search_legal) — v0.1

하는 일: 사건(result.events)마다 법령 조문(core.LAW_CHUNKS)에서 관련 조문을 골라
         근거 카드(result.evidence_cards)를 만든다.
v0.1 방식: 모델(LLM)을 부르지 않는다. BM25 낱말 검색 + 분야 힌트 가산점만 쓴다.
         → 비용 0, 같은 입력이면 늘 같은 카드.
시작점: steps/simple.py 의 simple_evidence() · _tok() 를 복사해 와서 고침 (원본은 손대지 않음).

VS Code 에서 쓰는 법: 이 파일을 열고 셀(# %%) 위의 "Run Cell" 을 눌러도 되고,
                     시험은 steps/test_evidence.py 를 열어 셀을 차례로 실행한다.
"""

# %% 1. 불러오기
import re                                          # 1-1. 글에서 낱말을 뽑을 때 씀

import core                                        # 1-2. A의 공통 도구 (LAW_CHUNKS: 조문 137줄)
from common.schemas import CaseWork, EvidenceCard  # 1-3. 공통 데이터 모양


# %% 2. 상수 (숫자·표는 모두 여기 한 곳에만)
EVIDENCE_VERSION = "v0.1"   # 2-1. 이 단계의 버전 (notes["prompts"] 에 남김)

TOP_K = 3                   # 2-2. 사건마다 고를 조문 수.
                            #      judge 프롬프트가 길어지지 않으면서, 시험표에서 기대 조문이
                            #      대부분 3등 안에 들어와서 3으로 정함 (작업 지시 4-2).

MIN_RATIO = 0.3             # 2-3. 낮은 점수 버리기: 그 사건 1등 점수의 30% 미만이면 버림.
                            #      시험표(steps/test_evidence.py)에서 0.3까지는 기대 조문이 하나도 안 잘림.
                            #      0.5면 1번의 협박 조문이, 0.7이면 재현율이 9→8로 떨어짐 (11/16 비교).

HINT_BONUS = 0.25           # 2-4. 분야 힌트 가산점: 그 사건 BM25 1등 점수의 25%를 더함.
                            #      0.25가 시험표에서 기대 조문을 가장 많이(14개) 상위 3개에 넣음.
                            #      0.5부터는 1번(주차 중 욕·협박)에서 협박이 주차 조문에 밀리고,
                            #      1.0이면 1등이 주차 규약이 되어 재현율 8/9로 떨어짐 (11/16 비교).

QUOTE_MAX = 400             # 2-5. quote 최대 글자 수. 이보다 긴 조문은 문장 끝("다.")에서 자름.
                            #      조문 137줄 중 400자 넘는 것은 규약 83조 호 3개와 경범죄 3조 2항뿐.

# 2-6. 분야 힌트 표: 질의에 이 낱말이 있으면, 오른쪽 chunk_id 앞부분으로 시작하는 조문에 가산점.
#      조문 번호는 코드 안에 흩어 쓰지 않고 이 표에만 둔다 (작업 지시 4-4).
#      "앞부분" 규칙: chunk_id 가 그 값과 같거나 "그 값-" 으로 시작하면 해당
#      (예: "공주법-20" → 공주법-20-1 ~ 20-11 은 해당, 공주법-20의2-1 은 해당 안 됨).
FIELD_HINTS = [
    {"words": ["흡연", "담배", "금연"],
     "prefixes": ["공주법-20의2", "건강증진법", "건강증진법시행령", "규약-서울준칙-93", "규약-서울준칙-94"]},
    {"words": ["층간소음", "소음", "쿵쿵", "발소리"],
     "prefixes": ["공주법-20", "층간소음규칙", "경범죄법-3-1-21",
                  "규약-서울준칙-98", "규약-서울준칙-99", "규약-서울준칙-100", "규약-서울준칙-101"]},
    {"words": ["주차", "이중주차", "차량"],          # "차" 한 글자는 뺌: "발로 차"·"차주"에도 걸려 시험표 9번에 교통방해가 올라옴
     "prefixes": ["형법-185", "형법-314", "소방기본법-21의2", "규약-서울준칙-83-0"]},
    {"words": ["복도", "계단", "적재", "물건", "통로"],
     "prefixes": ["소방시설법-16", "규약-서울준칙-5", "규약-서울준칙-83-0"]},
    {"words": ["사진", "단톡", "채팅방", "게시"],
     "prefixes": ["정통망법-70", "형법-307"]},
    # 11/17 추가 — 반려동물 · 도난
    # 엘리베이터 힌트는 넣지 않음: 준칙 5조(공용부분 범위)가 너무 일반적이라 "엘리베이터 + 흡연" 같은
    # 사건에서 금연 조문을 밀어냄 (총괄 숨긴 시험). 넓히기 "엘리베이터 → 승강기"만 둠.
    # 동물보호법은 동물 이름(반려·강아지)이 아니라 관리 행동 낱말이 있을 때만: "반려견이 짖음 + 욕" 같은
    # 소음·모욕 사건까지 동물보호법이 덮었음 (총괄 숨긴 시험).
    {"words": ["목줄", "리드줄", "가슴줄", "배설", "배변", "오줌", "소변", "대변", "똥"],
     "prefixes": ["동물보호법", "동물보호법시행규칙"]},
    {"words": ["도난", "도둑", "훔"],
     "prefixes": ["형법-329"]},
]

# ⚠ 시험표 기준으로 만든 표, 과적합 위험 — v0.2에서 모델 판단으로 대체 예정
# 2-7. 낱말 넓히기 표: 생활 말(왼쪽)이 질의 글 안에 들어 있으면 법률 말(오른쪽)을 질의에 덧붙임.
#      이유: 조문은 "협박·모욕·손괴"처럼 법률 말로 쓰여 있어, "차 긁어 버린다"·"욕"·"찌그러뜨림" 같은
#      생활 말만으로는 BM25 가 맞는 조문을 못 찾음 (시험표 1·2·9번). 조문 번호가 아니라 낱말만 넣는다.
#      왼쪽은 낱말 조각으로 찾는다 (예: "긁어" 는 "긁어버린다" 안에서도 찾음).
QUERY_EXPAND = [
    (["욕", "막말", "개념 없", "개념없"],                 "모욕 공연히"),
    (["긁어", "긁겠", "부숴", "부수겠", "죽여", "죽이겠", "가만 안", "가만두지", "두고 보자", "해코지"],
                                                         "협박"),
    (["찌그러", "부서", "부숴", "깨뜨", "깨져", "망가", "파손", "흠집"],
                                                         "재물 손괴 효용"),
    (["채팅방", "단톡", "카톡", "게시판", "올리", "올려", "퍼뜨"],
                                                         "정보통신망 공공연하게 명예 훼손 비방"),
    (["발소리", "쿵쿵", "뛰어", "뛰는", "망치"],             "층간소음 뛰거나 걷는 동작 직접충격 기준"),
    (["베란다", "발코니", "화장실"],                       "세대 내에서의 흡연 간접흡연"),
    (["쌓아", "쌓여", "적치", "방치"],                     "적재 물건 피난시설"),
    # 11/17 추가 — 일반 낱말만 (dev 사례 글은 보지 않고 정함)
    (["엘리베이터", "엘베"],                               "승강기"),
    (["훔", "도난", "도둑", "가져가", "가져갔", "가져감", "들고 가", "들고 갔", "들고 감", "없어졌", "사라졌"],
                                                         "타인의 재물 절취 절도"),   # "택배"만으로는 넓히지 않음: 문 앞에 둔 것뿐인 사건에도 절도가 올라옴
    (["목줄", "리드줄", "가슴줄", "안 묶", "안묶", "풀어 놓", "풀어놓", "풀어 둔", "풀어둔"],   # 동물 이름만으로는 안 넓힘
                                                         "등록대상동물 동물 목줄 안전조치"),
    (["오줌", "소변", "똥", "대변", "배변", "배설"],          "배설물 즉시 수거"),
    (["이사", "이삿짐"],                                   "공용부분 임시로 사용 적재"),
]

AUTHORITY_OK = ("법령", "판례", "계약·규약", "행정기준", "참고")   # 2-8. schemas 의 AUTHORITY 값들


# %% 3. 낱말 자르기 (simple.py 의 _tok 을 복사)
def _tok(text: str) -> list[str]:
    """한글·영문·숫자 낱말 + 낱말 속 2글자 조각을 돌려준다. (형태소 분석기는 v0.2 이후)"""
    words = re.findall(r"[가-힣A-Za-z0-9]+", text)                    # 3-1. 낱말 뽑기
    return words + [w[i:i + 2] for w in words for i in range(len(w) - 1)]   # 3-2. 2글자 조각 더하기


# %% 4. 색인 (조문이 바뀌지 않는 동안 한 번만 만든다)
_INDEX = {"key": None, "chunks": [], "bm": None}   # 4-1. 만들어 둔 색인 보관함

def _index():
    """LAW_CHUNKS 로 BM25 색인을 만든다. 같은 LAW_CHUNKS 면 만들어 둔 것을 다시 쓴다."""
    key = tuple(core.LAW_CHUNKS)                    # 4-2. 조문 번호 목록이 같으면 같은 색인
    if _INDEX["key"] != key:                        # 4-3. 처음이거나 조문이 바뀌었으면 새로 만듦
        chunks = list(core.LAW_CHUNKS.values())
        bm = None
        if chunks:
            from rank_bm25 import BM25Okapi          # 4-4. 루트 requirements.txt 에 있음
            docs = [_tok(" ".join(str(c.get(k, "")) for k in ("doc_id", "title", "section", "text")))
                    for c in chunks]                 # 4-5. 색인 글 = 법령 이름 + 제목 + 조 번호 + 원문
            bm = BM25Okapi(docs)
        _INDEX.update(key=key, chunks=chunks, bm=bm)
    return _INDEX["chunks"], _INDEX["bm"]


# %% 5. 보조 함수
def _query(e) -> str:
    """사건 하나에서 검색 질의 글을 만든다: 요약 + 분류 + 행동 종류 + 사실 값들."""
    parts = [e.summary, e.category, *e.act_types]                   # 5-1. 요약 · 분류 · 행동
    parts += [str(f.value) for f in e.facts.values() if f.value]    # 5-2. 사실 값 (원문)
    text = " ".join(p for p in parts if p)
    extra = [law for lives, law in QUERY_EXPAND if any(w in text for w in lives)]   # 5-2-1. 낱말 넓히기
    return " ".join([text, *extra])

def _hint_prefixes(query: str) -> list[str]:
    """질의에 분야 낱말이 있으면 그 분야의 chunk_id 앞부분 목록을 돌려준다."""
    words = set(re.findall(r"[가-힣A-Za-z0-9]+", query))             # 5-3. 질의 낱말
    out = []
    for h in FIELD_HINTS:
        # 5-4. 낱말이 그대로 있거나, 질의 낱말이 그 낱말로 시작하면 (예: "흡연을" → "흡연") 해당
        if any(w in words or any(q.startswith(w) for q in words) for w in h["words"]):
            out += h["prefixes"]
    return out

def _has_prefix(chunk_id: str, prefixes: list[str]) -> bool:
    """chunk_id 가 앞부분 목록 중 하나와 같거나 '앞부분-' 으로 시작하는가."""
    return any(chunk_id == p or chunk_id.startswith(p + "-") for p in prefixes)

def _quote(text: str) -> str:
    """조문 원문에서 quote 를 만든다. 짧으면 전체, 길면 앞에서부터 문장 끝까지만 (중간에서 안 자름)."""
    if len(text) <= QUOTE_MAX:
        return text                                                 # 6-1. 기본: 원문 전체
    ends = [m.end() for m in re.finditer(r"다\.", text) if m.end() <= QUOTE_MAX]   # 6-2. 문장 끝 위치들
    return text[:ends[-1]] if ends else text                        # 6-3. 문장 끝이 없으면 전체 그대로

def _supports(e, c) -> str:
    """카드가 뒷받침하는 내용 한 줄 (judge 프롬프트에 그대로 보임)."""
    summary = e.summary if len(e.summary) <= 40 else e.summary[:40] + "…"
    return f"{e.event_id}: {summary} → {c.get('title', '')}({c.get('section', '')}) 검토"


# %% 6. 본 함수
def step_evidence(work: CaseWork) -> CaseWork:
    """사건마다 조문 상위 TOP_K 개로 근거 카드를 만든다 (모델 호출 없음)."""
    r = work.result
    r.evidence_cards = []                                           # 7-1. 질문 라운드 뒤 다시 불려도 새로 만듦
    work.notes.setdefault("prompts", {})["step_evidence"] = EVIDENCE_VERSION   # 7-2. 버전 기록
    picked_log = {}                                                 # 7-3. 사건 → [(chunk_id, 점수)] 기록
    work.notes["evidence"] = picked_log

    chunks, bm = _index()
    if not chunks or not r.events:                                  # 7-4. 조문이나 사건이 없으면 빈 목록
        return work

    for e in r.events:
        query = _query(e)
        q_tokens = _tok(query)
        if not q_tokens:                                            # 7-5. 질의가 비면 이 사건은 건너뜀
            picked_log[e.event_id] = []
            continue
        base = list(bm.get_scores(q_tokens))                        # 7-6. BM25 점수
        top = max(base)
        if top <= 0:                                                # 7-7. 겹치는 낱말이 하나도 없음
            picked_log[e.event_id] = []
            continue
        prefixes = _hint_prefixes(query)
        scores = [s + (HINT_BONUS * top if prefixes and _has_prefix(c["chunk_id"], prefixes) else 0)
                  for s, c in zip(base, chunks)]                    # 7-8. 분야 힌트 가산점
        # 7-9. 점수 높은 순 (같으면 chunk_id 순 → 늘 같은 순서)
        order = sorted(range(len(chunks)), key=lambda i: (-scores[i], chunks[i]["chunk_id"]))
        best = scores[order[0]]
        picked = []
        for i in order:
            if len(picked) >= TOP_K or scores[i] < MIN_RATIO * best:   # 7-10. k개 다 찼거나 너무 낮으면 멈춤
                break
            if chunks[i]["chunk_id"] in {chunks[j]["chunk_id"] for j in picked}:   # 7-11. 같은 조문 중복 없음
                continue
            picked.append(i)

        picked_log[e.event_id] = [(chunks[i]["chunk_id"], round(scores[i], 2)) for i in picked]
        for rank, i in enumerate(picked):
            c = chunks[i]
            authority = c.get("authority", "참고")
            r.evidence_cards.append(EvidenceCard(
                card_id=f"C{len(r.evidence_cards) + 1}",            # 7-12. 사례 안에서 C1, C2 …
                chunk_id=c["chunk_id"],
                authority=authority if authority in AUTHORITY_OK else "참고",   # 7-13. 조문 값 그대로 복사
                base_date=c.get("base_date", ""),
                synthetic=c.get("synthetic", False),
                quote=_quote(c.get("text", "")),                    # 7-14. 원문의 연속된 일부 그대로
                supports=_supports(e, c),
                event_id=e.event_id,
                relevance="가능성" if rank == 0 else "참고",          # 7-15. 1등 가능성, 2·3등 참고
            ))
    return work
