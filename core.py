"""모든 단계가 같이 쓰는 도구 모음. Claude 호출, 파일 읽기, 단계 실행과 저장이 여기 있다.

API 키는 처음 Claude 를 부를 때 읽는다. 그래서 키가 없어도 불러오기와 시험은 할 수 있다.

단계 파일에서 쓰는 법:
    from core import call_llm, load_prompt, load_gold, LAW_CHUNKS, ELEMENTS, CATEGORIES
"""
import os, json, time, threading, subprocess
from pathlib import Path
from datetime import datetime, timezone, timedelta

from common.schemas import *          # CaseWork, CaseResult 같은 공통 데이터 모양을 전부 가져온다
assert SCHEMA_VERSION == "0.5"

import qwen_local

# 경로와 실행한 사람
ME = Path(__file__).resolve().parent              # 저장소 폴더
MEMBER = os.environ.get("HOMELEARN_MEMBER", "team")   # 실행 기록에 남는 이름. core.MEMBER = "sieun" 처럼 바꿔 쓴다

_who = threading.local()   # thread-local storage. run_case() 안에서만 쓰는 값

def set_member(name: str):
    """현재 스레드에서만 실행한 사람 이름은 정한다."""
    _who.name = name

def member() -> str:
    """현재 스레드에서 실행한 사람 이름을 돌려준다. 없으면 core.MEMBER"""
    return getattr(_who, "name", None) or MEMBER

DENSE = os.environ.get("HOMELEARN_DENSE", "off")
QWEN_SERVER_URL = os.environ.get("QWEN_SERVER_URL", "")      # 코랩 추론 서버 주소 (없으면 이 컴퓨터에서 직접)
QWEN_SERVER_TOKEN = os.environ.get("QWEN_SERVER_TOKEN", "")  # 서버가 확인하는 비밀 토큰
_server_qwen = {}   # 코랩 서버가 마지막으로 알려 준 Qwen 정보 (모델, revision, gpu)

_cfg = threading.local()

def set_analysis_llm(name: str):
    _cfg.llm = name

def analysis_llm() -> str:
    return getattr(_cfg, "llm", None) or ANALYSIS_LLM

def set_dense(mode: str):
    _cfg.dense = mode

def dense_mode() -> str:
    return getattr(_cfg, "dense", None) or DENSE
for sub in ["common/cases", "common/gold", "common/laws", "common/tables", "my_cases", "prompts", "runs"]:
    (ME / sub).mkdir(parents=True, exist_ok=True)

SWITCHES = {}

def register_switch(name: str, value):
    """실험 스위치 값을 SWITCHES 에 넣는다. save_run 이 run.json 의 switches 칸에 적는다"""
    SWITCHES[name] = value

# 실행 기록
NOTEBOOK = "HomeLearn"
MODEL = "claude-sonnet-5-5"                       # 팀에서 정하기 전까지 쓰는 임시 기본값
EFFORT = "medium"                                 # 생각 깊이. low, medium, high(API 기본), xhigh, max 중 하나
THINK_ROOM = 8000                                 # max_tokens 안에 생각과 답이 같이 들어가서 생각할 몫을 따로 더해 준다
RETRY_REASON_MAX = 300                            # 다시 묻는 이유를 남길 최대 글자 수
RUN_INFO = {                                      # run.json 에 그대로 들어간다
    "models": {"llm": MODEL},
    "model_settings": {"sdk": "anthropic 2.x (temperature 없음)", "effort": EFFORT, "think_room": THINK_ROOM},
    "prompts": {}, "rag": {}, "condition": "A",
}

class _Usage(threading.local):
    """스레드마다 따로 세는 사용량 기록."""
    def __init__(self):
        self.counts = {"llm_calls": 0, "tokens": 0, "input_tokens": 0, "output_tokens": 0, "retries": 0}
    def __getitem__(self, key):
        return self.counts[key]
    def __setitem__(self, key, value):
        self.counts[key] = value
    def __repr__(self):
        return str(self.counts)

class _ModelsUsed(threading.local):
    def __init__(self):
        self.names = []
    def append(self, name):
        self.names.append(name)
    def __len__(self):
        return len(self.names)
    def __getitem__(self, i):
        return self.names[i]
    def __repr__(self):
        return str(self.names)

