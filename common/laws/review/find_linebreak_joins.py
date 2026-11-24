"""PDF 줄바꿈 이음 자리 찾기 — law_chunks.jsonl 의 띄어쓰기 점검용.

PDF는 글자 단위로 줄을 바꿔서, parse_law_pdf.py 가 줄과 줄을 이을 때
"붙일지(안+정을 → 안정을) / 띄울지(마친 / 때에는)"를 추정합니다. 이 추정이 틀리면
"내거나큰소리로"처럼 띄어쓰기가 빠지거나, 반대로 낱말 중간이 띄어집니다.
check_law_chunks.py 는 띄어쓰기를 무시하고 대조하므로 이런 오류를 못 잡습니다.

이 스크립트는 parse_law_pdf.py 와 똑같은 판단을 다시 해 보면서, 이음 자리를 모두 적습니다.
아무것도 고치지 않습니다 (parse_law_pdf.py · law_chunks.jsonl 그대로).

사용 (common/laws 폴더에서, make/build_law_chunks.py 를 먼저 돌린 뒤):
    python3 review/find_linebreak_joins.py
결과: linebreak_joins.txt — 한 줄에 하나: chunk_id | 이음 자리 앞뒤 10글자 | 지금 처리(붙임/띄움)
      linebreak_evidence.tsv — 판단 근거: rawdata 의 모든 PDF에서 "한 줄 안"(띄어쓰기가 보이는 곳)에
        붙은꼴(앞어절+뒤어절)·띄운꼴(앞어절 뒤어절)이 몇 번 나오는지, 앞·뒤 어절이 홀로 쓰인 횟수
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
import parse_law_pdf as P                                   # 줄 읽기 · 띄어쓰기 판단을 그대로 빌려 씀
from build_law_chunks import (SOURCES, find_pdf, find_source_pdf, source_of, OUT_DEFAULT, REPORT_DIR,
                              load_annex, annex_lines, annex_notes)
from parse_rule_pdf import parse_rule_pdf, read_body_lines

SIDE = 10                                                   # 이음 자리 앞뒤로 보여 줄 글자 수


# %% 2. parse_law_pdf._merge 와 같은 순서로 줄을 이으면서, 이음 자리마다 기록 ----------
def joins_in(lines, vocab):
    """[(앞 줄 끝 글자들, 뒤 줄 첫 글자들, 띄움 여부, 앞 줄 마지막 어절, 뒤 줄 첫 어절), ...]"""
    out, prev_text = [], None
    for x0, spans in lines:
        text = "".join(t for t, _ in spans).strip()
        starts_new = (
            prev_text is None
            or x0 <= P.STRUCT_X
            or P.LINE_START_RE.match(text)
            or spans[0][1] == P.BLUE and text.startswith(("[", "<"))
        )
        if starts_new:                                     # 새 조·항·호 시작 → 이음 아님
            prev_text = text
            continue
        prev_text = prev_text.rstrip()
        space = P._needs_space(prev_text, text, vocab)     # parse_law_pdf 와 같은 판단
        w1 = prev_text.split()[-1] if prev_text.split() else ""
        w2 = text.split()[0] if text.split() else ""
        out.append((prev_text[-SIDE:], text[:SIDE], space, w1, w2))
        prev_text = prev_text + (" " if space else "") + text
    return out


# %% 3. 이음 자리가 어느 chunk 의 text 에 들어갔는지 찾기 ----------------------------
def main():
    rows = [json.loads(l) for l in OUT_DEFAULT.read_text(encoding="utf-8").splitlines() if l.strip()]
    pdfs = [str(p) for p in (find_pdf(s["law"]) for s in SOURCES) if p]
    raw = {p: P._read_lines(p) for p in pdfs}
    vocab = P._inner_tokens([ln for lines in raw.values() for ln in lines])   # parse_law_pdfs 와 같은 어절 사전

    # 준칙(한글 문서 PDF): 줄 읽기·이음 판단은 parse_rule_pdf.py 가 함
    rule_srcs = [(s, find_source_pdf(s)) for s in SOURCES if s.get("parser") == "rule"]
    rule_srcs = [(s, p) for s, p in rule_srcs if p]
    rule_names = {p.name for _, p in rule_srcs}

    # 근거로 쓸 글: rawdata 의 모든 PDF(시행령·시행규칙 포함)의 "한 줄 안" 글자. 줄 중간 표기는 띄어쓰기가 보이니까
    # (준칙 PDF는 띄어쓰기 글자가 없어서 법령 방식으로 읽으면 다 붙은꼴로 셈 → 글자 간격으로 띄어쓰기를 되살린 줄을 씀)
    evidence_pdfs = sorted(str(p) for p in (ROOT / "rawdata").glob("*.pdf") if p.name not in rule_names)
    one_line = [" " + "".join(t for t, _ in spans).strip() + " "
                for p in evidence_pdfs for _, spans in P._read_lines(p)]
    one_line += [" " + t + " " for _, p in rule_srcs for _, t in read_body_lines(str(p))]

    def count(s):
        return sum(l.count(s) for l in one_line)

    found, outside = [], 0

    def record(short, joins):
        nonlocal outside
        mine = [(r["chunk_id"], re.sub(r"\s+", "", r["text"]))
                for r in rows if (source_of(r["chunk_id"]) or {}).get("short") == short]
        for left, right, space, w1, w2 in joins:
            # chunk 찾기는 띄어쓰기를 빼고 맞춤 — spacing_fixes.tsv 로 이 자리나 바로 옆 자리를 고쳐도 같은 chunk 를 찾게
            key = re.sub(r"\s+", "", left + right)
            hit = [cid for cid, flat in mine if key in flat]
            if not hit:                                    # 우리 jsonl 에 없는 조문(다른 조)의 이음 → 셈만 함
                outside += 1
                continue
            ev = (count(w1 + w2), count(w1 + " " + w2), count(" " + w1 + " "), count(" " + w2 + " "))
            found.append((",".join(hit), left, right, space, w1, w2, ev))   # 같은 글이 두 chunk에 있으면 둘 다 적음

    short_of = {s["law"]: s["short"] for s in SOURCES}
    for pdf, lines in raw.items():
        short = next(sh for law, sh in short_of.items() if Path(pdf).name.startswith(law + "("))
        record(short, joins_in(lines, vocab))
    for src, pdf in rule_srcs:
        _, joins = parse_rule_pdf(str(pdf), src["law"], src["effective_date"])
        record(src["short"], joins)
    for t in load_annex():                                     # 별표 비고 (줄 끝 공백으로 띄움/붙임을 정함)
        if t.get("type") == "pick":                            # 고른 행은 비고가 없음
            continue
        pdf, lines = annex_lines(t)
        if pdf is not None:
            _, joins = annex_notes(t, lines)
            record(t["short"], joins)

    # 4. 결과 쓰기 ---------------------------------------------------------
    lines_out = [f"{cid} | {left}⏎{right} | {'띄움' if sp else '붙임'}" for cid, left, right, sp, *_ in found]
    ev_out = ["chunk_id\t앞⏎뒤\t지금\t앞어절\t뒤어절\t붙은꼴\t띄운꼴\t앞어절_홀로\t뒤어절_홀로"] + [
        f"{cid}\t{left}⏎{right}\t{'띄움' if sp else '붙임'}\t{w1}\t{w2}\t" + "\t".join(map(str, ev))
        for cid, left, right, sp, w1, w2, ev in found]
    (HERE / "linebreak_evidence.tsv").write_text("\n".join(ev_out) + "\n", encoding="utf-8")
    joined = sum(1 for _, _, _, sp, *_ in found if not sp)
    head = [
        f"# 이음 자리 {len(found)}개 (law_chunks.jsonl 안) · 붙임 {joined} · 띄움 {len(found) - joined}",
        f"# ⏎ = PDF 줄바꿈 자리. 붙임이면 앞뒤 글자를 띄어쓰기 없이 이었고, 띄움이면 한 칸 띄워 이었음",
        f"# (jsonl에 없는 다른 조문의 이음 {outside}개는 뺐음)",
    ]
    out = HERE / "linebreak_joins.txt"
    out.write_text("\n".join(head + lines_out) + "\n", encoding="utf-8")
    print("\n".join(head))
    print(f"→ {out}")


# %% 5. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    main()
