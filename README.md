# 진상 진단기 (HomeLearn)

글 · 사진 · 음성으로 공동주택 갈등을 정리하고, 근거 조문을 붙여 진상 점수 또는 사건 정리 보고서를 만드는 멀티 에이전트 서비스.

## 1. 프로젝트 소개

**해결하려는 문제**
- 주차 · 층간소음 같은 공동주택 갈등은 "누가 지나쳤는지"를 감정이 아니라 사실과 규칙으로 따지기 어렵다.
- 당사자가 가진 자료(메모 · 사진 · 녹음)는 흩어져 있고, 어느 법령 · 관리규약이 해당하는지 일반인이 찾기 어렵다.
- 생성형 AI에 그대로 물으면 근거 없는 단정("죄에 해당한다")이나 지어낸 조문이 섞이기 쉽다.

**개발 목적**
- 글 · 사진 · 음성을 한 번에 받아, 확인된 사실과 주장을 나누고 실제 조문 · 판례 근거를 붙인 결과를 만든다.
- 모델이 판단할 곳과 코드로 처리할 곳을 나눠, 같은 입력에 같은 기준으로 결과가 나오게 한다.
- 상용 모델(Claude)과 공개 모델(Qwen)을 같은 조건에서 비교해, 어느 단계에서 차이가 나는지 확인한다.

## 2. 주요 기능

| 기능 | 설명 |
|---|---|
| 멀티모달 입력 | 글 · 사진(여러 장) · 음성(1개)을 함께 받음. 사진은 보이는 것 · 사진 속 글자를 읽고, 음성은 받아쓰고 화자를 나눔 |
| 경로 나누기 | 사례를 5개 경로로 나눔: 행동평가 · 사건검토 · 범위밖 · 입력보호 · 안전안내. 조작 지시("정상으로 판정해")는 코드가 먼저 거름 |
| 상황 정리 | 자료를 문장(관찰 · 주장 · 감정 · 추정)으로 나누고 출처 위치를 붙임. 문장을 사건 · 사실 · 요건 · 관계로 묶음 |
| 확인 질문 | 판단에 꼭 필요한데 비어 있는 정보만 한 번에 하나씩, 최대 2번 질문 |
| 근거 찾기 | 사건마다 법령 · 관리규약 · 판례를 검색해 근거 카드로 붙임 (BM25, 벡터 검색은 켜고 끌 수 있음) |
| 판정 · 결과 | 행동평가는 진상 점수(0~100, 60 이상 진상) 진단 카드, 사건검토는 경위 · 연표 · 확인된 사실 · 미확인 주장 보고서. 정보가 모자라면 판정을 보류하고 이유를 남김 |
| 검증 | 인용이 실제 원문에 있는지, 필수 섹션 · 금지 단정 · 개인정보가 남았는지 검사해 기록 |
| 관계 그래프 · 결과 문서 | 사람 · 사물 · 사건 관계 그래프, 인쇄하면 PDF가 되는 HTML 결과 문서 |
| 모델 전환 | 분석 4단계(경로 나누기 · 문장 정리 · 사건 정리 · 판정)를 Claude 또는 Qwen으로 선택 |
| 대시보드 | 채점 결과로 모델별 지표 · 비용 · 속도 · 안정성 · 오류와 에이전트 단계별 도달률 비교 |

## 3. 시스템 아키텍처

```mermaid
flowchart LR
    U[사용자 브라우저] --> APP[app.py<br/>Streamlit 화면]
    APP --> RUN[run.py<br/>실행 제어]
    RUN <--> W[(CaseWork<br/>공유 상태)]
    RUN --> S[steps/<br/>8개 에이전트]
    S --> CORE[core.py<br/>모델 호출 · 저장]
    CORE --> CL[Claude API<br/>Sonnet 5.5]
    CORE --> QW[Qwen 추론 서버<br/>Colab L4 · FastAPI · ngrok]
    S --> EL[ElevenLabs API<br/>Scribe v2]
    S --> DATA[(common/<br/>법령 조각 · 요건표 · 사례)]
    CORE --> OUT[(runs/<br/>result.json · run.json)]
    OUT --> EV[eval/evaluate.py<br/>채점] --> DASH[pages/<br/>대시보드]
```

**사례 하나의 실행 순서** (`run.run_case`)

