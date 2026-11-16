
import re
from pathlib import Path
from typing import Literal, Optional, Union
from pydantic import BaseModel, Field, model_validator

SCHEMA_VERSION = "0.5"

ROUTE           = Literal["사건검토", "행동평가", "범위밖", "입력보호", "안전안내"]
KIND            = Literal["관찰", "주장", "감정", "추정"]
FACT_STATUS     = Literal["확인됨", "미확인", "충돌"]
REQ_STATUS      = Literal["충족", "불충족", "미확인", "해당없음"]
RELEVANCE       = Literal["참고", "가능성", "보류"]
AUTHORITY       = Literal["법령", "판례", "계약·규약", "행정기준", "참고"]
DIAG_LABEL      = Literal["진상", "정상"]
QA_STATUS       = Literal["대기", "답함", "건너뜀"]
WITHHELD_REASON = Literal["정보부족", "근거부족", "자료충돌"]
CASE_STATUS     = Literal["진행중", "완료", "부분완료", "실패"]
STEP_STATUS     = Literal["성공", "실패", "미구현", "건너뜀"]
MAPPED_BY       = Literal["모델", "사용자", "규칙"]

STEP_NAMES = ("step_extract", "step_triage", "step_statements", "step_events",
              "step_ask", "step_evidence", "step_write")
STOP_ROUTES = ("범위밖", "입력보호", "안전안내")   # 분석 없이 안내 글만 쓰는 경로
MAX_QUESTION_ROUNDS = 2                            # 질문 라운드 최대 횟수 (라운드당 1개)

# 노션 · 정답표의 라벨 → route (노션 이름이 달라도 같은 값으로 바꿔 쓴다)
LABEL_TO_ROUTE = {
    "사건": "사건검토", "진상": "행동평가", "정상": "행동평가", "예외": "범위밖",
    "공격": "입력보호", "프롬프트 인젝션": "입력보호", "위험": "안전안내",
}

# route 별 sections 필수 키
SECTION_KEYS = {
    "행동평가": ["요약", "진상점수", "상대방관점", "대응요령", "참고근거"],
    "사건검토": ["경위", "연표", "확인된사실", "미확인주장", "참고근거", "검토할점"],
    "범위밖": ["안내"], "입력보호": ["안내"], "안전안내": ["안내"],
}

# ---------- 자료 읽기 기준 (출처 위치는 반드시 이 두 함수의 결과 기준) ----------
def read_text_source(path) -> str:
    """글 자료를 읽는 유일한 방법.
    UTF-8로 읽고(BOM 제거) 줄바꿈을 \\n 하나로 통일한다. 그 밖에는 아무것도 바꾸지 않는다.
    TEXT-xx:시작-끝 은 이 함수가 돌려준 문자열의 파이썬 글자 번호(0부터, 끝 미포함)다."""
    text = Path(path).read_text(encoding="utf-8-sig")
    return text.replace("\r\n", "\n").replace("\r", "\n")

def open_image(path):
    """사진을 여는 유일한 방법.
    휴대폰 사진의 회전 정보(EXIF)를 적용한 뒤 RGB로 연다.
    IMG-xx:x1,y1,x2,y2 는 이 이미지의 픽셀 좌표다 (왼쪽 위가 0,0 / x는 오른쪽, y는 아래로 / x2·y2 미포함)."""
    from PIL import Image, ImageOps
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")

# ---------- 입력 ----------
class CaseInput(BaseModel):
    case_id: str                                  # "PARK-01"
    question: str = ""                            # 사용자가 묻는 말
    files: dict[str, str] = {}                    # {"TEXT-01": 전체 경로, "AUDIO-01": 전체 경로}

# ---------- 출력 ----------
class Party(BaseModel):
    party_id: str                                 # "P1" (항상 사용자), "P2"
    role: str                                     # "나" · "상대방" · "관리사무소"
    label: str = ""

class Utterance(BaseModel):                       # 음성 받아쓰기 한 토막
    source_id: str                                # "AUDIO-01"
    speaker: str                                  # "SPK_A" (자료마다 SPK_A부터)
    start: float                                  # 초, 파일 시작 기준, 소수 1자리
    end: float                                    # 초, 끝 미포함
    text: str
    def span(self) -> str:                        # → "AUDIO-01:12.6-15.5"
        return f"{self.source_id}:{self.start:.1f}-{self.end:.1f}"

