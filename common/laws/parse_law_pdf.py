"""국가법령정보센터 법령 PDF → 조문 단위 JSON.

텍스트를 정규식으로 지우는 대신 PDF의 위치·색 정보를 씁니다.
- 머리글(법령명, y≈31)·바닥글(법제처 N 국가법령정보센터, y≈804)은 좌표로 잘라냅니다.
  법령명 문자열을 지우지 않으므로 본문 「민법」 같은 인용은 그대로 남습니다.
- 파란 글씨(<개정 …>, [전문개정 …])는 개정 이력이라 history로 따로 보관합니다.
- 빨간 글씨는 시행 예정 조문이라 pending_amendment로 표시합니다.
- PDF는 글자 단위로 줄을 바꾸므로("안\n정을"), 줄 끝마다 띄어쓰기 여부를
  같은 문서들의 줄 안쪽 어절 사전으로 판단해 붙이거나 띄웁니다.

사용:
    python scripts/parse_law_pdf.py 법령1.pdf 법령2.pdf --out data/processed
노트북:
    from parse_law_pdf import parse_law_pdfs
    results = parse_law_pdfs([path1, path2])   # {파일경로: [조문, ...]}
"""

import argparse
import json
import re
import unicodedata
from pathlib import Path

import pymupdf

BODY_TOP, BODY_BOTTOM = 45, 795      # 머리글 y≈31, 바닥글 y≈804
STRUCT_X = 36                        # x0 30: 편·장·절·부칙, 34: 조 첫 줄
BLUE, RED = 0x0000FF, 0xFF0000

ARTICLE_RE = re.compile(
    r'^(제(\d+)조(?:의(\d+))?)\s*'
    r'(?:\(((?:[^()]|\([^()]*\))*)\)|\[((?:[^\[\]]|\([^()]*\))*)\]|(?=삭제)|$)'
)                                    # 민법 일부는 제50조[분사무소(分事務所) 설치의 등기]
                                     # 제목 없이 번호만 있으면 다른 조로 옮겨진 빈 조(시행령 제2조의2)
HEADING_RE = re.compile(r'^제\d+(편|장|절|관)\s+\S')
ADDENDA_RE = re.compile(r'^부\s*칙\s*<')
LINE_START_RE = re.compile(r'^(?:[①-⑳]|\d+\.\s|[가-하]\.\s|제\d+조|부\s*칙|\[|<)')
EFFECTIVE_RE = re.compile(r'\[시행일\s*:\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.\]')
FILE_RE = re.compile(r'^(.+?)\((법률|대통령령|총리령|부령|[^()]*령)\)\(제(\d+)호\)\((\d{8})\)')
SENTENCE_END = ('.', ',', '>', ']', ':')
WORD_END = tuple('은는이가을를의에와과도로고며면서및등한할된될인지여써나야기')
STANDALONE = {'그', '및', '각', '수', '등', '또는', '이', '위한', '위하여'}
ALWAYS_SPACED = ('및', '또는', '기타', '한다', '내지')  # 앞말과 붙여 쓰지 않는 말


def _page_lines(page):
    """본문 영역의 줄을 [(x0, [(text, color), ...]), ...]로 돌려줍니다."""
    clip = pymupdf.Rect(0, BODY_TOP, page.rect.width, BODY_BOTTOM)
    out = []
    for block in page.get_text("dict", clip=clip)["blocks"]:
        for line in block.get("lines", []):
            spans = [(s["text"], s["color"]) for s in line["spans"] if s["text"]]
            if ''.join(t for t, _ in spans).strip():
                out.append((line["bbox"][0], spans))
    return out


def _read_lines(path):
    doc = pymupdf.open(path)
    lines = [ln for page in doc for ln in _page_lines(page)]
    # 첫 장의 제목·시행일·소관부처 블록은 제1조 앞에서 버립니다.
    for i, (_, spans) in enumerate(lines):
        if re.match(r'\s*제1조', ''.join(t for t, _ in spans)):
            return lines[i:]
    return lines


def _inner_tokens(all_lines):
    """줄의 맨 앞·맨 뒤를 뺀 어절 집합. 줄바꿈으로 잘린 조각이 섞이지 않습니다."""
    vocab = set()
    for _, spans in all_lines:
        words = ''.join(t for t, _ in spans).split()
        vocab.update(words[1:-1])
    return vocab


def _needs_space(prev_text, next_text, vocab):
    """줄 끝 prev_text와 다음 줄 next_text 사이에 원래 띄어쓰기가 있었는지 추정합니다."""
    w1 = prev_text.split()[-1] if prev_text.split() else ''
    w2 = next_text.split()[0] if next_text.split() else ''
    if not w1 or not w2:
        return True
    if w1 + w2 in vocab:                      # 안+정을 → 안정을
        return False
    if w1 in vocab:                           # 마친 / 때에는
        return True
    if w1.endswith(SENTENCE_END):             # …한다. / 이 경우
        return True
    if w2.startswith(ALWAYS_SPACED):          # 제957조 / 및
        return True
    if len(w1) > 1 and w1.endswith(WORD_END):
        core = w2.rstrip('.,)」')
        if w2 in vocab and len(w2) > 1:       # 합의로 / 계약을
            return True
        if len(core) > 1 and any(t.startswith(core[:2]) for t in vocab):
            return True                       # 판매하는 / 상인에게서
        if core in STANDALONE or core[:1].isdigit() and not re.search(r'제\d+조의$', w1):
            return True                       # 쪽이 / 그, 공고할 / 5일의 (제3조의+2는 붙임)
    return False                              # 임차주+택, 집행개+시 (조각)