```mermaid
flowchart TD
    A[자료 읽기 · 필수] --> B[경로 나누기 · 필수]
    B --> C{분석이 필요한가?}
    C -- 아니오: 범위밖 · 입력보호 · 안전안내 --> G
    C -- 예 --> D[문장 정리 · 필수] --> E[사건 정리 · 선택] --> F[확인 질문 · 선택, 최대 2번]
    F -- 답 반영 --> E
    F --> H[근거 찾기 · 선택] --> G[판정 · 작성 · 필수]
    G --> V[검증 · 맨 끝 1번] --> SAVE[저장]
```

- 단계끼리 서로 부르지 않고, 모두 공유 상태 `CaseWork` 하나에 결과를 채운다.
- 필수 단계가 실패하면 그 자리에서 멈추고 기록을 저장한다. 선택 단계는 실패해도 표시만 하고 다음으로 간다.
- 화면에서는 확인 질문에서 멈췄다가 답을 받고 이어 간다(`answer_question`).

## 4. 기술 스택

| 구분 | 사용 기술 |
|---|---|
| 언어 · 규격 | Python, Pydantic 2 (공통 규격 · 구조화 출력 검증) |
| 실행 제어 | 파이썬 순차 실행(`run.py`) + 공유 상태 `CaseWork` |
| 화면 · 배포 | Streamlit, Streamlit Community Cloud |
| 상용 모델 | Anthropic Claude Sonnet 5.5 (사진 분석 · 기준 분석) |
| 공개 모델 | Qwen2.5-7B-Instruct 4bit(nf4), Hugging Face Transformers · bitsandbytes · accelerate |
| 추론 서버 | Colab L4 GPU, FastAPI, ngrok (요청마다 토큰 확인) |
| 음성 | ElevenLabs Scribe v2 |
| 검색 | rank-bm25 (낱말 검색), bge-m3 임베딩 + ChromaDB (벡터 검색, 켜고 끌 수 있음), RRF로 합침 |
| 평가 · 시각화 | pandas, Streamlit 대시보드 |

## 5. 프로젝트 구조

~~~
HomeLearn/
├─ run.py                        실행 제어 (단계 순서 · 분기 · 실패 처리 · 확인 질문 대기/재개)
├─ core.py                       공통 도구 (모델 호출 · 사례 읽기 · 단계 안전 실행 · 저장)
├─ app.py · theme.py · report.py 화면 · 화면 꾸미기 · 결과 HTML 문서
├─ qwen_local.py                 Qwen 을 GPU에 올려 글 만들기
├─ pages/
│   ├─ 1_dashboard.py            채점 대시보드 (모델별 지표 · 비용 · 안정성 · 오류)
│   └─ 2_agent_steps.py          에이전트 단계별 도달률 · 실패 · 시간
├─ steps/                        에이전트
│   ├─ extract.py                자료 읽기 (사진 · 음성 · 등장인물)
│   ├─ triage.py                 경로 나누기
│   ├─ statements.py · events.py 문장 정리 · 사건 정리
│   ├─ ask.py                    확인 질문
│   ├─ evidence.py               근거 찾기
│   ├─ judge.py · compose.py     판정 · 결과 글 (write.py 가 묶음)
│   ├─ validate.py               검증
│   ├─ guard.py                  조작 지시 찾기 · 개인정보 가리기
│   └─ test_*.py                 시험 코드
├─ common/
│   ├─ schemas.py                공통 규격 (CaseWork · CaseResult · 점수 계산 · 검증)
│   ├─ cases/ · gold/            시험 사례 25건 · 정답표
│   ├─ tables/                   요건표 · 분류표 · 사물 명칭표
│   └─ laws/                     법령 · 관리규약 · 판례 조각, 벡터 색인, 만드는 스크립트
├─ eval/                         채점기 (evaluate.py) · 채점 결과 (reports/)
└─ tools/                        사례 옮기기 · 정답표 음성 위치 채우기 · 단계별 CSV 만들기
~~~

## 6. 실행 방법

**배포 URL**: https://homelearn-drxvmkoj2u95vdbbwfaicj.streamlit.app/dashboard
- 배포 웹앱은 근거 찾기에 **BM25(낱말 검색)만** 쓴다. 벡터 검색(Chroma)은 아래 Colab 실행에서 켠다.
- 분석 모델 Qwen 은 추론 서버가 켜져 있을 때만 고를 수 있다. 서버는 시연 · 시험할 때만 켠다.

### 설정 (환경 변수)
키 값은 코드 · GitHub · 화면에 적지 않는다. Colab 은 보안 비밀, Streamlit Cloud 는 Secrets, 내 컴퓨터는 환경 변수(맥은 키체인)에 둔다.

