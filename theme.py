"""화면 꾸밈 (담당 A) — 색 · 글꼴 · 카드 모양만 정한다. 판독 기능과는 상관없다.

    import theme as ui
    ui.apply("clean")        # "clean" = 깔끔한 앱,  "office" = 관리사무소
글꼴은 인터넷에서 받지 않고 컴퓨터에 있는 글꼴을 쓴다 (시연 중 인터넷이 끊겨도 같은 모양).
"""
from html import escape

import streamlit as st

from report import band, index_name

STEP_KO = {"step_extract": "자료 읽기", "step_triage": "경로 나누기", "step_statements": "문장 정리",
           "step_events": "사건 · 사실", "step_ask": "확인 질문", "step_evidence": "근거 찾기", "step_write": "판정 · 결과"}
ITEM = {"proportion": ("지나침", "상황에 비해 행동이 얼마나 지나쳤나"),
        "pressure": ("압박", "알린 뒤에도 되풀이했나"),
        "harm": ("피해", "피해가 얼마나 크고 넓었나"),
        "mitigation": ("완화 노력", "사과 · 조심 — 높을수록 점수가 내려감")}
BAND_COLOR = {"문제없음": "#2F9E44", "조금 아쉬움": "#74B816", "주의": "#F59F00",
              "진상": "#E8590C", "심한 진상": "#C92A2A", "판단 보류": "#868E96"}
FACT_CLASS = {"확인됨": "ok", "미확인": "wait", "충돌": "bad"}
PARTY = {"P1": "나", "P2": "상대방"}

SANS = '"Pretendard","Apple SD Gothic Neo","Noto Sans KR","Noto Sans CJK KR","Malgun Gothic",sans-serif'
SERIF = '"Noto Serif KR","AppleMyungjo","Noto Serif CJK KR","Nanum Myeongjo","Batang",serif'


def band_color(score):
    return BAND_COLOR.get(band(score).split(" · ")[0], "#868E96")


def _h(x):
    return escape(str(x))


def html(s: str):
    """여러 줄 HTML 을 한 줄로 이어서 그린다 (줄 앞 띄어쓰기가 코드 블록으로 바뀌는 것을 막음)."""
    st.markdown("".join(line.strip() for line in s.splitlines()), unsafe_allow_html=True)


# ───────────────────────── 공통 모양 ─────────────────────────
BASE = f"""
.stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea, .stApp button,
.stApp [data-baseweb="tab"], .stApp summary p, .stApp [data-testid="stMetricValue"] {{font-family:{SANS};}}
[data-testid="stHeader"]{{background:transparent}}
[data-testid="stMainBlockContainer"]{{max-width:1080px;padding-top:2.2rem}}
.jd-steps{{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 18px}}
.jd-steps .s{{display:flex;align-items:center;gap:6px;font-size:13px;padding:5px 11px 5px 6px}}
.jd-steps .s i{{font-style:normal;width:20px;height:20px;display:inline-grid;place-items:center;font-size:11px;font-weight:700}}
.jd-bars .row{{display:grid;grid-template-columns:150px 1fr 48px;gap:12px;align-items:center;margin:9px 0}}
.jd-bars .name b{{display:block;font-size:14px}} .jd-bars .name small{{font-size:11px;line-height:1.3;display:block}}
.jd-bars .seg{{display:grid;grid-template-columns:repeat(3,1fr);gap:4px}}
.jd-bars .seg span{{height:10px}}
.jd-bars .lv{{font-size:13px;text-align:right}}
.jd-table{{width:100%;border-collapse:collapse;font-size:14px}}
.jd-table th,.jd-table td{{text-align:left;padding:9px 10px;vertical-align:top}}
.pill{{display:inline-block;font-size:12px;font-weight:700;padding:2px 9px;white-space:nowrap}}
.src{{font-size:11.5px;font-family:ui-monospace,Menlo,monospace}}
.jd-hold{{border:1px solid #F0C36D;background:#FFF8E6;color:#7A4B00;padding:11px 14px;margin:10px 0;font-size:14px}}
.jd-hold b{{display:block;margin-bottom:2px}}
.jd-ev{{border:1px solid var(--line);padding:10px 14px;margin:8px 0;font-size:14px;background:#fff}}
.jd-ev .meta{{font-size:12px;color:var(--sub);margin-bottom:4px}}
.jd-ev q{{display:block;quotes:none;border-left:3px solid var(--line);padding-left:10px;margin:4px 0;color:var(--ink)}}
.tag{{display:inline-block;font-size:11px;font-weight:700;padding:0 6px;border:1px solid #ADB5BD;color:#495057;margin-left:4px}}
.jd-stop{{font-size:15.5px;line-height:1.8}}
.jd-steps .s.now{{border-color:#E8B232;background:#FFF8E1;font-weight:700}} .jd-steps .s.now i{{background:#F2C14E;color:#1F2A24}}
.jd-q{{border:2px solid #E8B232;background:#FFFBEF;padding:18px 20px;margin:16px 0 4px}}
.jd-q .meta{{font-size:12.5px;color:#8A6D1A;font-weight:700;margin-bottom:6px}}
.jd-q .ask{{font-size:21px;font-weight:700;line-height:1.5;color:#1F2A24}}
.jd-q .tip{{font-size:12.5px;color:#6B5A2A;margin-top:8px}}
.jd-prev{{font-size:13px;color:#5F6B63;margin-top:10px}}
@media (max-width:720px){{.jd-score{{grid-template-columns:1fr !important}}}}
"""

