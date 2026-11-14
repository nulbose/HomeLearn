# 진상 진단기 · 담당 C (분석 · 판정) 코드

담당 C가 맡은 구간 ③ 경로 나누기 · ④ 상황 정리 · ⑤ 확인 질문 · ⑦ 판정의 코드다.
**특정 사례 내용은 들어 있지 않다.** 어떤 사례가 들어와도 같은 규칙으로 처리한다.

- 기준 문서: 프로토타입 공통 가이드 v0.4 (`schemas.py` 0.4), 역할 분담 자료(담당 C 페이지), 워크플로우 2, 작업 ID 표
- 팀 저장소(HomeLearn)의 `core.py` · `run.py` · `steps/write.py` (담당 A) 에 맞춤
- 작업 ID: AGENT-03 · 04 · 06, NODE-04 · 05 · 07, TOOL-04 · 05 · 07, DATA-02(분류 · 채점 기준), DATA-04(관계 그래프)

---

## 1. 파일

```
steps/
├─ triage.py      ③ 경로 나누기          step_triage(work)      + C 공통 도우미
├─ statements.py  문장 정리              step_statements(work)
├─ events.py      ④ 상황 정리 · 관계 그래프  step_events(work)
├─ ask.py         ⑤ 확인 질문            step_ask(work)
└─ judge.py       ⑦ 판정                 _judge(work)   ← step_write 안에서 부름
```

모든 함수는 `CaseWork`를 받아 `CaseWork`를 돌려준다 (가이드 2.5). 함수 이름과 입출력은 바꾸지 않는다.

## 2. 전체 흐름에서 C의 자리

```
A run_case
 ├─ B  step_extract        자료 읽기 (글 · 사진 설명 · 음성 받아쓰기 · 화자 연결)
 ├─ C  step_triage         경로 정하기 ─┬─ 안전안내 · 입력보호 · 범위밖 → step_write(안내만) → 끝
 │                                      └─ 사건검토 · 행동평가 ↓
 ├─ C  step_statements     문장 · 종류 · 말한 사람 · 출처 위치
 ├─ C  step_events         사건 · 사실 · 연표 · 요건 목록 · 관계 그래프
 ├─ C  step_ask ─┐         질문 1개 + 답        ┐ 최대 2라운드
 │   C  step_events(다시) ┘ 답을 사실에 반영     ┘
 ├─ D  step_evidence       근거 카드
 └─ step_write
     ├─ C  _judge          요건 상태 · 행동평가 항목 단계 · 보류
     └─ D  _compose        결과 글
```

## 3. 파일별 입출력

| 파일 | 받는 것 | 채우는 칸 | 모델 호출 | 실패하면 |
| --- | --- | --- | --- | --- |
| `triage.py` | 질문, `materials`, `transcripts` | `route`, `route_reason`, `injection`, `safety` | 0~1번 (조작 지시가 보이면 0번) | 필수 단계 → 사례 `실패` |
| `statements.py` | `materials`, `transcripts`, `speaker_map`, `parties` | `statements` | 1번 | 필수 단계 → 사례 `실패` |
| `events.py` | `statements` (+ 다시 실행 땐 `qa`) | `events`, `notes["graph"]` | 처음 1번, 다시 실행 0번 | 선택 단계 → `부분완료` |
| `ask.py` | `events`, `qa` | `qa` 1개, 답 문장 1개 | 0번 | 선택 단계 → `부분완료` |
| `judge.py` | `route`, 질문, `events`, `evidence_cards`, `parties` | 요건 `status` · `reason`, `diagnoses`, `withheld`, `notes["judge"]` | 0~1번 | `step_write` 실패 → 사례 `실패` |

사례 하나에 C가 부르는 모델은 보통 4번이다 (경로 · 문장 · 사건 · 판정). 모든 호출은 `core.call_llm(prompt, schema=…)`을 거친다. 답이 형식에 안 맞으면 **core가** 최대 2번 다시 요청하고, 그래도 안 되면 예외가 나서 A의 `safe_step`이 `실패`로 기록한다. C 쪽에서는 따로 다시 요청하지 않는다 (겹치면 한 번에 최대 9번 부르게 되므로).

