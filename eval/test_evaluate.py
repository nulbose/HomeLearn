"""채점기(evaluate.py) 시험 — 모델 없이, API 키 없이.

VS Code: 이 파일을 열고 셀(# %%) 위의 "Run Cell" 을 차례로 누른다.
터미널:  jinsang_boram 폴더에서  .venv/bin/python eval/test_evaluate.py

① 지표마다 손으로 계산한 값과 같은가  ② spans 짝짓기 규칙 1~4  ③ CER
④ 정답이 비면 "—" 이고 오류가 안 나는가  ⑤ 묶음(split) · 최근 실행 고르기 · 비교 모드
⑥ 실제 runs/ 의 11/13 실행 5개를 끝까지 채점하는가
"""

# %% 1. 불러오기
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core
from common.schemas import (CaseResult, EvidenceCard, Diagnosis, Statement, Event, Fact, Requirement, QA,
                            Withheld, Utterance)
import eval.evaluate as E

RESULTS = []                                         # (시험 이름, 기대, 실제, 맞음)

def check(name, want, got):
    """1-1. 기대값과 실제값 비교 (소수는 0.001 까지)."""
    ok = abs(want - got) < 1e-3 if isinstance(want, float) and isinstance(got, (int, float)) else want == got
    RESULTS.append((name, want, got, ok))


# %% 2. 가짜 결과 만들기 도구
def card(cid, chunk_id, relevance="참고", **change):
    """2-1. 조문 파일에서 값을 그대로 복사한 카드 (change 로 일부러 틀리게 만들 수 있음)."""
    ch = core.LAW_CHUNKS[chunk_id]
    data = dict(card_id=cid, chunk_id=chunk_id, authority=ch["authority"], base_date=ch["base_date"],
                quote=ch["text"][:20], supports="시험", event_id="T-E1", relevance=relevance, synthetic=False)
    data.update(change)
    return EvidenceCard(**data)

def result(route="사건검토", **kw) -> dict:
    """2-2. 필수 섹션을 다 갖춘 기본 결과 (kw 로 칸을 바꿈) → dict."""
    sections = {k: ["시험 줄"] for k in E.SECTION_KEYS[route]}
    base = dict(case_id="T-01", member="test", route=route, status="완료",
                step_status={"step_write": "성공"}, sections=sections)
    base.update(kw)
    return CaseResult(**base).model_dump()

MUST = [{"any_of": ["형법-283-1"]}, {"any_of": ["형법-366"]}, {"any_of": ["형법-260-1", "형법-262"]}]
NICE = ["형법-311"]


# %% 3. 조문 재현율 · 정밀도 · 놓친 묶음 · 엉뚱한 카드
r = result(evidence_cards=[card("C1", "형법-283-1"), card("C2", "형법-262"), card("C3", "형법-311"),
                           card("C4", "민법-217-1"), card("C5", "형법-366", relevance="보류")])
check("재현율: must 3묶음 중 2묶음 (any_of · 보류 카드 안 침)", 2 / 3, E.chunk_recall(r, MUST))
check("정밀도: 쓰인 카드 4장 중 정답 목록 안 3장", 3 / 4, E.chunk_precision(r, MUST, NICE))
check("엉뚱한 카드", ["민법-217-1"], E.stray_cards(r, MUST, NICE))
check("놓친 묶음", [["형법-366"]], E.missed_groups(r, MUST))
check("must 가 비면 재현율 —", None, E.chunk_recall(r, []))
check("카드가 없으면 정밀도 —", None, E.chunk_precision(result(), MUST, NICE))


# %% 3-1. gold 정답에 정답표 nice 합치기 (12/18 보람 · 시은 요청)
#   gold 에 expected_chunk_ids 가 있어도 정답표(expected)의 nice(추가 인정)는 정답으로 쳐야 한다.
with tempfile.TemporaryDirectory() as td:
    gdir = Path(td)
    (gdir / "T-NICE.json").write_text(json.dumps({"expected_chunk_ids": ["형법-283-1"]}, ensure_ascii=False), encoding="utf-8")
    exp_n = {"cases": {"T-NICE": {"must": [{"any_of": ["형법-366"]}], "nice": ["형법-311"]}}}
    ans = E.load_answer("T-NICE", exp_n, gold_dir=gdir)
    check("nice 합치기: must 는 gold 것 그대로", [{"any_of": ["형법-283-1"]}], ans["must"])
    check("nice 합치기: nice 는 정답표 것을 합침", ["형법-311"], ans["nice"])
    check("nice 합치기: 정답 출처는 gold", "gold", ans["chunk_src"])
    rn = result(evidence_cards=[card("C1", "형법-283-1"), card("C2", "형법-311")])
    check("nice 합치기: 추가 인정 카드는 정밀도에서 맞음 (2/2)", 1.0, E.chunk_precision(rn, ans["must"], ans["nice"]))
    check("nice 합치기: 추가 인정 카드는 엉뚱한 카드가 아님", [], E.stray_cards(rn, ans["must"], ans["nice"]))
    (gdir / "T-NONICE.json").write_text(json.dumps({"expected_chunk_ids": ["형법-283-1"]}, ensure_ascii=False), encoding="utf-8")
    check("nice 합치기: 정답표에 그 사례가 없으면 nice 는 빈 목록", [], E.load_answer("T-NONICE", exp_n, gold_dir=gdir)["nice"])


