# 법령 · 판례 근거 자료 (PREP-01 ~ 04)

- 작성: 2026-11-24 · D 보람 (법령 수집 및 색인 세션) · **11/24 폴더 정리**: 스크립트를 묶음 폴더 5개로 옮김
- **11/26 v2 (결정 15 일괄, 보람 "시작해")**: 181줄 → **216줄 · 15칸**. 조문 5개 추가 · 판례 2016도12563 뺌 · 공동주택 판례 15건 넣음 ·
  새 칸 6개(`fields` · `fields_draft` · `requirement_note` · `case_part` · `case_outcome` · `search_text`) · 색인과 Chroma 를 `search_text` 로 다시 만듦.
  앞 9칸은 그대로라 근거 찾기(`steps/evidence.py`)는 안 고침 (새 칸을 쓰는 것은 D 다음 단계). 옛 판은 `*_v181_261126` 으로 보관
- **12/24 흡연 조문 새 판 v244s (보람 결정 · 총괄 허락, 기본값 아님)**: v234s + 10줄 = 244줄. 서울 준칙에 공용공간 흡연 금지 조항이 없어서, 공용공간 흡연의 근거(건강증진법 9조⑤⑧)를 받치는 조문을 넣음 —
  국민건강증진법 시행규칙 6조의2(공동주택 금연구역의 지정) ①~⑥ · 6조의3(공동주택 금연구역 안내표지) ①~③ · 공동주택관리법 시행령 19조 ① 22호(준칙에 층간소음 · 간접흡연 사항). 기존 234줄은 글 · 순서 그대로.
  `make/edition_v244s_261224.json` 의 `add_sources`(SOURCES 의 `edition_only` 줄) · `source_patches`(있는 조에 항 · 호 더 고르기). 새 판 전용 PDF 는 따로 읽어 기본 판 띄어쓰기 판단이 안 흔들림.
  파일: `law_chunks_v244s_261224.jsonl` · `law_chunks_history_v244s_261224.json` · `index_v244s_261224/` · Chroma `laws_v4s_261224b` · 보고서 `make/build_report_v244s_261224.txt`. 새 10줄 꼬리표는 보람 확인 12/24 (초안 그대로 확정, jsonl sha f53f5e41).
  검색만 비교(모델 호출 0, RAG v0.5 설정): train 재현율 100.0→100.0 · 정밀도 81.7→80.6 / dev 83.3→83.3 · 63.9→65.7, 새 10줄이 카드로 뽑힌 적 0번 — `check/compare_editions_search.py` · `review/261224_흡연판_검색비교/`.
  **12/24 기본값 후보로 정함** (보람 → 총괄 전달): 바꾸는 때 = 3차 기준 실행과 그 비교가 끝난 뒤 · test(흡연) 전. 그때까지 기본 판은 v234s.
  실제로 바꾸는 일은 그날 보람 확인 뒤 총괄 · 시은 쪽에서 (법령 쪽은 안 함). 바꿀 것 세 가지를 **같이** 바꿔야 해요 (12/24 시은 확인):
  ① `law_chunks.jsonl` ← `law_chunks_v244s_261224.jsonl` (+ `law_chunks_history.json` ← `law_chunks_history_v244s_261224.json`)
  ② `index/` ← `index_v244s_261224/` 의 두 파일 — 실험은 numpy 라서, ①만 바꾸면 색인 sha 가 안 맞아 임베딩이 꺼지고 BM25 만 돌아요
  ③ `steps/evidence.py` CHROMA_COLLECTION = `laws_v4s_261224b` (Chroma 로 돌릴 때만 쓰임)
- **12/17 기본 판 바꿈 (바꾸는 날 1단계, 총괄 부탁 · 보람 "시작해")**: 216줄 → **v234s_261216 (234줄)**. 까닭: 청킹 고침 · RAG 1차 채택.
  `law_chunks.jsonl` · `law_chunks_history.json` · `index/` · `make/build_report.txt` = v234s 와 같음 · Chroma 기본 모음 `laws_v3s_261216`(`steps/evidence.py` 상수는 총괄 PR 에서).
  옛 216줄 판 보관: `law_chunks_v216_261126.jsonl` · `law_chunks_history_v216_261126.json` · `index_v216_261126/` · `make/build_report_v216_261126.txt` · Chroma `laws_v2_261126`.
  바꾼 기록 · 되돌리는 법: `law_chunks_versions.json`. 없어진 이름 `규약-서울준칙-83-0-1` → 요건표 · 정답표는 각 단계에서 새 이름으로.