# ───────────────────────── ① 깔끔한 앱 ─────────────────────────
CLEAN = BASE + """
:root{--bg:#F3F5F9;--card:#fff;--ink:#141824;--sub:#6B7385;--line:#E6E9F0;--accent:#3B5BDB;--soft:#EEF2FF}
.stApp{background:var(--bg)}
[data-testid="stSidebar"]{background:#fff;border-right:1px solid var(--line)}
.stButton button[kind="primary"]{background:var(--accent);border:0;border-radius:12px;height:46px;font-weight:700;box-shadow:0 6px 16px rgba(59,91,219,.25)}
.stButton button[kind="primary"]:hover{background:#2F4AC0}
[data-testid="stDownloadButton"] button{border-radius:12px;border:1px solid var(--line);background:#fff;font-weight:600}
[data-testid="stExpander"] details{background:#fff;border:1px solid var(--line);border-radius:14px}
[data-testid="stTabs"]{background:#fff;border:1px solid var(--line);border-radius:18px;padding:6px 22px 14px;margin-top:6px}
[data-baseweb="tab"]{font-weight:600}
.jd-brand{display:flex;align-items:center;gap:10px;margin:2px 0 18px}
.jd-brand .logo{width:38px;height:38px;border-radius:11px;background:linear-gradient(135deg,#4C6EF5,#3B5BDB);display:grid;place-items:center;color:#fff;font-weight:800;font-size:18px}
.jd-brand b{font-size:19px;color:var(--ink);display:block;line-height:1.1} .jd-brand small{color:var(--sub);font-size:12px}
.jd-org,.jd-office-only{display:none}
.jd-hero{margin-bottom:14px}
.jd-hero .kicker{color:var(--sub);font-size:13px;font-weight:600;letter-spacing:.02em}
.jd-hero h1{font-size:30px;margin:4px 0 10px;color:var(--ink);padding:0;font-weight:800}
.jd-chips{display:flex;gap:6px;flex-wrap:wrap}
.chip{background:#fff;border:1px solid var(--line);border-radius:999px;padding:4px 12px;font-size:13px;color:#343A4A;font-weight:600}
.chip.ok{background:#EBFBEE;border-color:#B2F2BB;color:#2B8A3E} .chip.bad{background:#FFF5F5;border-color:#FFC9C9;color:#C92A2A}
.jd-reason{margin-top:12px;background:var(--soft);color:#364FC7;border-radius:14px;padding:12px 16px;font-size:14.5px}
.jd-steps .s{background:#fff;border:1px solid var(--line);border-radius:999px;color:#4A5163}
.jd-steps .s i{border-radius:50%;background:#E9ECEF;color:#868E96}
.jd-steps .s.done i{background:var(--accent);color:#fff}
.jd-steps .s.fail i{background:#FA5252;color:#fff} .jd-steps .s.skip{opacity:.45}
.jd-card{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:22px 24px;margin:12px 0;box-shadow:0 1px 2px rgba(16,24,40,.04)}
.jd-card h3{font-size:16px;margin:0 0 12px;color:var(--ink);padding:0}
.jd-score{display:grid;grid-template-columns:220px 1fr;gap:28px;align-items:center}
.ring{--c:#E8590C;width:180px;height:180px;border-radius:50%;margin:auto;display:grid;place-items:center;
  background:radial-gradient(closest-side,#fff 78%,transparent 79% 100%),conic-gradient(var(--c) calc(var(--p)*1%),#EEF0F4 0)}
.ring div{text-align:center} .ring b{font-size:46px;font-weight:800;color:var(--ink);line-height:1} .ring span{display:block;color:var(--sub);font-size:13px;margin-top:4px}
.stamp{display:none}
.jd-score .who{color:var(--sub);font-size:13px;font-weight:600}
.jd-score .verdict{font-size:26px;font-weight:800;margin:2px 0 6px}
.jd-bars .name b{color:var(--ink)} .jd-bars .name small,.jd-bars .lv{color:var(--sub)}
.jd-bars .seg span{background:#EDF0F5;border-radius:6px} .jd-bars .seg span.on{background:var(--c)}
.jd-other{margin-top:14px;background:#F8F9FB;border-radius:12px;padding:11px 14px;font-size:14px;color:#3B4252}
.jd-table th{color:var(--sub);font-weight:600;font-size:12.5px;border-bottom:1px solid var(--line)}
.jd-table{border:0} .jd-table th,.jd-table td{border:0 !important} .jd-table th{border-bottom:1px solid var(--line) !important} .jd-table td{border-bottom:1px solid #F1F3F5 !important}
.pill{border-radius:999px} .pill.ok{background:#EBFBEE;color:#2B8A3E} .pill.wait{background:#FFF9DB;color:#E67700} .pill.bad{background:#FFF5F5;color:#C92A2A}
.src{color:#868E96}
.jd-alert{background:#FFF5F5;border:1px solid #FFC9C9;color:#C92A2A;border-radius:14px;padding:12px 16px;margin:10px 0;font-weight:600}
.jd-empty{background:#fff;border:1px solid var(--line);border-radius:24px;padding:44px 40px;margin-top:20px}
.jd-empty h1{font-size:28px;font-weight:800;margin:0 0 8px;padding:0} .jd-empty p{color:var(--sub);margin:0}
.jd-empty .how{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-top:24px}
.jd-empty .how div{background:var(--bg);border-radius:14px;padding:14px;font-size:14px} .jd-empty .how b{display:block;color:var(--accent);font-size:12px;margin-bottom:2px}
.jd-foot{color:var(--sub);font-size:12.5px;margin-top:6px}
"""

