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
check("정밀도: 쓰인 카드 4장 중 must∪nice 3장", 3 / 4, E.chunk_precision(r, MUST, NICE))
check("엉뚱한 카드", ["민법-217-1"], E.stray_cards(r, MUST, NICE))
check("놓친 묶음", [["형법-366"]], E.missed_groups(r, MUST))
check("must 가 비면 재현율 —", None, E.chunk_recall(r, []))
check("카드가 없으면 정밀도 —", None, E.chunk_precision(result(), MUST, NICE))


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


# %% 11. 결과 표
print("| # | 시험 | 기대 | 실제 | 맞음 |")
print("|---|---|---|---|---|")
for i, (name, want, got, ok) in enumerate(RESULTS, 1):
    show = lambda v: f"{v:.3f}" if isinstance(v, float) else str(v)
    print(f"| {i} | {name} | {show(want)} | {show(got)} | {'✅' if ok else '❌'} |")
print(f"\n통과 {sum(ok for *_, ok in RESULTS)}/{len(RESULTS)}")
