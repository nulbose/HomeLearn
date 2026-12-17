"""벡터 DB(Chroma)에 판 표시를 붙인 새 컬렉션 더하기 (옛 컬렉션은 그대로) — v0.1 (11/26 결정 15)

하는 일
    1) index/ (embeddings.npy · meta.json) 이 지금 law_chunks.jsonl 과 맞는지 먼저 확인 (check_index 와 같은 검사)
    2) 그 벡터를 그대로 Chroma 컬렉션 laws_v2_261126 에 넣음 → 색인 = Chroma (모델을 다시 안 돌림, 같은 bge-m3 벡터)
    3) 같은 이름 컬렉션만 지우고 다시 만듦. 다른 컬렉션(11/23 비교용 laws · case_bank)은 안 건드림
       (build_chroma.py 는 폴더째 지우고 다시 만들어서, 판을 남기려면 이 파일을 씀)
    저장 위치: iCloud 밖 ~/jinsang_vector/chroma/ · 모델 API · 인증값 안 씀

실행 (jinsang_boram/common/laws 폴더에서, 색인 전용 환경으로):
    ~/.venvs/jinsang_index/bin/python dense/add_chroma_version.py
    ~/.venvs/jinsang_index/bin/python dense/add_chroma_version.py --name laws_v3_YYMMDD   # 다른 판 이름
    # 261214 새 판: --name laws_v3_261214 --jsonl law_chunks_v234_261214.jsonl --index-dir index_v234_261214
    #   (같은 이름 컬렉션이 다른 판 파일로 만든 것이면 덮지 않고 멈춤)

컬렉션 내용
    id = chunk_id · document = text(카드 원문) · 벡터 = search_text 로 만든 bge-m3 벡터 (index/embeddings.npy)
    metadata = authority · title · section · doc_id · base_date · source_url · fields(쉼표로 이은 글) ·
               fields_draft · case_part · has_requirement_note · law_chunks_sha256
    거리: 코사인 거리 (= 1 − 코사인 유사도)
"""

# %% 1. 준비 ---------------------------------------------------------------
import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/dense)
ROOT = HERE.parent                                         # common/laws 폴더
for _p in [ROOT] + [ROOT / s for s in ("make", "review", "precedent", "dense", "check")]:
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from build_index import JSONL, INDEX_DIR, load_rows, sha256_file   # 색인과 같은 파일 · 같은 지문
from check_index import check as check_index

CHROMA_DIR = Path.home() / "jinsang_vector" / "chroma"     # 1-1. Chroma 저장 위치 (iCloud 밖, build_chroma.py 와 같음)
NAME = "laws_v3s_261216"                                   # 1-2. 기본 판 컬렉션 이름 (12/17 바꾸는 날, 전에는 laws_v2_261126 = 216줄 판)


# %% 2. 컬렉션 만들기 -------------------------------------------------------
def add_version(name=NAME, jsonl=JSONL, index_dir=INDEX_DIR):
    if not check_index(jsonl, index_dir):                                  # 2-1. 낡은 색인이면 멈춤
        raise SystemExit("색인이 law_chunks.jsonl 과 안 맞아요 — dense/build_index.py 를 먼저 돌리세요")
    import chromadb
    from chromadb.config import Settings
    rows = load_rows(jsonl)
    emb = np.load(Path(index_dir) / "embeddings.npy")
    meta = json.loads((Path(index_dir) / "meta.json").read_text(encoding="utf-8"))
    sha = sha256_file(jsonl)
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR), settings=Settings(anonymized_telemetry=False))   # 사용 통계 안 보냄
    before = sorted(c.name for c in client.list_collections())
    if name in before:                                                     # 2-2. 같은 이름만 지움 (다른 판은 그대로)
        old_sha = (client.get_collection(name).metadata or {}).get("law_chunks_sha256")
        if old_sha and old_sha != sha:                                     # 다른 판 파일로 같은 이름을 덮으려 하면 멈춤 (261214)
            raise SystemExit(f"컬렉션 {name} 은 다른 law_chunks 판으로 만든 것이에요 — 새 판은 --name 에 새 이름을 주세요")
        client.delete_collection(name)
    col = client.create_collection(name, embedding_function=None, configuration={"hnsw": {"space": "cosine"}},
                                   metadata={"model": meta["model"], "model_revision": meta["model_revision"],
                                             "doc_template": meta["doc_template"], "law_chunks_sha256": sha,
                                             "count": len(rows)})
    metas = [{"authority": r["authority"], "title": r["title"], "section": r["section"], "doc_id": r["doc_id"],
              "base_date": r["base_date"], "source_url": r["source_url"],
              "fields": ",".join(r.get("fields", [])), "fields_draft": bool(r.get("fields_draft", False)),
              "case_part": r.get("case_part", ""), "has_requirement_note": bool(r.get("requirement_note")),
              "law_chunks_sha256": sha} for r in rows]
    col.add(ids=[r["chunk_id"] for r in rows], documents=[r["text"] for r in rows],
            metadatas=metas, embeddings=emb)
    after = sorted(c.name for c in client.list_collections())
    return col, before, after


# %% 3. 확인: 넣은 벡터가 색인과 같은지 ---------------------------------------
def verify(col, jsonl=JSONL, index_dir=INDEX_DIR):
    rows = load_rows(jsonl)
    emb = np.load(Path(index_dir) / "embeddings.npy")
    got = col.get(ids=[r["chunk_id"] for r in rows], include=["embeddings"])
    order = {cid: i for i, cid in enumerate(got["ids"])}
    vecs = np.asarray([got["embeddings"][order[r["chunk_id"]]] for r in rows], dtype=np.float32)
    same = col.count() == len(rows) and float(np.abs(vecs - emb).max()) < 1e-6
    top = col.query(query_embeddings=emb[:1], n_results=1, include=["distances"])   # 첫 줄 벡터로 찾으면 자기 자신이 1등
    self_hit = top["ids"][0][0] == rows[0]["chunk_id"]
    return same, self_hit


# %% 4. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    INTERACTIVE = "__file__" not in globals() or "ipykernel" in sys.modules
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default=NAME, help="컬렉션 이름 (판 표시를 붙여 주세요)")
    ap.add_argument("--jsonl", default=str(JSONL), help="조문 파일 (새 판이면 law_chunks_v…jsonl)")
    ap.add_argument("--index-dir", default=str(INDEX_DIR), help="색인 폴더 (새 판이면 index_v…/)")
    args = ap.parse_args([] if INTERACTIVE else None)
    col, before, after = add_version(args.name, Path(args.jsonl), Path(args.index_dir))
    same, self_hit = verify(col, Path(args.jsonl), Path(args.index_dir))
    print(f"\n컬렉션 {args.name}: {col.count()}개 → {CHROMA_DIR}")
    print(f"컬렉션 목록: 전 {before} → 후 {after}")
    print(f"확인: 벡터가 색인과 같음 {same} · 첫 줄로 찾으면 자기 자신 1등 {self_hit}")
    print("결과:", "통과" if same and self_hit else "실패")