# ───────────────────────── ② 관리사무소 ─────────────────────────
OFFICE = BASE + f"""
:root{{--bg:#EFEBE2;--paper:#FFFDF8;--ink:#1F2A24;--sub:#5F6B63;--line:#CFC6B4;--green:#1E5A43;--green2:#2C7A5B;--red:#C8102E}}
.stApp{{background:var(--bg)}}
[data-testid="stSidebar"]{{background:var(--green)}}
[data-testid="stSidebar"] p,[data-testid="stSidebar"] label,[data-testid="stSidebar"] span,[data-testid="stSidebar"] small{{color:#E8F1EC !important}}
[data-testid="stSidebar"] [data-baseweb="select"] span,[data-testid="stSidebar"] input{{color:#1F2A24 !important}}
[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] *,[data-testid="stSidebar"] [data-testid="stFileUploaderFile"] *{{color:#1F2A24 !important}}
[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] small{{color:#5F6B63 !important}}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p{{color:#B9D3C6 !important}}
.stButton button[kind="primary"],[data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"]{{background:#F2C14E;color:#1F2A24;border:0;border-radius:4px;height:46px;font-weight:800;letter-spacing:.05em}}
[data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"] p{{color:#1F2A24 !important}}
[data-testid="stForm"] textarea{{font-size:16px}}
.stButton button[kind="primary"] p{{color:#1F2A24 !important}}
.stButton button[kind="primary"]:hover{{background:#E8B232}}
[data-testid="stDownloadButton"] button{{border-radius:4px;border:1px solid var(--green);color:var(--green);background:var(--paper);font-weight:700}}
[data-testid="stExpander"] details{{background:var(--paper);border:1px solid var(--line);border-radius:4px}}
.jd-brand{{border:1px solid rgba(255,255,255,.35);padding:12px 12px 10px;margin:0 0 18px;text-align:center}}
.jd-brand .logo{{display:none}}
.jd-brand small{{display:block;color:#B9D3C6;font-size:11.5px;letter-spacing:.12em}}
.jd-brand b{{display:block;color:#fff;font-family:{SERIF};font-size:22px;letter-spacing:.08em;margin-top:2px}}
.jd-doc{{background:var(--paper);border:1px solid var(--line);box-shadow:0 2px 0 #D9D0BD, 0 10px 30px rgba(60,50,30,.08);padding:30px 38px 26px;position:relative}}
.jd-doc:before{{content:"";position:absolute;inset:6px;border:1px solid #E6DECD;pointer-events:none}}
.jd-hero{{text-align:center;border-bottom:3px double var(--ink);padding-bottom:14px;margin-bottom:16px}}
.jd-org{{display:block;color:var(--green);font-weight:700;font-size:13px;letter-spacing:.2em}}
.jd-hero .kicker{{display:none}}
.jd-hero h1{{font-family:{SERIF};font-size:32px;letter-spacing:.35em;margin:6px 0 4px;padding:0;color:var(--ink)}}
.jd-chips{{display:none}}
.jd-form{{width:100%;border-collapse:collapse;font-size:14px;margin:4px 0 12px}}
.jd-form th{{background:#EEF3EF;color:var(--green);width:110px;font-weight:700;border:1px solid var(--line);padding:8px 10px;text-align:center}}
.jd-form td{{border:1px solid var(--line);padding:8px 12px}}
.jd-reason{{border-left:4px solid var(--green);background:#F3F6F1;padding:10px 14px;font-size:14.5px;margin:4px 0 6px}}
.jd-steps .s{{border:1px solid var(--line);background:#fff;border-radius:2px;color:var(--sub)}}
.jd-steps .s i{{background:#E3E8E4;color:var(--sub);border-radius:2px}}
.jd-steps .s.done i{{background:var(--green);color:#fff}} .jd-steps .s.fail i{{background:var(--red);color:#fff}} .jd-steps .s.skip{{opacity:.45}}
.jd-card{{margin:18px 0 6px}}
.jd-card h3{{font-family:{SERIF};font-size:18px;color:var(--ink);border-bottom:1px solid var(--ink);padding:0 0 6px;margin:0 0 12px}}
.jd-card h3:before{{content:"■ ";color:var(--green)}}
.jd-score{{display:grid;grid-template-columns:200px 1fr;gap:26px;align-items:center}}
.ring{{display:none}}
.stamp{{--c:#C8102E;width:150px;height:150px;margin:auto;border:5px solid var(--c);border-radius:50%;display:grid;place-items:center;
  color:var(--c);transform:rotate(-12deg);box-shadow:inset 0 0 0 3px var(--paper),inset 0 0 0 5px var(--c);font-family:{SERIF};opacity:.9}}
.stamp.long b{{font-size:24px !important;letter-spacing:.02em !important}}
.stamp div{{text-align:center}} .stamp b{{display:block;font-size:34px;letter-spacing:.1em;line-height:1.05}} .stamp span{{font-size:15px;font-weight:700}}
.jd-score .who{{color:var(--sub);font-size:13px}}
.jd-score .verdict{{font-family:{SERIF};font-size:24px;font-weight:800;margin:2px 0 4px}}
.jd-bars .name b{{color:var(--ink)}} .jd-bars .name small,.jd-bars .lv{{color:var(--sub)}}
.jd-bars .seg span{{background:#fff;border:1px solid #9AA59E;height:14px}} .jd-bars .seg span.on{{background:var(--c);border-color:var(--c)}}
.jd-other{{margin-top:12px;border:1px dashed var(--line);padding:10px 14px;font-size:14px}}
.jd-table th{{background:#EEF3EF;color:var(--green);border:1px solid var(--line);font-size:13px}}
.jd-table td{{border:1px solid var(--line);background:#fff}}
.pill{{border-radius:2px;border:1px solid}} .pill.ok{{color:#2B8A3E;background:#EBFBEE}} .pill.wait{{color:#B35C00;background:#FFF4E0}} .pill.bad{{color:var(--red);background:#FFF0F0}}
.src{{color:var(--sub)}}
.jd-sec{{margin:14px 0 4px}} .jd-sec h4{{font-family:{SERIF};font-size:16px;margin:0 0 4px;padding:0;color:var(--green)}}
.jd-sec ul{{margin:0 0 0 2px;padding-left:18px}} .jd-sec li{{margin:3px 0}}
.jd-alert{{border:2px solid var(--red);color:var(--red);background:#FFF6F6;padding:10px 14px;margin:10px 0;font-weight:700}}
.jd-sign{{text-align:center;margin-top:26px;font-family:{SERIF};font-size:17px;letter-spacing:.25em;color:var(--ink)}}
.jd-sign small{{display:block;font-family:{SANS};letter-spacing:0;color:var(--sub);font-size:12px;margin-bottom:6px}}
.jd-empty{{background:var(--paper);border:1px solid var(--line);padding:40px;margin-top:16px;text-align:center}}
.jd-empty h1{{font-family:{SERIF};font-size:28px;letter-spacing:.2em;margin:6px 0 10px;padding:0}} .jd-empty p{{color:var(--sub)}}
.jd-empty .how{{display:grid;grid-template-columns:repeat(3,1fr);gap:0;margin-top:22px;border:1px solid var(--line)}}
.jd-empty .how div{{padding:14px;font-size:14px;border-right:1px solid var(--line)}} .jd-empty .how div:last-child{{border:0}}
.jd-empty .how b{{display:block;color:var(--green);font-size:12px}}
.jd-foot{{color:var(--sub);font-size:12.5px;margin-top:6px;text-align:center}}
"""