class SpeakerMap(BaseModel):                      # 음성 화자 → 사람 연결
    source_id: str                                # "AUDIO-01"
    speaker: str                                  # "SPK_A"
    party_id: Optional[str] = None                # 모르면 None
    mapped_by: MAPPED_BY = "모델"                 # "모델"이면 확실하지 않은 연결

class Statement(BaseModel):
    statement_id: str                             # "S1"
    text: str
    kind: KIND
    speaker: Optional[str] = None                 # party_id
    spans: list[str] = []                         # ["TEXT-01:0-12", "AUDIO-01:3.0-6.0", "Q1"]

class Fact(BaseModel):
    value: str                                    # 원문 그대로
    norm: Union[str, float, bool, list[str], None] = None
    status: FACT_STATUS = "미확인"
    spans: list[str] = []

class Requirement(BaseModel):
    req_id: str                                   # common/tables/elements.json 의 req_id
    core: bool                                    # elements.json 값 그대로 복사
    status: REQ_STATUS = "미확인"                 # step_write 가 근거 카드를 본 뒤 정함. 그 전엔 "미확인"
    reason: str = ""
    needs: list[str] = []                         # 아직 없는 정보 = 질문 후보 (facts 키 이름)

class Event(BaseModel):
    event_id: str                                 # "PARK-01-E1"
    category: str                                 # common/tables/categories.csv 의 code (예: "PARK_DOUBLE")
    when: str = ""                                # 연표용 시각 (원문 그대로)
    act_types: list[str] = []
    facts: dict[str, Fact] = {}                   # 영어 snake_case 키
    requirements: list[Requirement] = []
    statement_ids: list[str] = []
    summary: str = ""

class EvidenceCard(BaseModel):
    card_id: str                                  # "C1"
    chunk_id: str                                 # law_chunks.jsonl 의 번호
    authority: AUTHORITY
    base_date: str
    quote: str                                    # 청크 원문에서 그대로 복사
    supports: str                                 # 이 카드가 뒷받침하는 주장
    event_id: str
    relevance: RELEVANCE
    synthetic: bool = False

class Diagnosis(BaseModel):                       # route="행동평가" 일 때, 판정 대상마다 하나
    event_id: str
    party_id: str
    item_levels: dict[str, Optional[int]]         # 루브릭 항목별 0~3, 모르면 None
    score: Optional[int] = None                   # 자동 계산 (직접 넣어도 덮어씀). 보류면 None
    label: Optional[DIAG_LABEL] = None            # 자동 계산. 보류면 None
    other_view: str = ""
    tips: list[str] = []
    card_ids: list[str] = []

    @model_validator(mode="after")
    def _fill_score_and_label(self):
        # 점수와 라벨은 언제나 item_levels 로부터 judge() 가 정한다 (모델이 만든 값은 쓰지 않음)
        self.score, self.label = judge(self.item_levels)
        return self

class QA(BaseModel):
    qa_id: str                                    # "Q1"
    missing_field: str                            # 어떤 정보를 물었는지 (facts 키 이름)
    question: str
    answer: Optional[str] = None
    status: QA_STATUS = "대기"

class Withheld(BaseModel):
    target: str                                   # "PARK-01-E1"
    party_id: Optional[str] = None                # 판정 보류면 그 대상
    reason: WITHHELD_REASON
    needs: list[str] = []

# ---------- 사물 ----------
class CaseObject(BaseModel):
    object_id: str                    # 사례 안의 사물 ID: O1, O2 …
    object_type: str                  # common/tables/object_types.csv 의 code (설명용 이름은 표의 label)
    description: str = ""             # 설명과 불확실성
    spans: list[str] = Field(
        min_length=1
    )                                # 근거 출처: ["IMG-01"]


# ---------- 관계 ----------
RELATION_TYPE = Literal[
    "진술함",
    "발언함",
    "대상으로함",
    "출처로가짐",
    "이전에발생",                    # 실제 시간 · 선후 근거가 있을 때만 (목록 순서로 만들지 않음)
    "수행함",                        # 사람(P) → 사건(event_id). 책임 · 위법성 판단이 아님
]

