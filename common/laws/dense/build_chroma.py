"""벡터 DB(Chroma) 만들기 · 확인 — 근거 찾기에는 연결하지 않는 확인용 (보람 요청 11/23 "VectorDB 실제 사용 확인") — v0.1

하는 일
    1) 컬렉션 laws      : 근거 카드 조각 (law_chunks.jsonl + 판례 초안, chunk_id 가 같으면 한 번만) — 법령·규약·판례
       컬렉션 case_bank : 판례 창고(rawdata/판례/case_bank.jsonl) 중 판결요지가 있는 판례
    2) 글을 벡터로 바꾸는 모델은 지금 임베딩 색인과 같은 것 (BAAI/bge-m3, index/meta.json 의 판) — 이미 받은 모델을 씀
    3) Chroma 에 저장: iCloud 밖 ~/jinsang_vector/chroma/ (저장소 · iCloud 에는 Chroma 파일을 두지 않음)
    4) 시험 사건 중 train 분야(주차 · 소음) 6개(steps/test_evidence.py 1·2·3·4·5·15번 요약 글)로 비교해서
       표를 rawdata/판례/chroma_compare_YYMMDD_HHMM.md 로 저장 (dev · test 분야 문장은 비교 · 조정에 쓰지 않음 — 보람 결정 11/23)
       - laws: 지금 근거 찾기(BM25) 상위 5 vs Chroma 상위 5, 겹치는 수
       - case_bank: Chroma 상위 3 판례 (사건번호 · 사건명 · 거리)
    ⚠ 아무 파일도 고치지 않음 (law_chunks.jsonl · steps/evidence.py 그대로). 모델 API · 인증값 안 씀 (비용 0)

실행 (jinsang_boram/common/laws 폴더에서, 색인 전용 환경으로):
    ~/.venvs/jinsang_index/bin/python dense/build_chroma.py
    VS Code: 위 환경을 커널로 고르고 셀(# %%)을 위에서부터 Run Cell
    다시 돌리면 두 컬렉션을 지우고 새로 만듭니다.
필요한 것: requirements_index.txt (torch · sentence-transformers · chromadb)

거리: Chroma 를 코사인 거리로 만듦 → 거리 = 1 − 코사인 유사도 (0에 가까울수록 비슷, 0 ~ 2)
"""

# %% 1. 준비 ---------------------------------------------------------------
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/dense, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)
for _p in [ROOT] + [ROOT / s for s in ("make", "review", "precedent", "dense", "check")]:   # 묶음 폴더끼리 서로 불러 쓰게
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
TOP = ROOT.parent.parent                                   # jinsang_boram 폴더
if str(TOP) not in sys.path:
    sys.path.insert(0, str(TOP))
from build_index import JSONL, INDEX_DIR, doc_text, load_model, embed, load_rows   # 색인과 같은 모델 · 같은 글 모양
from fetch_cases import BANK, CASE_DIR, norm_no as case_key

CHROMA_DIR = Path.home() / "jinsang_vector" / "chroma"     # 1-1. Chroma 저장 위치 (iCloud 밖)
CASE_DRAFT = CASE_DIR / "case_chunks_draft.jsonl"          # 1-2. 판례 조각 초안
QUERY_NUMS = [1, 2, 3, 4, 5, 15]                           # 1-2-1. 비교에 쓰는 시험 사건 번호 (test_evidence.py 순서, 1부터)
                                                           #   train 분야(주차 · 소음)만 — 보람 결정 11/23.
                                                           #   dev(엘리베이터 · 복도: 8·10~13) · test(흡연: 6·7·14) · 현관문 손괴(9)는
                                                           #   비교 · 조정에 쓰지 않으려고 뺌
LAWS_TOP = 5                                               # 1-3. laws 비교 때 볼 상위 개수
CASE_TOP = 3                                               # 1-4. case_bank 에서 보여 줄 판례 수


# %% 2. 넣을 글 모으기 ------------------------------------------------------
def laws_rows():
    """law_chunks.jsonl + 판례 초안 (같은 chunk_id 는 한 번만 — 판례가 이미 합쳐져 있어도 두 번 안 들어감)"""
    rows, seen = [], set()
    for r in load_rows(JSONL) + (load_rows(CASE_DRAFT) if CASE_DRAFT.exists() else []):
        if r["chunk_id"] not in seen:
            seen.add(r["chunk_id"])
            rows.append(r)
    return rows


