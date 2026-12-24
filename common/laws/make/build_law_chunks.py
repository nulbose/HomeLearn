"""법령 PDF → law_chunks.jsonl (코딩 가이드 v0.4 6.5절 9칸 + 261126 새 칸 6개 = 15칸).

261126 v2 (결정 15 일괄): 조문 5개 추가(형법 20 · 310, 민법 263 · 759, 집합건물법 2조 6호), 판례 2016도12563 뺌 · 15건 넣음,
    새 칸 fields · fields_draft · requirement_note · case_part · case_outcome · search_text (make/chunk_meta.json 에서).
    앞 9칸은 그대로라 core.load_tables · steps/evidence.py 는 고칠 것 없음. 옛 판: law_chunks_v181_261126.jsonl

261214 새 판 (--edition): 새 판 파일을 따로 만듦.
    make/edition_v234_261214.json = 준칙 83조 1호를 목 단위로 쪼개기 + 주차장관리규정(2017 표준안) 14조 8줄 넣기 (보람 12/14).
    python3 make/build_law_chunks.py --edition make/edition_v234_261214.json --out law_chunks_v234_261214.jsonl
261216 짧은 문맥 판: make/edition_v234s_261216.json (v234 + search_text 머리말은 20자 이하 줄만).

261217 기본 판 바꿈 (총괄 · 보람 "시작해", 바꾸는 날 1단계): 기본 판 = v234s (234줄).
    --edition 없이 돌리면 make/edition_v234s_261216.json 으로 law_chunks.jsonl 을 만듦 (= law_chunks_v234s_261216.jsonl 과 같음).
    옛 216줄 판은 --edition none 으로 다시 만들 수 있음 (기본 판 이름에는 못 씀, --out 에 새 이름):
    python3 make/build_law_chunks.py --edition none --out 어딘가/law_chunks_v216.jsonl --report-dir 어딘가
    보관본: law_chunks_v216_261126.jsonl · law_chunks_history_v216_261126.json · index_v216_261126/ · make/build_report_v216_261126.txt
261224 흡연 조문 새 판 (보람 결정 12/24 · 총괄 허락): make/edition_v244s_261224.json = v234s + 공용공간 흡연 근거 조문.
    판 설정의 add_sources(새 판 전용 조문 · SOURCES 의 edition_only 줄) · source_patches(있는 조에 항 · 호 더 고르기)로 넣음.
    기본 판(설정에 두 칸이 없음)은 그대로. 새 판 전용 PDF 는 따로 읽음 → 기본 판 줄의 띄어쓰기 판단이 흔들리지 않음.
    python3 make/build_law_chunks.py --edition make/edition_v244s_261224.json --out law_chunks_v244s_261224.jsonl

사용 (common/laws 폴더에서):
    python3 make/build_law_chunks.py
    python3 check/check_law_chunks.py    # 완료 기준 검사
    python3 make/build_law_chunks.py --pdf-dir 다른/폴더 --report-dir 다른/폴더   # 위치를 바꿀 때 (Colab 등)

- PDF는 common/laws/rawdata/ 에 둡니다 (없으면 ~/Downloads 에서도 찾음).
  국가법령정보센터에서 받은 PDF 이름 그대로 두면 됩니다. 예: 형법(법률)(제22007호)(20261002).pdf
- PDF가 없는 법령은 건너뛰고, 마지막에 "PDF 없음" 목록을 보여 줍니다.
- 조 제목이 예상과 다르면(⚠ 항목 번호가 틀린 경우) 넣지 않고 "확인 필요" 목록에 남깁니다.
- 결과: common/laws/law_chunks.jsonl (core.load_tables 가 바로 읽음) · 그 옆에 law_chunks_history.json(개정 표시)
  보고서: make/build_report.txt
"""

# %% 1. 준비 ---------------------------------------------------------------
import argparse
import copy
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/make, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)
for _p in [ROOT] + [ROOT / s for s in ("make", "review", "precedent", "dense", "check")]:   # 묶음 폴더끼리 서로 불러 쓰게
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from parse_law_pdf import parse_law_pdfs

# 위치는 여기 한 곳에서만 정함 (명령줄 --pdf-dir · --report-dir 로 바꿀 수 있음)
PDF_DIRS = [ROOT / "rawdata", Path.home() / "Downloads"]   # PDF 찾는 곳 (앞에서부터)
REPORT_DIR = HERE                                          # build_report.txt 쓰는 곳 (law_chunks_history.json 은 결과 jsonl 옆)
OUT_DEFAULT = ROOT / "law_chunks.jsonl"                    # 결과 조문 파일
DEFAULT_EDITION = HERE / "edition_v234s_261216.json"       # 기본 판을 만드는 설정 (261217 바꾸는 날부터, 전에는 설정 없음 = 216줄)
FIXES_FILE = HERE / "spacing_fixes.tsv"                    # PDF 줄바꿈 띄어쓰기 예외표 (사람이 검토해서 적음)
ANNEX_FILE = HERE / "annex_tables.json"                    # 별표 표의 칸 값 (PDF 원문 그대로 옮김)
CASE_CHUNKS = ROOT / "rawdata" / "판례" / "case_chunks_draft.jsonl"   # 고른 판례 조각 (법령 줄 뒤에 덧붙임, 261123 보람 결정으로 합침)
META_FILE = HERE / "chunk_meta.json"                       # 새 칸 원본: 분야 꼬리표 · 요건 메모 · 판례 결론 (261126 결정 15)

# 한 줄 칸 (261126 v2: 9칸 + 새 칸 6개). 앞 9칸은 그대로라 core.load_tables · 근거 찾기는 고칠 것 없음
BASE_FIELDS = ["chunk_id", "doc_id", "authority", "title", "section", "text", "base_date", "source_url", "synthetic"]
NEW_FIELDS = [
    "fields",            # 분야 꼬리표 목록 (점검 결과 xlsx '최종 분야', 새 줄은 초안)
    "fields_draft",      # true = 사람이 아직 확인 안 한 초안 꼬리표
    "requirement_note",  # 검토할 요건 메모 (원문 text 와 따로, 단정하지 않는 문구). 없으면 ""
    "case_part",         # 판례 text 를 가져온 칸 "판결요지" | "판시사항". 판례가 아니면 ""
    "case_outcome",      # 판례 결론과 누구에게 유리한지 (원문 아님, 요약). 판례가 아니면 ""
    "search_text",       # 검색용 글: 법 이름 + 조 제목 + (호면 그 위 머리말) + 원문 / 판례는 doc_id + 원문. text 는 카드 표시용 그대로
]
ALL_FIELDS = BASE_FIELDS + NEW_FIELDS