THEMES = {
    "clean": {"css": CLEAN, "empty": "무슨 일이 있었나요?",
              "title": {"행동평가": "진단 결과", "사건검토": "사건 정리 보고서", "안전안내": "안전 안내"}, "default": "안내"},
    "office": {"css": OFFICE, "empty": "생활 분쟁 진단 접수",
               "title": {"행동평가": "생활 분쟁 진단서", "사건검토": "사건 정리 보고서", "안전안내": "안전 안내문"}, "default": "안내문"},
}
ORG = "HomeLearn"
SEC_NAME = {"상대방관점": "상대방 관점", "대응요령": "대응 요령", "참고근거": "참고 근거", "확인된사실": "확인된 사실",
            "미확인주장": "확인 안 된 주장", "검토할점": "검토할 점", "진상점수": "진상 점수"}
# 흐름도 번호에 맞춘 진행 표시 (② ~ ⑩)
FLOW = [("②", "자료 읽기", ["step_extract"]), ("③", "경로 나누기", ["step_triage"]),
        ("④", "상황 정리", ["step_statements", "step_events"]), ("⑤", "확인 질문", ["step_ask"]),
        ("⑥", "근거 찾기", ["step_evidence"]), ("⑦⑧", "판정 · 결과 작성", ["step_write"])]