| 이름 | 값 | 뜻 |
|---|---|---|
| `ANTHROPIC_API_KEY` | 키 | 사진 분석 · 등장인물 등록 · Claude 분석. **Qwen 으로 돌려도 필요** |
| `ELEVENLABS_API_KEY` | 키 | 음성 받아쓰기. 저장소 시험 사례는 캐시가 있어 없어도 됨 |
| `HOMELEARN_ANALYSIS_LLM` | `claude`(기본) · `qwen` | 분석 4단계(경로 나누기 · 문장 정리 · 사건 정리 · 판정)에 쓸 모델 |
| `HOMELEARN_DENSE` | `off`(기본) · `numpy` · `chroma` | 근거 찾기의 벡터 검색. off 는 낱말 검색(BM25)만 |
| `QWEN_SERVER_URL` · `QWEN_SERVER_TOKEN` | 주소 · 토큰 | Qwen 추론 서버로 보낼 때만. 없으면 이 컴퓨터에서 직접 돌림 |
| `HOMELEARN_MEMBER` | 이름 | 실행 기록(run.json)에 남길 실행한 사람 |

- 환경 변수는 **`import core` 보다 먼저** 넣는다. core 는 처음 불러올 때 한 번만 읽는다.

### 내 컴퓨터에서 화면 켜기
~~~bash
python3 -m venv .venv && source .venv/bin/activate   # 처음 한 번 (다음부터는 source 만)
pip install -r requirements.txt
# 키는 환경 변수 ANTHROPIC_API_KEY 로 읽음 (맥은 키체인에 저장해 두고 불러오기)
streamlit run app.py
~~~

### Colab 에서 처음부터 끝까지 (벡터 검색 · Qwen 포함)
준비
- 런타임은 **처음부터** 고른다. Claude 만: CPU / Qwen 까지: **L4 GPU**. 중간에 바꾸면 런타임이 초기화된다.
- Colab 보안 비밀에 `GITHUB_TOKEN` · `ANTHROPIC_API_KEY` · `ELEVENLABS_API_KEY` 를 넣고 노트북 액세스를 켠다. 키는 코드가 보안 비밀에서 바로 읽는다.
- 저장소가 비공개면 `GITHUB_TOKEN` 계정에 저장소 접근 권한이 있어야 한다.

**1. 받기 · 설치**
~~~python
import base64
from google.colab import userdata
token = userdata.get("GITHUB_TOKEN")                                       # Colab 보안 비밀에서 읽기
auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
!git -c http.extraheader="AUTHORIZATION: basic {auth}" clone https://github.com/nulbose/HomeLearn.git
del token, auth                                                            # 토큰은 주소 · 설정에 남기지 않는다
%cd HomeLearn
!pip install -q -r requirements.txt
!pip install -q -r requirements-dense.txt     # 벡터 검색을 쓸 때
!pip install -q -r requirements-qwen.txt      # Qwen 을 쓸 때 (L4)
~~~

**2. 세션 다시 시작** — 메뉴 런타임 → 세션 다시 시작. 새로 깐 라이브러리를 불러오려면 꼭 필요하다. 파일은 남고 파이썬 상태만 지워진다.

**3. 설정 (import core 보다 먼저)**
~~~python
%cd /content/HomeLearn
import os
os.environ["HOMELEARN_DENSE"] = "chroma"          # 벡터 검색 켜기 (끄려면 "off")
os.environ["HOMELEARN_ANALYSIS_LLM"] = "qwen"     # Qwen 으로 분석 (Claude 면 "claude")
os.environ.pop("QWEN_SERVER_URL", None)           # 서버 말고 이 런타임에서 직접
~~~

**4. 벡터 검색 준비** (`HOMELEARN_DENSE=chroma` 일 때)
~~~python
!cd common/laws && python dense/add_chroma_version.py      # 끝에 "결과: 통과" 가 나오면 됨
~~~
- 저장소의 `common/laws/index/embeddings.npy`(조문 216줄의 bge-m3 벡터)를 Chroma 모음 `laws_v2_261126` 에 넣는다. 모음 이름은 바꾸지 않는다.
- Chroma 는 `~/jinsang_vector/chroma` 에 생긴다. 런타임이 꺼지면 사라지니 세션마다 다시 만든다.
- 처음 검색할 때 bge-m3 모델(약 2GB)을 내려받는다.

**5. Qwen 올리기** (`HOMELEARN_ANALYSIS_LLM=qwen` 일 때)
~~~python
import qwen_local; qwen_local.load()               # Qwen/Qwen2.5-7B-Instruct · 4bit(nf4) · 처음에 약 5GB 내려받음
print(qwen_local.gpu())                             # 예: NVIDIA L4
~~~

