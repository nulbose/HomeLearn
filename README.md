# 진상 진단기 (HomeLearn)

글 · 사진 · 음성으로 공동주택 갈등을 정리하고, 진상 점수 또는 사건 정리 보고서를 만드는 멀티 에이전트 서비스.

## 담당
| 담당 | 맡은 기능 | 주요 파일 |
|---|---|---|
| A 실행 · 화면 · 통합 | 전체 실행 순서 · 확인 질문 대기/재개 · 실행 기록(run.json)<br>웹 화면 · 관계 그래프 · 결과 문서<br>Claude/Qwen 모델 연결 · Qwen 추론 서버 · Qwen 버전 배포<br>입력 개인정보 가리기 · 본 실행 · 채점 대시보드 | `run.py` · `core.py` · `app.py` · `report.py` · `qwen_local.py` · `steps/guard.py` · `pages/` |
| B 멀티모달 추출 | 사진 분석 · 음성 받아쓰기 · 등장인물 등록<br>사진·음성 캐시 · Claude 버전 배포 | `steps/extract.py` |
| C 상황 분석 · 판정 | 경로 나누기 · 문장 정리 · 사건·관계 정리<br>확인 질문 고르기 · 요건·진상 판정 | `steps/triage.py` · `statements.py` · `events.py` · `ask.py` · `judge.py` |
| D 법률 근거 · 검증 · 평가 | 법령·관리규약·판례 수집 · 근거 검색(BM25 + 벡터)<br>결과 글 작성 · 결과 검증 · 채점기 | `steps/evidence.py` · `compose.py` · `validate.py` · `common/laws/` · `eval/` |
| 공통 | 시험 사례 · 정답표 · 요건표 · 분류표 | `common/cases/` · `common/gold/` · `common/tables/` |

## 폴더
~~~
HomeLearn/
├─ core.py · run.py              공통 도구 · 실행 순서
├─ app.py · theme.py · report.py 화면 · 결과 문서
├─ qwen_local.py                 Qwen 을 이 컴퓨터(GPU)에 올려 쓰기
├─ pages/1_dashboard.py          채점 대시보드 (app.py 왼쪽 메뉴의 dashboard)
├─ common/
│   ├─ schemas.py                공통 규격
│   ├─ cases/ · gold/            시험 사례 · 정답표
│   └─ laws/ · tables/           법령 조각 · 벡터 색인 · 요건표 · 분류표
├─ steps/                        단계 파일
├─ tools/                        보조 도구 (정답표 출처 위치 채우기 등)
└─ eval/                         채점 (evaluate.py) · 채점 결과 (reports/)
~~~

## 설정 (환경 변수)
키 값은 코드 · GitHub · 화면에 적지 않는다. Colab 은 보안 비밀, Streamlit Cloud 는 Secrets, 내 컴퓨터는 환경 변수(맥은 키체인)에 둔다.

| 이름 | 값 | 뜻 |
|---|---|---|
| `ANTHROPIC_API_KEY` | 키 | 사진 분석 · Claude 분석 |
| `ELEVENLABS_API_KEY` | 키 | 음성 받아쓰기 (캐시가 있으면 호출하지 않음) |
| `HOMELEARN_ANALYSIS_LLM` | `claude`(기본) · `qwen` | 분석 · 판정에 쓸 모델. qwen 이어도 사진은 Claude, 음성은 ElevenLabs |
| `HOMELEARN_DENSE` | `off`(기본) · `numpy` · `chroma` | 근거 찾기의 벡터 검색. off 는 낱말 검색(BM25)만 |
| `QWEN_SERVER_URL` · `QWEN_SERVER_TOKEN` | 주소 · 토큰 | Qwen 추론 서버로 보낼 때만. 없으면 이 컴퓨터에서 직접 돌림 |
| `HOMELEARN_MEMBER` | 이름 | 실행 기록(run.json)에 남길 실행한 사람 |

## Colab에서 시작
런타임: Claude 만 쓰면 CPU 로 충분하다. Qwen 을 쓰면 **L4 GPU**.
~~~python
import base64
from google.colab import userdata
token = userdata.get("GITHUB_TOKEN")                                       # Colab 보안 비밀에서 읽기
auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
!git -c http.extraheader="AUTHORIZATION: basic {auth}" clone https://github.com/nulbose/HomeLearn.git
del token, auth                                                            # 토큰은 주소 · 설정에 남기지 않는다
%cd HomeLearn
!pip install -q -r requirements.txt
~~~
- Colab 보안 비밀에 `GITHUB_TOKEN` · `ANTHROPIC_API_KEY` · `ELEVENLABS_API_KEY` 를 넣고 노트북 액세스를 켠다.