# %% 4. 인용 존재 · 검증 · 금지 단정 · 필수 섹션 · route
r = result(evidence_cards=[card("C1", "형법-283-1"), card("C2", "형법-366", quote="원문에 없는 글")])
val = E.run_validation(r)
check("인용 존재: 카드 2장 중 #3 하나 → 1/2", 0.5, E.cite_exist(r, val))
check("검증 통과: 실행오류 있으면 False", False, val["passed"])

r = result()
r["sections"]["경위"] = ["상대는 모욕죄에 해당합니다.", "차를 긁어 버린다고 했어요."]
val = E.run_validation(r)
check("금지 단정 #8 개수", 1, E.forbidden(r, {}, val)[0])
check("forbidden_claims 없으면 —", None, E.forbidden(r, {}, val)[1])
check("forbidden_claims 일치 1개", 1, E.forbidden(r, {"forbidden_claims": ["모욕죄에 해당합니다", "처벌됩니다"]}, val)[1])
check("필수 섹션 다 있음", True, E.sections_ok(result()))
r = result(); del r["sections"]["연표"]
check("필수 섹션 하나 빠짐", False, E.sections_ok(r))
check("route 맞음", True, E.route_ok(result(), "사건검토"))
check("route 틀림", False, E.route_ok(result(), "행동평가"))
check("route 정답 없음 —", None, E.route_ok(result(), None))


# %% 5. 점수 · 보류
FULL = {"proportion": 2, "pressure": 2, "harm": 2, "mitigation": 0}            # 점수 = 73 (진상)
r = result("행동평가", diagnoses=[Diagnosis(event_id="T-E1", party_id="P2", item_levels=FULL)])
check("점수가 범위 안 (60~80)", 1.0, E.score_check(r, {"diagnoses": [{"party_id": "P2", "label": "진상", "score_min": 60, "score_max": 80}]}))
check("점수가 범위 밖 (20~45)", 0.0, E.score_check(r, {"diagnoses": [{"party_id": "P2", "label": "정상", "score_min": 20, "score_max": 45}]}))
r2 = result("행동평가", diagnoses=[Diagnosis(event_id="T-E1", party_id="P2", item_levels={**FULL, "mitigation": None})],
            withheld=[Withheld(target="T-E1", party_id="P2", reason="정보부족", needs=["mitigation"])])
check("보류가 정답이고 보류함", 1.0, E.score_check(r2, {"diagnoses": [{"party_id": "P2", "label": None}]}))
check("보류가 정답인데 점수 냄", 0.0, E.score_check(r, {"diagnoses": [{"party_id": "P2", "label": None}]}))


# %% 6. spans 짝짓기 (가이드 5.2 규칙 1~4)
check("규칙1 글: 1자 겹침", 1, E.overlap("TEXT-01:0-10", "TEXT-01:9-20"))
check("규칙1 글: 끝이 맞닿으면 0", 0, E.overlap("TEXT-01:0-10", "TEXT-01:10-20"))
check("규칙1 음성: 0.1초 겹침", 1, E.overlap("AUDIO-01:1.0-2.0", "AUDIO-01:1.9-3.0"))
check("규칙1 음성: 맞닿으면 0", 0, E.overlap("AUDIO-01:1.0-2.0", "AUDIO-01:2.0-3.0"))
check("다른 자료는 0", 0, E.overlap("TEXT-01:0-10", "TEXT-02:0-10"))
check("규칙4 사진: 같은 ID면 겹침", 1, E.overlap("IMG-01", "IMG-01:10,10,50,50"))
check("규칙4 사진: 다른 ID면 0", 0, E.overlap("IMG-01", "IMG-02"))
gold_st = [{"spans": ["TEXT-01:0-20"], "kind": "관찰", "speaker": "P1"},
           {"spans": ["AUDIO-01:3.0-6.0"], "kind": "주장", "speaker": "P2"},
           {"spans": ["IMG-01"], "kind": "관찰", "speaker": None}]
