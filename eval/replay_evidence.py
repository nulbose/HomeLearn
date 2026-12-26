# 보람 D · RAG 심화 실험 E0 재는 도구 — 저장된 실행 결과로 "근거 찾기"만 다시 돌려 채점한다 (모델 호출 0 · 토큰 0)
# 버전: v0.1 (2026-12-09)
#
# 하는 일
#   1. EXP 폴더의 runs/ 를 전부 읽는다 (사례 × 반복 = 30개). 범위밖 · 입력보호처럼 정답 조문이 없는 사례는 채점에서 빠진다.
#   2. 실행마다 "근거 찾기 직전" 상태로 되돌린다 (사건 정리 결과는 그대로, 근거 카드만 비움).
#   3. 실험용 사본 eval/experiments/evidence_exp.py 로 근거 찾기만 다시 돌린다. --set 으로 스위치 값을 바꿀 수 있다.
#   4. eval/evaluate.py 의 채점 함수로 조문 재현율 · 정밀도를 매기고, 저장돼 있던 카드와도 비교한다.
#   5. eval/experiments/log.csv 에 한 줄, eval/experiments/<이름>.md 에 사례별 표를 남긴다.
#
# 쓰는 법 (벡터 검색을 쓰려면 chromadb · sentence-transformers 가 있는 환경으로):
#   ~/.venvs/jinsang_index/bin/python eval/replay_evidence.py --name E0-off    --dense off
#   ~/.venvs/jinsang_index/bin/python eval/replay_evidence.py --name E0-chroma --dense chroma
#   ~/.venvs/jinsang_index/bin/python eval/replay_evidence.py --name M1 --dense chroma --set FIELD_FILTER=True
#   (--runs 를 안 주면 11/26 Claude 실행 폴더를 쓴다. Qwen 은 --runs ~/Downloads/qwen_hybrid/EXP-20261126-175858-qwen-sieun/runs)
#
# 지키는 것
#   - 원본 steps/evidence.py 는 불러오지 않고 고치지도 않는다 (실험용 사본만 씀).
#   - 정답 파일은 evaluate.py 의 함수가 읽는다. 이 도구는 정답 내용을 화면에 찍지 않는다 (점수 · 엉뚱한 카드 번호만).
#   - LangGraph 가 없는 환경에서도 돌도록 my_replay_check.py 를 불러오지 않고, 필요한 부분만 옮겨 왔다 (2절).

# %% 1. 불러오기 · 기본값
import argparse
import csv
import hashlib
import importlib.util
import json
import os
import sys
import time
from datetime import datetime
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent                       # 1-1. jinsang_boram 폴더
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

DEFAULT_RUNS = Path.home() / "Downloads/claude_baseline/EXP-20261126-173501-claude-sieun/runs"   # 1-2. 주 기준선
LAW_EDITIONS = {   # 1-3. 다른 법령 판 (v0.2, 12/15) — 이름: (조각 파일, numpy 색인 폴더, Chroma 모음)
    "v234": (ROOT / "common/laws/law_chunks_v234_261214.jsonl", ROOT / "common/laws/index_v234_261214", "laws_v3_261214"),
}
EXP_DIR = ROOT / "eval" / "experiments"                              # 1-3. 사본 · 기록이 있는 곳
LOG_FILE = EXP_DIR / "log.csv"
TOOL_VERSION = "v0.3"   # v0.2 (12/15): --laws 로 법령 판 고르기 · --expected 로 정답 조문 파일 고르기


# %% 2. 저장된 실행 → 근거 찾기 직전 (my_replay_check.py v0.2 의 before_evidence 를 옮겨 옴)
def all_runs(runs_dir: Path) -> list[Path]:
    """2-1. 폴더 안 실행을 전부, 이름(= 시간) 순서로. 사례마다 최근 1개만 고르는 my_replay_check 와 다른 점."""
    return [d for d in sorted(Path(runs_dir).iterdir())
            if d.is_dir() and not d.name.startswith("_") and (d / "result.json").exists()]

