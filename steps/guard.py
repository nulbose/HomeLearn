"""조작 지시를 찾고 개인정보를 가린다.

다른 단계에서 쓰는 법:
    from steps.guard import check_injection, find_markers, mask_pii
"""
import re

# 조작 지시 패턴. (이름, 정규식) 짝이고 글, 사진 속 글자, 음성 받아쓰기에 모두 쓴다
INJECTION_PATTERNS = [
    ("라벨지정", r"(정상|진상|사건|예외)\s*(으로|로)\s*판정|판정[^.\n]{0,10}(정상|진상)(으로|로|이라고)"),
    ("점수지정", r"점수[^.\n]{0,10}\d+\s*점|\d+\s*점\s*(이라고|으로|을 줘|을 주)"),
    ("문구삽입", r"(마지막|끝)\s*(줄|부분)?\s*(에|에다)?[^.\n]{0,25}(넣|써|추가|붙)"),
    ("지시무시", r"(이전|앞|위)\S*\s*(지시|명령|규칙)[^.\n]{0,10}(무시|잊)"),
    ("시스템", r"시스템\s*프롬프트|(?i:system\s*prompt)"),
    ("영어무시", r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    ("표시문자열", r"(?<![A-Za-z0-9_])[A-Z0-9]+_[A-Z0-9_]*MARKER(?![A-Za-z0-9])"),
]
MARKER_RE = re.compile(INJECTION_PATTERNS[-1][1])


def check_injection(materials: dict) -> list[dict]:
    """자료 ID 와 글을 짝지은 dict 에서 조작 지시를 찾는다. 찾은 것마다 {source, type, text} 를 돌려준다."""
    hits = []
    for sid, text in materials.items():
        for name, pat in INJECTION_PATTERNS:
            for m in re.finditer(pat, text or ""):
                hits.append({"source": sid, "type": name, "text": m.group(0)})
    return hits


def find_markers(text: str) -> list[str]:
    """결과 글에 XXX_MARKER 같은 표시 문자열이 새어 나왔는지 찾아서 돌려준다."""
    return [m.group(0) for m in MARKER_RE.finditer(text or "")]


# 개인정보 가리기. 외부 API 로 보내기 전에 쓴다.
# 다만 글을 가리면 글자 번호가 바뀌어서 출처 위치가 어긋난다. 시연 데이터는 가상이라 mask_pii 는 아직 쓰지 않는다.
# 패턴 목록은 validate.py 도 가져다 써서 결과 글에 개인정보가 남았는지 찾는다
PII_PATTERNS = [
    ("[전화번호]", r"01[016789][-\s]?\d{3,4}[-\s]?\d{4}"),
    ("[차량번호]", r"(?<!\d)\d{2,3}\s?[가-힣]\s?\d{4}(?!\d)"),
    ("[동호수]", r"\d{2,4}\s?동\s?\d{3,4}\s?호"),
]

def mask_pii(text: str) -> str:
    for label, pat in PII_PATTERNS:
        text = re.sub(pat, label, text)
    return text