res_st = [{"spans": ["TEXT-01:15-30"], "kind": "관찰", "speaker": "P1"},      # 겹침 5
          {"spans": ["TEXT-01:0-18"], "kind": "주장", "speaker": "P1"},       # 겹침 18 ← 이것과 짝 (규칙2)
          {"spans": ["AUDIO-01:5.0-7.0"], "kind": "주장", "speaker": "P2"}]
check("규칙2: 겹침 큰 것 하나만 · 정답 하나에 결과 하나", [(0, 1), (1, 2)], sorted(E.match_statements(gold_st, res_st)))
rec, kind = E.fact_scores({"statements": res_st}, {"statements": gold_st})
check("사실 재현율 2/3", 2 / 3, rec)
check("kind 정확도 1/2 (첫 짝은 kind 다름)", 0.5, kind)


# %% 7. 요건 · 충돌 · 질문 · CER
ev = Event(event_id="T-E1", category="X", facts={
    "time": Fact(value="밤 11시 / 10시", status="충돌", spans=["TEXT-01:13-20", "AUDIO-01:1.0-2.0"])},
    requirements=[Requirement(req_id="THREAT-1", core=True, status="충족"),
                  Requirement(req_id="DAMAGE-1", core=True, status="미확인")])
r = result(events=[ev], qa=[QA(qa_id="Q1", missing_field="who", question="누구?")])
check("요건 상태 1/2", 0.5, E.req_accuracy(r, {"expected_requirements": [{"req_id": "THREAT-1", "status": "충족"},
                                                                        {"req_id": "DAMAGE-1", "status": "충족"}]}))
check("충돌 발견 1/2", 0.5, E.conflict_recall(r, {"expected_conflicts": [
    {"about": "time", "spans": ["TEXT-01:15-18", "AUDIO-01:1.5-1.8"]}, {"about": "damage", "spans": ["TEXT-01:0-5"]}]}))
check("질문 커버리지 1/2", 0.5, E.qa_coverage(r, {"expected_qa": ["who", "when"]}))
check("CER 가나다 vs 가나라 = 1/3", 1 / 3, E.cer("가나다", "가나라"))
check("CER 공백·문장부호 무시", 0.0, E.cer("가나, 다!", "가 나다"))
check("CER 정답 비면 None", None, E.cer("", "가"))


# %% 8. 정답 없음 → "—", 오류 없음
empty = {"gold": {}, "route": None, "label": None, "must": None, "nice": None, "chunk_src": None,
         "split": "dev", "script": Path("/없는/대본.txt")}
row = E.score_case({"result": result(), "run": {}, "dir": Path("x"), "case_id": "T-01"}, empty)
na_keys = ["route_ok", "chunk_recall", "chunk_precision", "cite_exist", "score_ok", "fact_recall", "kind_acc",
           "req_acc", "conflict_recall", "qa_coverage", "cer", "forbidden_claims", "temp_steps", "llm_calls"]
check("정답 없음: 지표가 모두 None", [], [k for k in na_keys if row[k] is not None])
check("요약에서 —", "—", E.fmt(E.summarize([row])["조문 재현율 (D)"]))