def before_evidence(run_dir: Path, core, CaseWork, CaseInput, CaseResult):
    """2-2. result.json → CaseWork. 근거 카드 · 검사 결과를 비우고, 저장돼 있던 카드는 따로 돌려준다."""
    raw = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    result = CaseResult.model_validate(raw)
    saved_cards = [c.model_dump() for c in result.evidence_cards]     # 2-2-1. E0 회귀 확인의 정답
    result.evidence_cards, result.checks = [], []
    for s in ("step_evidence", "step_write", "step_validate"):
        result.step_status.pop(s, None)
    try:
        case = core.load_case(result.case_id)                        # 2-2-2. 입력 파일 목록 · 질문 (정답 파일은 안 읽음)
    except Exception:
        case = CaseInput(case_id=result.case_id)
    work = CaseWork(case=case, result=result, answer_mode="scripted")
    work.notes["_stage"] = "evidence"
    return work, saved_cards


# %% 3. 실험용 사본 불러오기 · 스위치 바꾸기
def load_exp_module():
    """3-1. eval/experiments/evidence_exp.py 를 'evidence_exp' 라는 이름으로 불러온다."""
    path = EXP_DIR / "evidence_exp.py"
    spec = importlib.util.spec_from_file_location("evidence_exp", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def cast(text: str):
    """3-2. '3' → 3, '0.4' → 0.4, 'True' → True, 그 밖에는 글자 그대로."""
    low = text.strip().lower()
    if low in ("true", "false"):
        return low == "true"
    for f in (int, float):
        try:
            return f(text)
        except ValueError:
            pass
    return text

def apply_sets(mod, pairs: list[str]) -> dict:
    """3-3. --set 이름=값 을 사본 모듈에 넣는다. 없는 이름이면 멈춘다 (오타로 아무것도 안 바뀌는 일을 막음)."""
    done = {}
    for p in pairs:
        name, _, value = p.partition("=")
        name = name.strip()
        if not hasattr(mod, name):
            raise SystemExit(f"[멈춤] 사본에 '{name}' 이라는 값이 없어요. 스위치를 먼저 사본에 만들어야 해요.")
        setattr(mod, name, cast(value))
        done[name] = getattr(mod, name)
    return done


# %% 4. 채점 · 카드 비교
def merge_nice(ans: dict, expected: dict, cid: str) -> dict:
    """v0.3: gold 에서 must 를 가져온 사례(dev)는 nice 가 빈 칸 → 정답 조문 파일의 같은 사례 nice 를 더함.
    must 는 gold 그대로 · conditional 은 채점에 안 씀 (12/15)."""
    if ans.get("chunk_src") != "gold":
        return ans
    extra = expected.get("cases", {}).get(cid, {}).get("nice", [])
    must_ids = {c for g in (ans.get("must") or []) for c in g["any_of"]}
    ans = dict(ans)
    ans["nice"] = list(dict.fromkeys(list(ans.get("nice") or []) + [c for c in extra if c not in must_ids]))
    return ans

def card_key(c: dict) -> tuple:
    """4-1. 카드를 비교할 때 보는 칸: 사건 · 조문 · 쓰임(참고/가능성/보류)."""
    return (c.get("event_id"), c.get("chunk_id"), c.get("relevance"))

def precision_of(used: list[str], must, nice):
    """4-2. evaluate.chunk_precision 과 같은 식 (판례를 뺀 정밀도를 따로 내려고 목록을 받음)."""
    if must is None or not used:
        return None
    ok = {c for g in must for c in g["any_of"]} | set(nice or [])
    return sum(c in ok for c in used) / len(used)

def score_one(res: dict, ans: dict, ev) -> dict:
    """4-3. 실행 하나의 점수. ev = evaluate 모듈."""
    must, nice = ans["must"], ans["nice"]
    used = ev.cards_used(res)
    cards = res.get("evidence_cards", [])
    return {
        "recall": ev.chunk_recall(res, must),
        "precision": ev.chunk_precision(res, must, nice),
        "precision_no_prec": precision_of([c for c in used if not str(c).startswith("판례-")], must, nice),
        "stray": ev.stray_cards(res, must, nice),
        "missed": ev.missed_groups(res, must),
        "n_used": len(used),
        "n_hold": sum(1 for c in cards if c.get("relevance") == "보류"),
        "zero": bool(must) and len(used) == 0,
        "has_answer": bool(must),                                    # 범위밖 · 입력보호는 정답 조문이 빈 목록 → 채점에서 뺌
    }


# %% 5. 모으기 (반복 회차별 평균 → 평균 · 가장 나쁜 회차)
def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None

def by_round(rows: list[dict], key: str, worst=min) -> tuple:
    """5-1. 사례마다 실행을 시간순으로 1회차 · 2회차 · 3회차로 묶고, 회차마다 사례 평균 → (회차 평균들의 평균, 가장 나쁜 회차)."""
    rounds = {}
    for r in rows:
        rounds.setdefault(r["round"], []).append(r[key])
    per = [mean(v) for _, v in sorted(rounds.items())]
    per = [p for p in per if p is not None]
    return (mean(per), worst(per) if per else None)

def f2(p, r):
    if not p or not r:
        return None
    return 5 * p * r / (4 * p + r)


# %% 6. 판 기록 (바뀌면 기준선부터 다시 재야 하는 것들)
def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.exists() else "없음"

def version_of(pkg: str) -> str:
    try:
        return metadata.version(pkg)
    except Exception:
        return "없음"

def versions(mod, runs_dir: Path, first_run: Path, laws: Path = None, exp: Path = None) -> dict:
    laws = laws or ROOT / "common" / "laws" / "law_chunks.jsonl"
    exp = exp or ROOT / "eval" / "expected_chunks.json"
    commit = None
    try:
        commit = json.loads((first_run / "run.json").read_text(encoding="utf-8")).get("code", {}).get("commit")
    except Exception:
        pass
    return {
        "laws_lines": sum(1 for _ in laws.open(encoding="utf-8")) if laws.exists() else 0,
        "laws_hash": file_hash(laws),
        "chroma_collection": getattr(mod, "CHROMA_COLLECTION", None),
        "expected_version": json.loads(exp.read_text(encoding="utf-8")).get("_version") if exp.exists() else None,
        "expected_hash": file_hash(exp),
        "evidence_version": getattr(mod, "EVIDENCE_VERSION", None),
        "runs_folder": Path(runs_dir).parent.name,
        "run_commit": (commit or "")[:7],
        "torch": version_of("torch"), "transformers": version_of("transformers"),
        "sentence_transformers": version_of("sentence-transformers"), "chromadb": version_of("chromadb"),
    }


# %% 7. 실행
def main(argv=None):
    ap = argparse.ArgumentParser(description="근거 찾기만 다시 돌려 채점 (토큰 0)")
    ap.add_argument("--name", required=True, help="실험 이름 (예: E0-chroma, M1)")
    ap.add_argument("--runs", default=str(DEFAULT_RUNS), help="EXP 폴더의 runs/ 경로")
    ap.add_argument("--dense", default="chroma", choices=["off", "numpy", "chroma"], help="벡터 검색 방식")
    ap.add_argument("--set", action="append", default=[], help="사본 스위치 이름=값 (여러 번 가능)")
    ap.add_argument("--laws", default="", help="법령 판 (빈칸 = 기본 law_chunks.jsonl · v234 = 12/14 새 판)")
    ap.add_argument("--expected", default="", help="정답 조문 파일 (빈칸 = eval/expected_chunks.json)")
    ap.add_argument("--merge-nice", action="store_true",
                    help="v0.3: gold 에 must(expected_chunk_ids)가 있는 사례(dev)도 정답 조문 파일의 nice 를 더해 채점 (안 주면 예전과 같음)")
    args = ap.parse_args(argv)

    # 7-1. 벡터 방식은 core 를 불러오기 전에 정한다 (core.DENSE 가 이 값을 읽음)
    os.environ["HOMELEARN_DENSE"] = args.dense
    import core
    core.DENSE = args.dense
    from common.schemas import CaseWork, CaseInput, CaseResult
    import evaluate as ev                                            # eval/evaluate.py (채점 함수만 불러 씀)

    mod = load_exp_module()
    laws_path, exp_path = None, (Path(args.expected) if args.expected else None)
    if args.laws:                                                    # 7-1-2. 다른 법령 판으로 바꿔 끼우기 (v0.2)
        laws_path, index_dir, collection = LAW_EDITIONS[args.laws]
        core.LAW_CHUNKS.clear()                                      # 같은 dict 를 비우고 채움 (다른 곳이 같은 dict 를 봄)
        for raw in laws_path.read_text(encoding="utf-8").splitlines():
            if raw.strip():
                row = json.loads(raw)
                core.LAW_CHUNKS[row["chunk_id"]] = row
        mod.CHROMA_COLLECTION = collection
        import common.laws.dense_search as ds                        # 기본값 인자를 새 판 파일 · 색인으로
        ds.index_status.__defaults__ = (laws_path, index_dir)
        ds._load_index.__defaults__ = (index_dir,)
        ds.search_dense.__defaults__ = (10, laws_path, index_dir)
        print(f"[판] {laws_path.name} {len(core.LAW_CHUNKS)}줄 · 색인 {index_dir.name} · 모음 {collection} · 색인 상태 {ds.index_status()}")
    sets = apply_sets(mod, args.set)
    runs = all_runs(Path(args.runs).expanduser())
    if not runs:
        raise SystemExit(f"[멈춤] 실행 폴더가 없어요: {args.runs}")
    expected = ev.load_expected(exp_path) if exp_path else ev.load_expected()

    # 7-2. 실행마다: 되돌리기 → 근거 찾기만 다시 → 채점 → 저장 카드와 비교
    rows, seen, t_all = [], {}, 0.0
    for d in runs:
        work, saved_cards = before_evidence(d, core, CaseWork, CaseInput, CaseResult)
        cid = work.result.case_id
        seen[cid] = seen.get(cid, 0) + 1                              # 사례마다 몇 번째 실행인가 = 회차
        t0 = time.time()
        work = core.safe_step(mod.step_evidence, work)
        t_all += time.time() - t0
        ans = ev.load_answer(cid, expected)
        if args.merge_nice:
            ans = merge_nice(ans, expected, cid)
        new = score_one(work.result.model_dump(), ans, ev)
        old = score_one({"evidence_cards": saved_cards}, ans, ev)
        new_cards = [x.model_dump() for x in work.result.evidence_cards]
        same = [card_key(c) for c in new_cards] == [card_key(c) for c in saved_cards]   # 순서까지 같은가
        rows.append({"run": d.name, "case": cid, "round": seen[cid], "step": work.result.step_status.get("step_evidence"),
                     "same_as_saved": same, **new,
                     "old_recall": old["recall"], "old_precision": old["precision"]})

    # 7-3. 정답 조문이 있는 실행만 채점
    scored = [r for r in rows if r["has_answer"]]
    rec_mean, rec_worst = by_round(scored, "recall")
    pre_mean, pre_worst = by_round(scored, "precision")
    pnp_mean, _ = by_round(scored, "precision_no_prec")
    better = sum(1 for r in scored if (r["precision"] or 0) > (r["old_precision"] or 0) and (r["recall"] or 0) >= (r["old_recall"] or 0))
    worse = sum(1 for r in scored if (r["precision"] or 0) < (r["old_precision"] or 0) or (r["recall"] or 0) < (r["old_recall"] or 0))
    stray_all = [c for r in scored for c in r["stray"]]
    ver = versions(mod, Path(args.runs).expanduser(), runs[0], laws_path, exp_path)
    line = {
        "when": datetime.now().strftime("%Y-%m-%d %H:%M"), "name": args.name, "tool": TOOL_VERSION,
        "dense": args.dense, "sets": json.dumps(sets, ensure_ascii=False),
        "n_runs": len(rows), "n_scored": len(scored),
        "recall_mean": rec_mean, "recall_worst": rec_worst,
        "precision_mean": pre_mean, "precision_worst": pre_worst, "precision_no_prec": pnp_mean,
        "f2": f2(pre_mean, rec_mean),
        "cards_used": sum(r["n_used"] for r in scored), "cards_hold": sum(r["n_hold"] for r in scored),
        "zero_card_runs": sum(1 for r in scored if r["zero"]),
        "stray_total": len(stray_all), "stray_precedent": sum(1 for c in stray_all if str(c).startswith("판례-")),
        "same_as_saved": f"{sum(r['same_as_saved'] for r in rows)}/{len(rows)}",
        "better_runs": better, "worse_runs": worse,
        "step_fail": sum(1 for r in rows if r["step"] != "성공"),
        "sec_per_run": round(t_all / len(rows), 3), **ver,
    }

    # 7-4. 기록표 한 줄 (처음이면 머리줄부터)
    EXP_DIR.mkdir(parents=True, exist_ok=True)
    new_file = not LOG_FILE.exists()
    with LOG_FILE.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(line.keys()))
        if new_file:
            w.writeheader()
        w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in line.items()})

    # 7-5. 사례별 표 (md)
    pct = lambda x: "—" if x is None else f"{x * 100:.1f}"
    md = [f"# {args.name} — 근거 찾기 다시 돌리기 ({line['when']})", "",
          f"- 벡터: {args.dense} · 스위치: {line['sets']} · 실행 {len(rows)}개 (채점 {len(scored)}개) · 도구 {TOOL_VERSION}",
          f"- 판: 조문 {ver['laws_lines']}줄 ({ver['laws_hash']}) · 모음 {ver['chroma_collection']} · 정답 조문 {ver['expected_version']} ({ver['expected_hash']}) · 실행 커밋 {ver['run_commit']}",
          f"- 환경: torch {ver['torch']} · transformers {ver['transformers']} · sentence-transformers {ver['sentence_transformers']} · chromadb {ver['chromadb']}",
          f"- **저장 카드와 같음 {line['same_as_saved']}** · 재현율 {pct(rec_mean)} (가장 나쁜 회차 {pct(rec_worst)}) · 정밀도 {pct(pre_mean)} (가장 나쁜 회차 {pct(pre_worst)}) · 판례 뺀 정밀도 {pct(pnp_mean)}",
          "", "| 실행 | 사례 | 회차 | 저장 카드와 | 재현율 (전→후) | 정밀도 (전→후) | 카드 | 보류 | 엉뚱한 카드 |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if not r["has_answer"]:
            md.append(f"| {r['run']} | {r['case']} | {r['round']} | {'같음' if r['same_as_saved'] else '다름'} | (정답 없음) | | {r['n_used']} | {r['n_hold']} | |")
            continue
        md.append(f"| {r['run']} | {r['case']} | {r['round']} | {'같음' if r['same_as_saved'] else '**다름**'} | "
                  f"{pct(r['old_recall'])} → {pct(r['recall'])} | {pct(r['old_precision'])} → {pct(r['precision'])} | "
                  f"{r['n_used']} | {r['n_hold']} | {', '.join(r['stray'])} |")
    (EXP_DIR / f"{args.name}.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # 7-6. 화면 요약
    print(f"[{args.name}] 벡터 {args.dense} · 스위치 {line['sets']}")
    print(f"  저장 카드와 같음 {line['same_as_saved']} · 단계 실패 {line['step_fail']}")
    print(f"  재현율 {pct(rec_mean)} (가장 나쁜 회차 {pct(rec_worst)}) · 정밀도 {pct(pre_mean)} (가장 나쁜 회차 {pct(pre_worst)}) · F2 {line['f2'] and round(line['f2'], 3)}")
    print(f"  카드 {line['cards_used']}장 · 보류 {line['cards_hold']}장 · 0장 실행 {line['zero_card_runs']} · 엉뚱 {line['stray_total']} (판례 {line['stray_precedent']})")
    print(f"  기록: {LOG_FILE.relative_to(ROOT)} · {(EXP_DIR / (args.name + '.md')).relative_to(ROOT)}")


if __name__ == "__main__":
    main()
