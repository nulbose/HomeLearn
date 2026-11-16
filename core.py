"""공통 도구 (담당 A) — 모든 단계가 같이 쓰는 도구 모음.

가이드 v0.4 1번 셀을 저장소 구조에 맞게 옮긴 것.
바뀐 점: ① 경로 ME = 저장소 폴더  ② call_llm = Claude 호출 구현  ③ 키는 처음 호출할 때 읽음

단계 파일에서 쓰는 법:
    from core import call_llm, load_prompt, load_gold, LAW_CHUNKS, ELEMENTS, CATEGORIES
"""
import os, json, time
from pathlib import Path
from datetime import datetime, timezone, timedelta

from common.schemas import *          # 공통 데이터 모양 (CaseWork, CaseResult, ...)
assert SCHEMA_VERSION == "0.5"

# ===== 경로 · 이름 =====
ME = Path(__file__).resolve().parent              # 저장소 폴더 (/content/HomeLearn)
MEMBER = os.environ.get("HOMELEARN_MEMBER", "team")   # 노트북에서 core.MEMBER = "sieun" 처럼 바꿈
for sub in ["common/cases", "common/gold", "common/laws", "common/tables", "my_cases", "prompts", "runs"]:
    (ME / sub).mkdir(parents=True, exist_ok=True)

# ===== 실행 기록 =====
NOTEBOOK = "HomeLearn"
MODEL = "claude-sonnet-5-5"                       # 팀 합의 전 임시 기본값
EFFORT = "medium"                                 # 생각 깊이: low · medium · high(API 기본) · xhigh · max
THINK_ROOM = 8000                                 # 생각 토큰 여유분. max_tokens 에 생각 + 답이 같이 들어가서 더해 줌
RUN_INFO = {                                      # run.json 에 그대로 들어감
    "models": {"llm": MODEL},
    "model_settings": {"sdk": "anthropic 2.x (temperature 없음)", "effort": EFFORT, "think_room": THINK_ROOM},
    "prompts": {}, "rag": {}, "condition": "A",
}
USAGE = {"llm_calls": 0, "tokens": 0}             # call_llm 이 부를 때마다 늘림


# ===== Claude 호출 =====
_client = None

def _get_key(name: str) -> str:
    """키를 Colab 보안 비밀 → 환경 변수 순서로 찾는다. 키는 출력하지 않는다."""
    try:
        from google.colab import userdata
        key = userdata.get(name)
        if key:
            return key
    except Exception:
        pass
    key = os.environ.get(name)
    if not key:
        raise RuntimeError(f"{name} 가 없습니다. Colab 보안 비밀에 넣고 노트북 액세스를 켜세요.")
    return key

def _client_once():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(api_key=_get_key("ANTHROPIC_API_KEY"), max_retries=2, timeout=60)
    return _client

def call_llm(prompt: str, model: str = MODEL, *, system: str = "", max_tokens: int = 2000,
             images: list = None, schema=None, effort: str = None):
    """Claude 호출.
    - 기본: 답 글(str)을 돌려준다.
    - schema(pydantic 모델)를 주면 JSON 으로 읽어 검사하고 dict 를 돌려준다.
      형식이 틀리거나 답이 잘리면 이유를 붙여 최대 2번 다시 요청하고, 그래도 안 되면 예외.
    - images: [{"type": "image", "source": {...}}] 형태 목록 (사진 단계에서 사용)
    - max_tokens: '답'에 쓸 길이. Sonnet 5.5 는 기본으로 생각(thinking)을 하고 그 토큰도 max_tokens 에 들어가므로
      실제 요청에는 THINK_ROOM 만큼 더해서 보낸다 (요금은 실제로 쓴 만큼만).
    - effort: 생각 깊이. 안 주면 EFFORT. "" 를 주면 보내지 않음 (effort 를 모르는 다른 모델용)
    """
    client = _client_once()
    effort = EFFORT if effort is None else effort
    extra = {"output_config": {"effort": effort}} if effort else {}
    msgs = [{"role": "user", "content": [*(images or []), {"type": "text", "text": prompt}]}]
    err = ""
    for _ in range(3):
        r = client.messages.create(model=model, max_tokens=max_tokens + THINK_ROOM,  # 생각 + 답
                                   system=system, messages=msgs, **extra)       # temperature 는 받지 않음
        USAGE["llm_calls"] += 1
        USAGE["tokens"] += r.usage.input_tokens + r.usage.output_tokens
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        if r.stop_reason == "max_tokens":
            err = "답이 최대 길이에서 잘렸습니다. 필요한 칸만 더 짧게 쓰세요."
        elif schema is None:
            return text
        else:
            try:
                raw = text[text.find("{"): text.rfind("}") + 1]
                return schema.model_validate(json.loads(raw)).model_dump()
            except Exception as e:
                err = f"JSON 형식 오류: {e}. 형식에 맞는 JSON 만 다시 쓰세요."
        msgs += [{"role": "assistant", "content": text or "(빈 답)"}, {"role": "user", "content": err}]
    raise ValueError(f"call_llm: 3번 모두 형식에 맞는 답을 받지 못함 — {err}")