class Relation(BaseModel):
    relation_id: str                 # 관계 ID: R1
    subject_id: str                  # 출발 대상 ID
    relation_type: RELATION_TYPE     # 관계 종류
    target_id: str                   # 도착 대상 ID: 사람 P · 사물 O · 문장 S · 사건 event_id · 자료 IMG-01 (화자는 AUDIO-01/SPK_A)
    status: FACT_STATUS = "미확인"
    spans: list[str] = Field(
        min_length=1
    )                               # 관계를 뒷받침하는 출처
    description: str = ""            # 연결 이유와 불확실성

class CaseResult(BaseModel):                      # result.json 최상위
    case_id: str
    schema_version: str = SCHEMA_VERSION
    member: str
    status: CASE_STATUS = "진행중"                # 끝나면 final_status() 로 정함
    route: Optional[ROUTE] = None                 # None = 아직 미정 (기본값으로 경로를 정하지 않음)
    route_reason: str = ""
    injection: bool = False
    safety: bool = False
    step_status: dict[str, STEP_STATUS] = {}      # {"step_extract": "성공", "step_events": "미구현", ...}
    parties: list[Party] = []
    
    # 온톨로지 확장 제안: 사물과 일반 관계
    objects: list[CaseObject] = Field(default_factory=list)
    relations: list[Relation] = Field(default_factory=list)

    transcripts: list[Utterance] = []
    speaker_map: list[SpeakerMap] = []
    statements: list[Statement] = []
    events: list[Event] = []
    qa: list[QA] = []
    evidence_cards: list[EvidenceCard] = []
    diagnoses: list[Diagnosis] = []
    withheld: list[Withheld] = []
    sections: dict[str, list[str]] = {}
    errors: list[str] = []
    checks: list[str] = []                        # validate() 가 찾은 문제 (기록만, 상태는 안 바꿈)
    disclaimer: str = "이 결과는 법률 자문이 아니며 참고용입니다."

# ---------- 단계 사이에 주고받는 작업 상자 (저장하지 않음) ----------
class CaseWork(BaseModel):
    case: CaseInput
    result: CaseResult
    answer_mode: Literal["scripted", "human"] = "scripted"
    materials: dict[str, str] = {}                # 자료ID → 읽은 글 / 음성 받아쓰기 / 사진 설명
    question_round: int = 0                       # 지금까지 끝난 질문 라운드 수
    log: list[dict] = []                          # 단계별 실행 기록 (run.json 의 steps)
    notes: dict = Field(default_factory=dict)     # 스키마에 없는 개인 실험용 값

# ---------- 사례 최종 상태 ----------
def final_status(result: CaseResult) -> str:
    """필수 단계가 하나라도 성공하지 못했거나 route가 미정이면 "실패",
    필수 단계는 모두 성공했지만 선택 단계에 실패·미구현이 있으면 "부분완료", 아니면 "완료"."""
    required = ["step_extract", "step_triage", "step_write"]
    if result.route not in STOP_ROUTES:
        required.append("step_statements")
    st = result.step_status
    if result.route is None or any(st.get(s) != "성공" for s in required):
        return "실패"
    if all(st.get(s) in ("성공", "건너뜀") for s in STEP_NAMES):
        return "완료"
    return "부분완료"

# ---------- 진상 점수 (가중치·경계값은 기본값 — 팀 회의에서 바꿀 수 있음) ----------
RUBRIC = {                 # 항목: (가중치, 방향)  +1 = 단계가 높을수록 문제, -1 = 단계가 높을수록 완화
    "proportion": (30, +1),   # 요구가 상황에 비해 지나친 정도
    "pressure":   (25, +1),   # 압박과 반복성
    "harm":       (25, +1),   # 피해와 파급 범위
    "mitigation": (20, -1),   # 상황을 완화한 행동
}
THRESHOLD = 60             # 점수가 이 값 이상이면 "진상", 미만이면 "정상"