USAGE = _Usage()
MODELS_USED = _ModelsUsed()
RETRY_REASONS = _ModelsUsed()                                    # 다시 물은 이유 목록 (12/15, 단계 기록에 남김)

# 분석 모델 선택 (Claude · Qwen 비교용). 자료 읽기는 언제나 Claude, 분석 4단계만 바꾼다
ANALYSIS_LLM = os.environ.get("HOMELEARN_ANALYSIS_LLM", "claude")   # "claude" 또는 "qwen"
QWEN_MODEL_ID = qwen_local.MODEL_ID


# Claude 호출
_client = None

def _get_key(name: str) -> str:
    """Colab 보안 비밀에서 먼저 찾고, 없으면 환경 변수에서 찾는다. 키 값은 출력하지 않는다."""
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

def _qwen_remote(messages, max_tokens):
    """코랩 추론 서버에 글 모양 메시지를 보내고, qwen_local.generate 와 같은 모양으로 돌려준다."""
    import urllib.request, urllib.error
    req = urllib.request.Request(QWEN_SERVER_URL.rstrip("/") + "/generate",
                                      data=json.dumps({"messages": messages, "max_tokens": max_tokens}).encode("utf-8"),
                                      headers={"Content-Type": "application/json", "X-Token": QWEN_SERVER_TOKEN},
                                      method="POST")
                                 
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError) as e:
        raise RuntimeError(f"Qwen 서버 호출 실패: ({type(e).__name__})") from None
    _server_qwen.update(d.get("qwen") or {})   # 서버가 알려 준 revision, gpu 저장
    return d["text"], d["n_in"], d["n_out"], d["cut"]

def _qwen_generate(system, msgs, max_tokens):
    """Claude의 내용을 글로 바꿔서 Qwen에 보낸다. 답 글, 입력 토큰 수, 새 토큰 수, 잘렸는지를 돌려준다."""
    messages = [{"role": "system", "content": system}] if system else []
    for m in msgs:
        content = m["content"]
        if isinstance(content, list):
            content = "".join(b.get("text", "") for b in content if b.get("type") == "text")
        messages.append({"role": m["role"], "content": content})
    if QWEN_SERVER_URL:
        return _qwen_remote(messages, max_tokens)
    return qwen_local.generate(messages, max_tokens)

def call_llm(prompt: str, model: str = MODEL, *, system: str = "", max_tokens: int = 2000,
                          images: list = None, schema=None, effort: str = None, use: str = None):
    """Claude 를 부르고 답을 돌려준다.

    schema(pydantic 모델)를 주면 답을 JSON 으로 읽어 검사한 뒤 dict 로 돌려준다.
    형식이 틀리거나 답이 잘리면 이유를 붙여 두 번까지 다시 묻고, 그래도 안 되면 예외를 낸다.
    schema 가 없으면 답 글을 그대로 돌려준다.

    images 는 [{"type": "image", "source": {...}}] 모양 목록이고 사진 단계에서 쓴다.
    max_tokens 는 답에 쓸 길이다. Sonnet 5.5 는 기본으로 생각을 하는데 그 토큰도 max_tokens 에 들어가서,
    실제 요청에는 THINK_ROOM 을 더해 보낸다. 요금은 실제로 쓴 만큼만 나간다.
    effort 를 안 주면 EFFORT 를 쓰고, "" 를 주면 아예 보내지 않는다. effort 를 모르는 다른 모델용이다.
    """
    qwen = use == "analysis" and analysis_llm() == "qwen"
    if qwen and images:
        raise ValueError("call_llm: Qwen 분석 모델에는 사진을 넣을 수 없습니다")
    effort = EFFORT if effort is None else effort
    extra = {"output_config": {"effort": effort}} if effort else {}
    msgs = [{"role": "user", "content": [*(images or []), {"type": "text", "text": prompt}]}]
    err = ""
    for attempt in range(3):
        if attempt:
            USAGE["retries"] += 1
            RETRY_REASONS.append(err[:RETRY_REASON_MAX].replace("\n", " "))        
        if qwen:
            text, n_in, n_out, cut = _qwen_generate(system, msgs, max_tokens)
        else:
            client = _client_once()
            r = client.messages.create(model=model, max_tokens=max_tokens + THINK_ROOM,
                                       system=system, messages=msgs, **extra)   # temperature 는 받지 않아서 안 넣는다
            text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
            n_in, n_out, cut = r.usage.input_tokens, r.usage.output_tokens, r.stop_reason == "max_tokens"
        USAGE["llm_calls"] += 1
        USAGE["tokens"] += n_in + n_out
        USAGE["input_tokens"] += n_in
        USAGE["output_tokens"] += n_out
        MODELS_USED.append(QWEN_MODEL_ID if qwen else model)
        if cut:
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