# %% 2. 모을 조문 목록 (작업 지시 문서 2절) ------------------------------------
#    law: PDF 이름 앞부분(법령명) · short: chunk_id 약칭 · articles: (조, 의n, 제목에 들어 있어야 할 말)
#    제목 확인 말이 틀리면 그 조문은 넣지 않고 "확인 필요"로 남김 (⚠ 항목 번호 확인용)
SOURCES = [
    {"law": "형법", "short": "형법", "authority": "법령", "priority": 1,
     "articles": [(260, 0, "폭행"), (283, 0, "협박"), (307, 0, "명예훼손"), (311, 0, "모욕"),
                  (366, 0, "손괴"), (314, 0, "업무방해"), (185, 0, "교통방해"),
                  (257, 0, "상해"), (262, 0, "폭행치사상"), (319, 0, "주거침입"),      # 261116 추가: SMOKE-01 다침 · 문 앞까지 찾아옴
                  (329, 0, "절도"),                                       # 261117 추가: 복도 택배 도난 (엘리베이터·복도 보강 A-1)
                  (20, 0, "정당행위"), (310, 0, "위법성의 조각")]},          # 261126 추가 (결정 15): 판례 1-1 2025고합241 · 3-8 2024도14555 의 참조조문
    {"law": "민법", "short": "민법", "authority": "법령", "priority": 2,
     "articles": [(217, 0, "매연"), (750, 0, "불법행위"),
                  (214, 0, "방해"), (751, 0, "재산 이외의 손해"),          # 261116 추가: 214 = 그만해 달라는 청구(217과 짝) · 751 = 위자료 (총괄 결정)
                  (263, 0, "공유물의 사용"), (759, 0, "동물의 점유자")]},    # 261126 추가 (결정 15): 판례 1-4 2021가합24985 · 3-14 2007가단82390 의 참조조문
    # 261126 추가 (결정 15): 판례 1-4 2021가합24985(상가 차량 주차장 출입 통제)의 참조조문 — 제2조 제6호(대지사용권)만
    {"law": "집합건물의 소유 및 관리에 관한 법률", "short": "집합건물법", "authority": "법령", "priority": 3,
     "articles": [(2, 0, "정의")],
     "split_items": {(2, 0): [0]},                                         # 제2조는 항이 없음 → 호 단위
     "keep_only": {(2, 0): ["집합건물법-2-0-6"]}},                         # 제6호 '대지사용권'만 (머리말은 search_text 에만 붙임)
    {"law": "공동주택관리법", "short": "공주법", "authority": "법령", "priority": 2,
     "articles": [(18, 0, "관리규약"), (20, 0, "층간소음"), (20, 2, "간접흡연")]},
    {"law": "공동주택 층간소음의 범위와 기준에 관한 규칙", "short": "층간소음규칙", "authority": "법령", "priority": 2,
     "articles": [(2, 0, "범위"), (3, 0, "기준")]},                       # ⚠ 별표(데시벨 표)는 PDF 표라 따로 확인
    {"law": "국민건강증진법", "short": "건강증진법", "authority": "법령", "priority": 3,
     "articles": [(9, 0, "금연"), (34, 0, "과태료")],
     "keep_if": "공동주택",                                                # "공동주택"이 들어 있는 항만 넣음 (총괄 결정 261115)
     "keep_ids": {                                                         # 규칙 예외 (총괄 승인 261115)
         "건강증진법-9-8": "금연구역 흡연 금지 — 공동주택 금연구역 과태료(시행령 별표 5 바목 2)가 바로 이 항 위반이라서",
         "건강증진법-34-3": "제9조제8항 위반 과태료(10만원 이하)의 근거 항 — 시행령 별표 5 바목의 '근거 법조문'",
     }},
    {"law": "경범죄 처벌법", "short": "경범죄법", "authority": "법령", "priority": 3,
     "articles": [(3, 0, "경범죄")],
     "split_items": {(3, 0): [1]}},                                        # 제3조 제1항만 호 단위로 나눔 (호 41개, 인근소란 = 제21호) — 총괄 결정 261115
    {"law": "소방기본법", "short": "소방기본법", "authority": "법령", "priority": 3,
     "articles": [(21, 2, "전용구역"), (56, 0, "과태료")],                 # 56조는 ③(전용구역 방해 100만원)만 — 261116
     "keep_only": {(56, 0): ["소방기본법-56-3"]}},
    {"law": "소방기본법 시행령", "short": "소방기본법시행령", "authority": "법령", "priority": 3,
     "articles": [(7, 14, "방해행위")]},                                   # 전용구역 방해행위 기준 (PARK-06) — 261116
    {"law": "소방시설 설치 및 관리에 관한 법률", "short": "소방시설법", "authority": "법령", "priority": 3,
     "articles": [(16, 0, "피난시설"), (61, 0, "과태료")],                 # 61조는 ① 머리말 + 제3호(피난시설 위반 300만원)만 — 261116
     "split_items": {(61, 0): [1]},
     "keep_only": {(61, 0): ["소방시설법-61-1", "소방시설법-61-1-3"]}},
    {"law": "공동주택관리법 시행령", "short": "공주법시행령", "authority": "법령", "priority": 3,
     "articles": [(19, 0, "관리규약")],                                    # ② 머리말 + 제2호(공용부분 물건 적재 동의)만 — 준칙 제83조의 근거, 261116
     "split_items": {(19, 0): [2]},
     "keep_only": {(19, 0): ["공주법시행령-19-2", "공주법시행령-19-2-2"]}},
    {"law": "정보통신망 이용촉진 및 정보보호 등에 관한 법률", "short": "정통망법", "authority": "법령", "priority": 3,
     "articles": [(70, 0, "벌칙")]},                                       # 단지 채팅방 사진·글 게시 (PARK 사례) — 총괄 결정 261115. 원문 조 제목이 '벌칙'(①② 명예훼손)
    {"law": "스토킹범죄의 처벌 등에 관한 법률", "short": "스토킹처벌법", "authority": "법령", "priority": 3,   # 반복 방문·위협 — 261116
     "articles": [(2, 0, "정의"), (18, 0, "스토킹범죄")],
     "split_items": {(2, 0): [0]},                                         # 제2조는 항이 없음 → 호 단위
     "keep_only": {(2, 0): ["스토킹처벌법-2-0", "스토킹처벌법-2-0-1", "스토킹처벌법-2-0-2"],   # 머리말 · 스토킹행위 · 스토킹범죄
                   (18, 0): ["스토킹처벌법-18-1", "스토킹처벌법-18-2"]}},   # ③ 삭제는 뺌
    # 261117 추가 (엘리베이터·복도 보강 A-5): 공동주택 공용공간(엘리베이터 등)에서 반려견 목줄·배설물 — 준칙에는 이 조항이 없음
    {"law": "동물보호법", "short": "동물보호법", "authority": "법령", "priority": 3,
     "articles": [(16, 0, "등록대상동물의 관리"), (101, 0, "과태료")],
     "split_items": {(16, 0): [2], (101, 0): [4]},
     "keep_only": {(16, 0): ["동물보호법-16-2", "동물보호법-16-2-1", "동물보호법-16-2-3"],      # ② 머리말 · 목줄 안전조치 · 배설물(엘리베이터·계단)
                   (101, 0): ["동물보호법-101-4", "동물보호법-101-4-4", "동물보호법-101-4-6"]}},   # ④ 50만원 머리말 · 안전조치 위반 · 배설물 위반
    {"law": "동물보호법 시행규칙", "short": "동물보호법시행규칙", "authority": "법령", "priority": 3,
     "articles": [(11, 0, "안전조치")]},                                   # 목줄 2m · 공동주택 건물 내부 공용공간에서는 안거나 목덜미 잡기
    # 관리규약 준칙: 한글 문서 PDF라 parse_rule_pdf.py 로 읽음. 파일 이름이 법령 PDF 이름 규칙과 달라서 pdf_name 으로 지정
    {"law": "서울특별시 공동주택관리규약 준칙", "short": "규약-서울준칙", "authority": "계약·규약", "priority": 2,
     "parser": "rule", "pdf_name": "서울특별시 공동주택관리규약 준칙(고시)(19차개정)(20260331).pdf",
     "effective_date": "2026-03-31", "source_url": "https://openapt.seoul.go.kr/boardForm/boardDetail.do",
     "articles": [(5, 0, "공용부분"), (83, 0, "동의기준"), (89, 2, "괴롭힘"), (92, 0, "생활 안내"),
                  (93, 0, "간접흡연"), (94, 0, "간접흡연"), (98, 0, "층간소음"), (99, 0, "층간소음관리위원회"),
                  (100, 0, "층간소음관리위원회"), (101, 0, "층간소음"),             # 1차 후보 (총괄이 목차에서 고름, 261115)
                  (23, 0, "의무"), (102, 0, "벌칙")],                       # 261116 추가: 입주자 의무 · 규약 위반 때 조치(위반금)
     "split_items": {(83, 0): [0]},                                        # 제83조는 항이 없음 → 호 단위로 나눔 (0 = 항 없음) — 총괄 결정 261115
     "keep_only": {(23, 0): ["규약-서울준칙-23-1", "규약-서울준칙-23-2", "규약-서울준칙-23-3"]}},   # ④⑤(관리비·점검 출입)는 뺌
    # 261214 새 판 전용 (--edition 일 때만 줄이 생김): 서울시 주차장관리규정 표준안(2017. 7). PDF 글에 띄어쓰기가 하나도 없어서
    # 자동으로 읽지 않음(manual) → 글은 edition 파일의 manual_rows 에 손으로 적음(띄어쓰기만 되살림). 검사 ⑤가 이 PDF와 띄어쓰기 무시로 대조
    {"law": "서울특별시 주차장관리규정(안)", "short": "규약-서울주차", "authority": "계약·규약", "priority": 2,
     "parser": "rule", "manual": True, "pdf_name": "주차장관리규정(2017년 표준안).pdf", "articles": []},
    # 261224 새 판 전용 (edition 의 add_sources 에 약칭이 있을 때만 줄이 생김): 공동주택 금연구역 지정 절차 · 안내표지
    # 서울 준칙에 공용공간 흡연 금지 조항이 없어서, 공용공간 흡연의 근거(건강증진법 9조⑤⑧)를 받치는 절차 조문 (보람 결정 12/24, 총괄 허락)
    {"law": "국민건강증진법 시행규칙", "short": "건강증진법시행규칙", "authority": "법령", "priority": 3, "edition_only": True,
     "articles": [(6, 2, "공동주택 금연구역의 지정"), (6, 3, "공동주택 금연구역 안내표지")]},
]