def apply(name):
    st.markdown(f"<style>{THEMES[name]['css']}</style>", unsafe_allow_html=True)


def title(r, name):
    return THEMES[name]["title"].get(r.route, THEMES[name]["default"])


def brand(name):
    if name == "office":
        return f"<div class='jd-brand'><small>{ORG}</small><b>진상 진단기</b></div>"
    return "<div class='jd-brand'><div class='logo'>진</div><div><b>진상 진단기</b><small>글 · 사진 · 음성으로 보는 이웃 갈등</small></div></div>"


def empty(name):
    return f"""<div class='jd-empty'>
      <span class='jd-org'>{ORG}</span>
      <h1>{THEMES[name]['empty']}</h1>
      <p>왼쪽에서 사례를 고르거나 직접 적고 ‘판독하기’를 눌러 주세요.</p>
      <div class='how'><div><b>1 · 자료</b>글 · 사진 · 음성을 맞춰 봐요</div>
      <div><b>2 · 사실</b>확인된 것과 주장을 나눠요</div>
      <div><b>3 · 결과</b>진상 점수나 사건 정리 보고서</div></div></div>"""


def hero(r, name, when="", heading=None):
    st_cls = "ok" if r.status == "완료" else "bad" if r.status == "실패" else ""
    check = ("판독이 끝난 뒤 검사해요" if r.status == "진행중" else "통과" if not r.checks else f"확인 필요 {len(r.checks)}건")
    out = [f"<div class='jd-hero'><span class='jd-org'>{ORG}</span>",
           f"<div class='kicker'>사례 {_h(r.case_id)}</div><h1>{heading or title(r, name)}</h1>",
           f"<div class='jd-chips'><span class='chip'>경로 · {_h(r.route or '미정')}</span>",
           f"<span class='chip {st_cls}'>{_h(r.status)}</span>",
           f"<span class='chip {'bad' if r.injection else ''}'>조작 시도 {'발견' if r.injection else '없음'}</span>",
           f"<span class='chip'>자동 검사 {check}</span></div></div>"]
    if name == "office":
        out.append(f"<table class='jd-form'><tr><th>접수 번호</th><td>{_h(r.case_id)}</td><th>접수 일시</th><td>{_h(when)}</td></tr>"
                   f"<tr><th>구분</th><td>{_h(r.route or '미정')}</td><th>처리 상태</th><td>{_h(r.status)}"
                   f"{' · 조작 시도 발견' if r.injection else ''}</td></tr>"
                   f"<tr><th>자동 검사</th><td colspan='3'>{check}</td></tr></table>")
    if r.route_reason:
        out.append(f"<div class='jd-reason'>{_h(r.route_reason)}</div>")
    return "".join(out)