# 파일 읽기
def load_prompt(name: str) -> str:
    """prompts/{name}.txt 를 읽는다. 예: load_prompt("statements_v1")"""
    return (ME / "prompts" / f"{name}.txt").read_text(encoding="utf-8")

def load_case(case_id: str) -> CaseInput:
    """common/cases 에서 사례 폴더를 찾고, 없으면 my_cases 에서 찾아 CaseInput 을 만든다.
    input.json 에 적힌 파일이 하나라도 없으면 예외를 낸다."""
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
    """정답표를 읽는다. 없으면 빈 dict. 실행 중에는 scripted_answers 만 쓰고 나머지는 채점용이다."""
    path = ME / "common" / "gold" / f"{case_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

def load_tables():
    """법령 조각, 요건표, 분류표를 읽는다. 파일이 아직 없으면 빈 값을 주고, validate 는 그 검사를 건너뛴다."""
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

LAW_CHUNKS, ELEMENTS, CATEGORIES = load_tables()   # 단계 함수에서는 읽기만 한다

def load_object_types() -> set:
    """사물 명칭표(common/tables/object_types.csv)의 code 목록. 파일이 없으면 빈 값을 주고 검사를 건너뛴다."""
    path = ME / "common" / "tables" / "object_types.csv"
    if not path.exists():
        return set()
    import csv
    with path.open(encoding="utf-8-sig") as f:
        return {row["code"] for row in csv.DictReader(f) if row.get("code")}

OBJECT_TYPES = load_object_types()

_progress = threading.local()

def set_progress(fn):
    """단계가 시작, 끝날 때마다 부를 함수를 정한다. one 을 주면 끈다. 지금 이 스레드에만 걸린다.
    fn(step_name, status) 모양이고, 시작할 때는 status 가 None, 끝날 때는 "성공" 같은 상태다."""
    _progress.fn = fn

# 단계 실행과 저장
def safe_step(step, work: CaseWork) -> CaseWork:
    """단계 하나를 돌리고 결과를 step_status 와 log 에 남긴다. 예외가 나도 멈추지 않는다.
    NotImplementedError 면 "미구현", 다른 예외면 "실패"로 적고 errors 에 이유를 남긴다."""
    name, t0 = step.__name__, time.time()
    show = getattr(_progress, "fn", None)
    if show:
        show(name, None) # 시작 알림
    calls0, tokens0, retries0 = USAGE["llm_calls"], USAGE["tokens"], USAGE["retries"]
    in0, out0, used0 = USAGE["input_tokens"], USAGE["output_tokens"], len(MODELS_USED)
    why0 = len(RETRY_REASONS)
    try:
        work = step(work)
        status, error = "성공", None
    except NotImplementedError:
        status, error = "미구현", "미구현"
    except Exception as e:
        status, error = "실패", f"{type(e).__name__}: {e}"
        work.result.errors.append(f"{name}: {error}")
    work.result.step_status[name] = status
    if show:
        show(name, status) # 끝 알림
    used = sorted(set(MODELS_USED[used0:]))           # 이 단계에서 쓴 모델들
    work.log.append({"step": name, "status": status,
                     "model": ", ".join(used) or None,  # 모델을 안 쓴 단계는 None
                     "llm_calls": USAGE["llm_calls"] - calls0, "tokens": USAGE["tokens"] - tokens0,
                     "input_tokens": USAGE["input_tokens"] - in0, "output_tokens": USAGE["output_tokens"] - out0,
                     "retries": USAGE["retries"] - retries0,
                     "retry_reasons": RETRY_REASONS[why0:],
                     "seconds": round(time.time() - t0, 1), "error": error})
    return work