def sources_for(edition):
    """판에 따라 쓸 조문 목록 (261224). 기본 판 · 설정에 두 칸이 없는 판 = edition_only 가 아닌 줄만 (예전과 똑같음).
    add_sources = 새 판 전용 줄(edition_only)의 약칭 목록 · source_patches = {약칭: {article, split_items_add, keep_only_add}}
    (있는 조에서 항을 호 단위로 더 나누고, 고를 줄을 더함). SOURCES 자체는 바꾸지 않음 (복사본을 고침)"""
    edition = edition or {}
    add = set(edition.get("add_sources", []))
    unknown = add - {s["short"] for s in SOURCES if s.get("edition_only")}
    if unknown:
        raise ValueError(f"add_sources 에 SOURCES 의 새 판 전용 줄이 아닌 약칭: {sorted(unknown)}")
    out = [copy.deepcopy(s) for s in SOURCES if not s.get("edition_only") or s["short"] in add]
    for short, p in edition.get("source_patches", {}).items():
        hits = [s for s in out if s["short"] == short and not s.get("manual")]
        if len(hits) != 1:
            raise ValueError(f"source_patches {short}: SOURCES 에 이 약칭 줄이 {len(hits)}개")
        s, key = hits[0], tuple(p["article"])
        if key not in {(a, b) for a, b, _ in s["articles"]}:
            raise ValueError(f"source_patches {short}: 제{key[0]}조가 articles 에 없음")
        s.setdefault("split_items", {})[key] = sorted(set(s.get("split_items", {}).get(key, [])) | set(p.get("split_items_add", [])))
        if p.get("keep_only_add"):
            only = s.setdefault("keep_only", {}).setdefault(key, [])
            only += [c for c in p["keep_only_add"] if c not in only]
    return out

# 개정 표시: <개정 1995. 12. 29.>, <신설 …>, [제목개정 …], [전문개정 …] (표시 안 줄바꿈 포함)
HISTORY_RE = re.compile(r"\s*(<(?:개정|신설|타법개정)[^>]*>|\[(?:제목개정|전문개정|본조신설|종전)[^\]]*\])", re.S)
MARKS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


# %% 3. PDF 찾기 ------------------------------------------------------------
def find_pdf(law):
    """'형법(법률)(제…호)(YYYYMMDD).pdf' 모양과 딱 맞는 파일만 고름. 여러 개면 시행일이 가장 늦은 것.
    '… [별표] ….pdf', '… (1).pdf', '… 시행령(…).pdf' 처럼 모양이 다른 파일은 고르지 않음."""
    shape = re.compile(re.escape(law) + r"\([^()]+\)\(제\d+호\)\((\d{8})\)\.pdf")
    found = []
    for d in PDF_DIRS:
        if d.exists():
            for p in d.glob("*.pdf"):
                m = shape.fullmatch(unicodedata.normalize("NFC", p.name))
                if m:
                    found.append((m.group(1), p))
    return max(found)[1] if found else None