- **12/16 짧은 문맥 판 v234s (총괄 부탁 · 보람 확인, 12/17부터 기본 판)**: v234 와 조각 · `chunk_id` · `text` 는 같고 **`search_text` 68줄만** 다름 — 머리말 줄 중 20자 이하(예: "다. 부동의 사항")만 남기고 긴 조 · 호 머리말 문단은 뺌
  (형제 조각이 거의 같은 글이 돼 검색이 맞는 조각을 못 고르던 문제). `make/edition_v234s_261216.json` 의 `search_text_head_max: 20` → `build_law_chunks.py` `short_head()`.
  파일: `law_chunks_v234s_261216.jsonl` · `law_chunks_history_v234s_261216.json` · `index_v234s_261216/` · Chroma `laws_v3s_261216` · 보고서 `make/build_report_v234s_261216.txt`.
- **12/14 새 판 v234 (보람 결정, 기본값 아님)**: 기본 판 `law_chunks.jsonl`(216줄) · `index/` · `laws_v2_261126` 은 **그대로**, 새 판을 따로 만듦.
  준칙 83조 1호(530자)를 목 단위 11줄로 쪼갬(`규약-서울준칙-83-0-1-머리말` · `-가` · `-나-1~3` · `-다-1~6`, 옛 이름 `-83-0-1` 은 새 판에 없음) ·
  서울시 주차장관리규정 표준안(2017. 7) 제14조 ①~⑧ 8줄 추가(`규약-서울주차-14-1~8`, PDF 글에 띄어쓰기가 없어 띄어쓰기만 손으로 되살림 → `make/edition_v234_261214.json`, 검사 ⑤가 PDF와 대조).
  파일: `law_chunks_v234_261214.jsonl` · `law_chunks_history_v234_261214.json` · `index_v234_261214/` · Chroma `laws_v3_261214` · 보고서 `make/build_report_v234_261214.txt`.
  다른 코드가 바로 읽는 기본값으로 바꾸는 건 팀이 정한 때 따로 함
  (①의 폴더 이름이 `build/`가 아니라 `make/`인 까닭: 팀 저장소 `.gitignore`의 파이썬 기본 줄 `build/`에 걸려 GitHub에 안 올라가서)
- 이 폴더는 근거 카드에 쓸 **법령 · 관리규약 · 판례 조각**을 만들고 검사해요. 의미 검색용 색인도 여기서 만들어요.
- **근거 찾기(`steps/evidence.py`)는 `law_chunks.jsonl` 하나만 읽어요** (`core.LAW_CHUNKS`로). 나머지 파일은 이 파일을 만들거나 검사하는 데만 써요.
- 바깥에서 부르는 파일은 제자리에 있어요: `law_chunks.jsonl`(core.py) · `dense_search.py`(steps/evidence.py) · `requirements.txt`(코랩 노트북).

```
common/laws/
├─ README_laws.md · law_chunks.jsonl · law_chunks_history.json · index/ · rawdata/
├─ dense_search.py · requirements.txt · requirements_index.txt · 261115 2126 법령 수집 실행.ipynb
├─ make/       ① 법령 PDF → 근거 조각
├─ review/      ① 보조: 띄어쓰기 · 준칙 낱말 검토
├─ precedent/   ② 판례 수집
├─ dense/       ③ 의미 검색 (지금 꺼짐)
└─ check/       ④ 검사
```

## 1. 데이터

"맥에만"은 GitHub에 없고 보람 맥(iCloud)에만 있는 파일이에요.