def bank_rows():
    """판례 창고 중 판결요지가 있는 판례. 같은 판결이 일련번호만 달리 두 번 있으면(API에 그렇게 있음) 하나만"""
    rows = [json.loads(l) for l in BANK.read_text(encoding="utf-8").splitlines() if l.strip()]
    out, seen = [], set()
    for r in rows:
        key = (r["법원"], case_key(r["사건번호"]), r["선고일"])
        if r["판결요지 있음"] and key not in seen:
            seen.add(key)
            out.append(r)
    return out


def case_doc(r):
    """case_bank 에 넣는 글 = 사건명 + 판결요지 (laws 의 '제목 + 원문'과 같은 모양)"""
    return f"{r['사건명']}\n{r['판결요지']}"


# %% 3. Chroma 컬렉션 만들기 ------------------------------------------------
def make_collection(client, name, ids, docs, metas, vecs):
    """있으면 지우고 새로 만듦. 벡터는 우리가 만든 것(bge-m3)을 그대로 넣음 (Chroma 기본 모델은 안 씀)"""
    if name in [c.name for c in client.list_collections()]:
        client.delete_collection(name)
    col = client.create_collection(name, embedding_function=None,
                                   configuration={"hnsw": {"space": "cosine"}})
    col.add(ids=ids, documents=docs, metadatas=metas, embeddings=vecs)
    return col


def build(model):
    import shutil
    import chromadb
    from chromadb.config import Settings
    # 3-0. 다시 돌리면 폴더째 새로 만듦 (컬렉션만 지우면 옛 벡터 폴더가 남아 커짐). 이 전용 폴더일 때만 지움
    if CHROMA_DIR.exists() and CHROMA_DIR.parts[-2:] == ("jinsang_vector", "chroma"):
        shutil.rmtree(CHROMA_DIR)
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR), settings=Settings(anonymized_telemetry=False))  # 사용 통계 안 보냄
    times = {}

    t = time.time()                                                          # 3-1. laws
    lr = laws_rows()
    lv = embed(model, [doc_text(r) for r in lr])
    laws = make_collection(client, "laws", [r["chunk_id"] for r in lr], [r["text"] for r in lr],
                           [{"authority": r["authority"], "title": r["title"], "section": r["section"],
                             "doc_id": r["doc_id"], "base_date": r["base_date"], "source_url": r["source_url"]} for r in lr], lv)
    times["laws"] = time.time() - t

    t = time.time()                                                          # 3-2. case_bank
    br = bank_rows()
    bv = embed(model, [case_doc(r) for r in br])
    cases = make_collection(client, "case_bank", [f"prec-{r['판례일련번호']}" for r in br], [r["판결요지"] for r in br],
                            [{"사건번호": r["사건번호"], "법원": r["법원"] or "(없음)", "선고일": r["선고일"],
                              "사건명": r["사건명"], "링크": r["링크"]} for r in br], bv)
    times["case_bank"] = time.time() - t
    return client, laws, cases, times


# %% 4. 비교 (시험 사건 15개) ------------------------------------------------
def test_summaries():
    """steps/test_evidence.py 의 TESTS (요약 글, 기대 조문) — 그 파일은 import 하면 시험이 돌아서 글로 읽음"""
    src = (TOP / "steps" / "test_evidence.py").read_text(encoding="utf-8")
    start = src.index("TESTS = [")
    ns = {}
    exec(src[start:src.index("\n]\n", start) + 3], ns)
    return ns["TESTS"]


def compare(model, laws, cases):
    from compare_dense import bm25_order                                     # 05 근거 찾기와 같은 BM25 (읽기만)
    out = []
    tests = test_summaries()
    for num in QUERY_NUMS:                                                   # train 분야 6문장만
        summary, expected = tests[num - 1]
        q = embed(model, [summary])
        lres = laws.query(query_embeddings=q, n_results=LAWS_TOP, include=["distances"])
        cres = cases.query(query_embeddings=q, n_results=CASE_TOP, include=["metadatas", "distances"])
        out.append({
            "num": num, "summary": summary, "expected": expected,
            "bm25": bm25_order(summary)[:LAWS_TOP],
            "chroma": list(zip(lres["ids"][0], lres["distances"][0])),
            "cases": [(m["사건번호"], m["사건명"], m["법원"], d) for m, d in zip(cres["metadatas"][0], cres["distances"][0])],
        })
    return out


