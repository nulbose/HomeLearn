"""law_chunks.jsonl 완료 기준 검사 (D 법령 수집 작업 지시 6절).

사용 (common/laws 폴더에서):
    python3 check/check_law_chunks.py
    python3 check/check_law_chunks.py --file 다른.jsonl --pdf-dir 다른/폴더   # 위치를 바꿀 때 (Colab 등)
    python3 check/check_law_chunks.py --with-draft    # 판례 초안(rawdata/판례/case_chunks_draft.jsonl)을 이어 붙인 합친 모양 검사
    python3 check/check_law_chunks.py --file law_chunks_v234_261214.jsonl   # 새 판 검사 (261214: 목 줄 · 주차장관리규정 손 줄도 PDF와 대조)

검사:
  ① 모든 줄이 json.loads로 읽히고 칸이 정확히 15개 (순서까지)
  ② chunk_id 중복 0건
  ③ 코딩 가이드 load_tables()와 같은 방법으로 읽힘
  ④ authority 허용 값 · base_date(YYYY-MM-DD) · source_url 있음 · synthetic 참/거짓
  ⑤ text가 PDF 원문에 그대로 있음 (모든 줄 검사, 줄바꿈·띄어쓰기 차이만 무시)
     판례 줄(authority "판례")은 chunk_id 모양 · 판례 창고에 있는지 · API 원본 응답 판결요지에 그대로 있는지 · 선고일
  ⑥ 무작위 5줄을 화면에 보여 줌 (사람이 국가법령정보센터와 한 번 더 대조)
  ⑦ spacing_fixes.tsv 의 띄어쓰기 예외가 모두 적용됐는지 (고친 모양이 정확히 1번, 고치기 전 모양은 0번)
  ⑧ 별표 표 줄: annex_tables.json 칸 값이 별표 PDF 표 글자와 순서까지 똑같은지, jsonl 표 줄이 그 칸 값으로 만든 글과 같은지
     (비고 줄은 ⑤ 에서 별표 PDF와 원문 대조)
  ⑨ 새 칸 (261126 결정 15): fields(허용 값 목록) · fields_draft · requirement_note('검토할 요건:'으로 시작) ·
     case_part(판례만 판결요지/판시사항, section 과 맞음) · case_outcome(판례만) · search_text(원문을 그대로 품고,
     머리말은 그 위 줄 원문 또는 PDF 원문) · make/chunk_meta.json 과 같은지
  (① 칸은 9칸 + 새 칸 6개 = 15칸, 순서까지. 판례 ⑤ 는 case_part 칸의 원본 글(판결요지 또는 판시사항)과 대조)
"""

# %% 1. 준비 ---------------------------------------------------------------
import argparse
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/check, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)
for _p in [ROOT] + [ROOT / s for s in ("make", "review", "precedent", "dense", "check")]:   # 묶음 폴더끼리 서로 불러 쓰게
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from build_law_chunks import (SOURCES, find_pdf, find_source_pdf, source_of, HISTORY_RE, PDF_DIRS, OUT_DEFAULT,
                              load_fixes, fix_forms, edition_only_id, load_annex, annex_lines, table_text, annex_ids, pick_segments,
                              pick_text, ALL_FIELDS, add_new_fields, load_meta, case_key)

FIELDS = ALL_FIELDS                                                    # 9칸 + 새 칸 6개 (261126)
AUTHORITY = {"법령", "판례", "계약·규약", "행정기준", "참고"}          # schemas.py AUTHORITY 와 같음


# %% 2. 코딩 가이드 load_tables() 의 법령 부분 그대로 --------------------------
def load_like_guide(law_file):
    chunks = {}
    for line in law_file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            chunks[row["chunk_id"]] = row
    return chunks


# %% 3. PDF 원문 글자 (띄어쓰기·줄바꿈 무시) ----------------------------------
#    쪽 머리글(법령 이름, 맨 위)과 바닥글(법제처 N 국가법령정보센터, 맨 아래)은 글자로 지우지 않고
#    쪽의 위·아래 영역을 잘라서 뺀다. 본문 속 「형법」 같은 인용은 그대로 남아서 검사가 느슨해지지 않음.
#    (이 규칙은 검사에서만 씀. jsonl의 text는 건드리지 않음)
#    관리규약 준칙(한글 문서 PDF)은 쪽 번호 "- 64 -" 줄만 빼고 쪽 전체 글자를 씀 (머리글·바닥글 영역이 법령과 다름)
def pdf_letters(pdf, rule=False):
    import pymupdf
    from parse_law_pdf import BODY_TOP, BODY_BOTTOM
    if rule:
        text = "\n".join(l for page in pymupdf.open(pdf) for l in page.get_text().splitlines()
                         if not re.fullmatch(r"\s*-\s*\d+\s*-\s*", l))
    else:
        text = "".join(page.get_text(clip=pymupdf.Rect(0, BODY_TOP, page.rect.width, BODY_BOTTOM))
                       for page in pymupdf.open(pdf))
    text = HISTORY_RE.sub("", text)
    return re.sub(r"\s+", "", text)