| 파일 · 폴더 | 내용 |
|---|---|
| `law_chunks.jsonl` | **근거 카드 조각 234줄 (12/17부터 기본 판 = v234s_261216)** = 법령 135 · 계약·규약 61(서울시 관리규약 준칙 · 주차장관리규정 14조) · 판례 38. 옛 216줄 판 = `law_chunks_v216_261126.jsonl`. 한 줄 15칸 = 9칸(`chunk_id` · `doc_id` · `authority` · `title` · `section` · `text` · `base_date` · `source_url` · `synthetic`) + 새 칸 6개 (아래 표) |
| `law_chunks_v181_261126.jsonl` · `law_chunks_history_v181_261126.json` · `index_v181_261126/` | 11/26 반영 **전** 판 (181줄 · 9칸 · 옛 색인) — 전후 비교 · 청킹 비교용. 고치지 않음 |
| `law_chunks_v234_261214.jsonl` · `law_chunks_history_v234_261214.json` · `index_v234_261214/` | **12/14 새 판 (234줄, 기본값 아님)** — 83조 1호 쪼개기 + 주차장관리규정 14조. `make/edition_v234_261214.json` 으로 만듦 |
| `make/edition_v234_261214.json` | 새 판 바꾸기: 쪼갤 호(`split_mok`) · 손으로 적은 줄(`manual_rows`, 주차장관리규정 14조 8줄). `build_law_chunks.py --edition` 으로만 씀 |
| `law_chunks_v244s_261224.jsonl` · `law_chunks_history_v244s_261224.json` · `index_v244s_261224/` · `make/edition_v244s_261224.json` | **12/24 흡연 조문 새 판 (244줄, 기본값 아님)** — v234s + 건강증진법 시행규칙 6조의2 · 6조의3, 공동주택관리법 시행령 19조 ① 22호 |
| `law_chunks_v234s_261216.jsonl` · `law_chunks_history_v234s_261216.json` · `index_v234s_261216/` · `make/edition_v234s_261216.json` | **12/16 짧은 문맥 판 (234줄, 기본값 아님)** — v234 에서 search_text 머리말만 20자 이하 줄로 줄임(68줄) |
| `make/chunk_meta.json` | 새 칸의 원본: 분야 꼬리표(점검 결과 xlsx 181줄 + 새 줄 초안) · 요건 메모 10줄 · 판례 결론 21건. `build_law_chunks.py` 가 읽음 (꼬리표 없는 줄이 있으면 멈춤) |
| `law_chunks_history.json` | 조문마다 개정 표시(`<개정 …>` 등). text에서는 빼고 여기에 둠 (`law_chunks.jsonl` 옆에 만들어짐) |
| `law_chunks_versions.json` | **기본 판을 바꾼 기록** (12/17 216 → v234s): 날짜 · 까닭 · 옛 판 보관 이름 · sha256 · 없어진 조각 이름 · 되돌리는 법 |
| `index/` | 임베딩 색인: `embeddings.npy`(234 × 1024, 12/17부터 = `index_v234s_261216/` 와 같음, 옛 216줄 색인 = `index_v216_261126/`) · `meta.json`(모델 · 판 · sha256 · 잘린 줄) |
| `rawdata/` | 원본 PDF 27개 (법령 · 시행령 · 시행규칙 · 서울시 준칙 · 별표). **11/26 추가**: 집합건물법(법률 제19282호, 시행 2023-09-29, 19쪽, 11/26 12:26 받음, sha256 앞 16자리 `1d9d0c222d3e3dcc`) — 아직 SOURCES · law_chunks 에 안 넣음 (결정 15 일괄 때 2조 6호). **12/14 추가**: `주차장관리규정(2017년 표준안).pdf`(서울시, 12쪽, sha256 앞 16자리 `a0f36c83bafa0969`) — 새 판에만 씀 |
| `rawdata/판례/` | `picked_cases.txt`(고른 판례 6건, 11/26 2016도12563 뺌) · `picked_cases_apt.txt`(공동주택 15건, 11/26 보람 확정) · `case_chunks_draft.jsonl`(판례 조각 38줄, 옛 9줄은 `case_chunks_draft_v181_261126.jsonl`) · `case_bank.jsonl`(판례 창고) · `case_bank_apt.jsonl`(11/26 공동주택 후보 창고 315건) · `raw/`(API 원본 응답) · `chroma_compare_*.md`(비교 표) |
| `make/annex_tables.json` | 별표(표) 칸 값. PDF 원문 그대로 옮김 |
| `make/spacing_fixes.tsv` | PDF 줄바꿈 띄어쓰기 예외 29개 (사람이 검토해서 적음) |
| `make/build_report.txt` (맥에만) | 만들 때 보고서: 넣은 것 · 범위 밖으로 뺀 것 · 확인 필요 · 따로 할 것 |
| `make/spacing_fixes_status.json` (맥에만) | 띄어쓰기 예외 중 "이미 맞아서 필요 없어진 것" (검사 ⑦ 알림) |
| `review/linebreak_*.tsv/txt` (맥에만) | 줄바꿈 이음 자리 · 근거 숫자 · 판단표 |
| `review/rule_*.txt` (맥에만) | 관리규약 준칙 낱말 찾기 · 띄어쓰기 경계 기록 |
| `261115 2126 법령 수집 실행.ipynb` (맥에만) | ① · ④ 묶음을 위에서부터 돌려 보는 노트북 |

