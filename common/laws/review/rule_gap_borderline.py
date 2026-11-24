"""관리규약 준칙: 줄 안 띄어쓰기 중 "기준 근처"였던 자리 목록 → rule_gap_borderline.txt

parse_rule_pdf.py 는 글자 사이 간격이 글자 크기의 0.1 보다 넓으면 띄어쓰기로 봅니다.
간격 비율이 0.06~0.11 이었던 자리는 판단이 흔들릴 수 있어서, law_chunks.jsonl 에 들어간 줄만 골라 목록으로 남깁니다.
아무것도 고치지 않습니다. 고칠 자리는 사람이 보고 spacing_fixes.tsv 에 적습니다.

사용 (common/laws 폴더에서, make/build_law_chunks.py 다음에):
    python3 review/rule_gap_borderline.py
결과: rule_gap_borderline.txt — 한 줄에 하나: chunk_id | 앞 10글자⎵뒤 10글자 | 간격 비율 | 지금 처리(붙임/띄움)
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
from build_law_chunks import SOURCES, find_source_pdf, source_of, OUT_DEFAULT, REPORT_DIR
from parse_rule_pdf import read_body_lines, BORDER


# %% 2. 찾기 ----------------------------------------------------------------
def main():
    rows = [json.loads(l) for l in OUT_DEFAULT.read_text(encoding="utf-8").splitlines() if l.strip()]
    out, outside = [], 0
    for src in (s for s in SOURCES if s.get("parser") == "rule"):
        found = []
        read_body_lines(str(find_source_pdf(src)), found)
        mine = [(r["chunk_id"], re.sub(r"\s+", "", r["text"]))
                for r in rows if (source_of(r["chunk_id"]) or {}).get("short") == src["short"]]
        for left, right, ratio, space in found:
            key = re.sub(r"\s+", "", left + right)                 # 띄어쓰기 빼고 맞춰서 chunk 찾기
            hit = [cid for cid, flat in mine if key in flat]
            if not hit:
                outside += 1                                       # jsonl 에 안 넣은 조
                continue
            out.append(f"{','.join(hit)} | {left.rstrip()}⎵{right} | {ratio} | {'띄움' if space else '붙임'}")
    head = [f"# 줄 안 띄어쓰기 기준 근처 자리 (간격 비율 {BORDER[0]}~{BORDER[1]}, 기준 0.1): {len(out)}개 "
            f"· 붙임 {sum(1 for o in out if o.endswith('붙임'))} · 띄움 {sum(1 for o in out if o.endswith('띄움'))}",
            "# ⎵ = 그 간격 자리. 비율 = 글자 사이 빈 간격 / 글자 크기",
            f"# (jsonl에 안 넣은 조의 자리 {outside}개는 뺐음)"]
    path = HERE / "rule_gap_borderline.txt"
    path.write_text("\n".join(head + out) + "\n", encoding="utf-8")
    print("\n".join(head)); print(f"→ {path}")


# %% 3. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    main()
