"""판례 창고 수집 — 국가법령정보센터 Open API로 판례를 찾아 판결요지만 모아 둡니다 (PREP 판례 구축) — v0.1

하는 일
    0) 고른 판례(rawdata/판례/picked_cases.txt)를 사건번호로 직접 찾고 (검색어에 안 걸려도 창고에 들어가게)
    1) 검색어마다 판례 목록을 찾고 (판례 목록 조회 API)
    2) 판례마다 본문을 불러 (판례 본문 조회 API)
    3) 판결요지만 꺼내 rawdata/판례/case_bank.jsonl 에 한 판례 한 줄로 모읍니다.
    첫 요청이 https 로 안 되면 "https 실패" 안내만 찍고 멈춥니다 (http 로 바꿀지는 보람 님이 정함).
    ⚠ law_chunks.jsonl(근거 카드)에는 넣지 않습니다. 창고만 채웁니다.
      근거 카드에 넣을 판례는 보람 님이 고른 뒤 make_case_chunks.py 로 따로 만듭니다.

실행 (API 인증값이 있어야 해서 보람 님이 직접 돌립니다)
    맥 (터미널, common/laws 폴더에서):
        export LAW_OC=받은인증값
        python3 precedent/fetch_cases.py
    VS Code 셀(Run Cell): 셀을 위에서부터 실행하면 마지막 셀에서 "국가법령정보센터 인증값(OC)" 입력창이 떠요.
        거기에 붙여 넣고 Enter (글자는 화면에 안 보여요). 터미널의 export 는 셀 실행에 안 들어갈 수 있어서 입력창으로 받아요.
        LAW_OC 가 이미 있으면 입력창 없이 바로 시작해요. 터미널(python3 precedent/fetch_cases.py)에서도 export 를 안 했으면 같은 입력창이 떠요.
    Colab: 왼쪽 열쇠(보안 비밀)에 이름 LAW_OC 로 값을 넣고 "노트북 액세스"를 켠 뒤
        from google.colab import userdata; import os; os.environ["LAW_OC"] = userdata.get("LAW_OC")
        !python precedent/fetch_cases.py
    다시 돌리면: 이미 창고에 있는 판례는 본문을 다시 부르지 않고, 새로 찾은 검색어만 덧붙입니다.

인증값 규칙
    - LAW_OC 환경 변수에서 읽고, 없으면 입력창(getpass)으로 받아 이 실행의 환경 변수(os.environ["LAW_OC"])에만 넣습니다.
      코드·파일·화면·로그 어디에도 값을 적거나 찍지 않고, 파일로 저장하지 않습니다.
    - 저장하는 원본 응답에 인증값이 섞여 오면(판례상세링크 등) "OC_HIDDEN" 으로 바꿔서 저장합니다.
    - 오류가 나도 요청 주소(인증값이 들어 있음)는 찍지 않습니다.

확인한 공식 가이드 (11/23 확인)
    - 판례 목록 조회: https://open.law.go.kr/LSO/openApi/guideResult.do?htmlName=precListGuide
        요청 http://www.law.go.kr/DRF/lawSearch.do?target=prec
        변수 OC(필수) · target=prec(필수) · type=HTML/XML/JSON(필수) · search(1 판례명 · 2 본문검색 · 3 참조판례)
             query · display(기본 20, 최대 100) · page · org(대법원 400201, 하위법원 400202) · sort(ddes 선고일자 내림차순 기본) …
        응답 칸 totalCnt · page · prec id · 판례일련번호 · 사건명 · 사건번호 · 선고일자 · 법원명 · 법원종류코드
             · 사건종류명 · 판결유형 · 선고 · 데이터출처명 · 판례상세링크
    - 판례 본문 조회: https://open.law.go.kr/LSO/openApi/guideResult.do?htmlName=precInfoGuide
        요청 http://www.law.go.kr/DRF/lawService.do?target=prec
        변수 OC(필수) · target=prec(필수) · type(필수) · ID(필수, 판례 일련번호) · LM(판례명)
        응답 칸 판례정보일련번호 · 사건명 · 사건번호 · 선고일자 · 선고 · 법원명 · 법원종류코드 · 사건종류명
             · 사건종류코드 · 판결유형 · 판시사항 · 판결요지 · 참조조문 · 참조판례 · 판례내용
    - 주소: 가이드는 http, 11/23 https 200 확인 → https 로 씀 (1-5). 첫 요청이 https 로 안 되면 멈춤.
    - 사건번호로 찾기: 목록 조회의 nb 변수 (가이드 예시 lawSearch.do?…&target=prec&nb=2009느합133,2010느합21)
    - 가이드에 응답 예시(XML 뿌리 이름 등)가 없어서, 칸은 위 이름으로만 찾습니다 (뿌리 이름에 기대지 않음).
      처음 실제로 돌린 뒤 raw/ 의 응답 하나를 열어 칸 이름이 같은지 꼭 확인해 주세요.
"""