def report(results, info):
    """비교 결과 → 마크다운 글"""
    bold = lambda c, exp: f"**{c}**" if c in exp else c
    lines = [f"# Chroma 확인 — BM25 vs 벡터 검색 ({info['when']})", "",
             f"**질의 = train 분야(주차 · 소음) 시험 사건 {len(results)}개만, dev · test 분야 제외** "
             f"(steps/test_evidence.py {', '.join(str(r['num']) for r in results)}번 — 보람 결정 11/23)", "",
             f"- 컬렉션: laws {info['laws_n']}개 · case_bank {info['case_n']}개 (판결요지 있는 판례)",
             f"- 모델: {info['model']} · 거리: 코사인 거리 (0에 가까울수록 비슷)",
             f"- 저장: `{CHROMA_DIR}` ({info['size']})",
             f"- 질의: steps/test_evidence.py 시험 사건 {len(results)}개 요약 글 그대로 (BM25 는 05와 같이 낱말 넓히기 · 분야 힌트 포함)",
             "- **굵은 글씨** = 시험표의 기대 조문", "",
             f"## 1. laws — BM25 상위 {LAWS_TOP} vs Chroma 상위 {LAWS_TOP}", "",
             f"| # | 사건 요약 | BM25 상위 {LAWS_TOP} | Chroma 상위 {LAWS_TOP} (거리) | 겹침 | 기대 조문 (BM25 / Chroma) |",
             "|---|---|---|---|---|---|"]
    overlaps, hb, hc = [], 0, 0
    for r in results:
        i = r["num"]                                                     # 시험표 원래 번호
        ch_ids = [c for c, _ in r["chroma"]]
        ov = len(set(r["bm25"]) & set(ch_ids))
        overlaps.append(ov)
        eb, ec = any(c in r["expected"] for c in r["bm25"]), any(c in r["expected"] for c in ch_ids)
        hb, hc = hb + eb, hc + ec
        exp = r["expected"]
        bm_txt = " · ".join(bold(c, exp) for c in r["bm25"])
        ch_txt = " · ".join(f"{bold(c, exp)} ({d:.3f})" for c, d in r["chroma"])
        lines.append(f"| {i} | {r['summary']} | {bm_txt} | {ch_txt} | {ov}/{LAWS_TOP} | {'O' if eb else 'X'} / {'O' if ec else 'X'} |")
    lines += ["", f"- 겹침 평균: {np.mean(overlaps):.2f}/{LAWS_TOP}",
              f"- 기대 조문이 상위 {LAWS_TOP} 안에: BM25 {hb}/{len(results)} · Chroma {hc}/{len(results)}", "",
              f"## 2. case_bank — Chroma 상위 {CASE_TOP} 판례", "",
              "| # | 사건 요약 | 판례 (거리) |", "|---|---|---|"]
    for r in results:
        i = r["num"]                                                     # 시험표 원래 번호
        lines.append(f"| {i} | {r['summary']} | " +
                     "<br>".join(f"{no} {name} · {court} ({d:.3f})" for no, name, court, d in r["cases"]) + " |")
    return "\n".join(lines) + "\n", float(np.mean(overlaps)), hb, hc


# %% 5. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    meta = json.loads((INDEX_DIR / "meta.json").read_text(encoding="utf-8"))
    t0 = time.time()
    model = load_model(meta["model"], revision=meta["model_revision"])         # 5-1. 색인과 같은 모델 · 판 (받아 둔 것)
    t_model = time.time() - t0
    client, laws, cases, times = build(model)                                  # 5-2. 컬렉션 두 개
    print(f"laws {laws.count()}개 · case_bank {cases.count()}개 → {CHROMA_DIR}")
    t1 = time.time()
    results = compare(model, laws, cases)                                      # 5-3. 비교
    t_cmp = time.time() - t1
    size = sum(p.stat().st_size for p in CHROMA_DIR.rglob("*") if p.is_file())
    now = datetime.now()
    info = {"when": now.strftime("%Y-%m-%d %H:%M"), "laws_n": laws.count(), "case_n": cases.count(),
            "model": f"{meta['model']}@{meta['model_revision'][:8]}", "size": f"{size / 1e6:.1f}MB"}
    text, ov, hb, hc = report(results, info)
    text += (f"\n## 3. 걸린 시간\n\n- 모델 불러오기 {t_model:.1f}초 · laws 넣기 {times['laws']:.1f}초 · "
             f"case_bank 넣기 {times['case_bank']:.1f}초 · 비교 {t_cmp:.1f}초\n")
    out = CASE_DIR / f"chroma_compare_{now.strftime('%y%m%d_%H%M')}.md"      # 5-4. 표 저장
    out.write_text(text, encoding="utf-8")
    print(f"겹침 평균 {ov:.2f}/{LAWS_TOP} · 기대 조문 BM25 {hb} / Chroma {hc} ({len(results)}개 중)")
    print(f"시간: 모델 {t_model:.1f}초 · laws {times['laws']:.1f}초 · case_bank {times['case_bank']:.1f}초 · 비교 {t_cmp:.1f}초")
    print(f"→ {out}")