def find_source_pdf(src):
    """SOURCES 한 줄의 PDF. pdf_name 이 있으면 그 이름 그대로 찾고, 없으면 find_pdf 규칙으로."""
    if not src.get("pdf_name"):
        return find_pdf(src["law"])
    for d in PDF_DIRS:
        if d.exists():
            for p in d.glob("*.pdf"):
                if unicodedata.normalize("NFC", p.name) == src["pdf_name"]:
                    return p
    return None


def source_of(chunk_id):
    """chunk_id → SOURCES 한 줄 (약칭이 가장 길게 맞는 것. '규약-서울준칙-93-1' 처럼 약칭에 '-'가 있어도 됨)"""
    hits = [s for s in SOURCES if chunk_id.startswith(s["short"] + "-") or chunk_id == s["short"]]
    return max(hits, key=lambda s: len(s["short"])) if hits else None


# %% 4. 조문 하나 → 줄 여러 개 (항이 있으면 항마다 한 줄) ---------------------
def split_history(text):
    """본문에서 개정 표시를 떼어 (본문, [표시…])로 돌려줌."""
    history = [re.sub(r"\s+", " ", m.strip()) for m in HISTORY_RE.findall(text)]
    return HISTORY_RE.sub("", text).strip(), history


ITEM_RE = re.compile(r"\n(?=\d+\.(?:\s|[「“(]))")              # 호: 줄 첫머리 "1. " "21. " (준칙은 "1.「…"처럼 붙기도 함)


def split_items(part):
    """항 하나 → (첫 문장, [(호 번호, 호 원문), ...]). 호 번호가 1부터 빠짐없이 이어지지 않으면 오류."""
    head, *items = ITEM_RE.split(part)
    got = [(int(re.match(r"(\d+)\.", it).group(1)), it.strip()) for it in items]
    if [n for n, _ in got] != list(range(1, len(got) + 1)):
        raise ValueError(f"호 번호가 1부터 이어지지 않음: {[n for n, _ in got]}")
    return head.strip(), got


def to_chunks(art, src):
    base = f"{src['short']}-{art['article_no']}" + (f"의{art['article_sub']}" if art["article_sub"] else "")
    section = art["article_id"]                                    # "제260조" / "제20조의2"
    url = src.get("source_url") or "https://www.law.go.kr/" + quote(f"법령/{art['law_name']}/{section}")   # 법령은 그 조문으로 바로 가는 주소
    body, history = split_history(art["text"])
    parts = re.split(r"\n(?=[" + MARKS + "])", body) if body[:1] in MARKS else [body]
    split_paras = src.get("split_items", {}).get((art["article_no"], art["article_sub"]), [])

    def row(cid, sec, text):
        return {
            "chunk_id": cid,
            "doc_id": art["law_name"],
            "authority": src["authority"],
            "title": art["title"],
            "section": sec,
            "text": text,                                          # 원문 그대로 (항 번호 ①, 호 번호 21. 포함)
            "base_date": art["effective_date"],
            "source_url": url,
            "synthetic": False,
        }

    rows = []
    for part in parts:
        part = part.strip()
        n = MARKS.index(part[0]) + 1 if part[:1] in MARKS else None
        cid, sec = (f"{base}-{n}", f"{section} 제{n}항") if n else (base, section)
        if n is None and 0 in split_paras:                         # 항 없는 조의 호 단위: 머리말 -0, 호 -0-호 (0 = 항 없음)
            head, items = split_items(part)
            rows.append(row(f"{base}-0", section, head))
            rows += [dict(row(f"{base}-0-{k}", f"{section} 제{k}호", text), _head=head) for k, text in items]
        elif n in split_paras:                                     # 호 단위: 항 첫 문장 한 줄 + 호마다 한 줄
            head, items = split_items(part)                        # _head = 그 위 머리말 (search_text 에만 씀, 저장 전에 뺌 · 11/26)
            rows.append(row(cid, sec, head))
            rows += [dict(row(f"{cid}-{k}", f"{sec} 제{k}호", text), _head=head) for k, text in items]
        else:
            rows.append(row(cid, sec, part))
    return rows, history


# %% 5. 띄어쓰기 예외표 적용 ---------------------------------------------------
UNNEEDED_FIXES = []                                        # 이미 맞아서 필요 없어진 예외 (빌드 때 채움 → spacing_fixes_status.json)
FIX_STATUS_FILE = HERE / "spacing_fixes_status.json"


def load_fixes():
    """spacing_fixes.tsv → [{chunk_id, 앞, 뒤, 처리, 이유}, ...] (파일이 없으면 빈 목록)"""
    if not FIXES_FILE.exists():
        return []
    import csv
    return list(csv.DictReader(FIXES_FILE.open(encoding="utf-8"), delimiter="\t"))


def fix_forms(fix):
    """(지금 모양, 고친 모양). 띄움 = 붙어 있는 걸 띄움, 붙임 = 띄어 있는 걸 붙임"""
    joined, spaced = fix["앞"] + fix["뒤"], fix["앞"] + " " + fix["뒤"]
    return (joined, spaced) if fix["처리"] == "띄움" else (spaced, joined)


def edition_only_id(chunk_id):
    """새 판 전용 조문(SOURCES 의 edition_only 줄)의 chunk_id 인지 (261224)"""
    src = source_of(chunk_id)
    return bool(src and src.get("edition_only"))


def apply_fixes(rows):
    """예외 하나가 그 chunk 의 text 에서 정확히 한 번 맞아야 함. 0번·2번 이상이면 오류로 멈춤
    (오래된 예외가 조용히 남거나 엉뚱한 자리를 고치지 않게)."""
    by_id = {r["chunk_id"]: r for r in rows}
    UNNEEDED_FIXES.clear()
    for fx in load_fixes():
        row = by_id.get(fx["chunk_id"])
        if row is None and edition_only_id(fx["chunk_id"]):       # 새 판 전용 줄의 예외: 그 줄이 없는 판(기본 판 등)에서는 건너뜀 (261224)
            continue
        if row is None:
            raise ValueError(f"띄어쓰기 예외: {fx['chunk_id']} 줄이 없음")
        before, after = fix_forms(fx)
        n = row["text"].count(before)
        if n == 0 and row["text"].count(after) == 1:               # 이미 고친 모양 (PDF를 더 넣으면 띄어쓰기 판단이 맞아지기도 함, 261116)
            UNNEEDED_FIXES.append(f"{fx['chunk_id']} '{after}'")   # 통과는 시키되 알림으로 남김 (check ⑦ 에서 보여 줌)
            continue
        if n != 1:
            raise ValueError(f"띄어쓰기 예외: {fx['chunk_id']} 에서 '{before}' 가 {n}번 맞음 (정확히 1번이어야 함)")
        row["text"] = row["text"].replace(before, after)
    return len(load_fixes())


