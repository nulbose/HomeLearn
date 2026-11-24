"""관리규약 준칙 PDF(한글 문서에서 만든 PDF) → 조문 목록.

법령 PDF(국가법령정보센터)와 다른 점:
- 글자 사이에 띄어쓰기 글자가 없음. 띄어쓰기는 글자 사이 "빈 간격"으로만 보임
  → 글자 위치로 간격을 재서, 글자 크기의 GAP_RATIO 보다 넓으면 띄어쓰기로 봄.
- 앞쪽에 목차(점선 ·····), 쪽 번호 "- 64 -", 뒤쪽에 부칙·별표·별지·다른 규정(각자 제1조부터 다시 시작)이 붙어 있음
  → 본문은 "목차가 아닌 첫 '제1조('"부터 "부칙" 앞까지만 읽음.

돌려주는 조문 모양은 parse_law_pdf.py 와 같아서 build_law_chunks.py 의 to_chunks 를 그대로 씀.
줄바꿈 이음 판단도 parse_law_pdf._needs_space 를 그대로 씀 (이음 자리는 joins 에 기록).
"""

# 1. 준비 ---------------------------------------------------------------
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parse_law_pdf as P                                   # 줄 이음 띄어쓰기 판단 · 줄 시작 규칙을 빌려 씀

GAP_RATIO = 0.1          # 글자 간격 / 글자 크기. 이 문서는 낱말 안 ≤ 0.05, 낱말 사이 ≥ 0.12 로 뚜렷이 나뉨
PAGE_NO_RE = re.compile(r"^-\s*\d+\s*-$")                   # 쪽 번호 "- 64 -"
TOC_RE = re.compile(r"·{4,}")                               # 목차 점선
CHAPTER_RE = re.compile(r"^제\s*\d+\s*장(\s|$)")            # "제1장 총 칙" 같은 장 제목
ARTICLE_RE = re.compile(r"^제(\d+)조(?:의\s?(\d+))?\(([^)]*)\)\s*(.*)$")
# 새 논리 줄의 시작: 조 제목 "제N조(…)" · 항 ① · 호 "1. " · 목 "가. " 만.
# (법령용 P.LINE_START_RE 는 "제N조"로 시작하면 새 줄로 보는데, 이 문서는 문장 중간 줄이 "제20조제9항…"으로 시작하기도 함)
ITEM_START_RE = re.compile(r"^(?:[①-⑳]|\d+\.(?:\s|(?=[「“(]))|[가-하]\.\s)")   # "1.「소방…" 처럼 띄어쓰기 없이 붙은 호도 포함
TITLE_START_RE = re.compile(r"^제\d+조(?:의\s?\d+)?\(")                         # 조 제목이 두 줄로 나뉘어도("제104조(관리규약의 / 개정)") 시작으로 봄


# 2. 쪽마다 줄 읽기 (글자 간격으로 띄어쓰기 복원) ----------------------------------
BORDER = (0.06, 0.11)    # 기준 근처 간격 — 검토용으로 따로 모음 (rule_gap_borderline.py)


def _line_text(line, borderline=None):
    """글자 간격으로 띄어쓰기를 되살린 한 줄. borderline 목록을 주면 기준 근처 간격 자리를 [(앞, 뒤, 비율, 띄움)] 로 모음"""
    chars = [c for s in line["spans"] for c in s["chars"]]
    if not chars:
        return ""
    size = line["spans"][0]["size"] or 10
    out, marks = chars[0]["c"], []
    for a, b in zip(chars, chars[1:]):
        if b["c"].isspace():
            out += " "
            continue
        gap = b["bbox"][0] - a["bbox"][2]
        space = gap > GAP_RATIO * size and not out.endswith(" ")
        if BORDER[0] <= gap / size <= BORDER[1]:
            marks.append((len(out), round(gap / size, 3), space))
        out += (" " if space else "") + b["c"]
    if borderline is not None:
        for i, ratio, space in marks:
            borderline.append((out[max(0, i - 10):i], out[i:i + 11].lstrip(), ratio, space))
    return re.sub(r"\s+", " ", out).strip()


def read_body_lines(path, borderline=None):
    """본문 줄 [(x0, text), ...] — 목차·쪽 번호·장 제목은 빼고, 첫 '제1조(' 부터 '부칙' 앞까지"""
    import pymupdf
    lines, started = [], False
    for page in pymupdf.open(path):
        for block in page.get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                found = [] if borderline is not None else None
                text = _line_text(line, found)
                if found and started:                          # 본문 줄의 기준 근처 간격만 모음
                    borderline.extend(found)
                if not text or PAGE_NO_RE.match(text) or TOC_RE.search(text):
                    continue
                if not started:
                    started = bool(re.match(r"^제1조\(", text))
                    if not started:
                        continue
                elif text.replace(" ", "") in ("부", "부칙") or text.startswith("부칙"):
                    return lines                               # 본문 끝
                if CHAPTER_RE.match(text) or re.match(r"^제\s*\d+\s*절(\s|$)", text):
                    continue
                lines.append((line["bbox"][0], text))
    return lines


# 3. 줄 잇기 (조·항·호 단위) + 이음 자리 기록 -------------------------------------
def merge(lines):
    """[(x0, text)] → (논리 줄 목록, 이음 자리 [(앞 줄 끝, 뒤 줄 첫, 띄움, 앞어절, 뒤어절)])"""
    vocab = P._inner_tokens([(x0, [(t, 0)]) for x0, t in lines])
    merged, joins = [], []
    for x0, text in lines:
        if not merged or TITLE_START_RE.match(text) or ITEM_START_RE.match(text):
            merged.append(text)
            continue
        prev = merged[-1].rstrip()
        space = P._needs_space(prev, text, vocab)
        joins.append((prev[-10:], text[:10], space, prev.split()[-1], text.split()[0]))
        merged[-1] = prev + (" " if space else "") + text
    return merged, joins


# 4. 조 단위로 묶기 (parse_law_pdf 와 같은 모양) ----------------------------------
def parse_rule_pdf(path, law_name, effective_date):
    merged, joins = merge(read_body_lines(path))
    arts = []
    for text in merged:
        m = ARTICLE_RE.match(text)
        if m:
            no, sub, title, rest = int(m.group(1)), int(m.group(2) or 0), m.group(3).strip(), m.group(4).strip()
            arts.append({
                "law_name": law_name, "effective_date": effective_date,
                "article_no": no, "article_sub": sub, "article_id": f"제{no}조" + (f"의{sub}" if sub else ""),
                "title": title, "text": rest, "deleted": rest.startswith("삭제"), "future_version": False,
            })
        elif arts:
            arts[-1]["text"] += "\n" + text
    return arts, joins
