"""고른 판례 → 근거 카드 조각 초안 (law_chunks.jsonl 과 같은 9칸) — v0.2

하는 일: 판례 창고(rawdata/판례/case_bank.jsonl)에서 보람 님이 고른 판례만 꺼내
        판결요지를 [1] [2] … 마다 한 줄로 나눠 rawdata/판례/case_chunks_draft.jsonl 에 씁니다.
        판결요지는 한 글자도 고치지 않습니다 (요약·고쳐 쓰기 금지). 판시사항·전문은 넣지 않습니다.
        ⚠ law_chunks.jsonl 에는 넣지 않습니다. 합치는 것은 dev 기준선(11/24) 뒤, 총괄에 "합침"을 알린 다음입니다.

고르는 법: rawdata/판례/picked_cases.txt 에 한 줄에 하나씩 "법원 사건번호 [요지번호]" 를 적습니다.
    예) 대법원 2007도606 1,3     → [1] · [3] 만 넣음 (다른 번호는 뺌)
        대법원 2022도9187        → 판결요지 전체
    '#' 뒤는 메모, 빈 줄은 무시. fetch_cases.py 도 이 파일을 읽어 사건번호로 판례를 직접 찾습니다.

전원합의체 반대의견 빼기 (총괄 결정 11/23: 다수의견 요지만):
    한 요지([n]) 안에 "[대법관 ○○○의 반대의견]" · "[반대의견]" · "[별개의견]" · "[보충의견]" 같은 표시가 나오면
    그 표시부터 요지 끝까지는 넣지 않습니다. 남는 앞부분("[다수의견] …")은 원문에 이어진 글자 그대로라 원문 대조도 통과합니다.
    요지 전체가 반대의견으로 시작하면 그 요지는 통째로 뺍니다.

실행 (common/laws 폴더에서):
    python3 precedent/make_case_chunks.py
    python3 check/check_law_chunks.py --with-draft    # law_chunks.jsonl + 초안을 합친 모양을 검사 (파일은 안 바꿈)
                                                # 판례 줄은 API 원본 응답(raw/prec_*.xml)의 판결요지와 대조

한 줄 모양 (작업 지시 261123 1733, 3절):
    chunk_id  = 판례-법원-사건번호-요지번호     예) 판례-대법원-2008도1234-1
    doc_id    = "대법원 2009. 3. 12. 선고 2008도1234 판결"
    authority = "판례" · title = 사건명 · section = "판결요지 [1]" (나뉘지 않으면 "판결요지")
    text = 판결요지 원문 · base_date = 선고일 · source_url = 판례 화면 주소 · synthetic = false
"""

# %% 1. 준비 ---------------------------------------------------------------
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/precedent, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)
for _p in [ROOT] + [ROOT / s for s in ("make", "review", "precedent", "dense", "check")]:   # 묶음 폴더끼리 서로 불러 쓰게
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from fetch_cases import BANK, CASE_DIR, PICKED, load_bank, read_picked, norm_no

DRAFT = CASE_DIR / "case_chunks_draft.jsonl"       # 1-1. 만든 조각 초안
FIELDS = ["chunk_id", "doc_id", "authority", "title", "section", "text", "base_date", "source_url", "synthetic"]
MARK_RE = re.compile(r"\[(\d+)\]")                 # 1-2. 판결요지 안의 [1] [2] 표시
# 1-3. 다수의견이 아닌 의견의 시작 표시: [반대의견] · [대법관 김○○의 반대의견] · [대법관 ○, ○의 별개의견] · [다수의견에 대한 보충의견] …
OPINION_RE = re.compile(r"\[[^\[\]]*(반대|별개|보충)\s*의견[^\[\]]*\]")


# %% 2. 판결요지 나누기 · 반대의견 빼기 ------------------------------------------
def split_summary(summary):
    """'[1] … [2] …' → [(1, '[1] …'), (2, '[2] …')]. 표시가 없거나 [1]로 시작하지 않으면 통째로 [(0, 원문)]
    표시는 원문 글자라 text 에 그대로 남김 (법령의 ① 처럼)"""
    marks = list(MARK_RE.finditer(summary))
    if not marks or marks[0].start() != 0 or marks[0].group(1) != "1":
        return [(0, summary.strip())]
    nums = [int(m.group(1)) for m in marks]
    if nums != list(range(1, len(nums) + 1)):          # [1][2][3] 순서가 아니면(본문 속 인용 등) 나누지 않음
        return [(0, summary.strip())]
    cuts = [m.start() for m in marks] + [len(summary)]
    return [(n, summary[cuts[i]:cuts[i + 1]].strip()) for i, n in enumerate(nums)]