벡터 DB(Chroma)는 iCloud 밖 `~/jinsang_vector/chroma/`에 있어요. 이 폴더 · 저장소에는 두지 않아요.
컬렉션: `laws`(11/23 비교용 181개) · `case_bank`(11/23, 90개) · `laws_v2_261126`(11/26, 216개 = 옛 기본 판) · `laws_v3_261214`(12/14 새 판 234개) · **`laws_v3s_261216`(12/16 짧은 문맥 판 234개 = 12/17부터 기본 판, 지금 색인 벡터 그대로)** · `laws_v4s_261224b`(12/24 흡연 조문 새 판 244개, 꼬리표 확정 뒤, 기본값 아님) · `laws_v4s_261224`(같은 판의 초안 꼬리표 때 모음, 쓰지 않음).

**새 칸 6개 (11/26)**

| 칸 | 내용 |
|---|---|
| `fields` | 분야 꼬리표 목록 (공통 · 소음 · 주차 · 복도·계단 · 엘리베이터 · 흡연 · 기타). 180줄 = 점검 결과 xlsx '최종 분야'(보람 확인), 새 36줄 = 초안을 보람이 11/26 확인 |
| `fields_draft` | true = 사람이 아직 확인 안 한 초안 꼬리표. 11/26 보람이 새 36줄을 모두 확인해서 지금 0줄 (6줄 고침, 30줄 초안 그대로) |
| `requirement_note` | "검토할 요건: …" 메모 (원문 아님, 단정 안 함). 10줄: 점검 결과 요건 4 · 형법 319 · 형법 185 · 층간소음 규칙 4 |
| `case_part` | 판례 text 를 가져온 칸 `판결요지` \| `판시사항` (판결요지가 빈 판례 5건 = 12줄). 판례 아니면 "" |
| `case_outcome` | 판례 결론과 누구에게 유리한지 (원문 주문 · 이유를 읽고 적은 요약). 판례 아니면 "" |
| `search_text` | 검색용 글 = 법 이름 + 조 제목 + (호면 그 위 머리말) + 원문 / 판례 = doc_id + 원문. **`text` 는 카드 표시용 그대로** |

## 2. 스크립트 네 묶음

### ① 법령 PDF → 근거 조각 (`make/` · `review/`)

| 파일 | 하는 일 |
|---|---|
| `make/parse_law_pdf.py` | 국가법령정보센터 법령 PDF → 조 · 항 · 호 (줄 잇기 · 띄어쓰기 판단) |
| `make/parse_rule_pdf.py` | 서울시 관리규약 준칙(한글 문서 PDF) → 조 · 항 · 호 |
| `make/build_law_chunks.py` | **`law_chunks.jsonl` 만들기** (12/17부터 `--edition` 없이 돌리면 `make/edition_v234s_261216.json` 으로 기본 판, `--edition none --out 새이름` = 옛 216줄 판). 넣을 조문 목록(SOURCES) · 별표 · 띄어쓰기 예외 적용 · 판례 조각 덧붙이기 · 보고서 |
| `review/find_linebreak_joins.py` | 줄바꿈 이음 자리와 근거 숫자 모으기 (아무것도 안 고침) |
| `review/make_linebreak_review.py` | 이음 자리마다 맞음 · 고침 · 애매 검토표 |
| `review/rule_keywords.py` | 준칙 본문에서 주차 · 복도 · 반려 등 낱말 찾기 |
| `review/rule_gap_borderline.py` | 준칙 띄어쓰기 경계(글자 간격) 기록 |