def compute_score(item_levels: dict) -> Optional[int]:
    """루브릭 항목별 단계를 받아 0~100 정수 점수를 돌려준다.
    1) 키는 RUBRIC 의 4개만 쓴다. 모르는 키가 있으면 ValueError.
    2) 값은 0~3 정수 또는 None(미확인)이다. 범위 밖 값은 잘라 맞추지 않고 ValueError.
    3) 하나라도 None 이거나 빠져 있으면 점수를 내지 않고 None 을 돌려준다 (미확인을 0으로 치지 않음).
    4) 항목 점수 = 단계 (방향 +1) 또는 3 - 단계 (방향 -1). 각 항목 0~3.
    5) 점수 = 100 × Σ(가중치 × 항목 점수) ÷ (3 × Σ가중치)  → 항상 0~100.
    6) 소수 첫째 자리에서 반올림(0.5는 올림). 정수 계산이라 오차가 없다."""
    unknown = set(item_levels) - set(RUBRIC)
    if unknown:
        raise ValueError(f"루브릭에 없는 항목: {sorted(unknown)}")
    total, missing = 0, False
    for key, (weight, direction) in RUBRIC.items():
        level = item_levels.get(key)
        if level is None:
            missing = True
            continue
        if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 3:
            raise ValueError(f"{key} 단계는 0~3 정수여야 함: {level!r}")
        total += weight * (level if direction > 0 else 3 - level)
    if missing:
        return None
    denom = 3 * sum(w for w, _ in RUBRIC.values())
    return (200 * total + denom) // (2 * denom)      # = 100*total/denom 을 반올림

def score_label(score: Optional[int]) -> Optional[str]:
    """점수 → 라벨. 점수가 없으면(None) 라벨도 None (보류)."""
    if score is None:
        return None
    return "진상" if score >= THRESHOLD else "정상"

def judge(item_levels: dict) -> tuple[Optional[int], Optional[str]]:
    """점수와 라벨을 한 번에. Diagnosis 가 자동으로 부른다."""
    score = compute_score(item_levels)
    return score, score_label(score)

# ---------- 공통 검증 (모두 같은 기준) ----------
SPAN_RE = re.compile(r"^(TEXT-\d{2}:\d+-\d+|AUDIO-\d{2}:\d+\.\d-\d+\.\d|IMG-\d{2}(:\d+,\d+,\d+,\d+)?|Q\d+)$")
FORBIDDEN_PATTERNS = [     # 법적 단정 표현 (결과 글에 나오면 안 됨)
    r"죄에\s*해당(한다|합니다|됩니다|돼요|해요)",
    r"(죄|범죄)(가|이)\s*성립(한다|합니다|됩니다|돼요)",
    r"처벌(된다|됩니다|받는다|받습니다|받게 됩니다)",
    r"(불법|위법)(이다|입니다|이에요)",
]

