"""임베딩 색인으로 조문 찾기 (TOOL-06 search_legal 의 dense 쪽) — v0.1, 아직 05에 연결 안 함

    from common.laws.dense_search import search_dense
    search_dense("윗집 발소리가 밤늦게 계속됨", k=10)   # → [(chunk_id, 점수), …] 점수 = 코사인(높을수록 비슷)

- 색인(index/)이 없거나 낡았으면(만들 때의 law_chunks.jsonl sha256 ≠ 지금 파일) 경고를 내고 None 을 돌려줌
  → 부르는 쪽(05)은 None 이면 BM25 결과만 쓰면 됨. 고치려면 build_index.py 를 다시 돌림
- 모델·색인은 처음 부를 때 한 번만 불러서 이 모듈 안에 보관 (두 번째부터 빠름)
- torch · sentence-transformers 가 없어도 None + 경고 (requirements_index.txt)
"""

# %% 1. 준비 ---------------------------------------------------------------
import json
import sys
import warnings
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # common/laws 폴더
if str(HERE / "dense") not in sys.path:
    sys.path.insert(0, str(HERE / "dense"))   # build_index.py 는 dense/ 에 있음
from build_index import JSONL, INDEX_DIR, load_model, sha256_file   # 같은 폴더 (모델 이름·불러오는 법을 한 곳에서)

_STATE = {"model": None, "model_key": None, "emb": None, "meta": None, "meta_mtime": None}   # 1-1. 한 번 불러 둔 것


# %% 2. 색인 불러오기 · 낡았는지 확인 -----------------------------------------
def index_status(jsonl=JSONL, index_dir=INDEX_DIR):
    """(쓸 수 있음, 이유) — 색인 파일이 있고, 만들 때의 law_chunks.jsonl 과 지금 파일이 같은가"""
    meta_path, emb_path = Path(index_dir) / "meta.json", Path(index_dir) / "embeddings.npy"
    if not meta_path.exists() or not emb_path.exists():
        return False, f"색인 없음 ({index_dir}) — build_index.py 를 먼저 돌리세요"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("law_chunks_sha256") != sha256_file(jsonl):
        return False, "색인이 낡음 — law_chunks.jsonl 이 색인을 만든 뒤 바뀜. build_index.py 를 다시 돌리세요"
    return True, "ok"


def _load_index(index_dir=INDEX_DIR):
    """meta.json · embeddings.npy 를 읽어 보관 (meta.json 이 다시 만들어졌으면 새로 읽음)"""
    meta_path = Path(index_dir) / "meta.json"
    mtime = meta_path.stat().st_mtime
    if _STATE["meta_mtime"] != mtime:
        _STATE["meta"] = json.loads(meta_path.read_text(encoding="utf-8"))
        _STATE["emb"] = np.load(Path(index_dir) / "embeddings.npy")
        _STATE["meta_mtime"] = mtime
    return _STATE["meta"], _STATE["emb"]


def _get_model(meta):
    """색인을 만든 것과 같은 모델·판으로, 처음 한 번만 불러옴"""
    key = (meta["model"], meta.get("model_revision"))
    if _STATE["model_key"] != key:
        _STATE["model"] = load_model(meta["model"], revision=meta.get("model_revision"))
        _STATE["model_key"] = key
    return _STATE["model"]


# %% 3. 찾기 ----------------------------------------------------------------
def search_dense(query, k=10, jsonl=JSONL, index_dir=INDEX_DIR):
    """질의 글 → 비슷한 조문 상위 k개 [(chunk_id, 점수)]. 쓸 수 없으면 경고 + None"""
    ok, why = index_status(jsonl, index_dir)                             # 3-1. 낡은 색인은 안 씀
    if not ok:
        warnings.warn(f"search_dense: {why}", stacklevel=2)
        return None
    try:
        meta, emb = _load_index(index_dir)
        model = _get_model(meta)                                         # 3-2. 모델 (처음 한 번만)
    except ImportError as e:
        warnings.warn(f"search_dense: 임베딩 패키지 없음 ({e.name}) — pip install -r requirements_index.txt", stacklevel=2)
        return None
    q = model.encode([query], normalize_embeddings=True, convert_to_numpy=True)[0].astype(np.float32)
    scores = emb @ q                                                     # 3-3. 코사인 = 점곱 (둘 다 길이 1)
    ids = [r["chunk_id"] for r in meta["rows"]]
    order = sorted(range(len(ids)), key=lambda i: (-scores[i], ids[i]))[:k]   # 3-4. 높은 순, 같으면 chunk_id 순
    return [(ids[i], round(float(scores[i]), 4)) for i in order]


# %% 4. 해 보기 (셀 실행 · 터미널) --------------------------------------------
if __name__ == "__main__":
    for cid, s in search_dense("윗집 발소리와 쿵쿵 소리가 밤 11시 넘어서 계속됨", k=5) or []:
        print(f"{s:.4f}  {cid}")