### ② 판례 수집 (`precedent/`)

| 파일 | 하는 일 |
|---|---|
| `precedent/fetch_cases.py` | 국가법령정보센터 Open API로 판례 찾기 → 판결요지만 `rawdata/판례/case_bank.jsonl`에. 고른 판례는 사건번호로 직접 찾음 (**보람 님이 실행**, 인증값 필요) |
| `precedent/fetch_apt_cases.py` | 공동주택 후보 더 모으기: `fetch_cases`를 그대로 쓰되 검색어 22개 · 웹에서 본 사건번호 40개로, 창고는 `case_bank_apt.jsonl`에 따로 (**보람 님이 실행**) |
| `precedent/make_case_chunks.py` | `picked_cases.txt` + `picked_cases_apt.txt`에 적은 판례 → `case_chunks_draft.jsonl` (판결요지 [n]마다 한 줄, 원문 그대로, 전원합의체는 다수의견만). 11/26: 창고 두 개를 같이 읽음 · 판결요지가 비면 판시사항 · `일련번호:N` 으로 하나만 고름 |

### ③ 의미 검색 — 지금 꺼짐 (`steps/evidence.py`의 `USE_DENSE = False`)

| 파일 | 하는 일 |
|---|---|
| `dense/build_index.py` | `law_chunks.jsonl` → `index/` (BAAI/bge-m3 벡터, 11/26부터 `search_text` 칸을 넣음 · 512토큰 넘어 잘린 줄을 meta 에 적음) |
| `dense/add_chroma_version.py` | `index/` 벡터를 그대로 Chroma 새 컬렉션(기본 `laws_v3s_261216`, 12/17 전에는 `laws_v2_261126`)에 넣음. 옛 컬렉션은 그대로 · 색인과 같은지 확인 |
| `dense_search.py` (맨 위) | `search_dense(질의, k)` → 비슷한 조문. 색인이 낡으면 경고하고 None. 근거 찾기가 켤 때만 부름 |
| `dense/compare_dense.py` | 시험 사건으로 BM25 · 벡터 · 섞기(RRF) 비교 (보고용) |
| `dense/build_chroma.py` | 벡터 DB(Chroma) 확인용: 컬렉션 `laws` · `case_bank` 만들고 주차 · 소음 시험 사건 6개로 비교 |

### ④ 검사 (`check/`)

| 파일 | 하는 일 |
|---|---|
| `check/check_law_chunks.py` | `law_chunks.jsonl` 검사 ①~⑨ (⑨ = 11/26 새 칸): 9칸 · 중복 · 칸 값 · **PDF 원문 대조** · 띄어쓰기 예외 · 별표 표. 판례 줄은 API 원본 응답과 대조. `--with-draft`는 판례 초안을 합친 모양을 미리 검사 (이미 합쳐진 줄은 한 번만 셈) |
| `check/check_index.py` | `index/`가 지금 `law_chunks.jsonl`과 맞는지 (줄 수 · 순서 · sha256 · 벡터 길이). numpy만 있으면 됨 |

### 필요한 프로그램

| 파일 | 쓰는 묶음 | 어디에 설치 |
|---|---|---|
| `requirements.txt` | ① · ② · ④ (`pymupdf==2.1`, 판 고정) | `jinsang_boram/.venv` |
| `requirements_index.txt` | ③ (`torch` · `sentence-transformers` · `chromadb` 등, 판 고정) | iCloud 밖 `~/.venvs/jinsang_index` (모델은 `~/.cache/huggingface`) |

## 3. 서로 불러 쓰는 관계

묶음 폴더의 스크립트는 맨 위에서 `common/laws`와 묶음 폴더 5개를 모두 `sys.path`에 넣어요. 그래서 다른 폴더의 파일도 이름만으로 불러 써요. 데이터 경로는 모두 `common/laws` 기준이에요.