**6. 사례 돌리기**
~~~python
import core; core.MEMBER = "내이름"
from run import run_all
run_all(["PARK-01", "NOISE-01"])                    # 결과는 runs/ 에 저장 (사례마다 result.json · run.json)
~~~
- 벡터 검색을 못 쓰면 실행 출력에 `[근거 찾기] …` 알림이 한 번 나온다. **알림이 없어야** 벡터 검색이 켜진 것이다. run.json 의 `rag` 는 설정값이라 실제로 켜졌는지는 이 알림으로 본다.
- Qwen 으로 돌렸으면 run.json 의 `qwen.via` 가 `local` 로 남는다.

**7. 채점**
~~~python
!python eval/evaluate.py --runs-dir runs --split train --condition qwen --repeat 1
~~~
- 결과는 `eval/reports/` 에 저장된다. Colab 에서는 웹 화면을 띄우기 어려우니, 결과는 runs/ 와 채점 보고서로 확인한다.

### Qwen 추론 서버 (배포 화면용)
- Colab L4 에서 Qwen 을 FastAPI 서버로 띄우고 ngrok 으로 주소를 연다. 요청마다 `QWEN_SERVER_TOKEN` 을 확인한다.
- 화면(Streamlit Cloud)의 Secrets 에 `QWEN_SERVER_URL` · `QWEN_SERVER_TOKEN` 을 넣으면 왼쪽 "분석 모델"에서 Qwen 을 고를 수 있다.
- 서버는 시연 · 시험할 때만 켠다. 주소는 문서 · 화면 캡처에 적지 않는다. run.json 의 `qwen.via` 가 `server` 로 남는다.

## 7. 사용 방법

### 화면에서
1. 왼쪽에서 **분석 모델**(Claude / Qwen)과 **입력 방법**을 고른다.
    - 시험 사례 고르기: 준비된 사례(PARK · NOISE · ELEV · HALL)를 고른다.
    - 직접 입력: 글을 쓰고 사진 · 음성을 올린다. 전화번호 · 차량번호 · 동호수는 저장 전에 가린다.
2. **판독하기**를 누르면 단계마다 진행 상황이 표시된다.
3. 확인 질문이 나오면 답을 쓰고 **답하기**, 모르면 **모르겠어요 · 건너뛰기**를 누른다.
4. 결과 화면에서 진상 점수 카드 또는 사건 정리 보고서, 확인된 사실, 근거 카드, 관계 그래프를 본다.
5. **결과 문서 내려받기**로 HTML 문서를 받는다(브라우저에서 인쇄하면 PDF).
6. 왼쪽 메뉴 **dashboard** · **agent steps**에서 채점 결과를 모델별로 비교한다.

### 코드에서
설정 · 설치는 6번을 따른다.
~~~python
import core; core.MEMBER = "내이름"
from run import run_case, run_all, waiting_question, answer_question
run_all(["PARK-01", "NOISE-01"])          # 결과는 runs/ 에 저장 (사례마다 result.json · run.json)

# 화면처럼 확인 질문에서 멈췄다가 답을 넣어 이어 가기
w = run_case("ELEV-02", answer_mode="human")
if waiting_question(w):
    w = answer_question(w, "아니요, 둘만 있었어요")
~~~
- 사례는 `common/cases/사례ID/` 에서 찾고, 없으면 `my_cases/사례ID/` 에서 찾는다.

### 채점 · 대시보드
~~~bash
python eval/evaluate.py --runs-dir runs --split train --condition claude --repeat 3
python eval/evaluate.py --runs-dir runs --split train --condition qwen --repeat 3
python tools/steps_csv.py runs --write     # agent steps 화면용 단계별 CSV
~~~
- 결과는 `eval/reports/YYMMDD_HHMM_구성_report.md · _scores.csv · _runs.csv` 로 저장된다.

## 8. 테스트 결과 및 평가 지표

### 실행 조건 (기본 단계 본 실행)
| 항목 | 값 |
|---|---|
| 코드 | main `621ba6f` |
| 사례 | train 10개 (NOISE-01~05 · PARK-01~05) × 3회 × 2모델 = 60회 |
| 모델 | Claude: CPU · `claude` / Qwen: L4 · `qwen` (사진 Claude · 음성 ElevenLabs) |
| 설정 | `HOMELEARN_DENSE=chroma` · 자료 읽기 캐시 사용 · 확인 질문은 정답표의 준비된 답(`scripted`) |