# %% 1. 준비 ---------------------------------------------------------------
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()   # 이 묶음 폴더 (common/laws/precedent, 셀 실행이면 지금 폴더)
ROOT = HERE.parent                                         # common/laws 폴더 (law_chunks.jsonl · index/ · rawdata/ 가 있는 곳)
CASE_DIR = ROOT / "rawdata" / "판례"          # 1-1. 판례 자료 폴더 (⚠ common/cases/ 는 시험 사례 자리라 쓰지 않음)
RAW_DIR = CASE_DIR / "raw"                     # 1-2. API 원본 응답 (인증값은 지우고 저장)
BANK = CASE_DIR / "case_bank.jsonl"            # 1-3. 꺼낸 결과 (판례 한 개 = 한 줄)
PICKED = CASE_DIR / "picked_cases.txt"         # 1-4. 보람 님이 고른 판례 (사건번호로 직접 찾음 · make_case_chunks.py 도 씀)
BANK_APT = CASE_DIR / "case_bank_apt.jsonl"    # 1-4-1. 공동주택 후보 창고 (11/26, fetch_apt_cases.py 가 채움)
PICKED_APT = CASE_DIR / "picked_cases_apt.txt" # 1-4-2. 공동주택 판례 고른 목록 (11/26 보람 확정 15건)

# 1-5. API 주소: 가이드는 http 지만, 11/23 총괄이 https 응답 200을 확인해서 https 로 씀 (인증값이 암호화돼서 감)
#      https 가 안 되면 여기서 http 로 바꾸지 말고, 보람 님이 정한 뒤 바꿔요.
LIST_URL = "https://www.law.go.kr/DRF/lawSearch.do"    # 판례 목록 조회
BODY_URL = "https://www.law.go.kr/DRF/lawService.do"   # 판례 본문 조회


# %% 2. 고치기 쉬운 값 (검색어 · 개수 · 쉬는 시간) -------------------------------
QUERIES = [                                     # 2-1. 검색어 목록 (총괄 지시 11/23). 줄을 더하거나 빼면 됨
    "협박", "해악의 고지", "모욕", "명예훼손 공연성", "단체 채팅방", "재물손괴",
    "층간소음", "수인한도", "일반교통방해", "업무방해 위력", "주차", "승강기",
    "공동주택 관리규약", "간접흡연", "반려견 목줄",
]
MAX_PER_QUERY = 20       # 2-2. 검색어마다 가져올 최대 판례 수 (한 번 요청으로 받음, API 최대 100)
SEARCH_SCOPE = 2         # 2-3. 1 = 판례명(사건명)에서만 찾음 · 2 = 본문에서 찾음.
                         #      "해악의 고지"·"수인한도" 같은 말은 사건명에 거의 없어서 2(본문)로 둠
COURT_ORG = ""           # 2-4. "" = 모든 법원 · "400201" = 대법원만 · "400202" = 하위법원만
SLEEP_SEC = 1.0          # 2-5. 요청 사이 쉬는 시간(초) — 서버에 부담 주지 않게
TIMEOUT_SEC = 30         # 2-6. 한 요청을 기다리는 최대 시간(초)