# %% 3-1. 판례 줄 원문 대조 (판례는 PDF가 아니라 API 원본 응답 rawdata/판례/raw/prec_*.xml 과 대조) ------
CASE_ID_RE = re.compile(r"판례-[^-\s]+-[^\s]+-\d+")        # 판례-법원-사건번호-요지번호


def check_cases(case_rows, problems):
    """판례 줄: chunk_id 모양 · 창고에 있는 판례인지 · text 가 원본 응답의 판결요지(또는 판시사항) 안에 그대로 있는지.
    261126: 창고 두 개(case_bank · case_bank_apt)를 같이 보고, 판례는 source_url 의 일련번호로 찾음
            (같은 판결이 일련번호 둘인 1-4 때문). 대조할 칸 = case_part (없으면 판결요지). 맞은 줄 수를 돌려줌"""
    from fetch_cases import parse_body, RAW_DIR
    from make_case_chunks import load_banks
    bank = {str(b["판례일련번호"]): b for b in load_banks()}
    ok = 0
    for r in case_rows:
        cid = r["chunk_id"]
        if not CASE_ID_RE.fullmatch(cid):
            problems.append(f"{cid}: 판례 chunk_id 모양이 '판례-법원-사건번호-요지번호' 가 아님")
            continue
        m = re.search(r"precSeq=(\d+)", r.get("source_url", ""))
        hit = bank.get(m.group(1)) if m else None
        if hit and not cid.startswith("판례-" + hit["법원"] + "-" + re.sub(r"\s+", "", hit["사건번호"]) + "-"):
            problems.append(f"{cid}: source_url 일련번호의 판례({hit['법원']} {hit['사건번호']})와 chunk_id 가 다름")
            continue
        raw = RAW_DIR / f"prec_{hit['판례일련번호']}.xml" if hit else None
        if raw is None or not raw.exists():
            problems.append(f"{cid}: 대조할 판례 원본 응답을 못 찾음 (case_bank*.jsonl · raw/)")
            continue
        part = r.get("case_part") or "판결요지"
        summary = parse_body(raw.read_text(encoding="utf-8")).get(part, "")
        if re.sub(r"\s+", "", r["text"]) not in re.sub(r"\s+", "", summary):
            problems.append(f"{cid}: text가 판례 원본 {part}에 없음")
            continue
        if r["base_date"] != hit["선고일"]:
            problems.append(f"{cid}: base_date {r['base_date']} ≠ 선고일 {hit['선고일']}")
            continue
        ok += 1
    return ok


