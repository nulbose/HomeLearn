"""두 법령 판의 근거 검색만 비교 (모델 호출 0 · 토큰 0) — 261224 총괄 부탁 (보람이 "검색만 비교" 고름)

하는 일
  1. eval/replay_evidence.py 를 그대로 불러 씀 (파일은 안 고침). 저장된 train · dev 실행으로 "근거 찾기"만 다시 돌림
  2. 판(조각 파일 · numpy 색인 · Chroma 이름)은 아래 EDITIONS 에서 --edition 으로 고름
  3. 기록(log.csv · 사례별 md · 카드 목록 json)은 eval/ 가 아니라 --out 폴더에 씀
  4. --compare 로 두 판 결과를 나란히: 정밀도 · 재현율, 달라진 실행, 새 줄이 흡연 아닌 사례 카드에 끼어든 횟수

지키는 것
  - steps/evidence.py · core.py · eval/ 은 고치지 않음 (불러 쓰기만)
  - test(SMOKE) 실행은 돌리지 않음: 실행 폴더 이름에 SMOKE 가 있으면 멈춤
  - 정답 조문 내용은 화면 · 파일에 찍지 않음 (점수 · 카드 이름만)

쓰는 법 (jinsang_boram 폴더에서, 벡터 · 재정렬 모델이 있는 환경):
  HF_HUB_OFFLINE=1 ~/.venvs/jinsang_index/bin/python common/laws/check/compare_editions_search.py --edition v234s --split train
  HF_HUB_OFFLINE=1 ~/.venvs/jinsang_index/bin/python common/laws/check/compare_editions_search.py --edition v244s --split train
  (dev 도 같게) → ~/.venvs/jinsang_index/bin/python common/laws/check/compare_editions_search.py --compare
"""

# %% 1. 불러오기 · 위치
import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]                          # 1-1. jinsang_boram 폴더
LAWS = ROOT / "common" / "laws"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
OUT_DEFAULT = LAWS / "review" / "261224_흡연판_검색비교"            # 1-2. 기록 폴더 (eval/ 밖)

# %% 2. 판 · 실행 폴더 · 설정
EDITIONS = {   # 2-1. 이름: (조각 파일, numpy 색인 폴더, Chroma 모음)
    "v234s": (LAWS / "law_chunks_v234s_261216.jsonl", LAWS / "index_v234s_261216", "laws_v3s_261216"),   # 지금 기본 판
    "v244s": (LAWS / "law_chunks_v244s_261224.jsonl", LAWS / "index_v244s_261224", "laws_v4s_261224b"),  # 흡연 조문 새 판 (꼬리표 확정 뒤 12/24 · 옛 laws_v4s_261224 는 초안 꼬리표 판)
}
RUNS = {       # 2-2. 저장된 실행 (v0.5 채택 기록 12/17 V05-noGAP 과 같은 폴더)
    "train": Path.home() / "Downloads/claude_baseline/EXP-20261126-173501-claude-sieun/runs",   # NOISE · PARK × 3회
    "dev": Path.home() / "Downloads/dev_runs_261215",                                          # ELEV · HALL × 3회
}
V05_SETS = [   # 2-3. RAG v0.5 채택 설정 (log.csv 의 V05-noGAP-tr · dv 줄과 똑같이) — 섞는 비율 0.85 · 조건 거르기 · 재정렬 30%
    "GATE_SCORE=bm25", "HOLD_RATIO=0.6", "SAME_ARTICLE_MAX=1", "PREC_COND=1", "REQ_LINK_DEMOTE=0.3",
    "LINK_SKIP=규약-서울준칙-5-1,규약-서울준칙-5-2,집합건물법-2-0-6", "RULE_A=1", "RULE_C=1", "RULE_F=1", "RULE_A_SLOT=1",
    "CC_ALPHA=0.85", "EXPAND_STEM_ALL=1", "COND_TABLE=eval/experiments/chunk_conditions_v0.2b.json",
    "RERANK_N=10", "RERANK_MIX=0.3",
]
DENSE = "numpy"   # 2-4. V05-noGAP 과 같은 벡터 방식 (두 판 똑같이). 벡터 값은 Chroma 와 같음 (add_chroma_version 확인)


