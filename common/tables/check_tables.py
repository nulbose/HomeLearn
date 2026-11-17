"""요건표 · 분류표 검사 (PREP-05) — 모델 없이, API 키 없이.  v0.2 (11/17 엘리베이터 · 복도 보강)

VS Code: 이 파일을 열고 셀(# %%) 위의 "Run Cell" 을 차례로 누른다.
터미널:  jinsang_boram 폴더에서  .venv/bin/python common/tables/check_tables.py

검사하는 것 (작업 지시서 4절):
  ① core.load_tables() 로 읽히는가, 요건 · 묶음 · 분류 수
  ② req_id 중복 없음 · 형식(대문자-번호)
  ③ 묶음마다 필수(core=true) 요건 1개 이상
  ④ chunk_ids 가 모두 law_chunks.jsonl 에 있음
  ⑤ needs 키가 영어 snake_case, ask.py 질문 표(QUESTIONS)에 없는 새 키 알림
  ⑥ categories.csv 의 groups 칸 이름이 elements.json 묶음에 있음
  ⑦ events.py 프롬프트에 들어갈 '묶음: 정보 키' 글 보기
  ⑧ 가짜 사건으로 요건 복사 → schemas.validate 의 요건번호 · 분류코드 문제 0
마지막 줄이 "통과 n/n" 이면 끝. 하나라도 ❌ 이면 종료 코드 1.
"""

# %% 1. 불러오기 (저장소 맨 위 폴더를 찾아 경로에 넣음)
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # 1-1. jinsang_boram 폴더
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core                                         # 1-2. 공통 도구 (표를 읽어 ELEMENTS · CATEGORIES 를 만듦)
from common.schemas import CaseResult, Event, validate
from steps.events import _groups_text, _requirements_for   # 1-3. C 가 표를 쓰는 함수 그대로
from steps.ask import QUESTIONS

TABLES = ROOT / "common" / "tables"
RESULTS = []                                        # 1-4. (검사 이름, 통과 여부, 설명)


def check(name, ok, detail=""):                     # 1-5. 검사 하나를 기록하고 바로 출력
    RESULTS.append((name, bool(ok), detail))
    print(f"{'✅' if ok else '❌'} {name}" + (f" — {detail}" if detail else ""))


# %% 2. 읽기와 개수
raw = json.loads((TABLES / "elements.json").read_text(encoding="utf-8"))   # 2-1. 원본 (중복 검사용)
rows = raw["elements"]
elements = core.ELEMENTS                            # 2-2. core 가 읽은 것 (req_id → 요건)
categories = core.CATEGORIES                        # 2-3. core 가 읽은 분류 code 모음
with (TABLES / "categories.csv").open(encoding="utf-8-sig") as f:
    cat_rows = list(csv.DictReader(f))

groups = defaultdict(list)                          # 2-4. 묶음 이름 → 요건들
for e in rows:
    groups[e["group"]].append(e)

print(f"표 버전 {raw.get('_version')} · 요건 {len(rows)}개 · 묶음 {len(groups)}개 · 분류 {len(cat_rows)}개\n")
check("core.load_tables() 로 읽힘", len(elements) > 0 and len(categories) > 0,
      f"ELEMENTS {len(elements)} · CATEGORIES {len(categories)}")


# %% 3. req_id 중복 · 형식
dup = [k for k, n in Counter(e["req_id"] for e in rows).items() if n > 1]
check("req_id 중복 없음", not dup, ", ".join(dup))
bad_id = [e["req_id"] for e in rows if not re.fullmatch(r"[A-Z-]+-\d+", e["req_id"])]
check("req_id 형식 '대문자-번호'", not bad_id, ", ".join(bad_id))
need_fields = ["req_id", "group", "label", "core", "needs", "chunk_ids"]
missing = [e.get("req_id", "?") for e in rows if any(k not in e for k in need_fields)]
check("요건마다 칸 6개", not missing, ", ".join(missing))
bad_core = [e["req_id"] for e in rows if not isinstance(e["core"], bool)]
check("core 는 true / false", not bad_core, ", ".join(bad_core))


# %% 4. 묶음마다 필수 요건 1개 이상
no_core = [g for g, es in groups.items() if not any(e["core"] for e in es)]
check("묶음마다 core=true 1개 이상", not no_core, ", ".join(no_core))
mixed = [g for g, es in groups.items() if len({e["req_id"].rsplit("-", 1)[0] for e in es}) > 1]
check("한 묶음은 한 약칭만 씀", not mixed, ", ".join(mixed))