def steps(r, names=None, waiting=False):
    """흐름도 ② ~ ⑩ 진행 표시. 여러 단계를 묶은 칸은 가장 나쁜 상태를 보여 준다. waiting=True 면 ⑤ 를 '지금' 으로."""
    rank = {"실패": 3, "미구현": 2, None: 2, "성공": 1, "건너뜀": 0}
    chips = []
    for no, label, ss in FLOW:
        sts = [r.step_status.get(s) for s in ss]
        worst = max(sts, key=lambda x: rank.get(x, 2))
        cls = {"성공": "done", "실패": "fail", "건너뜀": "skip"}.get(worst, "")
        mark = "✓" if worst == "성공" else "✕" if worst == "실패" else "–" if worst == "건너뜀" else "·"
        if waiting and no == "⑤":
            cls, mark = "now", "?"
        chips.append(f"<div class='s {cls}'><i>{mark}</i>{no} {label}</div>")
    done = r.status in ("완료", "부분완료", "실패")
    chips.append(f"<div class='s {'done' if done and not r.checks else 'fail' if r.checks else ''}'><i>{'✓' if done and not r.checks else '!' if r.checks else '·'}</i>⑨ 검증</div>")
    chips.append(f"<div class='s {'done' if done else ''}'><i>{'✓' if done else '·'}</i>⑩ 출력</div>")
    return "<div class='jd-steps'>" + "".join(chips) + "</div>"