## 실행해 보기
~~~python
import core; core.MEMBER = "내이름"
from run import run_all
run_all(["ELEV-02", "HALL-01", "HALL-05"])   # 결과는 runs/ 에 저장 (사례마다 result.json · run.json)
~~~
- 사례는 `common/cases/사례ID/` 에서 찾고, 없으면 `my_cases/사례ID/` 에서 찾는다.

## 벡터 검색 켜기 (Chroma)
~~~python
!pip install -q -r requirements-dense.txt
!cd common/laws && python dense/add_chroma_version.py      # 끝에 "결과: 통과" 가 나오면 됨
import os; os.environ["HOMELEARN_DENSE"] = "chroma"         # import core 보다 먼저
~~~
- 저장소의 `common/laws/index/embeddings.npy`(조문 216줄의 bge-m3 벡터)를 Chroma 모음 `laws_v2_261126` 에 넣는다. 모음 이름은 바꾸지 않는다.
- Chroma 는 `~/jinsang_vector/chroma` 에 생긴다. Colab 은 런타임이 꺼지면 사라지니 세션마다 다시 만든다.
- 벡터를 못 쓰면 실행 화면에 `[근거 찾기] …` 알림이 한 번 나온다. 알림이 없어야 벡터 검색이 켜진 것이다.

## Qwen으로 돌리기
모델: `Qwen/Qwen2.5-7B-Instruct` · 4bit(nf4) · 탐욕적 생성(do_sample=False). 런타임은 **L4 GPU**.

**① Colab 에서 직접 (평가 실행용)**
~~~python
!pip install -q -r requirements-qwen.txt
import os
os.environ["HOMELEARN_ANALYSIS_LLM"] = "qwen"
os.environ.pop("QWEN_SERVER_URL", None)                    # 서버 말고 이 런타임에서 직접
import qwen_local; qwen_local.load()
print(qwen_local.gpu())                                    # 예: NVIDIA L4
~~~
- 이후 `run_all(...)` 은 위와 같다. run.json 의 `qwen.via` 가 `local` 로 남는다.

**② 추론 서버 (배포 화면용)**
- Colab L4 에서 Qwen 을 FastAPI 서버로 띄우고 ngrok 으로 주소를 연다. 요청마다 `QWEN_SERVER_TOKEN` 을 확인한다.
- 화면(Streamlit Cloud)의 Secrets 에 `QWEN_SERVER_URL` · `QWEN_SERVER_TOKEN` 을 넣으면 왼쪽 "분석 모델"에서 Qwen 을 고를 수 있다.
- 서버는 시연 · 시험할 때만 켠다. 주소는 문서 · 화면 캡처에 적지 않는다. run.json 의 `qwen.via` 가 `server` 로 남는다.

## 채점 · 대시보드
~~~bash
python eval/evaluate.py --runs-dir runs --split train --condition claude --repeat 3
python eval/evaluate.py --runs-dir runs --split train --condition qwen --repeat 3
~~~
- 결과는 `eval/reports/YYMMDD_HHMM_구성_report.md · _scores.csv · _runs.csv` 로 저장된다.
- `streamlit run app.py` → 왼쪽 메뉴 **dashboard**: `eval/reports` 의 `_runs.csv` 를 읽어 모델별로 비교한다 (기본은 모델마다 가장 최근 파일).

## 기본 단계 본 실행 
| 항목 | 값 |
|---|---|
| 코드 | main `621ba6f` |
| 사례 | train 10개 (NOISE-01~05 · PARK-01~05) × 3회 |
| 모델 | Claude 노트: CPU · `claude` / Qwen 노트: L4 · `qwen` (사진 Claude · 음성 ElevenLabs) |
| 설정 | `HOMELEARN_DENSE=chroma` · 자료 읽기 캐시 사용 · 확인 질문은 정답표의 준비된 답(`scripted`) |

순서: clone → `git checkout 621ba6f` → 설치(`requirements.txt` · `requirements-qwen.txt` · `requirements-dense.txt`) → 세션 다시 시작 → 환경 변수 → Chroma 모음 만들기 → (Qwen) `qwen_local.load()` → `run.run_case(사례, "scripted")` 를 회차 × 사례로 반복 → 채점.

## 화면 켜기 (내 컴퓨터)
~~~bash
python3 -m venv .venv && source .venv/bin/activate   # 처음 한 번 (다음부터는 source 만)
pip install -r requirements.txt
# 키는 환경 변수 ANTHROPIC_API_KEY 로 읽음 (맥은 키체인에 저장해 두고 불러오기)
streamlit run app.py                                  
~~~

## 올리기
각자 브랜치에서 작업하고, main 에는 깃허브 Pull Request 로 합친다.