# %% 3. 인증값 읽기 · 원본에서 인증값 지우기 -------------------------------------
def get_oc(ask=True):
    """인증값: ① LAW_OC 환경 변수 → ② 없으면 입력창(getpass, 글자 안 보임)으로 받아 os.environ["LAW_OC"]에만 넣음.
    입력을 안 하면(빈 값 · 창 닫힘) None. 값은 어디에도 찍지 않고 파일로 저장하지 않음"""
    oc = os.environ.get("LAW_OC", "").strip()
    if not oc and ask:
        import getpass
        try:
            oc = getpass.getpass("국가법령정보센터 인증값(OC): ").strip()
        except (EOFError, KeyboardInterrupt):                            # 입력창을 닫거나 입력할 곳이 없을 때
            oc = ""
        if oc:
            os.environ["LAW_OC"] = oc                                   # 이 실행 안에서만 (파일에 안 남음)
    return oc or None


def hide_oc(text, oc):
    """원본 응답 글에 인증값이 들어 있으면 OC_HIDDEN 으로 바꿈 (예: 판례상세링크의 OC=…)"""
    if oc:
        text = text.replace(oc, "OC_HIDDEN")
    return re.sub(r"(OC=)[A-Za-z0-9_.\-]+", r"\1OC_HIDDEN", text)       # 값 글자만 바꿈 (뒤의 ]]> · & 같은 XML 표시는 그대로)


def fetch_xml(url, params, oc):
    """API 한 번 부르기 → 응답 글(str). 오류가 나면 주소를 찍지 않고 None"""
    query = urllib.parse.urlencode({"OC": oc, **params})
    try:
        with urllib.request.urlopen(f"{url}?{query}", timeout=TIMEOUT_SEC) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception as e:                                       # 오류 글에 주소(인증값)가 섞일 수 있어 종류만 보여 줌
        print(f"  ⚠ 요청 실패 ({type(e).__name__}) — 잠시 뒤 다시 돌려 보세요")
        return None


# %% 4. 응답에서 칸 꺼내기 (가이드의 칸 이름으로만 찾음) ---------------------------
def _text(el, tag):
    """el 안(어느 깊이든)에서 tag 칸의 글자. 없으면 빈 글"""
    found = el.find(f".//{tag}")
    return (found.text or "").strip() if found is not None else ""


def api_error(xml_text):
    """API 가 거절한 응답이면 (result 글, msg 글), 아니면 None.
    예) <Response><result>사용자 정보 검증에 실패하였습니다.</result><msg>… IP주소 및 도메인주소를 등록해 주세요.</msg></Response>
    정상 응답(PrecSearch · PrecService)에는 <result> 칸이 없음 (11/23 실제 응답으로 확인)"""
    if "검증에 실패" in xml_text:
        m_r = re.search(r"<result>(.*?)</result>", xml_text, re.S)
        m_m = re.search(r"<msg>(.*?)</msg>", xml_text, re.S)
        return (m_r.group(1).strip() if m_r else "사용자 정보 검증에 실패", m_m.group(1).strip() if m_m else "")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    result = root.find(".//result")
    if result is None or root.find(".//판례일련번호") is not None or root.find(".//판결요지") is not None:
        return None
    return ((result.text or "").strip(), _text(root, "msg"))


def parse_list(xml_text):
    """목록 응답 → [{판례일련번호, 사건명, 사건번호, 선고일자, 법원명, 판결유형, 선고}, ...] 와 totalCnt"""
    root = ET.fromstring(xml_text)
    items = []
    for el in root.iter():
        if el.find("판례일련번호") is not None:                   # 판례 한 건 = '판례일련번호' 칸을 바로 아래 가진 묶음
            items.append({k: _text(el, k) for k in
                          ("판례일련번호", "사건명", "사건번호", "선고일자", "법원명", "판결유형", "선고")})
    total = _text(root, "totalCnt")
    return items, int(total) if total.isdigit() else None


def clean_summary(s):
    """판결요지 글: 줄바꿈 표시(<br/>)만 줄바꿈으로 바꾸고 앞뒤 빈칸을 뺌. 낱말은 한 글자도 안 고침"""
    s = re.sub(r"<br\s*/?>", "\n", s or "", flags=re.I)
    return "\n".join(line.strip() for line in s.splitlines()).strip()


def parse_body(xml_text):
    """본문 응답 → {사건명, 사건번호, 선고일자, 법원명, 판결유형, 선고, 판결요지, 판시사항}
    판시사항(11/26 추가): 판결요지가 비어 있는 판례는 판시사항으로 조각을 만들어서 (보람 결정 11/26)"""
    root = ET.fromstring(xml_text)
    out = {k: _text(root, k) for k in ("사건명", "사건번호", "선고일자", "법원명", "판결유형", "선고")}
    out["판결요지"] = clean_summary(_text(root, "판결요지"))
    out["판시사항"] = clean_summary(_text(root, "판시사항"))
    return out