# %% 3. 한 판 · 한 묶음 돌리기 (replay_evidence.main 을 그대로 부르고, 기록 위치와 판 목록만 바꿈)
def run_one(edition: str, split: str, out: Path):
    runs = RUNS[split]
    names = [d.name for d in runs.iterdir() if d.is_dir()]
    if any("SMOKE" in n for n in names):                            # 3-1. test 는 돌리지 않음
        raise SystemExit(f"[멈춤] {runs} 에 SMOKE(test) 실행이 있어요")
    import replay_evidence as rp
    real_exp = rp.EXP_DIR / "evidence_exp.py"                       # 3-2. 실험 사본은 원래 자리에서 읽기만
    holder = {}

    def load_exp_module():
        spec = importlib.util.spec_from_file_location("evidence_exp", real_exp)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        holder["mod"] = mod                                         # 사본의 TRACE(사건마다 순위 위 20개)를 읽으려고 잡아 둠
        return mod

    out.mkdir(parents=True, exist_ok=True)
    rp.load_exp_module = load_exp_module
    rp.EXP_DIR, rp.LOG_FILE = out, out / "log.csv"                  # 3-3. 기록은 eval/ 밖으로
    rp.LAW_EDITIONS.update(EDITIONS)                                # 3-4. 판 목록에 두 판을 더함 (파일은 안 고침)

    got = []                                                        # 3-5. 실행마다 새 카드 목록 · 점수를 받아 둠
    orig = rp.score_one

    def score_one(res, ans, ev):
        s = orig(res, ans, ev)
        if "case_id" in res:                                        # 새로 돌린 결과만 (저장 카드 쪽은 case_id 가 없음)
            got.append({"case": res["case_id"], "cards": [c.get("chunk_id") for c in res.get("evidence_cards", [])],
                        "used": ev.cards_used(res), "recall": s["recall"], "precision": s["precision"],
                        "stray": s["stray"], "has_answer": s["has_answer"],
                        # 사건마다 순위 위 20개 (조문, 섞은 점수, BM25) — 질문 글은 남기지 않음. 동작은 안 바뀜
                        "top20": {k: v["top"] for k, v in getattr(holder.get("mod"), "TRACE", {}).items()}})
            if holder.get("mod") is not None:
                holder["mod"].TRACE.clear()                         # 다음 실행과 섞이지 않게
        return s

    rp.score_one = score_one
    name = f"{edition}-{split}"
    argv = ["--name", name, "--runs", str(runs), "--dense", DENSE, "--laws", edition]
    for s in V05_SETS:
        argv += ["--set", s]
    try:
        rp.main(argv)
    except ValueError:                                              # 맨 끝 화면 줄(기록 위치를 ROOT 기준으로 찍음)만 실패 — 기록은 이미 씀
        pass
    for i, g in enumerate(got):                                     # 3-6. 회차 (사례마다 시간 순서)
        g["round"] = sum(1 for x in got[:i] if x["case"] == g["case"]) + 1
    (out / f"{name}_cards.json").write_text(json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ {out / (name + '_cards.json')} ({len(got)}개 실행)")


# %% 4. 두 판 나란히
def mean_by_round(rows, key):
    """replay_evidence.by_round 와 같은 식: 회차마다 사례 평균 → 회차 평균들의 평균"""
    per = {}
    for r in rows:
        if r["has_answer"] and r[key] is not None:
            per.setdefault(r["round"], []).append(r[key])
    vals = [sum(v) / len(v) for _, v in sorted(per.items())]
    return sum(vals) / len(vals) if vals else None


def compare(out: Path, a="v234s", b="v244s"):
    pct = lambda x: "—" if x is None else f"{x * 100:.1f}"
    new_ids = None
    lines = []
    for split in ("train", "dev"):
        A = json.loads((out / f"{a}-{split}_cards.json").read_text(encoding="utf-8"))
        B = json.loads((out / f"{b}-{split}_cards.json").read_text(encoding="utf-8"))
        if new_ids is None:                                         # 새 판에만 있는 조각 이름
            ida = {json.loads(l)["chunk_id"] for l in EDITIONS[a][0].read_text(encoding="utf-8").splitlines() if l.strip()}
            new_ids = [json.loads(l)["chunk_id"] for l in EDITIONS[b][0].read_text(encoding="utf-8").splitlines()
                       if l.strip() and json.loads(l)["chunk_id"] not in ida]
        lines.append(f"[{split}] 실행 {len(A)}개 (채점 {sum(r['has_answer'] for r in A)}개)")
        for key, label in (("precision", "정밀도"), ("recall", "재현율")):
            lines.append(f"  {label}: {a} {pct(mean_by_round(A, key))} → {b} {pct(mean_by_round(B, key))}")
        diff = [(x, y) for x, y in zip(A, B) if x["cards"] != y["cards"]]
        lines.append(f"  카드 목록이 달라진 실행: {len(diff)}개")
        for x, y in diff:
            plus = [c for c in y["cards"] if c not in x["cards"]]
            minus = [c for c in x["cards"] if c not in y["cards"]]
            lines.append(f"    - {x['case']} {x['round']}회차: 더함 {plus} · 빠짐 {minus} · "
                         f"정밀도 {pct(x['precision'])}→{pct(y['precision'])} · 재현율 {pct(x['recall'])}→{pct(y['recall'])}")
        into = [(r["case"], r["round"], c) for r in B for c in r["cards"] if c in new_ids]
        lines.append(f"  새 {len(new_ids)}줄이 카드(쓰임 · 보류 모두)에 들어간 횟수: {len(into)}" +
                     "".join(f"\n    - {c} {k}회차: {i}" for c, k, i in into))
    text = "\n".join(lines)
    (out / "compare.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


# %% 5. 실행
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--edition", choices=list(EDITIONS))
    ap.add_argument("--split", choices=list(RUNS))
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--compare", action="store_true", help="두 판 결과 나란히 (앞에서 네 번 돌린 뒤)")
    args = ap.parse_args()
    if args.compare:
        compare(Path(args.out))
    else:
        if not (args.edition and args.split):
            raise SystemExit("--edition 과 --split 을 주세요 (또는 --compare)")
        run_one(args.edition, args.split, Path(args.out))