| 스크립트 | 불러 쓰는 것 |
|---|---|
| `make/build_law_chunks` | `make/parse_law_pdf` · `make/parse_rule_pdf` (+ 판례 초안 파일을 읽음) |
| `make/parse_rule_pdf` | `make/parse_law_pdf` |
| `check/check_law_chunks` | `make/build_law_chunks` · `make/parse_law_pdf` · `precedent/fetch_cases` |
| `review/find_linebreak_joins` | `make/build_law_chunks` · `make/parse_law_pdf` · `make/parse_rule_pdf` |
| `review/rule_keywords` · `review/rule_gap_borderline` | `make/build_law_chunks` · `make/parse_rule_pdf` |
| `precedent/make_case_chunks` | `precedent/fetch_cases` |
| `dense_search` · `check/check_index` | `dense/build_index` |
| `dense/compare_dense` | `dense_search` · `core` · `steps/evidence` (읽기만) |
| `dense/build_chroma` | `dense/build_index` · `precedent/fetch_cases` · `dense/compare_dense` |
| `steps/evidence.py` (근거 찾기) | `common.laws.dense_search` — `USE_DENSE = True`일 때만 |

## 4. 다시 만드는 순서

`common/laws` 폴더에서 돌려요. ①·②·④ 묶음은 `../../.venv/bin/python`, ③ 묶음은 `~/.venvs/jinsang_index/bin/python`이에요.

**법령을 고치거나 더할 때** (`make/build_law_chunks.py`의 SOURCES를 고친 뒤)

```bash
../../.venv/bin/python make/build_law_chunks.py
../../.venv/bin/python check/check_law_chunks.py          # 결과: 통과
../../.venv/bin/python review/find_linebreak_joins.py     # 새 줄바꿈 이음 자리 검토
../../.venv/bin/python review/make_linebreak_review.py    # 애매 0 확인 (아니면 make/spacing_fixes.tsv)
~/.venvs/jinsang_index/bin/python dense/build_index.py
~/.venvs/jinsang_index/bin/python check/check_index.py    # 결과: 통과
```

**판례를 넣을 때**

```bash
../../.venv/bin/python precedent/fetch_cases.py           # 보람 님 실행 (인증값 입력창)
#   → rawdata/판례/picked_cases.txt 에 고른 판례 적기
../../.venv/bin/python precedent/make_case_chunks.py
../../.venv/bin/python check/check_law_chunks.py --with-draft   # 합친 모양 미리 검사
../../.venv/bin/python make/build_law_chunks.py          # 판례 초안을 법령 뒤에 덧붙임
../../.venv/bin/python check/check_law_chunks.py
~/.venvs/jinsang_index/bin/python dense/build_index.py
~/.venvs/jinsang_index/bin/python check/check_index.py
~/.venvs/jinsang_index/bin/python dense/add_chroma_version.py --name laws_v3_YYMMDD   # Chroma 에 판을 남길 때
```

분야 꼬리표 · 요건 메모 · 판례 결론을 고칠 때는 `make/chunk_meta.json` 을 고친 뒤 위 순서로 다시 돌려요 (새 줄을 넣으면 그 줄의 꼬리표도 꼭 넣기).

**공식 파일을 건드리지 않고 시험만 할 때**: `make/build_law_chunks.py --out 다른/폴더/law_chunks.jsonl --report-dir 다른/폴더` (history도 그 옆에 생김). `my_prep.py`가 이렇게 `_practice/`로 돌려요.

`law_chunks.jsonl`이 바뀌면 근거 찾기 시험(`steps/test_evidence.py` 등 D 시험 4개)도 다시 돌려요. 벡터 DB 확인이 필요하면 마지막에 `dense/build_chroma.py`를 돌려요.

## 5. 보안

- 국가법령정보센터 인증값(OC)은 **환경 변수 `LAW_OC`에서만** 읽어요. 없으면 `precedent/fetch_cases.py`가 입력창(글자 안 보임)으로 받아요.
- 코드 · 문서 · 저장 파일 어디에도 값이 없어요. 원본 응답에 섞여 오면 `OC_HIDDEN`으로 바꿔 저장해요.
- API가 거절하면(IP 미등록 등) 바로 멈추고 안내해요. 거절 응답은 저장하지 않아요.