# %% 6. 별표 (표 전용 처리) -----------------------------------------------------
#    표는 PDF 글자를 뽑으면 칸이 흩어지므로, 칸 값은 annex_tables.json 에 원문 그대로 적어 두고
#    정해진 틀로 이어 표 1줄을 만듦. 비고는 PDF 글을 그대로 항목마다 1줄.
def load_annex():
    return json.loads(ANNEX_FILE.read_text(encoding="utf-8"))["tables"] if ANNEX_FILE.exists() else []


def annex_lines(t):
    """별표 PDF에서 '[별표]' 줄부터 끝까지의 줄 (줄 끝 공백은 남김 — 띄어쓰기 판단에 씀)"""
    import pymupdf
    pdf = find_source_pdf({"pdf_name": t["pdf_name"]})
    if pdf is None:
        return None, []
    lines = [l for page in pymupdf.open(pdf) for l in page.get_text().split("\n")]
    start = next(i for i, l in enumerate(lines) if "[별표" in l)     # "[별표]" · "[별표 5]" 머리 줄부터 (앞쪽 법령 머리말은 뺌)
    return pdf, lines[start:]


def pick_segments(t):
    """pick 표의 칸 묶음 — 묶음마다 PDF에서 끊김 없이 이어진 글자여야 하고, 이 순서로 나와야 함"""
    return [[t["group"], t["unit"]] + t["head"] + t["counts"],      # 표 머리 (단위·위반 횟수)
            [t["parent"], t["basis"]],                              # 위 항목 + 근거 법조문
            [t["row"]] + t["values"]]                               # 고른 행 + 금액


def pick_text(t):
    """고른 행 하나 → 표 1줄"""
    cells = ", ".join(f"{c} {v}" for c, v in zip(t["counts"], t["values"]))
    return (f"{t['title']} {t['group']} {t['unit']} {t['parent']} (근거 법조문: {t['basis']}) — "
            f"{t['row']}: {t['head'][2]} {cells}")


def table_text(t):
    """칸 값 → 표 1줄. 첫 지표에만 시간대를 붙이고, 지표는 ' / ', 구분은 '. ' 로 이음"""
    cols, out, first = t["columns"], [], True
    for row in t["rows"]:
        parts = []
        for m in row["measures"]:
            cells = [f"{c['name']}{c['time'] if first else ''} {v}" for c, v in zip(cols, m["values"])]
            parts.append(f"{m['name']}: " + ", ".join(cells))
            first = False
        out.append(f"{row['kind']} — " + " / ".join(parts))
    return f"{t['caption']} " + ". ".join(out)


def annex_notes(t, lines):
    """비고 1~N → ([(번호, 원문)], 이음 자리). 줄 끝에 공백이 있으면 띄움, 없으면 붙임 (이 PDF는 낱말 경계 줄 끝에 공백을 남김)"""
    i = next(k for k, l in enumerate(lines) if l.strip() == t["notes_start"])
    items, joins = [], []
    for raw in lines[i + 1:]:
        if not raw.strip():
            continue
        if re.match(r"\d+\.\s", raw.strip()):
            items.append(raw.strip() + (" " if raw.endswith(" ") else ""))
        elif items:
            prev, space = items[-1], items[-1].endswith(" ")
            joins.append((prev.rstrip()[-10:], raw.strip()[:10], space, prev.split()[-1], raw.split()[0]))
            items[-1] = prev.rstrip() + (" " if space else "") + raw.strip() + (" " if raw.endswith(" ") else "")
    got = [(int(re.match(r"(\d+)\.", it).group(1)), it.strip()) for it in items]
    if [n for n, _ in got] != list(range(1, t["notes_count"] + 1)):
        raise ValueError(f"별표 비고 번호가 1~{t['notes_count']} 가 아님: {[n for n, _ in got]}")
    return got, joins


def annex_rows(t):
    """별표 하나 → (줄 목록, 보고 한 줄). PDF가 없으면 ([], None)"""
    pdf, lines = annex_lines(t)
    if pdf is None:
        return [], None
    base = {"doc_id": t["law"], "authority": t["authority"], "title": t["title"],
            "base_date": t["base_date"], "source_url": t["source_url"], "synthetic": False}

    def row(cid, sec, text):
        return {"chunk_id": cid, "doc_id": base["doc_id"], "authority": base["authority"], "title": base["title"],
                "section": sec, "text": text, "base_date": base["base_date"],
                "source_url": base["source_url"], "synthetic": False}

    if t.get("type") == "pick":                                    # 표에서 행 하나만 고름 (비고 없음)
        out = [row(t["id"], t["section"], pick_text(t))]
    else:                                                          # 표 전체 1줄 + 비고 항목마다 1줄
        out = [row(f"{t['short']}-별표-표", t["section"], table_text(t))]
        notes, _ = annex_notes(t, lines)
        out += [row(f"{t['short']}-별표-비고-{n}", f"{t['section']} 비고 제{n}호", text) for n, text in notes]
    return out, f"{t['law']} {t['section']} → {', '.join(r['chunk_id'] for r in out)}  [시행 {t['base_date']}, {pdf.name}]"


def annex_ids(t):
    """별표 하나가 만드는 chunk_id 의 앞부분 (검사에서 별표 줄을 알아보려고)"""
    return t["id"] if t.get("type") == "pick" else f"{t['short']}-별표-"


# %% 6-1. 새 칸 붙이기 (261126 결정 15) ---------------------------------------------
def load_meta(path=META_FILE):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def case_key(chunk_id):
    """'판례-대법원-2020마7677-3' → '판례-대법원-2020마7677' (판례 하나의 앞부분)"""
    return chunk_id.rsplit("-", 1)[0]


def search_text_of(r, head=""):
    """검색용 글. 법령 · 규약 · 별표 = 'doc_id title' 줄 + (호면 그 위 머리말 줄) + 원문, 판례 = doc_id 줄 + 원문"""
    if r["authority"] == "판례":
        return f"{r['doc_id']}\n{r['text']}"
    return f"{r['doc_id']} {r['title']}\n" + (f"{head}\n" if head else "") + r["text"]


def head_of(r, by_id):
    """호 줄의 그 위 머리말: 머리말 줄이 결과에 있으면 그 글(띄어쓰기 예외까지 적용된 것), 없으면 읽을 때 남긴 _head"""
    if "_head" not in r:
        return ""
    parent = by_id.get(r["chunk_id"].rsplit("-", 1)[0])
    return parent["text"] if parent else r["_head"]