def _merge(lines, vocab):
    """물리적 줄을 논리적 줄(조·항·호 단위)로 합칩니다. 각 줄은 [(text, color)]."""
    merged = []
    for x0, spans in lines:
        text = ''.join(t for t, _ in spans).strip()
        starts_new = (
            not merged
            or x0 <= STRUCT_X
            or LINE_START_RE.match(text)
            or spans[0][1] == BLUE and text.startswith(('[', '<'))
        )
        spans = [(t, c) for t, c in spans]
        spans[0] = (spans[0][0].lstrip(), spans[0][1])
        if starts_new:
            merged.append(spans)
            continue
        prev = merged[-1]
        prev[-1] = (prev[-1][0].rstrip(), prev[-1][1])
        prev_text = ''.join(t for t, _ in prev)
        if _needs_space(prev_text, text, vocab):
            prev[-1] = (prev[-1][0] + ' ', prev[-1][1])
        prev.extend(spans)
    return merged


def _render(spans):
    full = ''.join(t for t, _ in spans)
    clean = ''.join(t for t, c in spans if c != BLUE)
    history = [h.strip() for h in re.findall(r'<[^>]*>|\[[^\]]*\]',
               ''.join(t if c == BLUE else '\x00' for t, c in spans))]
    pending = any(c == RED for _, c in spans)
    return full.strip(), re.sub(r'[ \t]+', ' ', clean).strip(), history, pending


def _meta(path):
    name = unicodedata.normalize('NFC', Path(path).name)
    m = FILE_RE.match(name)
    if not m:
        raise ValueError(f'파일명에서 법령 정보를 읽지 못했습니다: {name}')
    law_name, law_type, law_no, ymd = m.groups()
    return {
        "source": law_name,
        "law_name": law_name,
        "law_type": law_type,
        "law_no": law_no,
        "effective_date": f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}",
        "source_type": "법령 (국가법령정보센터)",
        "source_file": name,
        "source_url": f"https://www.law.go.kr/법령/{law_name}",
    }


def _articles(merged, meta):
    articles, heading = [], {}
    current = None
    for spans in merged:
        full, clean, history, pending = _render(spans)
        if ADDENDA_RE.match(full):
            break
        h = HEADING_RE.match(full)
        if h:
            # 편이 바뀌면 장·절·관을, 장이 바뀌면 절·관을 비웁니다.
            levels = ['편', '장', '절', '관']
            for lv in levels[levels.index(h.group(1)):]:
                heading.pop(lv, None)
            heading[h.group(1)] = full
            continue
        m = ARTICLE_RE.match(clean)
        if m:
            article_id, no, sub = m.group(1), int(m.group(2)), int(m.group(3) or 0)
            title = m.group(4) or m.group(5)
            empty_label = '삭제' if '삭제' in clean[m.end():m.end() + 3] else '이동'
            # 조문 제목이 빨간색이면 같은 조의 시행 예정 버전이 한 번 더 실린 것입니다.
            future = spans[0][1] == RED
            current = {
                "doc_id": f"law_{meta['law_name']}_{article_id}" + ("_시행예정" if future else ""),
                "doc_label": f"[{meta['law_name']} {article_id}({title or empty_label})]",
                **meta,
                "article_id": article_id,
                "article_no": no,
                "article_sub": sub,
                "title": title or empty_label,
                "deleted": title is None,
                "future_version": future,
                "heading": ' > '.join(heading[k] for k in ['편', '장', '절', '관'] if k in heading),
                "_lines": [],
            }
            articles.append(current)
            full = full[len(m.group(0)):].strip() if full.startswith(m.group(0)) else full
            clean = clean[len(m.group(0)):].strip()
        if current is not None:
            current["_lines"].append((full, clean, history, pending))

    for a in articles:
        lines = [ln for ln in a.pop("_lines") if ln[0] or ln[2]]
        a["text"] = '\n'.join(ln[0] for ln in lines if ln[0])
        a["text_clean"] = '' if a["deleted"] else '\n'.join(ln[1] for ln in lines if ln[1])
        a["history"] = [h for ln in lines for h in ln[2]]
        a["pending_amendment"] = any(ln[3] for ln in lines)
        eff = next((EFFECTIVE_RE.search(h) for h in a["history"] if EFFECTIVE_RE.search(h)), None)
        a["pending_effective_date"] = f"{eff[1]}-{int(eff[2]):02d}-{int(eff[3]):02d}" if eff else None
        a["paragraphs"] = _paragraphs(a["text_clean"])
    return articles


def _paragraphs(text_clean):
    parts = re.split(r'(?m)^(?=[①-⑳])', text_clean)
    if len(parts) < 2:
        return []
    return [{"mark": p[0], "text": p[1:].strip()} for p in parts if p and p[0] in '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳']


def parse_law_pdfs(paths):
    """여러 법령 PDF를 함께 넣을수록 띄어쓰기 판단용 어절 사전이 커져 정확해집니다."""
    raw = {p: _read_lines(p) for p in paths}
    vocab = _inner_tokens([ln for lines in raw.values() for ln in lines])
    return {p: _articles(_merge(lines, vocab), _meta(p)) for p, lines in raw.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for path, arts in parse_law_pdfs(args.pdfs).items():
        name = arts[0]["law_name"] if arts else Path(path).stem
        dst = out / f"{name}_parsed.json"
        dst.write_text(json.dumps(arts, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{name}: 조문 {len(arts)}개 (삭제 {sum(a['deleted'] for a in arts)}) → {dst}")


if __name__ == "__main__":
    main()
