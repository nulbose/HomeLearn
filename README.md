# 진상 진단기 (HomeLearn)

## 담당
| 담당 | 파일 |
|---|---|
| A 실행 · 화면 · 통합 | core.py · run.py · app.py · common/ |
| B 자료 추출 | steps/extract.py · common/cases · common/gold |
| C 분석 · 판정 | steps/triage.py · statements.py · events.py · ask.py · judge.py |
| D 근거 · 결과 · 검증 | steps/evidence.py · compose.py · common/laws · common/tables |

## 규칙
- 자기 파일만 고친다. common/ · core.py · run.py · steps/write.py는 A만 고친다.
- 각자 자기 브랜치(b-extract, c-analysis, d-evidence)에서 작업한다. 점심 · 저녁에 A가 main에 합친다.
- API 키 · 토큰은 Colab 보안 비밀에만 둔다. 절대 올리지 않는다.
- git remote -v 는 실행하지 않는다 (주소에 토큰이 보임).

## Colab에서 시작
~~~python
from google.colab import userdata
token = userdata.get("GITHUB_TOKEN")
!git clone https://{token}@github.com/nulbose/HomeLearn.git
%cd HomeLearn
!pip install -q -r requirements.txt
!git checkout 내브랜치   # b-extract / c-analysis / d-evidence
~~~

## 올리기
~~~python
!git add steps/내파일.py
!git commit -m "무엇을 바꿨는지"
!git push origin 내브랜치
~~~