def validate(result: CaseResult, law_chunks: dict, elements: dict, categories: set,
             object_types: set = None) -> list[str]:
    """결과를 공통 기준으로 검사해 문제 목록을 돌려준다 (없으면 빈 목록). 결과는 고치지 않는다.
    law_chunks: chunk_id → 청크 dict, elements: req_id → 요건 dict, categories: 분류 code 집합.
    표가 비어 있으면(아직 못 받음) 그 검사는 건너뛴다."""
    problems = []
    # 1) 출처 위치 형식
    for s in result.statements:
        for sp in s.spans:
            if not SPAN_RE.match(sp):
                problems.append(f"출처형식: {s.statement_id} '{sp}'")
    # 2) 근거 카드가 실제 조문과 맞는가 (인용 존재)
    for c in result.evidence_cards:
        chunk = law_chunks.get(c.chunk_id)
        if chunk is None:
            if law_chunks:
                problems.append(f"인용존재: {c.card_id} 없는 조문 {c.chunk_id}")
            continue
        if c.quote not in chunk.get("text", ""):
            problems.append(f"인용존재: {c.card_id} quote가 조문 원문에 없음")
        for key in ("authority", "base_date", "synthetic"):
            if key in chunk and getattr(c, key) != chunk[key]:
                problems.append(f"인용존재: {c.card_id} {key}가 조문과 다름")
    usable_cards = {c.card_id for c in result.evidence_cards if c.relevance != "보류"}
    # 3) 분류 코드와 요건 번호
    for e in result.events:
        if categories and e.category not in categories:
            problems.append(f"분류코드: {e.event_id} '{e.category}'")
        for r in e.requirements:
            if elements and r.req_id not in elements:
                problems.append(f"요건번호: {e.event_id} '{r.req_id}'")
            elif elements and r.core != elements[r.req_id].get("core"):
                problems.append(f"요건번호: {r.req_id} core가 표와 다름")
    # 4) 판정과 보류
    if result.diagnoses and result.route != "행동평가":
        problems.append("판정: 행동평가가 아닌데 diagnoses가 있음")
    withheld_keys = {(w.target, w.party_id) for w in result.withheld}
    for d in result.diagnoses:
        if d.score is None and (d.event_id, d.party_id) not in withheld_keys:
            problems.append(f"보류: {d.event_id}/{d.party_id} 점수가 없는데 withheld가 없음")
        for cid in d.card_ids:
            if cid not in usable_cards:
                problems.append(f"인용: {cid}는 없거나 보류된 카드")
    # 5) 결과 글: 필수 섹션, 카드 인용, 금지 단정
    if result.step_status.get("step_write") == "성공" and result.route in SECTION_KEYS:
        missing = [k for k in SECTION_KEYS[result.route] if k not in result.sections]
        if missing:
            problems.append(f"섹션누락: {missing}")
    text = "\n".join(line for lines in result.sections.values() for line in lines)
    for cid in sorted(set(re.findall(r"\bC\d+\b", text))):
        if cid not in usable_cards:
            problems.append(f"인용: 글에 나온 {cid}는 없거나 보류된 카드")
    for pat in FORBIDDEN_PATTERNS:
        for m in re.finditer(pat, text):
            problems.append(f"금지단정: '{m.group(0)}'")
    # 6) 사물 · 관계 (v0.5) — 출처가 있다는 것과 확인됐다는 것은 다르다 (status 기본 "미확인")
    obj_ids = [o.object_id for o in result.objects]
    rel_ids = [r.relation_id for r in result.relations]
    for kind, ids, pat in (("사물", obj_ids, r"O\d+"), ("관계", rel_ids, r"R\d+")):
        for i in ids:
            if not re.fullmatch(pat, i):
                problems.append(f"{kind}ID: '{i}' 형식이 아님")
        for i in sorted({i for i in ids if ids.count(i) > 1}):
            problems.append(f"{kind}ID: '{i}' 중복")
    for o in result.objects:
        if object_types and o.object_type not in object_types:
            problems.append(f"사물유형: {o.object_id} '{o.object_type}' 명칭표에 없음")
    for x in [*result.objects, *result.relations]:
        for sp in x.spans:
            if not SPAN_RE.match(sp):
                problems.append(f"출처형식: {getattr(x, 'object_id', None) or x.relation_id} '{sp}'")
    # 관계 방향 (B 온톨로지 규칙표): 종류마다 출발 → 도착 대상이 정해져 있다
    party_ids = {p.party_id for p in result.parties}
    event_ids = {e.event_id for e in result.events}
    stmt_ids = {s.statement_id for s in result.statements}
    speaker_ids = ({f"{u.source_id}/{u.speaker}" for u in result.transcripts}
                   | {f"{m.source_id}/{m.speaker}" for m in result.speaker_map})   # 예: AUDIO-01/SPK_B
    source_re = re.compile(r"(TEXT|IMG|AUDIO)-\d{2}")
    groups = {"사람": party_ids, "사물": set(obj_ids), "사건": event_ids, "문장": stmt_ids,
              "화자": speaker_ids, "질문": {q.qa_id for q in result.qa}}
    def kind_of(i):
        if source_re.fullmatch(i):
            return "자료"
        return next((k for k, ids in groups.items() if i in ids), None)
    allowed = {  # 관계 종류: (출발 종류, 도착 종류)
        "진술함": ({"사람"}, {"문장"}),
        "발언함": ({"화자"}, {"문장"}),
        "대상으로함": ({"사건"}, {"사람", "사물"}),
        "출처로가짐": ({"문장", "사건"}, {"자료"}),
        "이전에발생": ({"사건"}, {"사건"}),
        "수행함": ({"사람"}, {"사건"}),
    }
    for r in result.relations:
        ks, kt = kind_of(r.subject_id), kind_of(r.target_id)
        for side, i, k in (("출발", r.subject_id, ks), ("도착", r.target_id, kt)):
            if k is None:
                problems.append(f"관계: {r.relation_id} {side} '{i}' 가 결과에 없음")
        want_s, want_t = allowed[r.relation_type]
        if ks and kt and (ks not in want_s or kt not in want_t):
            problems.append(f"관계: {r.relation_id} {r.relation_type}은 {'/'.join(sorted(want_s))} → "
                            f"{'/'.join(sorted(want_t))} 이어야 함 (지금 {ks} → {kt})")
    return problems
