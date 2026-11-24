"""임베딩 색인 검사 — index/ 가 지금 law_chunks.jsonl 과 맞는지 (numpy 만 있으면 돌아감, 모델 안 부름)

사용 (common/laws 폴더에서):
    python3 check/check_index.py      # 통과면 끝 코드 0, 아니면 1
검사:
    ① 파일 있음 (index/embeddings.npy · meta.json)
    ② 줄 수: 색인 = meta = law_chunks.jsonl, 차원 = meta.dim, float32
    ③ chunk_id 순서가 law_chunks.jsonl 과 같음
    ④ law_chunks.jsonl sha256 = meta (다르면 ⑤에서 어느 줄이 바뀌었는지 보여 줌)
    ⑤ 줄마다 text · 넣은 글 sha256 = meta
    ⑥ 벡터 길이 ≈ 1 (정규화), 빈 값(NaN) 없음
"""

# %% 1. 준비 ---------------------------------------------------------------
import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/check, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)
for _p in [ROOT] + [ROOT / s for s in ("make", "review", "precedent", "dense", "check")]:   # 묶음 폴더끼리 서로 불러 쓰게
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from build_index import JSONL, INDEX_DIR, load_rows, doc_text, sha256_file, sha256_text   # torch 없이 불러짐

NORM_TOL = 1e-3                                            # 1-1. 벡터 길이가 1에서 이만큼까지 벗어나도 됨


# %% 2. 검사 ----------------------------------------------------------------
def check(jsonl=JSONL, index_dir=INDEX_DIR):
    bad = []
    emb_path, meta_path = Path(index_dir) / "embeddings.npy", Path(index_dir) / "meta.json"
    if not emb_path.exists() or not meta_path.exists():                  # ①
        print(f"① 색인 파일 없음: {index_dir} — build_index.py 를 먼저 돌리세요")
        return False
    emb = np.load(emb_path)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    rows = load_rows(jsonl)
    print(f"① 색인 파일 있음 · 모델 {meta['model']}@{meta.get('model_revision', '?')[:8]} · 만든 시각 {meta['created_at']}")

    shape_ok = emb.shape == (len(rows), meta["dim"]) == (meta["count"], meta["dim"]) and len(meta["rows"]) == len(rows)
    print(f"② 줄 수: 색인 {emb.shape[0]} · meta {meta['count']} · jsonl {len(rows)} · 차원 {emb.shape[1]} · {emb.dtype}"
          + ("" if shape_ok and emb.dtype == np.float32 else "  ✗"))
    if not shape_ok or emb.dtype != np.float32:
        bad.append("②")

    ids_now, ids_meta = [r["chunk_id"] for r in rows], [m["chunk_id"] for m in meta["rows"]]
    print(f"③ chunk_id 순서: {'같음' if ids_now == ids_meta else '다름 ✗'}")
    if ids_now != ids_meta:
        bad.append("③")
        only_now, only_meta = set(ids_now) - set(ids_meta), set(ids_meta) - set(ids_now)
        print(f"   jsonl 에만: {sorted(only_now)[:10]} · 색인에만: {sorted(only_meta)[:10]}")

    same_file = meta["law_chunks_sha256"] == sha256_file(jsonl)
    print(f"④ law_chunks.jsonl sha256: {'같음' if same_file else '다름 ✗ (색인이 낡음 → build_index.py 다시)'}")
    if not same_file:
        bad.append("④")

    old = {m["chunk_id"]: m for m in meta["rows"]}
    changed = [r["chunk_id"] for r in rows if r["chunk_id"] in old and
               (old[r["chunk_id"]]["text_sha256"] != sha256_text(r["text"]) or
                old[r["chunk_id"]]["doc_sha256"] != sha256_text(doc_text(r)))]
    print(f"⑤ 줄마다 text sha256: {len(rows) - len(changed)}/{len(rows)} 같음" + (f"  ✗ 바뀐 줄 {changed[:10]}" if changed else ""))
    if changed:
        bad.append("⑤")

    norms = np.linalg.norm(emb, axis=1) if emb.size else np.array([])
    finite = bool(np.isfinite(emb).all())
    norm_ok = finite and emb.size and float(np.abs(norms - 1).max()) <= NORM_TOL
    print(f"⑥ 벡터 길이: 최소 {norms.min():.6f} · 최대 {norms.max():.6f} · NaN 없음 {finite}" + ("" if norm_ok else "  ✗"))
    if not norm_ok:
        bad.append("⑥")

    print(f"\n결과: {'통과' if not bad else '실패 ' + ' '.join(bad)}")
    return not bad


# %% 3. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    INTERACTIVE = "__file__" not in globals() or "ipykernel" in sys.modules   # VS Code 셀(대화형 창)로 돌리는 중인지
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", default=str(JSONL))
    ap.add_argument("--index-dir", default=str(INDEX_DIR))
    args = ap.parse_args([] if INTERACTIVE else None)    # 셀 실행이면 명령줄 인자 없이
    passed = check(Path(args.jsonl), Path(args.index_dir))
    if not INTERACTIVE:                                     # 셀 실행에서는 끝내기(sys.exit) 안 함
        sys.exit(0 if passed else 1)