# %% 9. 묶음 · 최근 실행 고르기 · 비교 모드 (임시 runs 폴더)
def fake_run(folder: Path, name: str, res: dict, tokens=100):
    d = folder / name; d.mkdir(parents=True)
    (d / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    (d / "run.json").write_text(json.dumps({"case_id": res["case_id"], "member": "test", "schema_version": "0.4",
                                            "common_version": None, "total": {"llm_calls": 1, "tokens": tokens, "seconds": 1.0},
                                            "steps": []}), encoding="utf-8")

with tempfile.TemporaryDirectory() as tmp:
    a, b = Path(tmp) / "A", Path(tmp) / "B"
    for folder, cards in ((a, []), (b, [card("C1", "형법-283-1"), card("C2", "형법-366")])):
        p1 = result(case_id="PARK-01", evidence_cards=cards)
        fake_run(folder, "20261116-100000_PARK-01", result(case_id="PARK-01"))            # 옛 실행
        fake_run(folder, "20261116-110000_PARK-01", p1)                                   # 최신 실행 ← 이것만 채점
        fake_run(folder, "20261116-110000_SPACE-01-BR", result("행동평가", case_id="SPACE-01-BR"))
        fake_run(folder, "20261116-110000_TRASH-01-BR", result("범위밖", case_id="TRASH-01-BR"))
    # 11/17: 정답표 split 칸(시은) — PARK = train. 정답표가 split 을 먼저 정하므로 PARK-01 은 train 묶음
    check("--split train: PARK-01 만", ["PARK-01"], [r["case_id"] for r in E.evaluate(b, split="train")["rows"]])
    check("기본 dev: PARK-01 은 안 들어감", [], [r["case_id"] for r in E.evaluate(b)["rows"]])
    check("--split test: SPACE-01-BR 만", ["SPACE-01-BR"], [r["case_id"] for r in E.evaluate(b, split="test")["rows"]])
    check("--split all: TRASH 는 언제나 뺌", ["PARK-01", "SPACE-01-BR"], [r["case_id"] for r in E.evaluate(b, split="all")["rows"]])
    check("최근 실행 고르기", "20261116-110000_PARK-01", E.evaluate(b, split="train")["rows"][0]["run_id"])
    check("--since 로 옛 실행 빼기 (없으면 0개)", 0, len(E.evaluate(b, since="20261116-120000", split="train")["rows"]))
    check("PARK-01 재현율 (정답표 expected_chunk_ids 가 [] 이면 정답 파일 must 2묶음 사용)", 1.0,
          E.evaluate(b, split="train")["rows"][0]["chunk_recall"])
    cmp = E.compare(str(a), str(b), split="train")
    check("비교 모드: 재현율 줄에 ▲", True, any(l.startswith("| 조문 재현율") and "▲" in l for l in cmp.splitlines()))
    md, cs = E.save_report(E.evaluate(b, split="all"), Path(tmp) / "reports")
    check("보고서 md · csv 생김", True, md.exists() and cs.exists())


# %% 10. 실제 runs/ 의 11/13 실행 5개 (옛 판이라 점수는 의미 없음 — 끝까지 도는지만)
old = E.evaluate(E.RUNS_DIR, until="20261113-235959", split="all")
check("실제 runs 5개 채점", ["PARK-01", "PARK-02", "PARK-03", "PARK-04", "PARK-05"], [r["case_id"] for r in old["rows"]])
REAL_MD = E.report_md(old)
check("실제 runs 보고서 글 만들어짐", True, "## 사례별" in REAL_MD)


# %% 10-1. v0.2 (11/23) — 구성 · 반복 · 구성 비교 · 비용 줄 (지시서 3장 표 1~8, 가짜 runs 기록, 토큰 0)
def fake_run2(folder: Path, name: str, res: dict, condition=None, tokens=100, seconds=1.0, extra=None, steps=None,
              more=None):
    """10-1-1. v0.2 시험용 가짜 실행. condition=None 이면 run.json 에 condition 칸 자체를 안 씀 (옛 기록 흉내).
    more = run.json 맨 위에 더 넣을 칸 (11/26: code · fallback · qwen)."""
    d = folder / name; d.mkdir(parents=True)
    (d / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    run = {"case_id": res["case_id"], "member": "test", "schema_version": "0.4", "common_version": None,
           "models": {"llm": "test-model"},
           "total": {"llm_calls": 2, "tokens": tokens, "seconds": seconds, **(extra or {})}, "steps": steps or []}
    if condition is not None:
        run["condition"] = condition
    run.update(more or {})
    (d / "run.json").write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")

BOTH = [card("C1", "형법-283-1"), card("C2", "형법-366")]          # PARK-01 must 2묶음 다 → 재현율 1.0
HALF = [card("C1", "형법-283-1")]                                   # 1묶음만 → 0.5
SUM = lambda ev, name: ev["summary"][name]
WORST = lambda ev, name: ev["summary_worst"].get(name)

with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    # 1. condition 없는 옛 기록 → "A" 로 읽고 같은 점수
    one = t / "one"
    fake_run2(one, "20261123-100000_PARK-01", result(case_id="PARK-01", evidence_cards=BOTH))
    check("v0.2-1 condition 없는 옛 기록은 'A'로 읽음", ["A"], [r["condition"] for r in E.read_runs(one)])
    plain, as_a = E.evaluate(one, split="train"), E.evaluate(one, split="train", condition="A")
    check("v0.2-1 --condition A 와 거르지 않은 것의 점수가 같음", True, plain["summary"] == as_a["summary"])

    # 2. 같은 사례 claude 1개 + qwen 1개 → --condition qwen 이면 qwen 실행만
    two = t / "two"
    fake_run2(two, "20261123-100000_PARK-01", result(case_id="PARK-01", evidence_cards=HALF), condition="qwen")
    fake_run2(two, "20261123-110000_PARK-01", result(case_id="PARK-01", evidence_cards=BOTH), condition="claude")
    q = E.evaluate(two, split="train", condition="qwen")
    check("v0.2-2 --condition qwen → qwen 실행만 (더 최신인 claude 는 안 고름)", ["20261123-100000_PARK-01"],
          [r["run_id"] for r in q["rows"]])
    check("v0.2-2 qwen 재현율 0.5", 0.5, q["rows"][0]["chunk_recall"])
        # v0.3 (12/15 시은): run_mode · answer_mode — 옛 기록 기본값 · 거르기
        # v0.3 (12/15 시은): run_mode · answer_mode — 옛 기록 기본값 · 거르기
    check("v0.3-1 run_mode · answer_mode 없는 옛 기록은 python · scripted 로 읽음", [("python", "scripted")],
          [(r["run_mode"], r["answer_mode"]) for r in E.read_runs(one)])
    modes = t / "modes"
    fake_run2(modes, "20261215-100000_PARK-01", result(case_id="PARK-01", evidence_cards=HALF), more={"run_mode": "py_fixed"})
    fake_run2(modes, "20261215-110000_PARK-01", result(case_id="PARK-01", evidence_cards=BOTH), more={"run_mode": "graph_fixed"})
    pm = E.evaluate(modes, split="train", run_mode="py_fixed")
    check("v0.3-2 --run-mode py_fixed → py_fixed 실행만 (더 최신인 graph_fixed 는 안 고름)", ["20261215-100000_PARK-01"],
          [r["run_id"] for r in pm["rows"]])

    # 3. 같은 사례 3회 (재현율 1.0 · 0.5 · 1.0) → --repeat 3 → 평균 0.833 · 가장 나쁨 0.5
    # 6. 같은 실행들의 토큰 100 · 300 · 200 → 낮을수록 좋은 지표라 '가장 나쁜 값'은 최댓값 300
    rep = t / "rep"
    for i, (cards, tok, sec) in enumerate([(BOTH, 100, 1.0), (HALF, 300, 5.0), (BOTH, 200, 2.0)]):
        fake_run2(rep, f"20261123-10000{i}_PARK-01", result(case_id="PARK-01", evidence_cards=cards),
                  condition="claude", tokens=tok, seconds=sec)
    r3 = E.evaluate(rep, split="train", condition="claude", repeat=3)
    check("v0.2-3 사례 줄: 재현율 평균 0.833", 2.5 / 3, r3["rows"][0]["chunk_recall"])
    check("v0.2-3 사례 줄: 재현율 가장 나쁨 0.5", 0.5, r3["rows"][0]["worst"]["chunk_recall"])
    check("v0.2-3 요약: 재현율 평균 0.833", 2.5 / 3, SUM(r3, "조문 재현율 (D)"))
    check("v0.2-3 요약: 재현율 가장 나쁨 0.5", 0.5, WORST(r3, "조문 재현율 (D)"))
    check("v0.2-3 요약 칸 모양 '평균 (가장 나쁨 …)'", "83.3% (가장 나쁨 50.0%)",
          E.cell(SUM(r3, "조문 재현율 (D)"), WORST(r3, "조문 재현율 (D)")))
    check("v0.2-6 토큰 평균 200", 200.0, SUM(r3, "사례당 토큰 (평균)"))
    check("v0.2-6 토큰 '가장 나쁜 값' = 최댓값 300", 300, WORST(r3, "사례당 토큰 (평균)"))
    check("v0.2-6 시간 최대 5초", 5.0, r3["rows"][0]["seconds_max"])
    check("v0.2-6 시간 평균의 '가장 나쁜 값' = 최댓값 5초", 5.0, WORST(r3, "사례당 시간 초 (평균)"))

    # 4. 실행이 2회뿐인 사례 → "2/3회", 오류 없음
    fake_run2(rep, "20261123-100000_PARK-03", result("행동평가", case_id="PARK-03"), condition="claude")
    fake_run2(rep, "20261123-100001_PARK-03", result("행동평가", case_id="PARK-03"), condition="claude")
    r4 = E.evaluate(rep, split="train", condition="claude", repeat=3)
    check("v0.2-4 모자란 사례 목록", ["PARK-03: 2/3회"], r4["short"])
    check("v0.2-4 보고서에 '2/3회'", True, "2/3회" in E.report_md(r4))

    # 5. 세 구성 중 한 구성에만 없는 사례 → 비교표에서 빠지고 목록에 적힘
    # 6. ▲▼ 방향: qwen 은 토큰이 적고(▲) 재현율이 낮음(▼)
    cc_dir = t / "cc"
    for c, cards, tok in [("claude", BOTH, 300), ("mixed", BOTH, 200), ("qwen", HALF, 100)]:
        fake_run2(cc_dir, f"20261123-10000{len(c)}_PARK-01", result(case_id="PARK-01", evidence_cards=cards),
                  condition=c, tokens=tok)
    for c in ("claude", "qwen"):                                    # PARK-03 은 mixed 에 없음
        fake_run2(cc_dir, f"20261123-11000{len(c)}_PARK-03", result("행동평가", case_id="PARK-03"), condition=c)
    cc = E.compare_conditions(["claude", "mixed", "qwen"], cc_dir, split="train")
    check("v0.2-5 비교한 사례 = 세 구성 모두 있는 PARK-01 만", ["PARK-01"], cc["common"])
    check("v0.2-5 빠진 사례 목록 (있는 구성 함께)", [("PARK-03", ["claude", "qwen"])], cc["missing"])
    check("v0.2-5 보고서에 빠진 사례 적힘", True, "PARK-03: 실행 있는 구성 ['claude', 'qwen']" in E.compare_conditions_md(cc))
    line = lambda name: next(l for l in cc["table"].splitlines() if l.startswith(f"| {name} |"))
    check("v0.2-6 토큰이 적은 qwen 은 ▲ (낮을수록 좋음)", True, "qwen ▲" in line("사례당 토큰 (평균)"))
    check("v0.2-6 재현율이 낮은 qwen 은 ▼", True, "qwen ▼" in line("조문 재현율 (D)"))
    check("v0.2-6 같은 값(mixed 재현율)은 차이 칸에 안 나옴", False, "mixed" in line("조문 재현율 (D)"))
    try:                                                            # 구성은 2~3개만 받음
        E.compare_conditions(["claude"], cc_dir); raised = False
    except ValueError:
        raised = True
    check("v0.2-5 구성 1개만 주면 알기 쉬운 오류", True, raised)

    # 7. 단계 하나가 "실패"인 실행 → 단계 실패 사례 수 1 (미구현은 안 셈)
    fail = t / "fail"
    fake_run2(fail, "20261123-100000_PARK-01", result(case_id="PARK-01", step_status={"step_write": "성공", "step_events": "실패"}))
    fake_run2(fail, "20261123-100000_PARK-03", result("행동평가", case_id="PARK-03", step_status={"step_write": "성공", "step_ask": "미구현"}))
    check("v0.2-7 단계 실패 사례 수 1", 1, SUM(E.evaluate(fail, split="train"), "단계 실패 사례 수"))

    # 8. input_tokens · output_tokens · retries · 단계별 model 이 있는 실행 / 없는 실행
    rich, poor = t / "rich", t / "poor"
    fake_run2(rich, "20261123-100000_PARK-01", result(case_id="PARK-01"), condition="qwen",
              extra={"input_tokens": 70, "output_tokens": 30, "retries": 2},
              steps=[{"step": "step_triage", "status": "성공", "model": "qwen2.5-7b"},
                     {"step": "step_write", "status": "성공", "model": "claude-sonnet-5-5"}])
    fake_run2(poor, "20261123-100000_PARK-01", result(case_id="PARK-01"), condition="qwen")
    er, ep = E.evaluate(rich, split="train"), E.evaluate(poor, split="train")
    check("v0.2-8 있으면: 입력 토큰 70 · 출력 30 · 다시 묻기 2",
          (70, 30, 2), (SUM(er, "사례당 입력 토큰 (평균)"), SUM(er, "사례당 출력 토큰 (평균)"), SUM(er, "사례당 다시 묻기 횟수 (평균)")))
    check("v0.2-8 있으면: 단계 → 모델 표", True, "| step_triage | qwen2.5-7b |" in "\n".join(E.step_model_lines(er)))
    check("v0.2-8 없으면: 세 줄 모두 —", ["—", "—", "—"],
          [E.fmt(SUM(ep, n)) for n in ("사례당 입력 토큰 (평균)", "사례당 출력 토큰 (평균)", "사례당 다시 묻기 횟수 (평균)")])
    check("v0.2-8 없으면: models.llm 한 줄만", True, "단계별 모델 기록 없음 — models.llm: test-model" in E.report_md(ep))

    # 보고서: 평가 조건 칸 · 파일 이름에 구성 이름
    md, _ = E.save_report(r3, t / "reports")
    check("v0.2 보고서 맨 위 평가 조건 칸", True, all(s in md.read_text(encoding="utf-8") for s in
          ("## 평가 조건", "| 구성 (condition) | claude |", "| 반복 횟수 | 사례마다 최근 3회 |", "test-model", E.EVAL_VERSION)))
    check("v0.2 보고서 파일 이름에 구성", True, md.name.endswith("_claude_report.md"))
    # 실행마다 한 줄 csv (11/24 시은 님 요청)
    import csv as _csv2
    run_lines = list(_csv2.DictReader(r3["runs_csv"].open(encoding="utf-8-sig")))
    n_runs_all = sum(len(x) for x in r3["run_rows"])
    check("실행별 csv: 실행 수만큼 줄 · 파일 이름 _claude_runs.csv", (n_runs_all, True),
          (len(run_lines), r3["runs_csv"].name.endswith("_claude_runs.csv")))
    check("실행별 csv: rep(1 = 최신) · model_analysis 칸 있음", True,
          bool(run_lines) and run_lines[0]["rep"] == "1" and "model_analysis" in run_lines[0])
    # 실행별 csv 의 rag 칸 (11/25 시은 님 요청): run.json rag 칸 → 켬/끔, 비었으면 off
    check("실행별 csv: rag 칸 있음 · 옛 기록(rag 없음)은 off", True,
          bool(run_lines) and all(x.get("rag") == "off" for x in run_lines))
    check("rag_mode: 표 · 글자 · 빈 표 · 없음", ["numpy", "chroma", "off", "off"],
          [E.rag_mode({"rag": {"dense": "numpy"}}), E.rag_mode({"rag": " Chroma "}),
           E.rag_mode({"rag": {}}), E.rag_mode({})])
    # 실행별 csv 의 commit · fallback · quant · gpu 칸 (11/26 시은 님 요청) — 가짜 run.json 3종
    # 1. Claude 실행: qwen 칸 없음 → quant · gpu 빈칸
    # 2. Qwen 서버 실행: gpu 있음, load_in_4bit 없음 → quant 빈칸 · gpu 그대로, fallback 목록은 json 글자
    # 3. 옛 실행: code · fallback 없음 → commit 빈칸 · fallback "[]"
    info = t / "info"
    SHA = "0123456789abcdef0123456789abcdef01234567"
    fake_run2(info, "20261126-100000_PARK-01", result(case_id="PARK-01"), condition="claude",
              more={"code": {"commit": SHA}, "fallback": []})
    fake_run2(info, "20261126-100001_PARK-01", result(case_id="PARK-01"), condition="claude",
              more={"code": {"commit": SHA}, "fallback": ["step_events", "증거 정리"],
                    "qwen": {"gpu": "NVIDIA L4"}})
    fake_run2(info, "20261126-100002_PARK-01", result(case_id="PARK-01"), condition="claude")
    ei = E.evaluate(info, split="train", condition="claude", repeat=3)
    E.save_runs_csv(ei, t / "info_runs.csv")
    lines4 = {x["run_id"][-10:-8]: x for x in _csv2.DictReader((t / "info_runs.csv").open(encoding="utf-8-sig"))}
    pick4 = lambda x: (x["commit"], x["fallback"], x["quant"], x["gpu"])
    check("실행별 csv: 칸 순서 rag 뒤에 commit · fallback · quant · gpu", ["rag", "commit", "fallback", "quant", "gpu"],
          E.RUN_CSV_KEYS[E.RUN_CSV_KEYS.index("rag"):E.RUN_CSV_KEYS.index("rag") + 5])
    check("실행별 csv 4칸: Claude 실행 (qwen 없음)", (SHA, "[]", "", ""), pick4(lines4["00"]))
    check("실행별 csv 4칸: Qwen 서버 실행 (gpu 있음 · 4비트 없음)", (SHA, '["step_events", "증거 정리"]', "", "NVIDIA L4"),
          pick4(lines4["01"]))
    check("실행별 csv 4칸: 옛 실행 (code · fallback 없음)", ("", "[]", "", ""), pick4(lines4["02"]))
    # 12/31: member 칸 — 맨 끝 한 번만, 값은 run.json member
    check("실행별 csv: member 칸은 맨 끝 한 번", ("member", 1), (E.RUN_CSV_KEYS[-1], E.RUN_CSV_KEYS.count("member")))
    check("실행별 csv: member 값 (가짜 run.json 은 test)", ["test", "test", "test"], [lines4[k]["member"] for k in ("00", "01", "02")])
    check("run_info: 4비트 있으면 quant 그대로", True, E.run_info({"qwen": {"load_in_4bit": True}})["quant"])
    # temp_steps 는 fallback 을 먼저 읽고, 없으면 옛 키 '임시버전'
    check("temp_steps: fallback 먼저 · 없으면 임시버전 · 둘 다 없으면 None",
          [["step_events"], ["step_ask"], None],
          [E.temp_steps({"fallback": ["step_events"], "임시버전": ["step_ask"]}),
           E.temp_steps({"임시버전": ["step_ask"]}), E.temp_steps({})])
    check("temp_steps: 채점 줄도 fallback 을 읽음", ["step_events", "증거 정리"],
          next(r for r in ei["run_rows"][0] if r["run_id"].endswith("100001_PARK-01"))["temp_steps"])
    check("v0.2 비교 보고서 파일 이름", True,E.save_compare(cc, t / "reports").name.endswith("_compare_claude_mixed_qwen.md"))
    REPORT_SAMPLE = E.report_md(r4)                                 # 보고용 예시 (가짜 기록)
    COMPARE_SAMPLE = E.compare_conditions_md(cc)


# %% 10-2. 숫자 모양 (11/23 보람 결정) — 보고서 md · 터미널만 쉼표, csv 는 숫자 그대로
check("표기: 토큰 합 = 정수 + 쉼표", "213,459", E.show(213459.4, "tokens", "sum"))
check("표기: 토큰 평균 (가장 나쁨)", "21,346 (가장 나쁨 25,012)", E.cell(21345.9, 25012.2, key="tokens", how="mean"))
check("표기: 0.5 는 올림 (21,345.5 → 21,346)", "21,346", E.show(21345.5, "tokens", "mean"))
check("표기: 호출 수 평균 = 소수 한 자리", "5.3", E.show(5.3, "llm_calls", "mean"))
check("표기: 호출 수 합 = 정수", "1,053", E.show(1053, "llm_calls", "sum"))
check("표기: 시간 평균 33.45 → 33.5", "33.5", E.show(33.45, "seconds", "mean"))
check("표기: 시간 합 · 최대", ("334.5", "65.9", "1,234.5"),
      (E.show(334.5, "seconds", "sum"), E.show(65.9, "seconds_max", "max"), E.show(1234.5, "seconds", "sum")))
check("표기: 금지 단정 수 0", "0", E.show(0, "forbidden_8", "sum"))
check("표기: 비율 · CER 는 그대로", ("87.5%", "0.123"), (E.show(0.875, "chunk_recall", "mean"), E.show(0.1234, "cer", "mean")))
check("표기: 없음은 —", "—", E.show(None, "tokens", "mean"))
check("표기: 차이도 쉼표 (토큰)", "▲ -1,200", E.diff_text(3000, 1800, "tokens", "mean"))
with tempfile.TemporaryDirectory() as tmp:
    fake_run2(Path(tmp) / "r", "20261123-100000_PARK-01", result(case_id="PARK-01"), tokens=21345, seconds=33.45)
    ev_n = E.evaluate(Path(tmp) / "r", split="train")
    md, cs = E.save_report(ev_n, Path(tmp) / "reports")
    md_text = md.read_text(encoding="utf-8")
    check("표기: 보고서 md 는 쉼표 · 소수 한 자리", True, "| 토큰 (합) | 21,345 |" in md_text and "| 사례당 시간 초 (평균) | 33.5 |" in md_text)
    import csv as _csv
    row_csv = next(_csv.DictReader(cs.open(encoding="utf-8-sig")))
    check("표기: csv 는 숫자 그대로 (쉼표 없음)", ("21345", "33.45"), (row_csv["tokens"], row_csv["seconds"]))


# %% 11. 결과 표
print("| # | 시험 | 기대 | 실제 | 맞음 |")
print("|---|---|---|---|---|")
for i, (name, want, got, ok) in enumerate(RESULTS, 1):
    show = lambda v: f"{v:.3f}" if isinstance(v, float) else str(v)
    print(f"| {i} | {name} | {show(want)} | {show(got)} | {'✅' if ok else '❌'} |")
print(f"\n통과 {sum(ok for *_, ok in RESULTS)}/{len(RESULTS)}")
