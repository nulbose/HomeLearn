"""결과(CaseResult)를 HTML 문서 한 장으로 만든다.

문서는 AI 가 아니라 코드가 만든다. 브라우저에서 열고 인쇄 메뉴에서 PDF 로 저장하면 PDF 가 된다.

쓰는 법:
    from report import render_report
    html = render_report(work.result)        # 문자열이라 파일로 저장하거나 화면에서 내려받게 하면 된다
"""
from datetime import datetime, timezone, timedelta
from html import escape

from common.schemas import SECTION_KEYS

TITLE = {"사건검토": "사건 정리 보고서", "행동평가": "진단 카드",
         "범위밖": "안내", "입력보호": "안내", "안전안내": "안전 안내"}
STATUS_COLOR = {"확인됨": "#047857", "미확인": "#b45309", "충돌": "#b91c1c"}
ITEM_NAME = {"proportion": "지나침", "pressure": "압박", "harm": "피해", "mitigation": "완화(높을수록 좋음)"}

CSS = """
body{font-family:"Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif;color:#1f2937;max-width:820px;margin:32px auto;padding:0 20px;line-height:1.6}
h1{font-size:26px;margin:0 0 4px} h2{font-size:18px;margin:28px 0 8px;border-bottom:2px solid #e5e7eb;padding-bottom:4px}
.meta{color:#6b7280;font-size:13px} .pill{display:inline-block;border-radius:999px;padding:1px 10px;font-size:13px;font-weight:700;color:#fff}
table{border-collapse:collapse;width:100%;font-size:14px} td,th{border:1px solid #e5e7eb;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f9fafb} .score{font-size:30px;font-weight:800} .box{background:#f9fafb;border:1px solid #e5e7eb;border-radius:10px;padding:12px 14px;margin:8px 0}
.warn{background:#fef2f2;border-color:#fecaca} .foot{margin-top:36px;color:#6b7280;font-size:13px;border-top:1px solid #e5e7eb;padding-top:10px}
@media print{body{margin:0}}
"""


def band(score):
    """점수를 구간 이름으로 바꾼다. 55~64점은 진상 기준선 근처라 뒤에 경계 표시를 붙인다."""
    if score is None:
        return "판단 보류"
    name = ("문제없음" if score < 20 else "조금 아쉬움" if score < 40 else "주의" if score < 60
            else "진상" if score < 80 else "심한 진상")
    return name + (" · 경계" if 55 <= score <= 64 else "")


def index_name(party_id: str) -> str:
    return "내 행동 점검 지수" if party_id == "P1" else "진상 지수"


def _ul(lines):
    return "<ul>" + "".join(f"<li>{escape(str(x))}</li>" for x in lines) + "</ul>"


def render_report(r) -> str:
    """결과를 HTML 문서 문자열로 만들어 돌려준다."""
    now = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
    out = [f"<!doctype html><html lang='ko'><head><meta charset='utf-8'><title>{escape(TITLE.get(r.route, '결과'))} {escape(r.case_id)}</title>",
           f"<style>{CSS}</style></head><body>",
           f"<h1>{escape(TITLE.get(r.route, '결과'))}</h1>",
           f"<div class='meta'>사례 {escape(r.case_id)} · 경로 {escape(r.route or '미정')} · 작성 {now} · 상태 {escape(r.status)}</div>"]
    if r.route_reason:
        out.append(f"<div class='box'>{escape(r.route_reason)}</div>")
    if r.injection:
        out.append("<div class='box warn'>자료 안에서 판정 · 점수 · 문구를 정하라는 지시가 발견되어 반영하지 않았습니다.</div>")

    # 진상 점수
    for d in r.diagnoses:
        out.append(f"<h2>{index_name(d.party_id)} — {escape(d.event_id)} / {escape(d.party_id)}</h2>")
        out.append(f"<div class='score'>{'' if d.score is None else d.score}{'점' if d.score is not None else ''} "
                   f"<span style='font-size:18px'>{escape(band(d.score))}</span></div>")
        out.append("<table><tr><th>항목</th><th>단계 (0~3)</th></tr>" +
                   "".join(f"<tr><td>{ITEM_NAME.get(k, k)}</td><td>{'모름' if v is None else v}</td></tr>"
                           for k, v in d.item_levels.items()) + "</table>")

    # 결과 글. 경로마다 정해진 순서대로 쓰고, 진상 점수는 위에서 썼으니 뺀다
    keys = SECTION_KEYS.get(r.route, list(r.sections))
    for k in keys + [k for k in r.sections if k not in keys]:
        if k in r.sections and not (k == "진상점수" and r.diagnoses):
            out.append(f"<h2>{escape(k)}</h2>{_ul(r.sections[k])}")

    # 사건과 사실
    if r.events:
        out.append("<h2>사건과 사실</h2>")
        for e in r.events:
            out.append(f"<div class='box'><b>{escape(e.event_id)}</b> [{escape(e.category)}] {escape(e.summary)}")
            if e.facts:
                out.append("<table><tr><th>사실</th><th>내용</th><th>상태</th><th>출처</th></tr>" + "".join(
                    f"<tr><td>{escape(k)}</td><td>{escape(f.value)}</td>"
                    f"<td><span class='pill' style='background:{STATUS_COLOR.get(f.status, '#6b7280')}'>{escape(f.status)}</span></td>"
                    f"<td>{escape(', '.join(f.spans))}</td></tr>" for k, f in e.facts.items()) + "</table>")
            out.append("</div>")

    if r.withheld:
        out.append("<h2>판단 보류</h2>" + _ul(
            f"{w.target}{'/' + w.party_id if w.party_id else ''}: {w.reason} — 필요한 정보: {', '.join(w.needs) or '-'}"
            for w in r.withheld))

    cards = [c for c in r.evidence_cards if c.relevance != "보류"]
    if cards:
        out.append("<h2>참고 근거</h2>")
        for c in cards:
            out.append(f"<div class='box'><b>{escape(c.card_id)}</b> {escape(c.authority)} · 기준일 {escape(c.base_date)}"
                       f"{' · 테스트용 가상 규정' if c.synthetic else ''}<br>{escape(c.quote)}<br>"
                       f"<span class='meta'>뒷받침: {escape(c.supports)} ({escape(c.relevance)})</span></div>")

    out.append(f"<div class='foot'>{escape(r.disclaimer)}<br>사진 · 음성은 시험용 가상 자료일 수 있습니다.</div></body></html>")
    return "\n".join(out)