def run_condition() -> dict:
    """저장하는 순간의 모델 조합. 채점기·대시보드는 condition 으로 Claude 결과와 Qwen 결과를 나눈다."""
    qwen = analysis_llm() == "qwen"
    info = {"condition": "qwen" if qwen else "claude",
            "models": {"extract": MODEL, "analysis": qwen_local.MODEL_ID if qwen else MODEL}}

    if qwen:
        if QWEN_SERVER_URL:   # 코랩 서버가 만든 경우: 서버가 알려 준 정보
            info["qwen"] = {**_server_qwen, "via": "server"}
        else:                 # 이 컴퓨터에서 직접 만든 경우
                        info["qwen"] = {**qwen_local.SETTINGS, "revision": qwen_local.revision(), "gpu": qwen_local.gpu(), "via": "local"}
    return info

def code_info() -> dict:
    """실행한 코드의 커밋 SHA와, 커밋하지 않은 변경이 있는지(dirty)."""
    def git(*args):
        try:
            r = subprocess.run(["git", *args], cwd=ME, capture_output=True, text=True, timeout=5)
            return r.stdout.strip() if r.returncode == 0 else None
        except Exception:
            return None

    sha = git("rev-parse", "HEAD")
    status = git("status", "--porcelain", "--untracked-files=no")
    return {"commit": sha, "dirty": None if status is None else bool(status)}

def save_run(work: CaseWork) -> Path:
    """runs/날짜-시각_사례ID/ 폴더에 result.json 과 run.json 을 저장하고 그 폴더를 돌려준다.
    runs/ 는 깃에 올리지 않는다."""
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d-%H%M%S")
    run_dir, n = ME / "runs" / f"{stamp}_{work.result.case_id}", 1
    while run_dir.exists():                                  # 같은 초에 또 돌려도 덮어쓰지 않게 번호를 붙인다
        n += 1
        run_dir = ME / "runs" / f"{stamp}_{work.result.case_id}-{n}"
    run_dir.mkdir(parents=True)
    (run_dir / "result.json").write_text(work.result.model_dump_json(indent=2), encoding="utf-8")
    version_file = ME / "common" / "VERSION.txt"
    run = {
        "run_id": run_dir.name, "case_id": work.result.case_id, "member": work.result.member,        
        "schema_version": SCHEMA_VERSION,
        "common_version": version_file.read_text().strip() if version_file.exists() else None,
        "notebook": NOTEBOOK, "status": work.result.status, "route": work.result.route,
        **RUN_INFO,
        **run_condition(),
        "code": code_info(),
        "rag": {"dense": dense_mode(), **work.notes.get("rag", {})},
        "switches": dict(SWITCHES),
        "ask": work.notes.get("ask"),                   # ask 단계 질문 기록 (모드 · 질문 · 답 상태 · 반려/재시도)
        "events_groups_history": work.notes.get("events_groups_history"),   # 사건 정리 회차마다 요건 묶음 기록
        "prompts": work.notes.get("prompts", {}),      # 단계마다 쌓인 프롬프트 버전 (RUN_INFO 의 빈 값을 덮어씀)
        "answer_mode": work.answer_mode,                # scripted · human
        "run_mode": work.notes.get("run_mode"),         # py_fixed · graph_fixed (실행한 쪽이 적음)
        "fallback": work.notes.get("임시버전", []),
        "cache": work.notes.get("cache", {}),
        "steps": work.log,
        "total": {"llm_calls": sum(s["llm_calls"] for s in work.log),
                  "tokens": sum(s["tokens"] for s in work.log),
                  "input_tokens": sum(s.get("input_tokens", 0) for s in work.log),
                  "output_tokens": sum(s.get("output_tokens", 0) for s in work.log),
                  "retries": sum(s.get("retries", 0) for s in work.log),
                  "seconds": round(sum(s["seconds"] for s in work.log), 1)},
    }
    (run_dir / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    return run_dir