def iso_date(s):
    """선고일자 '20090312' · '2009.03.12' → '2009-03-12' (모양이 다르면 그대로)"""
    d = re.sub(r"\D", "", s or "")
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) == 8 else (s or "")


def public_link(prec_id):
    """사람이 여는 판례 화면 주소 (인증값 없음).
    ⚠ 가이드에 없는 주소라, 처음 돌린 뒤 하나를 브라우저로 열어 맞는지 확인해 주세요"""
    return f"https://www.law.go.kr/precInfoP.do?precSeq={prec_id}"


# %% 5. 창고 읽기 · 쓰기 (같은 판례는 한 줄만) ------------------------------------
def load_bank(path=None):
    """{판례일련번호: 줄} — 파일이 없으면 빈 창고 (path 를 안 주면 BANK)"""
    path = path or BANK
    if not Path(path).exists():
        return {}
    rows = [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    return {r["판례일련번호"]: r for r in rows}


def save_bank(bank, path=None):
    """선고일 최신 순으로 저장 (같으면 사건번호 순 → 늘 같은 순서)"""
    path = path or BANK
    rows = sorted(bank.values(), key=lambda r: (r["선고일"], r["사건번호"]), reverse=True)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def same_case_key(court, case_no, date):
    """같은 판결인지 보는 열쇠: (법원, 사건번호 빈칸 뺌, 선고일 YYYY-MM-DD)
    API에는 같은 판결이 판례일련번호만 달리 두 번 있는 경우가 있음 (11/23 창고 244건 중 8쌍)"""
    return (court or "", re.sub(r"\s+", "", case_no or ""), iso_date(date))


def dedupe_bank(bank):
    """창고 안 같은 판결 여러 줄 → 한 줄 (판결요지 있는 쪽 · 일련번호가 작은 쪽을 남기고 찾은 검색어는 합침). 합친 수"""
    groups = {}
    for pid, r in bank.items():
        groups.setdefault(same_case_key(r["법원"], r["사건번호"], r["선고일"]), []).append(pid)
    merged = 0
    for pids in groups.values():
        if len(pids) < 2:
            continue
        pids.sort(key=lambda p: (not bank[p]["판결요지 있음"], int(p) if str(p).isdigit() else 0))
        keep = bank[pids[0]]
        for p in pids[1:]:
            for q in bank[p]["찾은 검색어"]:
                if q not in keep["찾은 검색어"]:
                    keep["찾은 검색어"].append(q)
            del bank[p]
            merged += 1
    return merged


def bank_row(prec_id, item, body, query):
    """창고 한 줄 (칸: 사건번호 · 법원 · 선고일 · 사건명 · 판결요지 · 링크 · 찾은 검색어 · 판결요지 있음)"""
    summary = body.get("판결요지", "")
    return {
        "판례일련번호": prec_id,
        "사건번호": body.get("사건번호") or item.get("사건번호", ""),
        "법원": body.get("법원명") or item.get("법원명", ""),
        "선고일": iso_date(body.get("선고일자") or item.get("선고일자", "")),
        "사건명": body.get("사건명") or item.get("사건명", ""),
        "판결유형": body.get("판결유형") or item.get("판결유형", ""),      # 판결 / 결정 (근거 카드 doc_id 만들 때 씀)
        "판결요지": summary,                                              # 원문 그대로 (없으면 "")
        "링크": public_link(prec_id),
        "찾은 검색어": [query],
        "판결요지 있음": bool(summary),
    }


# %% 6. 고른 판례 목록 읽기 (picked_cases.txt) ----------------------------------
def norm_no(s):
    """사건번호 비교용: 빈칸 빼기"""
    return re.sub(r"\s+", "", s or "")


def read_picked(path=None):
    """picked_cases.txt → [{"court", "no", "picks", "seq"}, ...]
    한 줄 모양: "법원 사건번호 [요지번호] [일련번호:N]"   예) 대법원 2007도606 1,3   · 대법원 2022도9187
      요지번호를 안 적으면 판결요지 전체, 적으면 그 번호의 [n] 만 넣음 (make_case_chunks.py)
      일련번호:N (11/26) = 같은 판결이 API에 일련번호 둘로 있을 때 쓸 것 하나를 고름 (예: 2021가합24985 일련번호:614671)
      '#' 뒤는 메모, 빈 줄은 무시"""
    path = Path(path or PICKED)
    out = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split("#")[0].split()
        if len(parts) < 2:
            continue
        seq = next((p.split(":", 1)[1] for p in parts[2:] if p.startswith("일련번호:")), None)
        rest = [p for p in parts[2:] if not p.startswith("일련번호:")]
        picks = [int(x) for x in rest[0].split(",")] if rest else None
        out.append({"court": parts[0], "no": norm_no(parts[1]), "picks": picks, "seq": seq})
    return out


# %% 7. 모으기 --------------------------------------------------------------
class HttpsFailed(Exception):
    """첫 요청이 https 로 안 될 때 — http 로 바꿀지는 보람 님이 정함"""


class ApiRefused(Exception):
    """API 가 요청을 거절함 (예: 사용자 검증 실패 = 이 컴퓨터 IP 미등록). args = (result 글, msg 글)"""


def remove_error_raw():
    """지난 실행에서 저장된 '거절 응답' 원본 파일을 지움 (다음 실행이 '받은 것'으로 착각하지 않게). 지운 수"""
    removed = 0
    for p in RAW_DIR.glob("*.xml"):
        if api_error(p.read_text(encoding="utf-8", errors="replace")):
            p.unlink()
            removed += 1
    return removed


def collect(oc, queries=QUERIES, picked=None, fetch=fetch_xml, sleep=time.sleep):
    """① 고른 판례를 사건번호(nb)로 → ② 검색어마다 목록 → 새 판례만 본문 조회 → 창고에 더함.
    fetch·sleep 은 시험 때 가짜로 바꿔 끼움. picked 를 안 주면 picked_cases.txt 를 읽음"""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    removed = remove_error_raw()                                             # 7-0. 지난번 거절 응답 파일 정리
    if removed:
        print(f"지난 실행의 거절 응답 파일 {removed}개를 지웠어요 (raw/)")
    bank = load_bank()
    merged = dedupe_bank(bank)                                               # 7-0-1. 같은 판결이 두 줄이면 한 줄로
    if merged:
        save_bank(bank)
        print(f"창고에서 일련번호만 다른 같은 판결 {merged}건을 한 줄로 합쳤어요")
    count = {"new": 0, "no_summary": 0, "requests": 0}

    def call(url, params):
        """요청 한 번 (+ 쉬기). 맨 첫 요청이 실패하면 https 문제로 보고 멈춤.
        API 가 거절한 응답(<result> 사용자 검증 실패 등)이면 저장하지 않고 바로 멈춤"""
        text = fetch(url, params, oc)
        count["requests"] += 1
        sleep(SLEEP_SEC)
        if text is None and count["requests"] == 1:
            raise HttpsFailed
        if text is None:
            return None
        text = hide_oc(text, oc)
        refused = api_error(text)
        if refused:
            raise ApiRefused(*refused)
        return text

    def list_items(params, raw_name, label):
        """목록 요청 → (판례 묶음 목록, 전체 수). 못 읽으면 ([], None)"""
        xml_text = call(LIST_URL, {"target": "prec", "type": "XML", **params})
        if xml_text is None:
            return [], None
        (RAW_DIR / raw_name).write_text(xml_text, encoding="utf-8")
        try:
            return parse_list(xml_text)
        except ET.ParseError:
            print(f"  {label}: 목록 응답을 읽지 못함 (raw/{raw_name} 확인)")
            return [], None

    def add(item, label):
        """판례 하나: 창고에 있으면(같은 일련번호, 또는 같은 법원·사건번호·선고일) 찾은 말만 덧붙이고, 없으면 본문을 불러 넣음"""
        prec_id = item["판례일련번호"]
        if prec_id not in bank:                                      # 일련번호만 다른 같은 판결 (API에 두 번 있는 경우)
            key = same_case_key(item["법원명"], item["사건번호"], item["선고일자"])
            prec_id = next((pid for pid, r in bank.items()
                            if same_case_key(r["법원"], r["사건번호"], r["선고일"]) == key), prec_id)
        if prec_id in bank:
            if label not in bank[prec_id]["찾은 검색어"]:
                bank[prec_id]["찾은 검색어"].append(label)
            return
        body_xml = call(BODY_URL, {"target": "prec", "type": "XML", "ID": prec_id})
        if body_xml is None:
            return
        (RAW_DIR / f"prec_{prec_id}.xml").write_text(body_xml, encoding="utf-8")
        try:
            body = parse_body(body_xml)
        except ET.ParseError:
            print(f"    {prec_id}: 본문 응답을 읽지 못함 (raw/prec_{prec_id}.xml 확인)")
            return
        bank[prec_id] = bank_row(prec_id, item, body, label)
        count["new"] += 1
        if not bank[prec_id]["판결요지 있음"]:
            count["no_summary"] += 1                                         # 판결요지 없음 → "없음"으로 남김

    picked = read_picked() if picked is None else picked
    try:
        # 7-1. 고른 판례: 사건번호(nb)로 직접 찾기 (창고에 같은 사건번호가 있으면 건너뜀)
        have_nos = {norm_no(r["사건번호"]) for r in bank.values()}
        for i, p in enumerate(picked, 1):
            label = f"사건번호 {p['no']}"
            if p["no"] in have_nos:
                print(f"[고른 판례 {i}/{len(picked)}] {p['court']} {p['no']}: 이미 창고에 있음")
                continue
            items, _ = list_items({"nb": p["no"]}, f"nb_{p['no']}.xml", label)
            same = [it for it in items if norm_no(it["사건번호"]) == p["no"]]
            same = [it for it in same if it["법원명"] == p["court"]] or same   # 같은 번호가 여러 법원이면 법원 이름이 같은 것
            print(f"[고른 판례 {i}/{len(picked)}] {p['court']} {p['no']}: "
                  + (f"찾음 ({same[0]['법원명']})" if same else "못 찾음 — 사건번호·법원을 확인해 주세요"))
            if same:
                add(same[0], label)
        if picked:
            save_bank(bank)

        # 7-2. 검색어마다 목록
        for qi, query in enumerate(queries, 1):
            params = {"search": SEARCH_SCOPE, "query": query, "display": MAX_PER_QUERY, "page": 1}
            if COURT_ORG:
                params["org"] = COURT_ORG
            safe_q = re.sub(r"[^\w가-힣]+", "_", query)
            items, total = list_items(params, f"list_{safe_q}.xml", query)
            print(f"[{qi}/{len(queries)}] {query}: 전체 {total}건 중 {len(items)}건 확인")
            for item in items[:MAX_PER_QUERY]:
                add(item, query)
            save_bank(bank)                                                  # 검색어 하나 끝날 때마다 저장 (중간에 멈춰도 남음)
    except HttpsFailed:
        print("https 실패 — 첫 요청이 https 주소로 되지 않았어요. 아무것도 받지 않고 멈춰요.\n"
              "  인터넷 연결을 확인하고 다시 돌려 보세요. 계속 안 되면 http 로 바꿀지 보람 님이 정해 주세요 (1-5 주소).")
        return None
    except ApiRefused as e:
        result, msg = e.args
        if count["new"]:
            save_bank(bank)                                                  # 거절 전까지 받은 것은 남김
        print("\nAPI가 요청을 거절해서 멈췄어요 (거절 응답은 저장하지 않았어요).\n"
              f"  result: {result}\n  msg: {msg}\n"
              "  → open.law.go.kr에서 이 컴퓨터의 공인 IP를 등록해 주세요. 등록한 뒤 다시 돌리면 돼요.")
        return None

    have = sum(r["판결요지 있음"] for r in bank.values())
    print(f"\n창고: 판례 {len(bank)}건 (판결요지 있음 {have} · 없음 {len(bank) - have}) "
          f"· 이번에 새로 {count['new']}건 (요지 없음 {count['no_summary']})")
    print(f"→ {BANK}")
    return bank


# %% 8. 실행 ----------------------------------------------------------------
if __name__ == "__main__":
    oc = get_oc()
    if not oc:
        print("LAW_OC를 넣어 주세요")
    else:
        collect(oc)
