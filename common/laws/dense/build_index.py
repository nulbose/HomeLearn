"""law_chunks.jsonl → 임베딩 색인 (PREP-03 임베딩 · PREP-04 색인) — v0.2 (11/26)

하는 일: 조문 한 줄마다 search_text 칸(검색용 글)을 BAAI/bge-m3 로 벡터(1024칸)로 바꿔 저장합니다.
        v0.2 (11/26 결정 15, 보람 확정): 넣는 글 = search_text (법 이름 + 조 제목 + 호면 그 위 머리말 + 원문 / 판례 doc_id + 원문).
        search_text 칸이 없는 옛 파일이면 v0.1 처럼 "제목 + 조 번호 + 원문". 옛 색인(181줄)은 ../index_v181_261126/
        아무 조문도 고치지 않습니다 (law_chunks.jsonl 은 읽기만).
결과 (common/laws/index/):
    embeddings.npy — 줄 수 × 1024, float32, 길이 1로 맞춤(정규화) → 점곱 = 코사인 유사도
    meta.json      — chunk_id 순서, 모델 이름·판(커밋), 차원, 만든 시각, law_chunks.jsonl 의 sha256,
                     줄마다 text sha256 (색인이 낡았는지 dense_search.py · check_index.py 가 봄)

Chroma 는 이번에 쓰지 않음 (총괄 결정 261116): iCloud 폴더에서 sqlite 파일이 동기화로 깨질 위험,
164줄은 numpy 코사인으로 충분. 다이어그램의 Chroma 는 심화 때 붙임.

사용 (common/laws 폴더에서):
    맥:    ~/.venvs/jinsang_index/bin/python dense/build_index.py
    Colab: !pip install -r requirements_index.txt  →  !python dense/build_index.py
    law_chunks.jsonl 이 바뀌면(띄어쓰기 예외·조문 추가) make/build_law_chunks.py → check/check_law_chunks.py →
    dense/build_index.py → check/check_index.py 순서로 다시 돌립니다 (164줄이라 금방 끝남).
"""

# %% 1. 준비 ---------------------------------------------------------------
import argparse
import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/dense, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)
JSONL = ROOT / "law_chunks.jsonl"          # 1-1. 읽을 조문 파일
INDEX_DIR = ROOT / "index"                 # 1-2. 색인을 둘 곳
MODEL_NAME = "BAAI/bge-m3"                 # 1-3. 임베딩 모델 (다이어그램 후보, dense 벡터만 씀)
MAX_LEN = 512                              # 1-4. 한 줄에 읽는 최대 토큰 수. 가장 긴 조문(경범죄 3조 2항)도 안 잘림
BATCH = 16                                 # 1-5. 한 번에 넣는 줄 수 (맥 M2 메모리에 맞춤)


# %% 2. 넣을 글 · 지문(sha256) ----------------------------------------------
def load_rows(path=JSONL):
    """law_chunks.jsonl → 줄 목록 (파일 순서 그대로)"""
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def doc_text(r):
    """색인에 넣는 글 = search_text 칸 (11/26). 없으면 옛 모양 '제목 + 조 번호 + 원문' (총괄 결정 11/16)"""
    return r.get("search_text") or f"{r['title']} {r['section']}\n{r['text']}"


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha256_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# %% 3. 기기 고르기 · 모델 불러오기 -------------------------------------------
def pick_device():
    """Colab GPU(cuda) → 맥(mps) → cpu 순서"""
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def model_revision(name=MODEL_NAME):
    """받아 둔 모델의 커밋 번호 (~/.cache/huggingface/hub/…/snapshots/<커밋>/). 같은 판을 다시 쓰려고 적어 둠"""
    from huggingface_hub import hf_hub_download
    return Path(hf_hub_download(name, "config.json")).parent.name


def load_model(name=MODEL_NAME, revision=None, device=None):
    """sentence-transformers 로 모델을 불러옴 (처음이면 ~/.cache/huggingface 에 약 2.3GB 내려받음)"""
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(name, revision=revision, device=device or pick_device())
    model.max_seq_length = MAX_LEN
    return model


def embed(model, texts):
    """글 목록 → (줄 수 × 1024) float32, 길이 1로 맞춤"""
    vecs = model.encode(texts, batch_size=BATCH, normalize_embeddings=True,
                        convert_to_numpy=True, show_progress_bar=len(texts) > BATCH)
    return np.asarray(vecs, dtype=np.float32)


# %% 4. 색인 만들기 · 저장 --------------------------------------------------
def build(jsonl=JSONL, out_dir=INDEX_DIR):
    t0 = time.time()
    rows = load_rows(jsonl)
    texts = [doc_text(r) for r in rows]                                   # 4-1. 넣을 글
    device = pick_device()
    model = load_model(device=device)                                     # 4-2. 모델 (처음이면 내려받기)
    t1 = time.time()
    tok = model.tokenizer                                                 # 4-2-1. 잘리는 줄 세기 (MAX_LEN 넘으면 뒤가 안 읽힘)
    too_long = [(r["chunk_id"], n) for r, t in zip(rows, texts)
                if (n := len(tok(t, add_special_tokens=True)["input_ids"])) > MAX_LEN]
    vecs = embed(model, texts)                                            # 4-3. 벡터로 바꾸기
    t2 = time.time()

    import sentence_transformers, torch, transformers
    meta = {                                                              # 4-4. 색인 설명서
        "model": MODEL_NAME,
        "model_revision": model_revision(),
        "dim": int(vecs.shape[1]),
        "count": len(rows),
        "normalized": True,
        "doc_template": "search_text" if all(r.get("search_text") for r in rows) else "{title} {section}\\n{text}",
        "truncated_rows": too_long,                                     # MAX_LEN 토큰을 넘어 뒤가 잘린 줄 (chunk_id, 토큰 수)
        "max_seq_length": MAX_LEN,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "device": device,
        "versions": {"sentence_transformers": sentence_transformers.__version__,
                     "transformers": transformers.__version__, "torch": torch.__version__,
                     "numpy": np.__version__, "python": sys.version.split()[0]},
        "law_chunks_sha256": sha256_file(jsonl),
        "rows": [{"chunk_id": r["chunk_id"], "text_sha256": sha256_text(r["text"]),
                  "doc_sha256": sha256_text(t)} for r, t in zip(rows, texts)],   # 줄마다 지문 (원문 · 넣은 글)
    }
    out_dir = Path(out_dir)
    out_dir.mkdir(exist_ok=True)
    np.save(out_dir / "embeddings.npy", vecs)                             # 4-5. 저장
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"색인: {len(rows)}줄 × {vecs.shape[1]} ({vecs.dtype}) · 기기 {device} · 모델 {MODEL_NAME}@{meta['model_revision'][:8]}")
    print(f"넣은 글: {meta['doc_template']} · {MAX_LEN} 토큰 넘어 뒤가 잘린 줄 {len(too_long)}개 {too_long}")
    print(f"시간: 모델 불러오기 {t1 - t0:.1f}초 · 벡터 만들기 {t2 - t1:.1f}초")
    print(f"→ {out_dir / 'embeddings.npy'}\n→ {out_dir / 'meta.json'}")
    return meta


# %% 5. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    INTERACTIVE = "__file__" not in globals() or "ipykernel" in sys.modules   # VS Code 셀(대화형 창)로 돌리는 중인지
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", default=str(JSONL))
    ap.add_argument("--out-dir", default=str(INDEX_DIR))
    args = ap.parse_args([] if INTERACTIVE else None)    # 셀 실행이면 명령줄 인자 없이
    build(Path(args.jsonl), Path(args.out_dir))