def short_head(head, head_max):
    """짧은 문맥 판(261216, 새 판 설정의 search_text_head_max 일 때만): 머리말 줄 중 head_max 자 이하인 줄만 남김
    (예: "다. 부동의 사항"은 남기고, 조 머리말 · 호 머리말 같은 긴 문단은 뺌). 줄 순서는 그대로"""
    return "\n".join(l.strip() for l in head.split("\n") if l.strip() and len(l.strip()) <= head_max)


def add_new_fields(rows, meta=None, head_max=None):
    """줄마다 새 칸 6개를 붙이고 칸 순서를 ALL_FIELDS 로 맞춤. 꼬리표가 없는 줄이 있으면 멈춤 (조용히 빈칸 안 둠)
    head_max 가 있으면(짧은 문맥 판) search_text 의 머리말을 short_head 로 줄임. chunk_id · text 는 그대로"""
    meta = meta or load_meta()
    by_id = {r["chunk_id"]: r for r in rows}
    out, missing = [], []
    for r in rows:
        is_case = r["authority"] == "판례"
        m = meta["rows"].get(r["chunk_id"]) or (meta["rows"].get(case_key(r["chunk_id"])) if is_case else None)
        if m is None:
            missing.append(r["chunk_id"])
            continue
        new = {
            "fields": list(m["fields"]),
            "fields_draft": bool(m["fields_draft"]),
            "requirement_note": m.get("requirement_note", ""),
            "case_part": r.get("case_part", "판결요지") if is_case else "",
            "case_outcome": meta["cases"].get(case_key(r["chunk_id"]), "") if is_case else "",
            "search_text": search_text_of(r, short_head(head_of(r, by_id), head_max) if head_max else head_of(r, by_id)),
        }
        out.append({k: (r[k] if k in BASE_FIELDS else new[k]) for k in ALL_FIELDS})
    if missing:
        raise ValueError(f"chunk_meta.json 에 분야 꼬리표가 없는 줄: {missing}")
    return out


# %% 6-2. 새 판 바꾸기 (261214, --edition 일 때만) ---------------------------------------
#    기본 판(216줄)은 이 함수를 거치지 않음. 글은 한 글자도 안 바꾸고 자르기만 하거나(목 쪼개기), 손으로 적은 줄을 덧붙임
MOK_RE = re.compile(r"\s(?=[가-하]\. )")                    # 목: 글 중간의 "가. " "나. " "다. "
SUB_RE = re.compile(r"\s(?=\d+\) )")                        # 목 아래 번호: "1) " "2) " …


def split_mok(r, by_id, spec):
    """호 한 줄 → 호 머리말 1줄 + 목마다 1줄(목 아래 1) 2) … 가 있으면 번호마다 1줄).
    이름: 머리말 = spec['head_id'], 목 = 호이름-가, 번호 = 호이름-나-1. 옛 호 이름은 새 판에 남기지 않음 (보람 12/14)
    _head(검색용 글에만 붙는 머리말 줄들) = 조 머리말 · 호 머리말 · 목 머리("나. 동의 사항")"""
    base, sec = r["chunk_id"], r["section"]
    parent = by_id.get(base.rsplit("-", 1)[0])                    # 조 머리말 줄 (규약-서울준칙-83-0)
    top = parent["text"] if parent else r.get("_head", "")
    head, *moks = MOK_RE.split(r["text"])
    letters = [m[0] for m in moks]
    if letters != list("가나다라마바사아자차카타파하"[:len(moks)]):
        raise ValueError(f"{base}: 목 글자가 가부터 이어지지 않음 {letters}")
    keep = lambda d: {k: v for k, v in d.items() if k != "_head"}
    out = [dict(keep(r), chunk_id=spec["head_id"], section=sec, text=head.strip(), _head=top)]
    for m in moks:
        mok_head, *subs = SUB_RE.split(m.strip())
        if subs:                                                   # 번호마다 1줄, 목 머리("나. 동의 사항")는 _head 로
            nums = [int(re.match(r"(\d+)\)", s).group(1)) for s in subs]
            if nums != list(range(1, len(subs) + 1)):
                raise ValueError(f"{base} {m[0]}목: 번호가 1부터 이어지지 않음 {nums}")
            out += [dict(keep(r), chunk_id=f"{base}-{m[0]}-{k}", section=f"{sec} {m[0]}목 {k})", text=s.strip(),
                         _head="\n".join([top, head.strip(), mok_head.strip()]))
                    for k, s in zip(nums, subs)]
        else:                                                      # 번호가 없는 목은 통째로 1줄
            out.append(dict(keep(r), chunk_id=f"{base}-{m[0]}", section=f"{sec} {m[0]}목", text=m.strip(),
                            _head="\n".join([top, head.strip()])))
    flat = lambda s: re.sub(r"\s+", "", s)
    texts = iter(x["text"] for x in out)
    again = next(texts)                                            # 머리말
    for m in moks:                                                 # 목 머리(번호 있는 목만 따로 뺐음)를 제자리에 넣어 다시 이음
        mok_head, *subs = SUB_RE.split(m.strip())
        again += (mok_head + "".join(next(texts) for _ in subs)) if subs else next(texts)
    if flat(again) != flat(r["text"]):
        raise ValueError(f"{base}: 쪼갠 글을 다시 이으면 원래 글과 다름")
    return out


def apply_edition(rows, edition, report, history):
    """새 판: split_mok 에 적힌 호를 쪼개고(제자리에), manual_rows 를 법령 줄 뒤에 덧붙임"""
    by_id = {r["chunk_id"]: r for r in rows}
    out = []
    for r in rows:
        spec = edition.get("split_mok", {}).get(r["chunk_id"])
        if spec is None:
            out.append(r)
            continue
        got = split_mok(r, by_id, spec)
        out += got
        report["넣음"].append(f"[새 판] {r['chunk_id']}({len(r['text'])}자) 를 목 단위로 쪼갬 → {', '.join(x['chunk_id'] for x in got)}")
    manual = [{k: m[k] for k in BASE_FIELDS} for m in edition.get("manual_rows", [])]
    for m in manual:
        src = source_of(m["chunk_id"])
        if src is None or not src.get("manual"):
            raise ValueError(f"{m['chunk_id']}: 손 줄인데 SOURCES 에 manual 약칭이 없음")
    out += manual
    for key in dict.fromkeys(m["chunk_id"].rsplit("-", 1)[0] for m in manual):
        history[key] = []                                          # 표준안은 개정 표시가 없음
    if manual:
        report["넣음"].append(f"[새 판] 손으로 적은 줄 {len(manual)}개 (PDF 띄어쓰기 없음 → 띄어쓰기만 되살림, 검사 ⑤가 PDF와 대조) → "
                            f"{', '.join(m['chunk_id'] for m in manual)}")
    report["규칙"].append(f"[새 판] {edition.get('name')}: {edition.get('note', '')}")
    return out