# ===== 파일 읽기 =====
def load_prompt(name: str) -> str:
    """prompts/{name}.txt 를 읽는다. 예: load_prompt("statements_v1")"""
    return (ME / "prompts" / f"{name}.txt").read_text(encoding="utf-8")

def load_case(case_id: str) -> CaseInput:
    """common/cases (없으면 my_cases) 에서 input.json 을 읽어 CaseInput 을 만든다. 파일이 없으면 예외."""
    folder = ME / "common" / "cases" / case_id
    if not folder.exists():
        folder = ME / "my_cases" / case_id
    data = json.loads((folder / "input.json").read_text(encoding="utf-8"))
    files = {sid: str(folder / name) for sid, name in data.get("files", {}).items()}
    for path in files.values():
        if not Path(path).exists():
            raise FileNotFoundError(path)
    return CaseInput(case_id=data["case_id"], question=data.get("question", ""), files=files)

def load_gold(case_id: str) -> dict:
    """정답표. 실행 중에는 scripted_answers 만 쓴다. 없으면 빈 dict."""
    path = ME / "common" / "gold" / f"{case_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

def load_tables():
    """공통 표 세 개를 읽는다. 파일이 아직 없으면 빈 값 (validate 는 그 검사를 건너뜀)."""
    common = ME / "common"
    chunks, elements, categories = {}, {}, set()
    law_file = common / "laws" / "law_chunks.jsonl"
    if law_file.exists():
        for line in law_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                chunks[row["chunk_id"]] = row
    el_file = common / "tables" / "elements.json"
    if el_file.exists():
        elements = {e["req_id"]: e for e in json.loads(el_file.read_text(encoding="utf-8"))["elements"]}
    cat_file = common / "tables" / "categories.csv"
    if cat_file.exists():
        import csv
        with cat_file.open(encoding="utf-8-sig") as f:
            categories = {row["code"] for row in csv.DictReader(f)}
    return chunks, elements, categories

LAW_CHUNKS, ELEMENTS, CATEGORIES = load_tables()   # 단계 함수에서 읽기만 한다

def load_object_types() -> set:
    """사물 명칭표(common/tables/object_types.csv)의 code 목록. 파일이 없으면 빈 값 (검사를 건너뜀)."""
    path = ME / "common" / "tables" / "object_types.csv"
    if not path.exists():
        return set()
    import csv
    with path.open(encoding="utf-8-sig") as f:
        return {row["code"] for row in csv.DictReader(f) if row.get("code")}

OBJECT_TYPES = load_object_types()


# ===== 단계 실행 · 저장 =====
def safe_step(step, work: CaseWork) -> CaseWork:
    """단계 하나를 실행하고 결과를 step_status 와 log 에 남긴다. 예외가 나도 멈추지 않는다.
    NotImplementedError → "미구현", 그 밖의 예외 → "실패" (errors 에 "단계: 이유")."""
    name, t0 = step.__name__, time.time()
    calls0, tokens0 = USAGE["llm_calls"], USAGE["tokens"]
    try:
        work = step(work)
        status, error = "성공", None
    except NotImplementedError:
        status, error = "미구현", "미구현"
    except Exception as e:
        status, error = "실패", f"{type(e).__name__}: {e}"
        work.result.errors.append(f"{name}: {error}")
    work.result.step_status[name] = status
    work.log.append({"step": name, "status": status,
                     "llm_calls": USAGE["llm_calls"] - calls0, "tokens": USAGE["tokens"] - tokens0,
                     "seconds": round(time.time() - t0, 1), "error": error})
    return work

def save_run(work: CaseWork) -> Path:
    """runs/{날짜-시각}_{사례ID}/ 에 result.json 과 run.json 을 저장한다. (runs/ 는 깃에 올라가지 않음)"""
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d-%H%M%S")
    run_dir, n = ME / "runs" / f"{stamp}_{work.result.case_id}", 1
    while run_dir.exists():                                  # 같은 초에 다시 돌린 경우 덮어쓰지 않음
        n += 1
        run_dir = ME / "runs" / f"{stamp}_{work.result.case_id}-{n}"
    run_dir.mkdir(parents=True)
    (run_dir / "result.json").write_text(work.result.model_dump_json(indent=2), encoding="utf-8")
    version_file = ME / "common" / "VERSION.txt"
    run = {
        "run_id": run_dir.name, "case_id": work.result.case_id, "member": MEMBER,
        "schema_version": SCHEMA_VERSION,
        "common_version": version_file.read_text().strip() if version_file.exists() else None,
        "notebook": NOTEBOOK, "status": work.result.status, "route": work.result.route,
        **RUN_INFO,
        "steps": work.log,
        "total": {"llm_calls": sum(s["llm_calls"] for s in work.log),
                  "tokens": sum(s["tokens"] for s in work.log),
                  "seconds": round(sum(s["seconds"] for s in work.log), 1)},
    }
    (run_dir / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    return run_dir