# %% 3-2. 새 칸 검사 (261126 결정 15) ---------------------------------------------
def check_new_fields(rows, letters, problems):
    """⑨ fields · fields_draft · requirement_note · case_part · case_outcome · search_text"""
    meta = load_meta()
    allowed = set(meta["field_values"])
    by_id = {r["chunk_id"]: r for r in rows}
    n = {"fields": 0, "draft": 0, "note": 0, "case": 0, "search": 0}
    bad_before = len(problems)
    for r in rows:
        cid, is_case = r["chunk_id"], r.get("authority") == "판례"
        f = r.get("fields")
        if not (isinstance(f, list) and f and len(set(f)) == len(f) and set(f) <= allowed):
            problems.append(f"{cid}: fields 가 허용 값 목록이 아님 {f}")
        else:
            n["fields"] += 1
        m = meta["rows"].get(cid) or (meta["rows"].get(case_key(cid)) if is_case else None)
        if m is None or m["fields"] != f or m["fields_draft"] != r.get("fields_draft") \
                or m.get("requirement_note", "") != r.get("requirement_note"):
            problems.append(f"{cid}: 새 칸이 make/chunk_meta.json 과 다름")
        if not isinstance(r.get("fields_draft"), bool):
            problems.append(f"{cid}: fields_draft 가 참/거짓이 아님")
        n["draft"] += r.get("fields_draft") is True
        note = r.get("requirement_note")
        if not isinstance(note, str) or (note and not note.startswith("검토할 요건:")):
            problems.append(f"{cid}: requirement_note 는 '' 또는 '검토할 요건:'으로 시작해야 함")
        n["note"] += bool(note)
        part, outcome = r.get("case_part"), r.get("case_outcome")
        if is_case:
            if part not in ("판결요지", "판시사항") or not r["section"].startswith(part):
                problems.append(f"{cid}: case_part '{part}' 가 판결요지/판시사항이 아니거나 section 과 다름")
            if not outcome or outcome != meta["cases"].get(case_key(cid)):
                problems.append(f"{cid}: case_outcome 이 비었거나 chunk_meta.json 과 다름")
            n["case"] += 1
        elif part != "" or outcome != "":
            problems.append(f"{cid}: 판례가 아닌데 case_part · case_outcome 이 채워짐")
        st = r.get("search_text")
        ok = isinstance(st, str)
        if ok and is_case:
            ok = st == f"{r['doc_id']}\n{r['text']}"
        elif ok:
            first = f"{r['doc_id']} {r['title']}\n"
            ok = st.startswith(first) and st.endswith(r["text"])
            mid = st[len(first):len(st) - len(r["text"])] if ok else ""
            if ok and mid:                                   # 호 줄의 머리말: 그 위 줄 원문이거나 PDF 원문에 있어야 함
                head = mid[:-1] if mid.endswith("\n") else None
                parent = by_id.get(cid.rsplit("-", 1)[0])
                if head is None or not re.search(r"(호|목|\d\))$", r["section"]):   # 호 줄 · 새 판의 목 줄(261214)
                    ok = False
                elif parent is not None:
                    ok = head == parent["text"]
                else:
                    src = source_of(cid)
                    pdf = find_source_pdf(src) if src else None
                    if pdf is not None and pdf not in letters:
                        letters[pdf] = pdf_letters(pdf, rule=src.get("parser") == "rule")
                    flat_head = re.sub(r"\s+", "", head)
                    ok = pdf is not None and (flat_head in letters[pdf] or      # 머리말 한 덩어리, 또는
                                              all(re.sub(r"\s+", "", h) in letters[pdf]   # 새 판 목 줄: 조 · 호 · 목 머리 줄마다
                                                  for h in head.split("\n")))
        if not ok:
            problems.append(f"{cid}: search_text 모양이 규칙과 다름 (법 이름 + 조 제목 + 머리말 + 원문 / 판례 doc_id + 원문)")
        n["search"] += ok
    print(f"⑨ 새 칸: fields {n['fields']}/{len(rows)} · 초안 {n['draft']}줄 · 요건 메모 {n['note']}줄 · 판례 칸 {n['case']}줄 · "
          f"search_text {n['search']}/{len(rows)} · 문제 {len(problems) - bad_before}건")