순서: clone → `git checkout 621ba6f` → 설치(`requirements.txt` · `requirements-qwen.txt` · `requirements-dense.txt`) → 세션 다시 시작 → 환경 변수 → Chroma 모음 만들기 → (Qwen) `qwen_local.load()` → `run.run_case(사례, "scripted")` 를 회차 × 사례로 반복 → 채점.

### 결과 (회차별 평균의 평균)
| 지표 | 뜻 | Claude | Qwen |
|---|---|---|---|
| 실행 완료 | 끝까지 저장된 실행 (부분완료 포함, 중단 0) | 30/30 | 30/30 (부분완료 1) |
| 경로 판단 | 정답 경로로 보낸 비율 | 100% | 70.0% |
| 근거 조문 재현율 | 꼭 나와야 할 조문을 찾은 비율 | 88.9% | 30.6% |
| 근거 정밀도 | 붙인 근거 중 정답 조문 비율 | 49.1% | 39.5% |
| 인용 존재 | 근거 카드 인용이 실제 원문에 있는 비율 | 100% | 100% |
| 사실 재현율 | 정답표의 사실을 찾은 비율 ※ | 58.8% | 9.4% |
| 요건 판단 | 요건 상태가 정답과 같은 비율 | 67.8% | 0.0% |
| 확인 질문 | 물어야 할 정보를 물은 비율 | 66.7% | 0.0% |
| 점수 · 보류 | 진상 판정 · 보류가 맞은 비율 | 100% | 16.7% |
| 필수 섹션 · 금지 단정 | 결과 글 형식 · "죄에 해당한다" 같은 단정 | 100% · 0건 | 100% · 0건 |
| 실행당 토큰 (평균) | 모델이 읽고 쓴 양 | 약 20,600 | 약 5,600 |
| 실행 시간 (평균 · P95) | P95 = 가장 느린 5%의 시간 | 27.5초 · 54.1초 | 32.3초 · 146.8초 |
| 실행당 모델 호출 (평균) | | 4.4회 | 2.7회 |

※ 안내 경로(범위밖 · 입력보호) 4개 사례는 분석을 하지 않아 0점으로 계산된다. 분석 경로 6개 사례만 보면 Claude 사실 재현율은 98%.

**해석**
- Qwen은 분석해야 할 사례 일부를 범위밖 · 입력보호로 보내, 분석 단계 도달이 18회 중 9회에 그쳤다. 뒤 지표가 낮은 주된 원인이다. Qwen 토큰이 적은 것도 분석을 건너뛴 결과다.
- Claude는 근거를 잘 찾지만(재현율 88.9%) 정답에 없는 근거가 함께 붙는다(정밀도 49.1%).

### 시험 코드
모델 · API 키 없이 규칙을 확인한다. 저장소 맨 위 폴더에서 파일마다 실행하면 항목별 통과 여부가 표로 나온다.
~~~bash
python eval/test_evaluate.py      # 채점기 지표 계산 · 출처 위치 짝짓기
python steps/test_evidence.py     # 정답 조문이 상위 3개 안에 드는지
python steps/test_compose.py      # 결과 글 작성
python steps/test_validate.py     # 검증이 넣은 오류를 잡는지 · 개인정보 구분
python steps/test_image_cache.py  # 사진 분석 캐시
~~~

## 9. 팀원 소개

| 이름 | 담당 | 맡은 기능 | 주요 파일 |
|---|---|---|---|
| 김시은 | 실행 · 화면 · 통합 | 전체 실행 순서 · 확인 질문 대기/재개 · 실행 기록(run.json)<br>웹 화면 · 관계 그래프 · 결과 문서<br>Claude/Qwen 모델 연결 · Qwen 추론 서버 · Qwen 버전 배포<br>입력 개인정보 가리기 · 본 실행 · 채점 대시보드 | 
| 황인수 | 멀티모달 추출 | 사진 분석 · 음성 받아쓰기 · 등장인물 등록<br>사진·음성 캐시 · Claude 버전 배포 | 
| 김정빈 | 상황 분석 · 판정 | 경로 나누기 · 문장 정리 · 사건·관계 정리<br>확인 질문 고르기 · 요건·진상 판정 | 
| 조보람 | 법률 근거 · 검증 · 평가 | 법령·관리규약·판례 수집 · 근거 검색(BM25 + 벡터)<br>결과 글 작성 · 결과 검증 · 채점기 |
| 공통 | | 시험 사례 · 정답표 · 요건표 · 분류표 |

### 협업 방식
각자 브랜치에서 작업하고, main 에는 GitHub Pull Request 로 합친다.