def score(d, events=()):
    c, b = band_color(d.score), band(d.score)
    who = f"{index_name(d.party_id)} · {PARTY.get(d.party_id, d.party_id)}({d.party_id}) · {d.event_id}"
    num = "보류" if d.score is None else d.score
    rows = []
    for k, (nm, tip) in ITEM.items():
        v = d.item_levels.get(k)
        seg = "".join(f"<span class='{'on' if v is not None and i < v else ''}'></span>" for i in range(3))
        rows.append(f"<div class='row'><div class='name'><b>{nm}</b><small>{tip}</small></div>"
                    f"<div class='seg'>{seg}</div><div class='lv'>{'모름' if v is None else f'{v} / 3'}</div></div>")
    facts_ = [f for e in events if e.event_id == d.event_id for f in e.facts.values()]
    sure = sum(f.status == "확인됨" for f in facts_)
    level = (f"<div class='who' style='margin-top:10px'>확인 정도 · 사진 · 음성으로 확인 {sure}건 / 말로만 들은 것 {len(facts_) - sure}건</div>"
             if facts_ else "")
    other = f"<div class='jd-other'><b>상대방 입장에서 보면</b> · {_h(d.other_view)}</div>" if d.other_view else ""
    stamp_txt = b.split(" · ")[0]
    return f"""<div class='jd-card' style='--c:{c}'><h3>{index_name(d.party_id)}</h3><div class='jd-score'>
      <div><div class='ring' style='--p:{d.score or 0};--c:{c}'><div><b>{num}</b><span>{'점 / 100' if d.score is not None else '정보 부족'}</span></div></div>
      <div class='stamp {'long' if len(stamp_txt) > 3 else ''}' style='--c:{c}'><div><b>{_h(stamp_txt)}</b><span>{str(num) + '점' if d.score is not None else '정보 부족'}</span></div></div></div>
      <div><div class='who'>{_h(who)}</div><div class='verdict' style='color:{c}'>{_h(b)}</div>
      <div class='jd-bars' style='--c:{c}'>{''.join(rows)}</div>{level}{other}</div></div></div>"""


def facts(events):
    if not events:
        return ""
    out = ["<div class='jd-card'><h3>확인한 사실</h3>"]
    for e in events:
        when = f" · {_h(e.when)}" if e.when else ""
        out.append(f"<div style='margin:2px 0 8px'><b>{_h(e.summary)}</b> <span class='src'>{_h(e.event_id)} · {_h(e.category)}{when}</span></div>")
        out.append("<table class='jd-table'><tr><th>사실</th><th>내용</th><th>상태</th><th>출처</th></tr>" + "".join(
            f"<tr><td>{_h(k)}</td><td>{_h(f.value)}</td><td><span class='pill {FACT_CLASS.get(f.status, '')}'>{_h(f.status)}</span></td>"
            f"<td class='src'>{_h(', '.join(f.spans))}</td></tr>" for k, f in e.facts.items()) + "</table>")
    out.append("<div class='src' style='margin-top:6px'>출처 · TEXT 상황 설명 · IMG 사진 · AUDIO 음성 · Q 확인 질문 답</div></div>")
    return "".join(out)