# %% 4. 검사 ----------------------------------------------------------------
def check(path, extra=None):
    """path 를 검사. extra(판례 초안 등)를 주면 path 뒤에 이어 붙인 '합친 모양'을 검사 (파일은 안 바꿈)"""
    problems, rows = [], []
    lines = path.read_text(encoding="utf-8").splitlines()
    if extra is not None:
        have = set(lines)
        add = [l for l in Path(extra).read_text(encoding="utf-8").splitlines() if l.strip()]
        have_ids = {json.loads(l)["chunk_id"] for l in lines if l.strip()}
        drafts = [json.loads(l) for l in add]
        full = add_new_fields(drafts)                            # 초안(10칸) → 합칠 때와 같은 15칸 (261126)
        new = [json.dumps(r, ensure_ascii=False) for r in full if r["chunk_id"] not in have_ids]   # 이미 합쳐진 줄은 두 번 넣지 않음
        lines += new
        print(f"(합친 모양 미리 검사: {path.name} + {Path(extra).name} — 새 줄 {len(new)} · 이미 합쳐진 줄 {len(add) - len(new)})")
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as e:
            problems.append(f"{i}번째 줄: json으로 안 읽힘 ({e})")
            continue
        if list(row) != FIELDS:
            problems.append(f"{i}번째 줄: 칸이 {len(FIELDS)}개(순서까지)가 아님 {list(row)}")
        rows.append(row)
    print(f"① {len(rows)}줄 읽음")

    ids = [r.get("chunk_id") for r in rows]
    dup = sorted({x for x in ids if ids.count(x) > 1})
    if dup:
        problems.append(f"chunk_id 중복: {dup}")
    print(f"② chunk_id 중복 {len(dup)}건")

    loaded = load_like_guide(path)
    if extra is not None:
        loaded.update({r["chunk_id"]: r for r in rows})
    if len(loaded) != len(rows):
        problems.append(f"load_tables 방식으로 읽은 수 {len(loaded)} ≠ 줄 수 {len(rows)}")
    print(f"③ load_tables 방식으로 {len(loaded)}개 읽힘")

    for r in rows:
        cid = r.get("chunk_id")
        if r.get("authority") not in AUTHORITY:
            problems.append(f"{cid}: authority 값 '{r.get('authority')}'")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(r.get("base_date"))):
            problems.append(f"{cid}: base_date 형식 '{r.get('base_date')}'")
        if not str(r.get("source_url", "")).startswith("https://"):     # 법령은 law.go.kr, 준칙은 서울시 공동주택 통합정보마당
            problems.append(f"{cid}: source_url 없음")
        if not isinstance(r.get("synthetic"), bool):
            problems.append(f"{cid}: synthetic 이 참/거짓이 아님")
        if re.search(r"<(개정|신설)|\[(제목개정|전문개정)", r.get("text", "")):
            problems.append(f"{cid}: text에 개정 표시가 남아 있음")
    print("④ authority · base_date · source_url · synthetic 확인")

    annexes = {annex_ids(t): t for t in load_annex()}
    by_id_all = {r["chunk_id"]: r for r in rows}
    letters, missing, checked = {}, 0, 0
    case_rows = [r for r in rows if r.get("authority") == "판례"]
    case_ok = check_cases(case_rows, problems) if case_rows else 0
    for r in rows:
        if r.get("synthetic") or r.get("authority") == "판례":   # 판례 줄은 위 check_cases 에서 원본 응답과 대조
            continue
        annex = next((t for p, t in annexes.items() if r["chunk_id"].startswith(p)), None)
        if annex and (r["chunk_id"].endswith("-별표-표") or annex.get("type") == "pick"):
            continue                                       # 표 줄은 ⑧ 에서 칸 값으로 검사
        checked += 1
        src = source_of(r["chunk_id"])
        if annex:                                          # 별표 비고 줄 → 별표 PDF와 대조
            src, pdf = {}, find_source_pdf({"pdf_name": annex["pdf_name"]})
        else:
            pdf = find_source_pdf(src) if src else None
        if pdf is None:
            problems.append(f"{r['chunk_id']}: 대조할 PDF를 못 찾음")
            continue
        if pdf not in letters:
            letters[pdf] = pdf_letters(pdf, rule=src.get("parser") == "rule")
        if re.sub(r"\s+", "", r["text"]) not in letters[pdf]:
            missing += 1
            problems.append(f"{r['chunk_id']}: text가 PDF 원문에 없음")
    print(f"⑤ PDF 원문 대조: {checked - missing}/{checked}줄 일치 (별표 표 줄은 ⑧)")
    if case_rows:
        print(f"⑤ 판례 원문 대조: {case_ok}/{len(case_rows)}줄 일치 (API 원본 응답의 판결요지 · 판시사항과, case_part 칸대로)")

    # ⑧ 별표 표: ① annex_tables.json 칸 값이 PDF 표 글자와 순서까지 똑같은지 ② jsonl 표 줄이 그 칸 값으로 만든 글과 같은지
    flat_of = lambda s: re.sub(r"\s+", "", s)
    for prefix, t in annexes.items():
        pdf, lines = annex_lines(t)
        if pdf is None:
            problems.append(f"{prefix}: 별표 PDF를 못 찾음")
            continue
        flat = flat_of("".join(lines))
        if t.get("type") == "pick":                        # 고른 행: 묶음마다 PDF에 이어진 글자로 있고, 이 순서로 나와야 함
            pos, ok, segs = -1, True, pick_segments(t)
            for seg in segs:
                at = flat.find("".join(flat_of(c) for c in seg), pos + 1)
                if at < 0:
                    ok = False
                    problems.append(f"{t['id']}: annex_tables.json 칸 묶음이 PDF에 이어진 글자로 없음 (또는 순서가 다름) {seg[:2]}…")
                else:
                    pos = at
            row = by_id_all.get(t["id"])
            same = row is not None and row["text"] == pick_text(t)
            if not same:
                problems.append(f"{t['id']}: jsonl 표 줄이 annex_tables.json 칸 값으로 만든 글과 다름")
            n = sum(len(s) for s in segs)
            print(f"⑧ 별표 표 {t['id']}: 칸 {n}개 묶음 {len(segs)}개 {'PDF와 같음' if ok else 'PDF와 다름'}, jsonl {'같음' if same else '다름'}")
            continue
        region = flat[flat.index(re.sub(r"\s+", "", t["header"])):flat.index(re.sub(r"\s+", "", t["notes_start"]))]
        cells = [t["header"], t["caption"]] + [x for c in t["columns"] for x in (c["name"], c["time"])]
        for row in t["rows"]:
            cells.append(row["kind"])
            for m in row["measures"]:
                cells += [m["name"]] + m["values"]
        want = "".join(re.sub(r"\s+", "", c) for c in cells)
        bad = [] if want == region else [c for c in cells if re.sub(r"\s+", "", c) not in region]
        if want != region:
            problems.append(f"{prefix}표: annex_tables.json 칸 값이 PDF 표와 다름 (순서 또는 값) {bad[:5]}")
        row = by_id_all.get(prefix + "표")
        if row is None or row["text"] != table_text(t):
            problems.append(f"{prefix}표: jsonl 표 줄이 annex_tables.json 칸 값으로 만든 글과 다름")
        print(f"⑧ 별표 표 {prefix}표: 칸 {len(cells)}개 {'PDF와 같음' if want == region else 'PDF와 다름'}, "
              f"jsonl {'같음' if row is not None and row['text'] == table_text(t) else '다름'}")

    check_new_fields(rows, letters, problems)

    by_id, fixes, ok = {r["chunk_id"]: r for r in rows}, load_fixes(), 0
    skipped = [fx for fx in fixes if fx["chunk_id"] not in by_id and edition_only_id(fx["chunk_id"])]
    fixes = [fx for fx in fixes if fx not in skipped]      # 새 판 전용 줄의 예외는 그 줄이 있는 판에서만 셈 (261224)
    for fx in fixes:                                       # 띄어쓰기 예외표가 모두 적용됐는지
        row = by_id.get(fx["chunk_id"])
        before, after = fix_forms(fx)
        if row is None:
            problems.append(f"띄어쓰기 예외: {fx['chunk_id']} 줄이 없음")
        elif row["text"].count(after) != 1 or before in row["text"]:
            problems.append(f"띄어쓰기 예외 안 됨: {fx['chunk_id']} '{after}'")
        else:
            ok += 1
    print(f"⑦ 띄어쓰기 예외 적용: {ok}/{len(fixes)}개" + (f" (이 판에 없는 새 판 전용 줄의 예외 {len(skipped)}개는 건너뜀)" if skipped else ""))
    status_file = ROOT / "make" / "spacing_fixes_status.json"        # 빌드가 남긴 "이미 맞아서 필요 없어진 예외" (알림, 통과는 그대로)
    unneeded = json.loads(status_file.read_text(encoding="utf-8")).get("unneeded", []) if status_file.exists() else []
    print(f"⑦ 알림 — 이미 맞음, 예외 불필요: {len(unneeded)}개" + "".join(f"\n    - {u}" for u in unneeded))

    print("\n⑥ 무작위 5줄 (국가법령정보센터 화면과 눈으로 대조)")
    for r in random.sample(rows, min(5, len(rows))):
        print(f"  [{r['chunk_id']}] {r['doc_id']} {r['section']}({r['title']}) 시행 {r['base_date']}\n    {r['text']}\n    {r['source_url']}")

    print("\n결과:", "통과" if not problems else f"문제 {len(problems)}건")
    for p in problems:
        print("  -", p)
    return not problems