# %% 7. 실행 ----------------------------------------------------------------
def build(out_path, report_dir=None, edition=None):
    report_dir = Path(report_dir or REPORT_DIR)
    rows, history = [], {}
    report = {"규칙": [
        "chunk_id = 약칭-조[의n]-항[-호]. 항이 없으면 약칭-조. 호 단위는 경범죄법 제3조 제1항만 (경범죄법-3-1 = 항 첫 문장, 경범죄법-3-1-21 = 제21호 인근소란)",
        "항 없는 조의 호는 -0-호: 규약-서울준칙-83-0 = 조 머리말, 규약-서울준칙-83-0-1 ~ -0-8 = 제1호~제8호 (목·1)~6)은 그 호 안에 그대로)",
    ], "넣음": [], "범위 밖 제외": [], "PDF 없음": [], "확인 필요": [], "따로 할 것": []}
    plan = [(s, find_source_pdf(s)) for s in sources_for(edition) if not s.get("manual")]   # manual = 새 판 손 줄 (아래 apply_edition)
    pdfs = [str(p) for s, p in plan if p and s.get("parser") != "rule" and not s.get("edition_only")]
    parsed = parse_law_pdfs(pdfs) if pdfs else {}                  # 법령 PDF는 같이 넣어야 띄어쓰기 판단이 정확함
    for s, p in plan:                                              # 새 판 전용 PDF 는 따로 읽음 (261224): 같이 넣으면 기본 판 줄의
        if p and s.get("edition_only"):                            # 띄어쓰기 판단이 흔들릴 수 있어서. 검사 ⑤는 띄어쓰기를 빼고 대조
            parsed.update(parse_law_pdfs([str(p)]))
    for src, pdf in plan:
        if not pdf:
            report["PDF 없음"].append(f"{src['law']} (우선 {src['priority']}) → 조문 {[f'{a}' + (f'의{b}' if b else '') for a, b, _ in src['articles']]}")
            continue
        if src.get("parser") == "rule":                            # 관리규약 준칙 (한글 문서 PDF)
            from parse_rule_pdf import parse_rule_pdf
            arts, _ = parse_rule_pdf(str(pdf), src["law"], src["effective_date"])
        else:
            arts = parsed[str(pdf)]
        index = {(a["article_no"], a["article_sub"]): a for a in arts if not a["deleted"] and not a["future_version"]}
        for no, sub, must in src["articles"]:
            label = f"{src['law']} 제{no}조" + (f"의{sub}" if sub else "")
            art = index.get((no, sub))
            if art is None:
                report["확인 필요"].append(f"{label}: PDF에 없음 (삭제됐거나 번호가 다름)")
                continue
            if must not in art["title"]:
                report["확인 필요"].append(f"{label}: 제목이 '{art['title']}' — '{must}' 조문이 아님. 번호 다시 확인")
                continue
            got, hist = to_chunks(art, src)
            only = src.get("keep_only", {}).get((no, sub))             # 고른 항·호만 넣음 (261116)
            if only:
                missing = [c for c in only if c not in {r["chunk_id"] for r in got}]
                if missing:
                    report["확인 필요"].append(f"{label}: 고른 줄이 없음 {missing}")
                    continue
                report["범위 밖 제외"] += [f"{r['chunk_id']}: 고른 항·호가 아님 — {r['text'][:30]}…"
                                           for r in got if r["chunk_id"] not in only]
                got = [r for r in got if r["chunk_id"] in only]
            history[got[0]["chunk_id"].rsplit("-", 1)[0] if len(got) > 1 else got[0]["chunk_id"]] = hist
            if src.get("keep_if"):                                 # 범위 규칙: 이 말이 든 항만 남김 (번호는 원래 항 번호 그대로)
                keep_ids = src.get("keep_ids", {})                 # 규칙 예외로 넣는 항 (이유 함께)
                for r in got:
                    if r["chunk_id"] in keep_ids and src["keep_if"] not in r["text"]:
                        report["규칙"].append(f"범위 규칙 예외로 넣음: {r['chunk_id']} — {keep_ids[r['chunk_id']]}")
                    elif src["keep_if"] not in r["text"]:
                        report["범위 밖 제외"].append(f"{r['chunk_id']}: text에 '{src['keep_if']}'이 없음 — {r['text'][:30]}…")
                got = [r for r in got if src["keep_if"] in r["text"] or r["chunk_id"] in keep_ids]
                if not got:
                    report["확인 필요"].append(f"{label}: '{src['keep_if']}'이 든 항이 없음")
                    continue
            rows += got
            report["넣음"].append(f"{label}({art['title']}) → {', '.join(r['chunk_id'] for r in got)}  [시행 {art['effective_date']}, {pdf.name}]")
    for t in load_annex():                                         # 별표 (표 전용 처리)
        got, line = annex_rows(t)
        if not got:
            report["PDF 없음"].append(f"{t['law']} {t['section']} → {t['pdf_name']}")
            continue
        rows += got
        history[t["id"] if t.get("type") == "pick" else f"{t['short']}-별표"] = t.get("history", [])
        report["넣음"].append(line)
        report["범위 밖 제외"] += [f"{t['law']} {t['section'].split(' 제')[0]} {x}" for x in t.get("excluded", [])]
    report["범위 밖 제외"].append("폐기물관리법 — 서비스 범위(4개 분야) 밖, 사용자 결정 11/16 (PDF는 _backup/261116_범위밖_폐기물/)")
    report["규칙"].append("준칙 출처: 서울시 공동주택 통합정보마당 자료실, 19차 개정 전문(2026-03-31), 주소에 게시글 번호 없음")
    report["규칙"].append("별표는 표 전용 처리(annex_tables.json): 표 1줄(-별표-표) = 칸 값을 정해진 틀로 이음, 비고 = 원문 그대로 항목마다 1줄(-별표-비고-N)")
    report["규칙"].append("시행령 별표 5(과태료)는 '공동주택'이 든 행 하나만 넣음(건강증진법시행령-별표5-표-바-2). PDF에 시행일이 없어 base_date는 개정일 2021-11-30")
    report["따로 할 것"] += [
        "준칙: 주차·적치·복도·계단·반려 조항은 rule_keywords.txt 목록에서 총괄이 고른 뒤 넣음 (제85·86조는 넣지 않기로 함)",
        "준칙 별표 3(공용부분의 범위): 표라서 이번에는 뺌",
        "국민건강증진법 시행령 별표 5 제1호 일반기준(위반 횟수 세는 법, 감경·가중): 이번에는 뺌",
        "민법 2026-03-17판 = 최신 (사용자 확인 11/15)",
        "소방시설법 2024-12-01판 = 현행 (사용자 확인 11/15)",
        "2차: 행정기준 (판례는 261123 기본 단계로 당겨 넣음 — 보람 결정)",
        "v0.2 (법령 수집 세션): 줄바꿈 띄어쓰기 판단이 함께 읽는 PDF 수에 따라 흔들림 → 근거 낱말 횟수를 파일 하나로 고정하고, 일부러 다시 만들 때만 바꾸기 (261116 기록)",
        "임베딩 색인(index/): law_chunks.jsonl 이 바뀌면 build_law_chunks.py → check_law_chunks.py → build_index.py → check_index.py 순서로 다시 돌림 (색인이 낡으면 dense_search 가 경고 + None)",
        "임베딩 색인은 numpy 코사인으로 둠 — Chroma 는 이번에 안 씀(iCloud 동기화로 sqlite 깨질 위험, 164줄은 numpy로 충분). 다이어그램의 Chroma 는 심화 때 붙임 (총괄 결정 261116)",
    ]
    n_fix = apply_fixes(rows)                                      # parse 결과에 띄어쓰기 예외표 적용 (법령 줄만)
    report["규칙"].append(f"PDF 줄바꿈 띄어쓰기 예외 {n_fix}개 적용 (spacing_fixes.tsv, 검토 기록은 linebreak_review.tsv)")
    if edition:                                                    # 새 판만: 예외표까지 적용한 글을 쪼갬 · 손 줄 덧붙임 (261214)
        rows = apply_edition(rows, edition, report, history)

    # 판례: rawdata/판례/case_chunks_draft.jsonl (보람 님이 고른 판례의 판결요지, make_case_chunks.py 가 만듦)를
    #       법령 줄 뒤에 그대로 덧붙임. 한 글자도 고치지 않음 (띄어쓰기 예외도 적용 안 함). 파일이 없으면 건너뜀
    if CASE_CHUNKS.exists():
        cases = [json.loads(l) for l in CASE_CHUNKS.read_text(encoding="utf-8").splitlines() if l.strip()]
        rows += cases
        for doc in dict.fromkeys(r["doc_id"] for r in cases):          # 판례마다 한 줄 (넣은 순서)
            got = [r["chunk_id"] for r in cases if r["doc_id"] == doc]
            history[got[0].rsplit("-", 1)[0]] = []                     # 판례는 개정 표시가 없음
            report["넣음"].append(f"판례 {doc} → {', '.join(got)}  [판결요지, {CASE_CHUNKS.name}]")
        n_holding = sum(r.get("case_part") == "판시사항" for r in cases)
        report["규칙"].append(f"판례 {len(cases)}줄: 판결요지 원문 그대로 (판결요지가 빈 판례는 판시사항 원문 {n_holding}줄), "
                            f"전원합의체는 다수의견만 (rawdata/판례/picked_cases.txt · picked_cases_apt.txt → "
                            f"make_case_chunks.py, 원문 대조는 API 원본 응답과)")
    ids = [r["chunk_id"] for r in rows]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise ValueError(f"chunk_id 중복: {dup}")
    head_max = (edition or {}).get("search_text_head_max")       # 짧은 문맥 판 (261216 총괄 부탁) — 없으면 예전 그대로
    rows = add_new_fields(rows, head_max=head_max)                 # 새 칸 6개 (261126 결정 15, make/chunk_meta.json)
    if head_max:
        report["규칙"].append(f"[짧은 문맥] search_text 머리말은 {head_max}자 이하 줄만 (긴 조 · 호 머리말 문단은 뺌, text 는 그대로)")
    report["규칙"].append(f"새 칸 {', '.join(NEW_FIELDS)} (make/chunk_meta.json) — 분야 초안 "
                        f"{sum(r['fields_draft'] for r in rows)}줄 · 요건 메모 {sum(bool(r['requirement_note']) for r in rows)}줄 · "
                        f"판례 결론 {sum(bool(r['case_outcome']) for r in rows)}줄")
    report["예외 불필요 (이미 맞음 — 알림)"] = list(UNNEEDED_FIXES)
    is_default = out_path.resolve() == OUT_DEFAULT.resolve()
    default_name = json.loads(DEFAULT_EDITION.read_text(encoding="utf-8")).get("name")
    if is_default and (edition or {}).get("name") != default_name:   # 기본 판 이름에는 기본 설정으로 만든 판만 (261217)
        raise ValueError(f"기본 판 law_chunks.jsonl 은 {DEFAULT_EDITION.name} 로만 만듦 — 다른 판은 --out 에 새 이름을 주세요")
    if is_default:                                                 # 다른 판은 기본 판의 알림 파일을 덮지 않음
        FIX_STATUS_FILE.write_text(json.dumps({"unneeded": UNNEEDED_FIXES}, ensure_ascii=False, indent=1), encoding="utf-8")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    report_dir.mkdir(parents=True, exist_ok=True)
    # 기본 판: law_chunks_history.json · build_report.txt / 새 판: 파일 이름에 판 표시 (기본 판 파일을 덮지 않음)
    tag = out_path.stem.replace("law_chunks", "", 1)             # law_chunks.jsonl → "" · law_chunks_v234s_261216.jsonl → "_v234s_261216"
    (out_path.parent / f"law_chunks_history{tag}.json").write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"{out_path.name}: {len(rows)}줄"]
    for k, v in report.items():
        lines += ["", f"[{k}] {len(v)}건"] + [f"  - {x}" for x in v]
    text = "\n".join(lines)
    (report_dir / f"build_report{tag}.txt").write_text(text + "\n", encoding="utf-8")
    return text


if __name__ == "__main__":
    INTERACTIVE = "__file__" not in globals() or "ipykernel" in sys.modules   # VS Code 셀(대화형 창)로 돌리는 중인지
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_DEFAULT), help="결과 law_chunks.jsonl 위치")
    ap.add_argument("--pdf-dir", action="append", help="PDF 찾을 폴더 (여러 번 줄 수 있음). 주면 기본 위치 대신 씀")
    ap.add_argument("--report-dir", default=str(REPORT_DIR), help="build_report.txt 쓸 폴더 (law_chunks_history.json 은 --out 옆)")
    ap.add_argument("--edition", default=str(DEFAULT_EDITION),
                    help="판 설정 파일. 주지 않으면 기본 판(make/edition_v234s_261216.json). none = 옛 216줄 판 (--out 에 새 이름)")
    args = ap.parse_args([] if INTERACTIVE else None)    # 셀 실행이면 명령줄 인자 없이
    if args.pdf_dir:
        PDF_DIRS[:] = [Path(d) for d in args.pdf_dir]
    edition = None if args.edition == "none" else json.loads(Path(args.edition).read_text(encoding="utf-8"))
    print(build(Path(args.out), args.report_dir, edition))