# %% 5. 근거 조문이 실제로 있는가
no_chunk = [(e["req_id"], c) for e in rows for c in e["chunk_ids"] if c not in core.LAW_CHUNKS]
check("chunk_ids 모두 law_chunks.jsonl 에 있음", not no_chunk, str(no_chunk))
empty = [e["req_id"] for e in rows if not e["chunk_ids"]]
check("요건마다 근거 조문 1개 이상", not empty, ", ".join(empty))


# %% 6. needs 키 — 이름 모양과 질문 표
all_keys = sorted({k for e in rows for k in e["needs"]})
bad_key = [k for k in all_keys if not re.fullmatch(r"[a-z][a-z0-9_]*", k)]
check("needs 키가 snake_case", not bad_key, ", ".join(bad_key))
no_need = [e["req_id"] for e in rows if e["core"] and not e["needs"]]
check("필수 요건은 needs 가 비지 않음 (질문 · 보류가 생기려면)", not no_need, ", ".join(no_need))
new_keys = [k for k in all_keys if k not in QUESTIONS]
unused_q = [k for k in QUESTIONS if k not in all_keys]
print(f"\nℹ needs 키 {len(all_keys)}개 중 QUESTIONS 에 있는 것 {len(all_keys) - len(new_keys)}개")
print(f"ℹ 새 키 {len(new_keys)}개 (일반 질문 문장으로 나감 → README_tables.md 의 제안 문장을 정빈 님께): {', '.join(new_keys)}")
print(f"ℹ QUESTIONS 에만 있고 표에서 안 쓰는 키: {', '.join(unused_q) or '없음'}\n")


# %% 7. 분류표
codes = [r["code"] for r in cat_rows]
check("분류 code 중복 없음", len(codes) == len(set(codes)))
bad_code = [c for c in codes if not re.fullmatch(r"[A-Z]+(_[A-Z]+)*", c)]
check("분류 code 형식 '대문자_대문자'", not bad_code, ", ".join(bad_code))
unknown = [(r["code"], g) for r in cat_rows for g in filter(None, r["groups"].split("|")) if g not in groups]
check("categories.csv 의 groups 가 요건표 묶음에 있음", not unknown, str(unknown))
used = {g for r in cat_rows for g in r["groups"].split("|") if g}
orphan = [g for g in groups if g not in used]
check("요건표 묶음이 분류표 어딘가에 쓰임", not orphan, ", ".join(orphan))


# %% 8. events.py 프롬프트에 들어갈 글 (사람이 읽어 보기)
print("\n----- events.py 프롬프트의 '요건 묶음' 칸 -----")
print(_groups_text(elements))
print("-" * 44 + "\n")


# %% 9. 가짜 사건으로 요건 복사 → 공통 검증
facts = {}                                          # 9-1. 사실이 하나도 없는 사건
reqs = _requirements_for(["협박"], facts, elements)
want = [e["req_id"] for e in rows if e["group"] == "협박"]
check("'협박' 묶음 요건이 표 순서대로 복사됨", [r.req_id for r in reqs] == want, ", ".join(r.req_id for r in reqs))
check("복사된 needs 가 표와 같음 (사실이 없을 때)",
      all(r.needs == elements[r.req_id]["needs"] for r in reqs))

all_reqs = _requirements_for(list(groups), facts, elements)   # 9-2. 모든 묶음을 한 사건에
result = CaseResult(case_id="TABLE-TEST", member="table_check", route="사건검토",
                    events=[Event(event_id="TABLE-TEST-E1", category=codes[0], requirements=all_reqs)])
problems = validate(result, core.LAW_CHUNKS, elements, categories)
table_problems = [p for p in problems if p.startswith(("요건번호", "분류코드"))]
check("validate #4 (요건번호 · 분류코드) 문제 0", not table_problems and len(all_reqs) == len(rows),
      f"요건 {len(all_reqs)}개 · {table_problems}")

wrong = CaseResult(case_id="TABLE-TEST", member="table_check", route="사건검토",   # 9-3. 일부러 틀린 것은 잡히는가
                   events=[Event(event_id="TABLE-TEST-E2", category="PARK_UNKNOWN",
                                 requirements=[r.model_copy(update={"core": not r.core}) for r in reqs[:1]])])
caught = [p for p in validate(wrong, core.LAW_CHUNKS, elements, categories) if p.startswith(("요건번호", "분류코드"))]
check("틀린 분류 · core 는 잡힘", len(caught) == 2, str(caught))


# %% 10. 결과
passed = sum(ok for _, ok, _ in RESULTS)
print(f"\n통과 {passed}/{len(RESULTS)}")
if passed != len(RESULTS):
    sys.exit(1)
