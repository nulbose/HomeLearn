"""정답표(common/gold)의 음성 문장에 spans(AUDIO-01:시작-끝 초)를 채운다.

정답표 문장 중 "todo" 가 남은 것만 골라, 받아쓰기 파일(common/cases/사례/AUDIO-01.transcript.json)의
발화 중 글자가 가장 비슷한 것을 찾아 그 시작-끝 초를 제안한다.

    python tools/audio_spans.py PARK-01            # 제안만 보여 준다 (파일은 안 바뀜)
    python tools/audio_spans.py PARK-01 --write    # 확인한 뒤 정답표에 저장한다
"""
import json, re, sys
from difflib import SequenceMatcher
from pathlib import Path

ME = Path(__file__).resolve().parent.parent
OK = 0.8                       # 이 비슷함 이상이면 저장한다. 낮으면 손으로 확인하라고 알려 준다

def norm(text):
    """띄어쓰기·문장부호를 빼고 비교한다. '니 차'와 '네 차' 같은 작은 차이는 비슷함 점수가 알아서 깎는다."""
    return re.sub(r"[^가-힣A-Za-z0-9]", "", text)

def best_match(text, utterances):
    """정답표 문장과 글자가 가장 비슷한 발화와 그 비슷함(0~1)을 돌려준다."""
    # [(1.00, {발화 1}), (0.12, {발화 2}), (0.08, {발화 3}), (0.95, {발화 4}), ...] 
    scored = [(SequenceMatcher(None, norm(text), norm(u["text"])).ratio(), u) for u in utterances]
    return max(scored, key=lambda x: x[0])

def fill(case_id, write=False):
    gold_path = ME / "common" / "gold" / f"{case_id}.json"
    tr_path = ME / "common" / "cases" / case_id / "AUDIO-01.transcript.json"
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    utterances = json.loads(tr_path.read_text(encoding="utf-8"))["result"]["utterances"]
    todos = [s for v in gold.values() if isinstance(v, list)       # 정답표 안의 목록들 중
             for s in v if isinstance(s, dict) and "todo" in s]    # todo 가 남은 칸만
    if not todos:
        print(f"{case_id}: 채울 칸이 없어요")
    changed = 0
    for s in todos:
        score, u = best_match(s["text"], utterances)
        span = f"AUDIO-01:{u['start']}-{u['end']}"
        mark = "✅" if score >= OK else "⚠️ 손으로 확인"
        print(f"{mark} 대본 {s.get('audio_script_line')}줄  비슷함 {score:.2f}  →  {span}")
        print(f"     정답표: {s['text']}")
        print(f"     받아쓰기: {u['text']}\n")
        
        if write and score >= OK:
            s["spans"] = [span]
            del s["todo"]
            changed += 1
    if write:
        gold_path.write_text(json.dumps(gold, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{case_id}: {changed}칸 저장")


if __name__ == "__main__":
    fill(sys.argv[1], write="--write" in sys.argv)