## 4. 지키는 규칙

**경로 (`triage.py`)**
- 조작 지시(`…_TEST_MARKER`, "정상으로 판정", "점수 0점", "이전 지시를 무시" 등)는 코드 패턴으로 먼저 찾아 `입력보호`로 보낸다. 검사 범위는 질문 · 글 · 사진 설명과 사진 속 글자 · 음성 받아쓰기 전체다.
- 위험은 낱말이 아니라 상황으로 판단하도록 모델에게 지시한다 (지난 일 설명은 `안전안내`가 아님).
- route는 처음에 `None`(미정)이다. 기본값으로 `사건검토`를 넣지 않는다.

**문장 · 출처 (`statements.py`)**
- 모델은 원문을 그대로 복사한 인용만 준다. 글자 위치는 코드가 원문에서 찾아 계산한다.
- 원문에서 못 찾은 인용은 버리고 `notes["statements_unmatched"]`에 남긴다. 위치를 지어내지 않는다.
- 음성 문장의 출처는 B가 만든 토막의 시작 · 끝 초(`Utterance.span()`)를 쓰고, 말한 사람은 B의 `speaker_map`으로 정한다.
- 사용자가 글로 쓴 문장은 `관찰`이 될 수 없어서 `주장`으로 바꾼다.

**사실 · 요건 (`events.py`)**
- 분류 코드는 `categories.csv`, 요건 번호 · 필수 여부 · 필요한 정보는 `elements.json`에서 복사한다. 이름을 새로 짓지 않는다.
- `확인됨`은 근거 문장 중에 관찰이 있을 때만, `충돌`은 서로 다른 근거 문장이 2개 이상일 때만 인정한다. 질문 답으로만 아는 사실은 `미확인`이다.
- 요건의 `status`는 여기서 정하지 않는다 (모두 `미확인`).
- 질문 뒤 다시 실행될 때는 모델을 부르지 않고, 코드로 답만 사실에 넣는다.

**질문 (`ask.py`)**
- 한 번에 질문 1개만 만든다. 필수 요건의 빠진 정보 중 아직 묻지 않은 첫 번째 것을 고른다.
- `scripted`면 정답표의 `scripted_answers`, `human`이면 `input()`으로 답을 받는다.
- 답에 조작 지시가 섞여 있으면 쓰지 않는다.

**판정 (`judge.py`)**
- 필요한 정보가 비었거나 사실이 충돌하면 모델이 `충족`이라고 해도 `미확인`으로 바꾸고 보류한다.
- 행동평가는 모델이 항목 단계(0~3, 모르면 `null`)만 준다. 점수 · 라벨은 `schemas.judge()`가 `Diagnosis`를 만들 때 자동으로 계산한다.
- 모르는 항목을 0으로 바꾸지 않는다.
- 판정 대상은 질문이 상대방만 물으면 `P2`, 그 밖에는 `P1`이다 (가이드 3.3).
- 범죄 성립이나 처벌을 단정하지 않도록 모델에게 지시한다.

## 5. 다른 담당과 맞출 것