def majority_only(text):
    """반대·별개·보충의견 표시부터 끝까지 잘라 냄 → (남은 글, 잘랐는지). 다 잘리면 남은 글이 '[n]' 뿐일 수 있음"""
    m = OPINION_RE.search(text)
    if not m:
        return text, False
    return text[:m.start()].rstrip(), True


# %% 3. 한 판례 → 조각 줄 -----------------------------------------------------
def doc_id_of(r):
    """'대법원 2009. 3. 12. 선고 2008도1234 판결' (날짜 앞 0은 뺌 — 판례 인용 표기)"""
    y, m, d = r["선고일"].split("-")
    return f"{r['법원']} {int(y)}. {int(m)}. {int(d)}. 선고 {r['사건번호']} {r.get('판결유형') or '판결'}"


def case_rows(r, picks=None, notes=None):
    """picks: 넣을 요지 번호 목록 (None = 전부). notes: 알림을 모을 목록"""
    notes = [] if notes is None else notes
    parts = split_summary(r["판결요지"])
    have = [n for n, _ in parts]
    if picks and have == [0] and picks == [1]:                       # 요지가 하나뿐이라 [1] 표시가 없는 판례 → 그 하나
        picks = None
    if picks:
        missing = [p for p in picks if p not in have]
        if missing:
            notes.append(f"{r['법원']} {r['사건번호']}: 요지 번호 {missing} 가 없음 (있는 번호 {have})")
        parts = [(n, t) for n, t in parts if n in picks]
    case_no = norm_no(r["사건번호"])
    out = []
    for n, text in parts:
        text, cut = majority_only(text)
        if cut:
            notes.append(f"{r['법원']} {r['사건번호']} [{n}]: 반대·별개·보충의견 부분을 뺌 (다수의견만)")
        if not re.sub(r"\[\d+\]|\[다수의견\]|\s", "", text):              # 다수의견 글이 하나도 안 남음 → 뺌
            notes.append(f"{r['법원']} {r['사건번호']} [{n}]: 다수의견 글이 없어 뺌")
            continue
        out.append({
            "chunk_id": f"판례-{r['법원']}-{case_no}-{n or 1}",
            "doc_id": doc_id_of(r),
            "authority": "판례",
            "title": r["사건명"],
            "section": f"판결요지 [{n}]" if n else "판결요지",
            "text": text,
            "base_date": r["선고일"],
            "source_url": r["링크"],
            "synthetic": False,
        })
    return out


# %% 4. 고른 목록대로 초안 쓰기 ------------------------------------------------
def make(picked_path=PICKED, bank_path=BANK, out=DRAFT):
    bank = list(load_bank(bank_path).values())
    rows, problems, notes = [], [], []
    for p in read_picked(picked_path):
        hits = [r for r in bank if norm_no(r["사건번호"]) == p["no"]]
        hits = [r for r in hits if r["법원"] == p["court"]] or hits      # 법원 이름 표기가 달라도(…지방법원/…지법) 번호로 찾음
        if not hits:
            problems.append(f"{p['court']} {p['no']}: 창고에 없음 (fetch_cases.py 를 먼저 돌려 주세요)")
        elif not hits[0]["판결요지 있음"]:
            problems.append(f"{p['court']} {p['no']}: 판결요지가 없는 판례라 넣지 않음")
        else:
            rows += case_rows(hits[0], p["picks"], notes)
    Path(out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"조각 {len(rows)}줄 → {out}")
    for n in notes:
        print("  ·", n)
    for p in problems:
        print("  ⚠", p)
    return rows, problems + notes


# %% 5. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    if not PICKED.exists():
        print(f"고른 판례 목록이 없어요: {PICKED}\n  한 줄에 하나씩 '대법원 2008도1234' 처럼 적어 주세요")
    else:
        make()