# %% 5. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    INTERACTIVE = "__file__" not in globals() or "ipykernel" in sys.modules   # VS Code 셀(대화형 창)로 돌리는 중인지
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=str(OUT_DEFAULT), help="검사할 law_chunks.jsonl (기본: common/laws)")
    ap.add_argument("--pdf-dir", action="append", help="대조할 PDF 폴더 (여러 번 줄 수 있음). 주면 기본 위치 대신 씀")
    ap.add_argument("--with-draft", nargs="?", const=str(ROOT / "rawdata" / "판례" / "case_chunks_draft.jsonl"),
                    help="판례 초안을 이어 붙인 합친 모양을 검사 (파일은 안 바꿈). 값 없이 쓰면 rawdata/판례/case_chunks_draft.jsonl")
    args = ap.parse_args([] if INTERACTIVE else None)    # 셀 실행이면 명령줄 인자 없이
    if args.pdf_dir:
        PDF_DIRS[:] = [Path(d) for d in args.pdf_dir]          # build_law_chunks 의 목록을 그대로 바꿔서 find_pdf 가 씀
    passed = check(Path(args.file), args.with_draft)
    if not INTERACTIVE:                                     # 셀 실행에서는 끝내기(sys.exit) 안 함
        sys.exit(0 if passed else 1)
