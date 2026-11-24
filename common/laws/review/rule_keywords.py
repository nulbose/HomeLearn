"""관리규약 준칙 본문에서 낱말로 조·항·호 찾기 → rule_keywords.txt

넣을 조를 고르기 전에 "어디에 그 말이 나오는지" 목록만 만듭니다 (jsonl 은 건드리지 않음).

사용 (common/laws 폴더에서):
    python3 review/rule_keywords.py
결과: rule_keywords.txt — 한 줄에 하나: 낱말 | 조(제목) 항 호 | 앞 40글자 | 이미 넣었는지
"""

# %% 1. 준비 ---------------------------------------------------------------
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/review, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)
for _p in [ROOT] + [ROOT / s for s in ("make", "review", "precedent", "dense", "check")]:   # 묶음 폴더끼리 서로 불러 쓰게
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from build_law_chunks import SOURCES, find_source_pdf, OUT_DEFAULT, REPORT_DIR, MARKS
from parse_rule_pdf import parse_rule_pdf

KEYWORDS = ["주차", "적치", "복도", "계단", "애완", "반려"]


# %% 2. 조 → 줄(항·호·목) 단위로 나누면서 위치 붙이기 ----------------------------------
def units(art):
    """조 하나 → [(위치 이름, 줄 글)] — 위치는 '제5조 제2항 제1호' 처럼"""
    para, ho, out = None, None, []
    for line in art["text"].split("\n"):
        line = line.strip()
        if not line:
            continue
        mok = None
        if line[:1] in MARKS:                                  # 항 ①
            para, ho = MARKS.index(line[0]) + 1, None
        elif re.match(r"\d+\.", line):                         # 호 1.
            ho = int(re.match(r"(\d+)\.", line).group(1))
        elif re.match(r"[가-하]\.", line):                     # 목 가.
            mok = line[0]
        where = (art["article_id"] + (f" 제{para}항" if para else "") + (f" 제{ho}호" if ho else "")
                 + (f" {mok}목" if mok else ""))
        out.append((where, line))
    return out


# %% 3. 찾기 ----------------------------------------------------------------
def main():
    src = next(s for s in SOURCES if s.get("parser") == "rule")
    arts, _ = parse_rule_pdf(str(find_source_pdf(src)), src["law"], src["effective_date"])
    have = {json.loads(l)["section"] for l in OUT_DEFAULT.read_text(encoding="utf-8").splitlines()
            if l.strip() and json.loads(l)["chunk_id"].startswith(src["short"] + "-")}
    have_articles = {s.split()[0] for s in have}
    rows = []
    for kw in KEYWORDS:
        for art in arts:
            for where, line in units(art):
                if kw in line:
                    done = "넣음" if art["article_id"] in have_articles else ""
                    rows.append(f"{kw} | {where} ({art['title']}) | {line[:40]} | {done}")
    head = [f"# 서울시 관리규약 준칙 본문 낱말 찾기: {', '.join(KEYWORDS)}",
            "# 칸: 낱말 | 위치 (조 제목) | 그 줄 앞 40글자 | '넣음' = 그 조가 이미 law_chunks.jsonl 에 있음"]
    for kw in KEYWORDS:
        n = sum(1 for r in rows if r.startswith(kw + " |"))
        head.append(f"# {kw}: {n}곳")
    out = HERE / "rule_keywords.txt"
    out.write_text("\n".join(head + rows) + "\n", encoding="utf-8")
    print("\n".join(head)); print(f"→ {out}")


# %% 4. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    main()