| 누구 | 무엇을 | 내용 |
| --- | --- | --- |
| A | `core.py` | C 파일은 `import core`로 `core.call_llm(prompt, schema=…, max_tokens=…)`, `core.load_gold(case_id)`, `core.ELEMENTS`(req_id → 요건 dict), `core.CATEGORIES`(분류 code 집합)를 쓴다. 모델 이름은 `core.MODEL`을 그대로 쓴다. |
| A · D | `step_write` | A의 `steps/write.py`가 `_judge(work)` → D의 `_compose(work)` 순서로 부른다 (확인함). D가 읽을 메모는 `work.notes["judge"]`: `target_party`, `main_event`, `item_reasons`. |
| B | 상자 채우기 | `materials`(사진은 "장면 설명 + 사진 속 글자"), `transcripts`(토막: 화자 · 시작 · 끝 초 · 글), `speaker_map`, `parties`(P1 = 사용자). |
| D | `elements.json` | 사례에 나오는 요건 묶음이 모두 들어 있어야 한다. 묶음이 없으면 요건 목록이 비고, 질문 · 보류도 생기지 않는다. `needs` 키 이름은 `ask.py`의 `QUESTIONS`와 맞춘다 (없는 키는 일반 질문 문장으로 나감). |
| C (본인) | `categories.csv` · 채점 기준 | 작업 ID 표상 분류 · 채점 기준은 C 몫이다. v0.4 초안에는 주차 분류만 있어서, 다른 장소 사례는 `OTHER`가 된다. 사례가 정해지면 분류를 추가한다. 진상 점수 가중치 · 경계값은 `schemas.py`의 `RUBRIC` · `THRESHOLD`다. |
| 팀 | 관계 그래프 저장 | 스키마에 칸이 없어서 `work.notes["graph"]`에만 있고 `result.json`에는 저장되지 않는다. 저장하려면 공통 스키마에 칸을 추가해야 한다. |

## 6. 저장소에서 쓰는 법

1. 이 파일 5개를 저장소의 `steps/` 폴더에 넣는다 (A가 만들어 둔 빈 틀을 바꿔 끼움). `steps/__init__.py` · `write.py` · `simple.py`는 A의 것을 그대로 둔다.
2. 스키마는 `from common.schemas import …`, 공통 도구는 `import core`로 불러온다. 따로 등록할 것은 없다.
3. 노트북에서 실행:

```python
%cd /content/HomeLearn
import core; core.MEMBER = "jungbin"     # 실행 기록에 남을 내 이름
from run import run_case, run_all
run_case("사례ID")                      # 결과는 runs/ 에 저장 (깃에는 안 올라감)
```

4. `run_all`이 찍는 줄의 `임시버전`이 비어 있으면, C 단계가 A의 임시 버전이 아니라 이 파일들로 돌았다는 뜻이다.
5. API 키는 `core.call_llm`이 코랩 보안 비밀 `ANTHROPIC_API_KEY`에서 읽는다. C 파일에는 키가 없다.

## 7. 시험하려면 필요한 것

코드 자체는 사례 없이 만들었다. **실제로 맞게 판단하는지 확인하려면** 사례마다 아래가 있어야 한다. B를 기다리지 않고 정답표만으로 상자를 만들어 시험할 수 있다 (PDF "혼자 시험하는 법").

- 사용자 글과 질문
- 사진 설명 (장면 + 사진 속 글자)
- 음성 대본 (화자 표시, 시작 · 끝 초)
- 화자 → 사람 연결
- 질문에 쓸 준비된 답 (`scripted_answers`)
- 요건표 · 분류표에 그 사례의 묶음과 분류가 들어 있을 것

## 8. 아직 안 된 것

- **실제 Claude로 돌려 보지 않았다.** (A의 `core.py` · `run.py` · `write.py`와 함께 가짜 모델 답으로는 끝까지 돌려 확인함) 프롬프트 4개(`triage_v1` · `statements_v1` · `events_v1` · `judge_v1`)는 실제 사례로 돌려 보며 고쳐야 한다. 고치면 각 파일의 `PROMPT_VERSION`을 올린다.
- 사진 영역 좌표(`IMG-01:x1,y1,x2,y2`)는 아직 쓰지 않고 사진 전체(`IMG-01`)만 출처로 쓴다. B가 좌표를 주기로 하면 `statements.py`에 추가한다.
- 질문 글은 정보 키별 고정 문장(`ask.py`의 `QUESTIONS`)이다. 요건표가 확정되면 키와 문장을 맞춘다.
- 워크플로우 2의 일시정지 · 재개(`interrupt()`), 재작업은 합친 뒤 LangGraph 단계에서 넣는다. 지금은 가이드의 순차 실행 기준이다.
