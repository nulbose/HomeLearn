"""줄바꿈 이음 자리 검토표 만들기 → linebreak_review.tsv

find_linebreak_joins.py 가 만든 linebreak_evidence.tsv(이음 자리 120개 + 근거 숫자)에
판단(맞음/고침/애매)과 근거를 붙입니다. "고침"은 spacing_fixes.tsv 에 적힌 자리이고,
build_law_chunks.py 는 spacing_fixes.tsv 만 읽어서 고칩니다 (이 검토표는 기록용).

사용 (common/laws 폴더에서, find_linebreak_joins.py 다음에):
    python3 review/make_linebreak_review.py
"""

# %% 1. 준비 ---------------------------------------------------------------
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/review, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)

# %% 2. 근거 숫자만으로는 설명이 안 되는 자리의 판단 (사람이 읽고 정한 것) -----------------
#    키: (chunk_id 앞부분, 앞어절, 뒤어절)  값: (판단, 근거)
NOTES = {
    ("경범죄법-3-1-34", "중대범죄", "수사청수사관이나"): ("맞음", "기관 이름 '중대범죄수사청'은 한 낱말 (형법 제128조 줄 중간 표기 '중대범죄수사청,'). 이 PDF도 줄 중간에 '수사청수사관'을 붙여 씀"),
    ("경범죄법-3-1-35", "잡아", "주기로"): ("맞음", "같은 호 줄 중간에 '잡아주면서'로 붙여 씀 → 이 법은 '잡아주다'를 붙여 쓰는 표기"),
    ("공주법-20-1", "층간소음[벽간", "소음"): ("맞음", "'벽간소음'은 '층간소음'과 같은 한 낱말"),
    ("공주법-20-1", "한다", "]으로"): ("맞음", "닫는 괄호 ']'는 앞말에 붙임"),
    ("공주법-18-1", "“시ㆍ도", "지사”라"): ("맞음", "'시ㆍ도지사'는 가운뎃점으로 이은 한 낱말"),
    ("층간소음규칙-2", "급수ㆍ", "배수로"): ("맞음", "가운뎃점(ㆍ)으로 이은 낱말은 붙여 씀"),
    ("경범죄법-3-1-20", "기차ㆍ자동차", "ㆍ배"): ("맞음", "가운뎃점(ㆍ)으로 이은 낱말은 붙여 씀"),
    ("경범죄법-3-1-31", "진찰ㆍ치료", "ㆍ예방한다고"): ("맞음", "가운뎃점(ㆍ)으로 이은 낱말은 붙여 씀"),
    ("경범죄법-3-1-7", "표장", "(標章)"): ("맞음", "한자 괄호는 앞말에 붙임"),
    ("소방기본법-21의2-1", "“전용구", "역”이라"): ("맞음", "'전용구역' 낱말 중간에서 잘림"),
    ("경범죄법-3-2", "승선시키", "는"): ("맞음", "어미 '-는'은 용언에 붙임 (승선시키는)"),
    # (서울시 관리규약 준칙 애매 4곳은 11/15 사용자 승인으로 spacing_fixes.tsv 의 '고침'이 됨)
}


JOSA = {"을", "를", "이", "가", "은", "는", "의", "에", "로", "으로", "와", "과", "도", "에서", "에게"}   # 줄 첫머리에 홀로 온 조사


# %% 3. 판단 ----------------------------------------------------------------
def main():
    fixes = list(csv.DictReader((ROOT / "make" / "spacing_fixes.tsv").open(encoding="utf-8"), delimiter="\t"))
    ev = list(csv.DictReader((HERE / "linebreak_evidence.tsv").open(encoding="utf-8"), delimiter="\t"))
    out = [["chunk_id", "앞⏎뒤", "지금 처리", "판단", "근거"]]
    used = set()
    for r in ev:
        cids, w1, w2, now = r["chunk_id"].split(","), r["앞어절"], r["뒤어절"], r["지금"]
        joined, spaced = int(r["붙은꼴"]), int(r["띄운꼴"])
        fix = next((f for f in fixes if f["chunk_id"] in cids
                    and f["앞"].split()[-1] == w1 and f["뒤"].split()[0] == w2), None)
        note = next((v for (c, a, b), v in NOTES.items() if c in cids and a == w1 and b == w2), None)
        if fix:
            judge, why = "고침", f"{fix['처리']}으로 고침 — {fix['이유']}"
            used.add(id(fix))
        elif note:
            judge, why = note
        elif now == "붙임" and joined and not spaced:
            judge, why = "맞음", f"낱말 중간에서 잘림 — 줄 안에서 붙은꼴 '{w1}{w2}' {joined}번, 띄운꼴 0번"
        elif now == "붙임" and (w1[-1:] in "‧․·ㆍ" or w2[:1] in "‧․·ㆍ"):
            judge, why = "맞음", "가운뎃점(‧ ․ · ㆍ)으로 이은 낱말은 붙여 씀"
        elif now == "붙임" and w2.rstrip(".,") in JOSA:
            judge, why = "맞음", f"앞말에 붙는 조사 — '{w1}{w2}'"
        elif now == "붙임":
            judge, why = "맞음", f"낱말 중간에서 잘림 — '{w1}'·'{w2}'는 홀로 쓰이지 않는 조각"
        elif spaced:
            judge, why = "맞음", f"줄 안에서 띄운꼴 '{w1} {w2}' {spaced}번, 붙은꼴 {joined}번"
        else:
            judge, why = "맞음", f"'{w1}'이 조사·어미로 끝난 어절이라 다음 낱말과 띄움"
        out.append([r["chunk_id"], r["앞⏎뒤"], now, judge, why])
    missing = [f for f in fixes if id(f) not in used]
    if missing:                                              # 고칠 자리가 이음 자리 목록에 없으면 멈춤
        raise ValueError(f"spacing_fixes.tsv 의 자리가 이음 자리 목록에 없음: {[m['chunk_id'] for m in missing]}")
    with (HERE / "linebreak_review.tsv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f, delimiter="\t").writerows(out)
    count = {k: sum(1 for row in out[1:] if row[3] == k) for k in ("맞음", "고침", "애매")}
    print(f"검토 {len(out) - 1}개: 맞음 {count['맞음']} · 고침 {count['고침']} · 애매 {count['애매']}")


# %% 4. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    main()