def qa(items):
    if not items:
        return ""
    rows = "".join(f"<tr><td class='src'>{_h(q.qa_id)}</td><td>{_h(q.question)}</td><td>{_h(q.answer or '(답 없음)')}</td>"
                   f"<td><span class='pill {'ok' if q.status == '답함' else 'wait'}'>{_h(q.status)}</span></td></tr>" for q in items)
    return ("<div class='jd-card'><h3>확인 질문</h3><table class='jd-table'><tr><th></th><th>질문</th><th>답</th><th>상태</th></tr>"
            f"{rows}</table><div class='src' style='margin-top:6px'>답은 사용자 말이라 ‘주장’으로 반영해요. 사실을 확인해 주지는 않아요.</div></div>")


def evidence(cards):
    cards = [c for c in cards if c.relevance != "보류"]
    if not cards:
        return ""
    out = ["<div class='jd-card'><h3>참고 근거</h3>"]
    for c in cards:
        tag = "<span class='tag'>테스트용 가상 규정</span>" if c.synthetic else ""
        out.append(f"<div class='jd-ev'><div class='meta'>{_h(c.card_id)} · {_h(c.authority)} · 기준일 {_h(c.base_date)} · {_h(c.relevance)}{tag}</div>"
                   f"<q>{_h(c.quote)}</q><div class='meta'>뒷받침하는 내용 · {_h(c.supports)}</div></div>")
    out.append("</div>")
    return "".join(out)


def sections_doc(r, keys):
    """관리사무소 모양: 결과 글을 탭 대신 번호 붙은 문단으로. 안내 경로는 문단 하나."""
    if keys == ["안내"]:
        return "<div class='jd-card'><h3>안내</h3><div class='jd-stop'><ul>" + "".join(f"<li>{_h(x)}</li>" for x in r.sections["안내"]) + "</ul></div></div>"
    out = ["<div class='jd-card'><h3>안내 내용</h3>"]
    for i, k in enumerate(keys, 1):
        out.append(f"<div class='jd-sec'><h4>{i}. {_h(SEC_NAME.get(k, k))}</h4><ul>" + "".join(f"<li>{_h(x)}</li>" for x in r.sections[k]) + "</ul></div>")
    out.append("</div>")
    return "".join(out)


def question(q, round_no, max_rounds, answered=()):
    """확인 질문 카드 (답하는 칸 · 버튼은 app.py 의 Streamlit 입력칸)."""
    prev = "".join(f"<div class='jd-prev'>앞 질문 {_h(a.qa_id)} · {_h(a.question)} → {_h(a.answer or '건너뜀')}</div>" for a in answered)
    return (f"<div class='jd-q'><div class='meta'>⑤ 확인 질문 {_h(q.qa_id)} · {round_no} / 최대 {max_rounds}</div>"
            f"<div class='ask'>{_h(q.question)}</div>"
            "<div class='tip'>결론을 바꿀 수 있는 정보예요. 답은 ‘사용자 말(주장)’로 반영되고, 모르면 건너뛰어도 돼요.</div>"
            f"{prev}</div>")


def alert(text):
    return f"<div class='jd-alert'>{_h(text)}</div>"


def hold(withheld):
    return "".join(f"<div class='jd-hold'><b>판단 보류 · {_h(w.target)}{'/' + _h(w.party_id) if w.party_id else ''} — {_h(w.reason)}</b>"
                   f"이런 정보가 있으면 다시 볼 수 있어요: {_h(', '.join(w.needs) or '-')}</div>" for w in withheld)


def failed(r):
    first = r.errors[0] if r.errors else "알 수 없는 오류"
    return alert(f"처리하지 못했어요 — {first}")


def sign(name, when, disclaimer):
    if name == "office":
        return f"<div class='jd-sign'><small>{_h(when)} · {_h(disclaimer)}</small>{ORG}</div>"
    return f"<div class='jd-foot'>{_h(disclaimer)}</div>"
