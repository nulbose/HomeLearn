# 법령 · 판례 근거 자료 (PREP-01 ~ 04)

- 작성: 2026-11-24 · D 보람 (법령 수집 및 색인 세션) · **11/24 폴더 정리**: 스크립트를 묶음 폴더 5개로 옮김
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
| `law_chunks.jsonl` | **근거 카드 조각 181줄** = 법령 129 · 계약·규약 43(서울시 관리규약 준칙) · 판례 9. 한 줄 9칸(`chunk_id` · `doc_id` · `authority` · `title` · `section` · `text` · `base_date` · `source_url` · `synthetic`) |
| `law_chunks_history.json` | 조문마다 개정 표시(`<개정 …>` 등). text에서는 빼고 여기에 둠 (`law_chunks.jsonl` 옆에 만들어짐) |
| `index/` | 임베딩 색인: `embeddings.npy`(181 × 1024) · `meta.json`(모델 · 판 · sha256) |
| `rawdata/` | 원본 PDF 25개 (법령 · 시행령 · 시행규칙 · 서울시 준칙 · 별표) |
| `rawdata/판례/` | `picked_cases.txt`(고른 판례 7건) · `case_chunks_draft.jsonl`(판례 조각 9줄) · `case_bank.jsonl`(판례 창고) · `raw/`(API 원본 응답) · `chroma_compare_*.md`(비교 표) |
| `make/annex_tables.json` | 별표(표) 칸 값. PDF 원문 그대로 옮김 |
| `make/spacing_fixes.tsv` | PDF 줄바꿈 띄어쓰기 예외 29개 (사람이 검토해서 적음) |
| `make/build_report.txt` (맥에만) | 만들 때 보고서: 넣은 것 · 범위 밖으로 뺀 것 · 확인 필요 · 따로 할 것 |
| `make/spacing_fixes_status.json` (맥에만) | 띄어쓰기 예외 중 "이미 맞아서 필요 없어진 것" (검사 ⑦ 알림) |
| `review/linebreak_*.tsv/txt` (맥에만) | 줄바꿈 이음 자리 · 근거 숫자 · 판단표 |
| `review/rule_*.txt` (맥에만) | 관리규약 준칙 낱말 찾기 · 띄어쓰기 경계 기록 |
| `261115 2126 법령 수집 실행.ipynb` (맥에만) | ① · ④ 묶음을 위에서부터 돌려 보는 노트북 |

벡터 DB(Chroma)는 iCloud 밖 `~/jinsang_vector/chroma/`에 있어요. 이 폴더 · 저장소에는 두지 않아요.

## 2. 스크립트 네 묶음

### ① 법령 PDF → 근거 조각 (`make/` · `review/`)

| 파일 | 하는 일 |
|---|---|
| `make/parse_law_pdf.py` | 국가법령정보센터 법령 PDF → 조 · 항 · 호 (줄 잇기 · 띄어쓰기 판단) |
| `make/parse_rule_pdf.py` | 서울시 관리규약 준칙(한글 문서 PDF) → 조 · 항 · 호 |
| `make/build_law_chunks.py` | **`law_chunks.jsonl` 만들기.** 넣을 조문 목록(SOURCES) · 별표 · 띄어쓰기 예외 적용 · 판례 조각 덧붙이기 · 보고서 |
| `review/find_linebreak_joins.py` | 줄바꿈 이음 자리와 근거 숫자 모으기 (아무것도 안 고침) |
| `review/make_linebreak_review.py` | 이음 자리마다 맞음 · 고침 · 애매 검토표 |
| `review/rule_keywords.py` | 준칙 본문에서 주차 · 복도 · 반려 등 낱말 찾기 |
| `review/rule_gap_borderline.py` | 준칙 띄어쓰기 경계(글자 간격) 기록 |

### ② 판례 수집 (`precedent/`)

| 파일 | 하는 일 |
|---|---|
| `precedent/fetch_cases.py` | 국가법령정보센터 Open API로 판례 찾기 → 판결요지만 `rawdata/판례/case_bank.jsonl`에. 고른 판례는 사건번호로 직접 찾음 (**보람 님이 실행**, 인증값 필요) |
| `precedent/make_case_chunks.py` | `picked_cases.txt`에 적은 판례 → `case_chunks_draft.jsonl` (판결요지 [n]마다 한 줄, 원문 그대로, 전원합의체는 다수의견만) |

### ③ 의미 검색 — 지금 꺼짐 (`steps/evidence.py`의 `USE_DENSE = False`)

| 파일 | 하는 일 |
|---|---|
| `dense/build_index.py` | `law_chunks.jsonl` → `index/` (BAAI/bge-m3 벡터) |
| `dense_search.py` (맨 위) | `search_dense(질의, k)` → 비슷한 조문. 색인이 낡으면 경고하고 None. 근거 찾기가 켤 때만 부름 |
| `dense/compare_dense.py` | 시험 사건으로 BM25 · 벡터 · 섞기(RRF) 비교 (보고용) |
| `dense/build_chroma.py` | 벡터 DB(Chroma) 확인용: 컬렉션 `laws` · `case_bank` 만들고 주차 · 소음 시험 사건 6개로 비교 |

### ④ 검사 (`check/`)

| 파일 | 하는 일 |
|---|---|
| `check/check_law_chunks.py` | `law_chunks.jsonl` 검사 ①~⑧: 9칸 · 중복 · 칸 값 · **PDF 원문 대조** · 띄어쓰기 예외 · 별표 표. 판례 줄은 API 원본 응답과 대조. `--with-draft`는 판례 초안을 합친 모양을 미리 검사 (이미 합쳐진 줄은 한 번만 셈) |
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
```

**공식 파일을 건드리지 않고 시험만 할 때**: `make/build_law_chunks.py --out 다른/폴더/law_chunks.jsonl --report-dir 다른/폴더` (history도 그 옆에 생김). `my_prep.py`가 이렇게 `_practice/`로 돌려요.

`law_chunks.jsonl`이 바뀌면 근거 찾기 시험(`steps/test_evidence.py` 등 D 시험 4개)도 다시 돌려요. 벡터 DB 확인이 필요하면 마지막에 `dense/build_chroma.py`를 돌려요.

## 5. 보안

- 국가법령정보센터 인증값(OC)은 **환경 변수 `LAW_OC`에서만** 읽어요. 없으면 `precedent/fetch_cases.py`가 입력창(글자 안 보임)으로 받아요.
- 코드 · 문서 · 저장 파일 어디에도 값이 없어요. 원본 응답에 섞여 오면 `OC_HIDDEN`으로 바꿔 저장해요.
- API가 거절하면(IP 미등록 등) 바로 멈추고 안내해요. 거절 응답은 저장하지 않아요.
