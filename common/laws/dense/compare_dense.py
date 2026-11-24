"""보고용 비교: 근거 찾기 시험 9개로 BM25(05 지금 방식) · dense · RRF(BM25+dense) 상위 3개 — 05 결과는 안 바꿈

- BM25: steps/evidence.py 의 질의 만들기·낱말 넓히기·분야 힌트를 그대로 읽어 와서 전체 순위를 냄 (파일은 안 고침)
- dense: 시험 사건 요약 글만 search_dense 에 넣음
- RRF: 두 순위를 섞음. 점수 = Σ 1/(60 + 순위)  (k=60, 순위는 1부터)
사용 (jinsang_boram 폴더에서):  ~/.venvs/jinsang_index/bin/python common/laws/dense/compare_dense.py
"""

# %% 1. 준비 ---------------------------------------------------------------
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/dense, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)
for _p in [ROOT] + [ROOT / s for s in ("make", "review", "precedent", "dense", "check")]:   # 묶음 폴더끼리 서로 불러 쓰게
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
TOP = ROOT.parent.parent                                   # jinsang_boram 폴더
if str(TOP) not in sys.path:
    sys.path.insert(0, str(TOP))

import core
from common.schemas import Event
from steps import evidence as ev                           # 05 파일: 읽기만
from dense_search import search_dense

RRF_K = 60                                                 # 1-1. RRF 상수 (총괄 지정)
TOP_N = 3                                                  # 1-2. 상위 몇 개 안에 들면 맞음으로 볼지 (05와 같음)

# 1-3. 시험표: steps/test_evidence.py 의 TESTS 를 그대로 가져옴 (그 파일은 import 하면 시험이 돌아서 글로 읽음)
_src = (TOP / "steps" / "test_evidence.py").read_text(encoding="utf-8")
_ns = {}
exec(_src[_src.index("TESTS = ["):_src.index("\n]\n", _src.index("TESTS = [")) + 3], _ns)
TESTS = _ns["TESTS"]


# %% 2. 순위 세 가지 ---------------------------------------------------------
def bm25_order(summary):
    """05 v0.1 과 같은 점수(BM25 + 분야 힌트)로 전체 순위 [chunk_id, …]"""
    chunks, bm = ev._index()
    e = Event(event_id="X", category="OTHER", summary=summary)
    query = ev._query(e)
    base = list(bm.get_scores(ev._tok(query)))
    top = max(base)
    prefixes = ev._hint_prefixes(query)
    scores = [s + (ev.HINT_BONUS * top if prefixes and ev._has_prefix(c["chunk_id"], prefixes) else 0)
              for s, c in zip(base, chunks)]
    order = sorted(range(len(chunks)), key=lambda i: (-scores[i], chunks[i]["chunk_id"]))
    return [chunks[i]["chunk_id"] for i in order]


def dense_order(summary):
    return [cid for cid, _ in search_dense(summary, k=len(core.LAW_CHUNKS))]


def rrf(*orders):
    score = {}
    for order in orders:
        for rank, cid in enumerate(order, 1):
            score[cid] = score.get(cid, 0) + 1 / (RRF_K + rank)
    return sorted(score, key=lambda c: (-score[c], c))


# %% 3. 표 -----------------------------------------------------------------
def main():
    hits = {"BM25": 0, "dense": 0, "RRF": 0}
    print("| # | 사건 요약 | 기대 | BM25 상위 3 | dense 상위 3 | RRF 상위 3 |")
    print("|---|---|---|---|---|---|")
    for i, (summary, expected) in enumerate(TESTS, 1):
        b, d = bm25_order(summary), dense_order(summary)
        r = rrf(b, d)
        cells = []
        for name, order in (("BM25", b), ("dense", d), ("RRF", r)):
            top = order[:TOP_N]
            ok = any(c in expected for c in top)
            hits[name] += ok
            cells.append(" · ".join(f"**{c}**" if c in expected else c for c in top) + (" ✅" if ok else " ❌"))
        print(f"| {i} | {summary} | {' · '.join(expected)} | " + " | ".join(cells) + " |")
    n = len(TESTS)
    print(f"\n상위 {TOP_N} 안에 기대 조문: BM25 {hits['BM25']}/{n} · dense {hits['dense']}/{n} · RRF {hits['RRF']}/{n}")
    print("(BM25 열은 점수 아래 30% 자르기를 안 한 순위라, 05 시험의 상위 3개보다 길 수 있음)")


# %% 4. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    main()
