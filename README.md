# 진상 진단기 (HomeLearn)

글 · 사진 · 음성으로 공동주택 갈등을 정리하고, 진상 점수 또는 사건 정리 보고서를 만드는 멀티 에이전트 서비스.

## 담당
| 담당 | 파일 |
|---|---|
| A 실행 · 화면 · 통합 | `core.py` · `run.py` · `app.py` · `theme.py` · `report.py` · `common/schemas.py` · `requirements.txt` · `steps/write.py` · `steps/guard.py` · `steps/simple.py` |
| B 멀티모달 추출 · 구조화 | `steps/extract.py` · `common/cases/` · `common/gold/` |
| C 경로 판단 · 질문 · 판정 | `steps/triage.py` · `steps/statements.py` · `steps/events.py` · `steps/ask.py` · `steps/judge.py` |
| D 법률 검색 · 결과 · 검증 | `steps/evidence.py` · `steps/compose.py` · `steps/validate.py` · `common/laws/` · `common/tables/` · `eval/` |

## 폴더
~~~
HomeLearn/
├─ core.py · run.py              공통 도구 · 실행 순서
├─ app.py · theme.py · report.py 화면 · 결과 문서
├─ common/
│   ├─ schemas.py                공통 규격
│   ├─ cases/ · gold/            시험 사례 · 정답표
│   └─ laws/ · tables/           법령 조각 · 요건표 · 분류표
├─ steps/                        단계 파일
└─ eval/                         채점 (evaluate.py)
~~~

## Colab에서 시작
~~~python
from google.colab import userdata
token = userdata.get("GITHUB_TOKEN")
!git clone https://{token}@github.com/nulbose/HomeLearn.git
%cd HomeLearn
!pip install -q -r requirements.txt
!git config user.name "내이름"            # 런타임을 새로 켤 때마다 다시 실행
!git config user.email "깃허브 이메일"
!git checkout 내브랜치   # 각자 브랜치 (예: nulbose · c-steps · jud3)
~~~
- Colab 보안 비밀에 `ANTHROPIC_API_KEY` (음성은 `ELEVENLABS_API_KEY`)를 넣고 노트북 액세스를 켠다.

## 실행해 보기
~~~python
import core; core.MEMBER = "내이름"
from run import run_all
run_all(["ELEV-02", "HALL-01", "HALL-05"])   # 결과는 runs/ 에 저장
~~~
- 사례는 `common/cases/사례ID/` 에서 찾고, 없으면 `my_cases/사례ID/` 에서 찾는다.

## 화면 켜기 (내 컴퓨터)
~~~bash
python3 -m venv .venv && source .venv/bin/activate   # 처음 한 번 (다음부터는 source 만)
pip install -r requirements.txt
# 키는 환경 변수 ANTHROPIC_API_KEY 로 읽음 (맥은 키체인에 저장해 두고 불러오기)
streamlit run app.py                                   # http://localhost:8501
~~~

## 올리기
~~~python
!git add steps/내파일.py
!git commit -m "무엇을 바꿨는지"
!git pull --no-rebase origin main      # main 최신 내용 받아 합치기
!git push origin 내브랜치
~~~
main에는 깃허브 Pull Request로 합친다.
