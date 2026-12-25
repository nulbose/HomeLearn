"""담당 D. ⑥ 근거 찾기 (AGENT-05 법령 리서치 · NODE-06 · TOOL-06 search_legal)

하는 일: 사건(result.events)마다 법령 조문(core.LAW_CHUNKS)에서 관련 조문을 골라
         근거 카드(result.evidence_cards)를 만든다.
시작점: steps/simple.py 의 simple_evidence() · _tok() 를 복사해 와서 고침 (원본은 손대지 않음).

VS Code 에서 쓰는 법: 이 파일을 열고 셀(# %%) 위의 "Run Cell" 을 눌러도 되고,
                     시험은 steps/test_evidence.py 를 열어 셀을 차례로 실행한다.

v0.5 (12/17, RAG 1차 채택안 · 보람): 실험 사본(eval/experiments/evidence_exp.py)에서 채택한 것만 옮김 → 2-17 · 2-18
  거르기(약한 카드 보류 · 같은 조문 한 장 · 판례 조건) · 메타데이터(요건표 연결 밖 낮추기 · 정의 조문 연결 빼기 · '안 되는 법' A·C·F)
  · 결합 비율(점수 가중합 0.85) · 낱말 표 어간 · 재정렬(Re-ranking) 30% · Top-k 자동 조정 · 조건부 필터
  끄기: 환경 변수 HOMELEARN_RAG=v0.4 → v0.4-1 과 똑같이 돎 (2-18). 값 하나씩도 이 파일 상수로 켜고 끔
  기록: 설정 값은 core.register_switch 로 run.json switches 칸에 (실행마다 같음)
        실제로 쓴 것(dense_used · fusion · rerank_used)은 실행마다 새로 work.notes["rag"] 에 (12/17 시은 지적: switches 는 안 비워짐)
"""

# %% 1. 불러오기
import csv                                         # 사건의 종류에 대한 분류표(categories.csv) 읽기(예: 주차·흡연·층간소음)
import os                                          # 환경 변수(HOMELEARN_RAG) 읽기 (v0.5)
import re                                          # 특정 규칙이나 패턴을 가진 글자를 찾기 -> 현재 목적은 "제1항의 죄"처럼 따름 항을 찾는 것
from pathlib import Path                           # 분류표 파일 위치 찾기, pathlib 경로 도구 모음
from typing import get_args                        # schemas.py에서 AUTHORITY를 가져옴, get_args 괄호 안에 넣은 것들을 가져오기

import core                                        # core.py를 불러오기
from common.schemas import AUTHORITY, CaseWork, EvidenceCard  # schemas.py에서 AUTHORITY(출처), CaseWork(사건), EvidenceCard(근거카드)를 불러오기

# %% 2. 상수값 설정

# 2-1. 이 파일 코드의 파일 버전
EVIDENCE_VERSION = "v0.5"

# 2-2. 색인 글
# True : search_text(법 이름 + 조 제목 + (호면 위 항 머리말) + 원문)로 색인. 카드에는 원문만 보임
# False: 법 이름 + 조 제목 + 조 번호 + 원문
USE_SEARCH_TEXT = True

# 2-3. 일상어 → 법률용어 매핑 : 사건 요약에 왼쪽 문구(일상어)가 나오면, 오른쪽 문구(법률용어)도 같이 찾음
# 이유: 법 조문에는 "협박·모욕·손괴"처럼 적혀 있어서 "차 긁어 버린다", "욕" 같은 말로는 못 찾음
# 왼쪽 말은 낱말 일부만 맞아도 됨. 예) "긁어" → "긁어버린다" 안에서도 찾음
# 왼쪽이 목록 두 개면, 두 목록에서 하나씩 모두 나와야 함 (맨 아래 관리주체 줄)
# 주의: 시험 문제를 보고 만든 표라, 시험 문제에만 잘 맞을 수 있음
# 일부러 넣지 않은 낱말
# - "택배": 문 앞에 택배를 둔 것뿐인 싸움에도 절도가 올라옴
# - "강아지·반려" 같은 동물 이름: 목줄을 안 했다는 말이 있을 때만 넓힘
# - "관리사무소"만 나올 때: "관리실 앞에 이중주차"처럼 장소로만 나오면 관리주체 조문이 주차·소방 조문을 밀어냄
#   → 관리사무소에 연락·신고·요청한 일이 있을 때만 넓힘
QUERY_EXPAND = [
    (["욕", "막말", "개념 없", "개념없"],                 "모욕 공연히"),
    (["긁어", "긁겠", "부숴", "부수겠", "죽여", "죽이겠", "가만 안", "가만두지", "두고 보자", "해코지"],
                                                         "협박"),
    (["찌그러", "부서", "부숴", "깨뜨", "깨져", "망가", "파손", "흠집", "긁힌", "긁힘", "긁혀", "긁혔",
      "찍힌 자국", "찍힘 자국", "찌그러진", "금이 가", "깨진"],
                                                         "재물 손괴 효용"),
    (["채팅방", "단톡", "카톡", "게시판", "올리", "올려", "퍼뜨"],
                                                         "정보통신망 공공연하게 명예 훼손 비방"),
    (["발소리", "쿵쿵", "뛰어", "뛰는", "망치"],             "층간소음 뛰거나 걷는 동작 직접충격 기준"),
    (["베란다", "발코니", "화장실"],                       "세대 내에서의 흡연 간접흡연"),
    (["쌓아", "쌓여", "적치", "방치"],                     "적재 물건 피난시설"),
    (["엘리베이터", "엘베"],                               "승강기"),
    (["훔", "도난", "도둑", "가져가", "가져갔", "가져감", "들고 가", "들고 갔", "들고 감", "없어졌", "사라졌"],
                                                         "타인의 재물 절취 절도"),
    (["목줄", "리드줄", "가슴줄", "안 묶", "안묶", "풀어 놓", "풀어놓", "풀어 둔", "풀어둔"],
                                                         "등록대상동물 동물 목줄 안전조치"),
    (["오줌", "소변", "똥", "대변", "배변", "배설"],          "배설물 즉시 수거"),
    (["이사", "이삿짐"],                                   "공용부분 임시로 사용 적재"),
    ([["관리사무소", "관리실"], ["연락", "알리", "알렸", "전화", "신고", "요청", "전달", "민원", "항의"]],
                                                         "관리주체"),
]

# 2-4. 조문을 찾을 때 사건 요약과 법률용어를 각각 몇 번 반복해서 넣을지(같은 말을 여러 번 넣으면 점수에 더 크게 반영됨)
SUMMARY_WEIGHT = 1  # 시험결과: 1>2, train 재현율 0.833, 정밀도 0.514 vs 0.486
EXPAND_WEIGHT = 3   # QUERY_EXPAND("협박" 등)을 몇 번 넣을지
                    # 1이면 train 재현율 0.667, 2~4는 0.833 으로 같아 가운데 3으로 둠

# 2-5. 분야 힌트 표: 이야기에 왼쪽 낱말(words)이 나오면, 오른쪽 조문(prefixes)에 점수를 더 줌
# 조문 번호는 앞부분만 적음. 예) "건강증진법" → 건강증진법으로 시작하는 조문 전부
# 주의: "공주법-20"은 공주법-20-1, 20-2 …만 해당하고 공주법-20의2는 해당 안 됨
# 일부러 넣지 않은 낱말
# - "차": "발로 차", "차주"에도 걸려서 엉뚱하게 교통방해 조문이 올라옴
# - "엘리베이터": "엘리베이터에서 담배" 같은 싸움에서 금연 조문이 밀려남
# - "강아지·반려" 같은 동물 이름: "강아지가 짖고 욕함"에도 동물보호법이 1등이 됨
#  → 목줄·배변처럼 동물을 돌보는 일에 대한 낱말만 넣음
FIELD_HINTS = [
    {"words": ["흡연", "담배", "금연"],
     "prefixes": ["공주법-20의2", "건강증진법", "건강증진법시행령", "규약-서울준칙-93", "규약-서울준칙-94"]},
    {"words": ["층간소음", "소음", "쿵쿵", "발소리"],
     "prefixes": ["공주법-20", "층간소음규칙", "경범죄법-3-1-21",
                  "규약-서울준칙-98", "규약-서울준칙-99", "규약-서울준칙-100", "규약-서울준칙-101"]},
    {"words": ["주차", "이중주차", "차량"],          # "차" 한 글자는 뺌: "발로 차"·"차주"에도 걸려 시험표 9번에 교통방해가 올라옴
     "prefixes": ["형법-185", "형법-314", "소방기본법-21의2", "규약-서울준칙-83-0"]},
    {"words": ["복도", "계단", "적재", "물건", "통로"],
     "prefixes": ["소방시설법-16", "규약-서울준칙-5", "규약-서울준칙-83-0"]},
    {"words": ["사진", "단톡", "채팅방", "게시"],
     "prefixes": ["정통망법-70", "형법-307"]},
    {"words": ["목줄", "리드줄", "가슴줄", "배설", "배변", "오줌", "소변", "대변", "똥"],
     "prefixes": ["동물보호법", "동물보호법시행규칙"]},
    {"words": ["도난", "도둑", "훔"],
     "prefixes": ["형법-329"]},
    {"words": ["파손", "손괴", "흠집", "긁힌", "긁힘", "긁혀", "찌그러", "깨진"],   # 11/17 재물손괴 (분류가 OTHER 여도 걸림)
     "prefixes": ["형법-366"]},
    {"words": ["협박"],   # v0.3: 낱말 확장 "협박"(2-2)이 걸리면 협박 조문에도 가산점
     "prefixes": ["형법-283"]},    #  요약에 "현관문 두드림·녹음" 같은 말이 붙으면 경범죄 조문이 협박 조문을 밀어냈음 (NOISE-01, 11/24 실행)
]

# 2-6. 사건 종류(주차·소음 등)에 맞는 조문에 점수 더 주기: 1등 점수의 25%만큼 더함
# 11/16 시험 결과: 0.25 → 맞는 조문이 가장 많이(14개) 3등 안에 들어옴 / 0.5  → 1번 문제(주차 중 욕·협박)에서 협박 조문이 주차 조문에 밀림 / 1.0  → 1등이 주차 규약이 되고, 맞는 조문 9개 중 8개만 찾음
HINT_BONUS = 0.25

# 2-7. "제1항의 죄"처럼 다른 항을을 가리키는 칸은 감점
# 예) 형법 제283조 (협박)
#     ① 사람을 협박한 자는 … 처한다. → 점수 그대로 반영(내용이 다 적혀 있음)
#     ② 자기 부모에게 제1항의 죄를 범한 때에는 … → 점수를 반으로 줄임
#     ③ 제1항 및 제2항의 죄는 피해자가 원하지 않으면 … → 점수를 반으로 줄임
# 이유: ②·③에도 "협박" 글자가 있어서, 이웃 협박 사건에 ① 대신 ②·③이 뽑혔음 / 깎은 만큼 ①은 점수가 높아서 ①이 먼저 뽑히게 함
# 예외: 다른 항을 가리켜도 "의 죄·의 형"이 없으면 깎지 않음 (예: 공동주택관리법 제20조 ② "제1항에 따른 층간소음")
#      예) 공동주택관리법 제20조 ② 제1항에 따른 층간소음으로 피해를 입은 사람은 관리사무소(관리주체)에 알리고, 소음을 낸 집에 그만하라고 권고해 달라고 요청할 수 있다.
#         → 이웃 싸움에 꼭 필요한 내용이 직접 적혀 있음
FOLLOW_RE = re.compile(r"(제\d+항|전항)[^.]{0,15}?의\s*(죄|형)|몰수")
FOLLOW_PENALTY = 0.5  # 임의값
#     "제d항의 죄", "제d항의 형", "전항의 죄·형", "몰수" 글자를 찾는 정규식. 15글자 안에 "의 죄"·"의 형"이 없으면 감점 안 함
#     "제d항" 또는 "전항"이 나오고, 그 뒤 마침표 없이 15글자 안에 "의 죄" 또는 "의 형"이 나오면 찾음. 또는 "몰수"가 있으면 찾음.
#     \d+ = 숫자 여러 개(1, 12, 123), |	또는, [^.]	마침표(.)가 아닌 글자 하나, {0,15} 앞의 것이 0개~15개, ? 그중 가장 짧게 잡기
#     \s* 빈칸 없어도 되고 여러 개도 됨

# 2-8. 주제 낱말이 없으면 빼는 조문: 사건 요약·분류·행동에 왼쪽 낱말이 하나도 없으면 오른쪽 앞부분 조문은 점수 0
# 소방: 소방기본법 21조의2·시행령 7조의14는 '소방차 전용구역' 이야기인데, "주차" 낱말만 겹쳐서
#       그냥 이중주차한 사건에 1~3등으로 붙었음 (PARK-01·02·03, train 3회)
#       소방시설법(복도 피난시설)은 빼지 않음: "복도에 짐을 쌓음"처럼 소방 낱말 없이도 맞는 조문
# 흡연: 소방 조문을 빼자 그 자리에 금연구역 조문(건강증진법 9조 ⑤ "지하주차장")이 "주차장" 낱말만 겹쳐 올라옴
#       (PARK-02·03, train 3회) → 담배 이야기가 없는 사건에서는 흡연 조문을 뺌
# 한 줄 = (주제 낱말, 뺄 조문 앞부분, 이 분야로 분류된 사건이면 낱말이 없어도 빼지 않음)
#   예) 분류가 흡연(SMOKE_…)인데 요약에 "담배"가 안 적힌 경우에도 흡연 조문은 남김
TOPIC_GATES = [
    (["소방", "전용구역", "소화전", "화재"],          ["소방기본법", "소방기본법시행령"], ""),
    (["흡연", "담배", "금연", "연기", "꽁초"],         ["건강증진법", "건강증진법시행령", "공주법-20의2",
                                                      "규약-서울준칙-93", "규약-서울준칙-94"], "흡연"),
]

# 2-9. 벡터 검색(임베딩) 섞기 - 뜻이 비슷한 조문도 찾기
# BM25 순위와 임베딩 순위를 RRF로 합쳐서 최종 순위를 정함
# 점수 = 1/(RRF_K + BM25 순위) + 1/(RRF_K + 임베딩 순위) → 두 개 다 순위가 높을수록 점수가 큼
# 켜고 끄기: 환경 변수 HOMELEARN_DENSE = off(기본) · numpy · chroma (최종 실행은 chroma) → 5절 _dense_mode()
USE_DENSE = False  # 예비값: core에 DENSE 값이 없을 때만 씀. False = 끔, True = 켬
RRF_K = 60         # RRF 논문(Cormack 외, 2009)이 쓴 값 그대로

# 2-9-1. 벡터 DB(Chroma) 자리 (v0.4, 11/26) — 법령 수집 세션이 dense/add_chroma_version.py 로 넣은 모음
# 모음 안 벡터 = index/embeddings.npy 와 같은 bge-m3 벡터 (search_text 로 만든 것) → numpy 와 같은 순위가 나와야 함
# 질문 글은 numpy 때와 같은 모델로 벡터를 만들어 Chroma 에 물어봄
# 이 폴더 · 모음이 없거나, 모음 개수가 자료 줄 수와 다르면 한 번 알리고 numpy 로 찾음
CHROMA_DIR = Path.home() / "jinsang_vector" / "chroma"    # iCloud 밖 (README_laws 1장)
CHROMA_COLLECTION = "laws_v3s_261216"                      # 234줄 판 v234s (12/17 바꾸는 날 · 옛 216줄 판 = laws_v2_261126)

# 2-10. 사건마다 고를 조문 수
# 테스트 결과 맞는 조문이 대부분 3등 안에 들어와서 3으로 정함. 2로 하면 재현율이 11/16 → 10/16 으로 떨어짐
TOP_K = 3

# 2-11. 버림 기준: 그 사건 1등 점수의 30%보다 낮으면 버림
# 11/16 시험 결과: 0.3 → 맞는 조문이 하나도 안 버려짐 / 0.5 → 1번 문제의 협박 조문이 버려짐 / 0.7 → 맞는 조문 9개 중 8개만 남음
MIN_RATIO = 0.3

# 2-12. 판례 주제 표: 판례 카드는 이 표의 조건을 모두 통과할 때만 붙음 (표에 없는 판례는 붙지 않음)
# 왜: 판례는 판결요지가 길어서 "위층·이웃·차" 같은 흔한 낱말로 점수가 쌓임 → 주차 사건에 층간소음 판결,
# - "prefixes": 판례
# - "statutes": 법
# - "fields"  : 사건 분야
# - "words"   : 사건 요약·분류·행동에 이 낱말 중 하나가 있어야 함 (여러 사람 앞에서 한 일인지)
# 판례를 새로 넣으면 이 표에도 한 줄 넣어야 카드로 나옴
# v0.4 (11/26): 새 판례 15건 연결 (초안 — 보람 확인 대기). 판례 번호 대신 요지 줄 번호(…-1, …-4)를 적으면 그 줄만 카드로 나감
#   - 질문 모양(판시사항, 예: "‘육로’의 의미")만 있는 줄과 절차 내용 줄(2020마7677-3 간접강제)은 빼고, 사실에 법리를 적용한 줄을 고름
#   - 조건은 되도록 "함께 뽑힌 조문"(statutes)으로: 그 죄 · 그 법이 걸린 사건에만 붙게 (판례가 흔한 낱말로 엉뚱하게 붙지 않게)
#   - 2016도12563(농로 일반교통방해)은 자료에서 빠져서 지움 → 육로 판례는 2001도6903 · 2009도13376 으로
PUBLIC_WORDS = ["단톡", "채팅방", "카톡방", "게시판", "게시", "올리", "올려", "퍼뜨", "여러 사람", "사람들 앞", "공개"]
POST_WORDS = ["게시", "안내문", "공고", "벽보", "전단", "붙여", "붙인", "떼"]     # 붙여 둔 글을 뗀 일인지 (2014도13083)
PRECEDENT_TOPICS = [
    # 1. 협박 · 명예훼손 · 모욕
    {"prefixes": ["판례-대법원-2007도606", "판례-대법원-2022도9187"],          # 협박: 해악의 고지
     "statutes": ["형법-283"]},
    {"prefixes": ["판례-대법원-2020도5813", "판례-대법원-2020도8336"],         # 명예훼손·모욕: 공연성
     "statutes": ["형법-307", "형법-311", "정통망법-70"], "words": PUBLIC_WORDS},
    # 2. 명예훼손 · 모욕
    {"prefixes": ["판례-대법원-2024도14555-1", "판례-대법원-2024도14555-3"],  # 게시판 비판 글: 진실 · 공익이면 위법 아님(310조), 가벼운 표현은 모욕 아님
     "statutes": ["형법-307", "형법-310", "정통망법-70"], "words": PUBLIC_WORDS},   #  -2(공익성 세부 기준)는 -1 과 겹쳐 뺌
    {"prefixes": ["판례-대법원-2025도3012"],                                  # 가벼운 욕은 원칙적으로 모욕 아님 (아파트 회의실)
     "statutes": ["형법-311"]},
    # 3. 층간소음
    {"prefixes": ["판례-서울북부지법-2022가합21884"],                         # 층간소음 손해배상
     "fields": ["소음"]},
    {"prefixes": ["판례-대법원-2008다57975"],                               # 참을 수 있는 정도(수인한도) 일반 기준
     "fields": ["소음", "흡연"]},
    {"prefixes": ["판례-대법원-2023도10313"],                               # 보복 소음(벽 · 천장 두드리기)도 스토킹
     "statutes": ["스토킹처벌법"]},
    {"prefixes": ["판례-대법원-2020마7677-1", "판례-대법원-2020마7677-4"],     # 지나친 층간소음 항의(전화 수십 번)는 위법 → 접근금지
     "statutes": ["민법-750", "민법-751", "스토킹처벌법"], "fields": ["소음"]},#  -2(금지청구 요건)는 질문 모양 · -3(간접강제)은 절차라 뺌
    {"prefixes": ["판례-대법원-2016도19417-2", "판례-대법원-2016도19417-3"],   # 집에서 크게 떠들고 음악 = 경범죄 인근소란
     "statutes": ["경범죄법-3-1-21"]},                                    #  -1(경찰관 직무집행법 일반론)은 이웃 다툼과 멀어 뺌
    # 4. 주차 
    {"prefixes": ["판례-서울북부지법-2025고합241"],                          # 공용 주차장 개인 표지판을 결의로 뗀 것 = 정당행위(무죄)
     "statutes": ["형법-366", "형법-20"], "fields": ["주차"]},
    {"prefixes": ["판례-대법원-2019도13764-2"],                            # 남의 차를 못 빼게 막은 것도 재물손괴 (-1 은 질문 모양)
     "statutes": ["형법-366"], "fields": ["주차"]},
    {"prefixes": ["판례-대법원-2014도3270"],                               # 개인 차 운전은 업무방해죄의 '업무' 아님
     "statutes": ["형법-314"]},
    {"prefixes": ["판례-서울북부지법-2021가합24985"],                        # 단지 차량 출입 통제가 참을 수 있는 정도를 넘지 않음
     "statutes": ["민법-214"], "fields": ["주차"]},                       #  민법-217(매연)은 이중주차에도 걸려서 뺌
    {"prefixes": ["판례-대법원-2001도6903", "판례-대법원-2009도13376-2"],     # 일반교통방해: 육로 (2016도12563 대신, 13376-1 은 질문 모양)
     "statutes": ["형법-185"]},
    # 5. 공용공간 · 다툼 · 반려견
    {"prefixes": ["판례-대법원-2021도15507"],                             # 아파트 공용부분(엘리베이터 · 계단 · 복도)도 주거침입 대상
     "statutes": ["형법-319"]},
    {"prefixes": ["판례-대법원-2014도13083"],                             # 엘리베이터 게시문을 뗀 것만으로는 문서손괴 아님
     "statutes": ["형법-366"], "words": POST_WORDS},
    {"prefixes": ["판례-대법원-2023도5440"],                              # 몸에 안 닿은 유형력은 신체 위험이 있어야 폭행
     "statutes": ["형법-260"]},
    {"prefixes": ["판례-부산지법-2007가단82390"],                          # 복도에 목줄 없이 나온 개 → 견주 배상
     "statutes": ["동물보호법-16", "동물보호법시행규칙-11", "민법-759", "민법-750"]},
]

# 2-13. 판례 점수 기준: 판례 점수가 그 사건 조문 1등 점수의 PREC_MIN_RATIO 이상이어야 붙음
# 0.3 = 조문 버림 기준(MIN_RATIO)과 같게 둠
PREC_MIN_RATIO = 0.3

# 2-14. 근거 카드 종류: schemas.py의 AUTHORITY 를 그대로 가져옴. "참고"는 법령·판례·규약이 아닌 것
AUTHORITY_OK = get_args(AUTHORITY)

# 2-15. 근거 카드에 옮겨 적는 조문 글은 400글자까지
# 더 길면 400글자 안에서 마지막 "다."까지만 자름 (문장 중간에서 안 끊으려고)
# 조문 137개 중 400글자 넘는 건 4개뿐: 규약 83조 3개 칸, 경범죄법 3조 2항
QUOTE_MAX = 400

# 2-16. 보류 기준: 2·3등 카드 점수가 1등의 HOLD_RATIO 미만이면 relevance에서 "보류".
# 보류 카드는 judge·compose·evaluate.py에서 빠짐. 1등은 늘 쓰임.
# 11/17 시험 결과: train runs 10개 재실행 비교 시 0 → 0.5 에서 정밀도 0.456 → 0.514, 재현율 그대로. / 0.6 이면 PARK-01 협박(283조 ①)이 보류로 빠져 재현율 0.833 → 0.750.
HOLD_RATIO = 0.5

# 2-17. v0.5 채택 설정 (12/17 · RAG 1차 실험에서 채택 · 근거: [심화프로젝트] 261216 1607 RAG 1차 실험 마무리 · 0947 PR 준비 문서)
#   숫자는 새 법령 판(234줄) · 정답표 v0.2 기준 train 59.2 → 81.7% (재현율 88.9 → 100) · dev 14.6 → 63.9% (33.3 → 83.3)
#   (Top-k 자동 조정 GAP_CUT 끔 = 실제 v0.5 기준. 켜면 정밀도 train 82.8 · dev 75.0, 재현율은 같음)
#   값 하나를 원래대로 돌리려면 괄호 안 v0.4 값으로 바꿈. 한꺼번에 돌리려면 2-18 (HOMELEARN_RAG=v0.4)
HOLD_RATIO = 0.6         # 보류 기준 (v0.4: 0.5) — 아래 GATE_SCORE 점수로 1등의 60% 미만이면 보류
GATE_SCORE = "bm25"      # 버림 · 보류 · 판례 기준을 잴 점수 (v0.4: "mixed" = 섞은 점수). "bm25" = 벡터 섞기 전 낱말 점수
                         #   까닭: 섞은 점수(RRF)는 값 차이가 작아 기준이 거의 안 걸림 (실험 E1)
SAME_ARTICLE_MAX = 1     # 같은 조(예: 준칙 83조 1호 여러 목)의 카드는 사건마다 이 수까지 (v0.4: 0 = 제한 없음) (실험 E2a)
PREC_COND = True         # 판례 조건: 아래 PREC_COND_WORDS 의 낱말이 사건에 있을 때만 그 판례를 붙임 (v0.4: False) (실험 E2e)
PREC_COND_WORDS = {
    "판례-서울북부지법-2022가합21884": ["손해배상", "배상", "위자료", "보상", "소송", "청구"],   # 층간소음 손해배상: 피해자가 배상을 청구할 때
    "판례-대법원-2025도3012": ["단톡", "채팅방", "여러 사람", "사람들 앞", "회의", "공개", "게시"],  # 가벼운 욕 모욕: 여러 사람 앞에서 한 말일 때
}
REQ_LINK_DEMOTE = 0.3    # 메타데이터 연결: 사건 분류 → 요건표(elements.json)에 걸린 조문 밖 조문(판례 제외)은 점수 × 0.3 (v0.4: 1.0 = 안 낮춤) (실험 R2)
LINK_SKIP = ["규약-서울준칙-5-1", "규약-서울준칙-5-2", "집합건물법-2-0-6"]   # 요건표 연결에서 뺄 '뜻만 정한' 조문 (v0.4: 없음) (실험 V)
RULE_A = True            # '안 되는 법' A: 분야가 정해져 있고 '소음'이 아니면 층간소음 전용 조문을 뺌 (v0.4: False)
RULE_C = True            # '안 되는 법' C: 사건 글에 반려동물 말이 없으면 동물보호법을 뺌 (v0.4: False)
RULE_F = True            # '안 되는 법' F: 뜻만 정한 조문(준칙 5조 · 집합건물법 2조)은 늘 뺌 (v0.4: False)
RULE_SLOT = True         # 위 규칙으로 뺀 카드도 자리는 차지한 것으로 셈 — 빈자리를 엉뚱한 다음 카드로 안 채움 (v0.4: False)
CC_ALPHA = 0.85          # 하이브리드 결합 비율: 점수 = 0.85 × 벡터 점수 + 0.15 × 낱말 점수 (둘 다 0~1 로 맞춤) (v0.4: 0 = RRF 순위 섞기)
                         #   근거: Bruch 외 (2023) 점수 가중합 · 벡터 검색이 꺼져 있으면 쓰이지 않음 (실험 CC)
EXPAND_STEM_ALL = True   # 일상어 표(2-3) 각 줄에 어간 · 흔한 활용형을 더함 (예: 깨진 → 깨지 · 깨뜨) (v0.4: False) (실험 X3)
STEM_ADD = {
    "협박": ["부수", "죽이", "가만 두지", "긁어 버리"],
    "재물 손괴 효용": ["깨지", "깨뜨", "부서지", "망가지", "긁히", "긁혔", "찌그러졌"],
    "정보통신망 공공연하게 명예 훼손 비방": ["올렸", "올린", "게시", "퍼뜨렸", "퍼트"],
    "층간소음 뛰거나 걷는 동작 직접충격 기준": ["뛰고", "뛰었", "뛰다", "뛰어다", "쿵쾅"],
    "적재 물건 피난시설": ["쌓", "방치했", "적치"],
    "타인의 재물 절취 절도": ["가져간", "훔쳐", "훔친", "들고 간"],
    "등록대상동물 동물 목줄 안전조치": ["묶지 않", "묶지않", "풀어 놨", "풀어놨"],
    "배설물 즉시 수거": ["배설물", "용변"],
    "관리주체": ["알려", "연락했", "신고했", "요청했"],
}
RERANK_N = 10            # 재정렬(Re-ranking): 조문 순위 위 10개를 재정렬 모델로 다시 매김 (v0.4: 0 = 안 함)
RERANK_MIX = 0.3         # 재정렬 점수 결합 비율: 0.7 × 지금 점수 + 0.3 × 재정렬 점수 (둘 다 0~1 로 맞춤) — 통째로 바꾸면 dev 가 나빠짐 (실험 MIX)
RERANK_MODEL = "BAAI/bge-reranker-v2-m3"                      # 처음 한 번 약 2GB 내려받음 · 못 불러오면 재정렬만 건너뜀
RERANK_REV = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"       # 모델 판 고정 (결과가 바뀌지 않게)
GAP_CUT = False          # Top-k 자동 조정: 위 GAP_N 개 점수 중 가장 크게 떨어지는 곳 아래는 안 붙임 — 근거: Taguchi 외 (2025) Adaptive-k
                         #   12/17 보람 결정: 끔. 팀 시험 문장에서 1장에서 끊어 필수 조문을 놓침 (켜면 dev 정밀도는 오르지만 재현율 위험)
GAP_N = 10
COND_TABLE = "common/tables/chunk_conditions.json"   # 조건부 필터: 표에 있는 조문 · 판례는 사건 글에 그 낱말이 있을 때만 붙임 (v0.4: "" = 끔)

# 2-18. 한꺼번에 v0.4-1 로 돌리기: 환경 변수 HOMELEARN_RAG=v0.4 (2차에서 RAG 끈 실행 · 비교용). 기본 = v0.5
RAG_PRESET = os.environ.get("HOMELEARN_RAG", "v0.5").strip().lower()
if RAG_PRESET in ("v0.4", "v0.4-1", "off"):
    HOLD_RATIO, GATE_SCORE, SAME_ARTICLE_MAX, PREC_COND = 0.5, "mixed", 0, False
    REQ_LINK_DEMOTE, LINK_SKIP = 1.0, []
    RULE_A = RULE_C = RULE_F = RULE_SLOT = False
    CC_ALPHA, EXPAND_STEM_ALL, RERANK_N, RERANK_MIX, GAP_CUT, COND_TABLE = 0.0, False, 0, 0.0, False, ""

# %% 3. 낱말 자르기 (simple.py 의 _tok 을 복사)
# 예) "옆집이 협박함" → 옆집이, 협박함, 옆집, 집이, 협박, 박함
# 2글자로도 자르는 이유: "협박함"과 조문의 "협박한"이 "협박"으로 겹치게 하려고
# 검토: 나중에 형태소 분석기로 바꾸면 낱말을 더 정확하게 자를 수 있음
def _tok(text: str) -> list[str]:
    """한글·영문·숫자 낱말 + 낱말 속 2글자 조각을 돌려준다."""
    words = re.findall(r"[가-힣A-Za-z0-9]+", text)    # 한글·영문·숫자 낱말 뽑기
    # re.findall: 규칙에 맞는 글자 덩어리를 전부 찾아 목록으로 돌려줌
    #             [가-힣A-Za-z0-9]+ = 한글·영문·숫자가 1개 이상 이어진 덩어리
    #             예) "옆집이, 협박함!" → 옆집이, 협박함
    return words + [w[i:i + 2] for w in words for i in range(len(w) - 1)]   # 2글자 조각 더하기
    # w[i:i + 2]: 낱말 w에서 i번째부터 두 글자를 자름
    #             예) 협박함 → 협박, 박함
    # words + [...]: 처음 낱말 목록 뒤에 2글자 조각 목록을 이어 붙임

# %% 4. BM25 색인 만들기 (조문이 바뀌지 않는 동안 한 번만 만든다)
def _doc_text(c: dict) -> str:
    """4-1. 조문 한 줄 → 색인 글(찾을 때 볼 글)"""
    if USE_SEARCH_TEXT and c.get("search_text"):    # search_text = 법 이름 + 조 제목 + (호면 위 항 머리말) + 원문
        return c["search_text"]
    return " ".join(str(c.get(k, "")) for k in ("doc_id", "title", "section", "text"))   # 옛 방식: 법 이름 + 조 제목 + 조 번호 + 원문

_INDEX = {"key": None, "chunks": [], "bm": None}    # _INDEX = 색인 보관함
                                                    # key: (조문 번호 목록, 색인 글 방식), chunks: 조문 목록, bm: BM25 색인

def _index():
    """4-2. LAW_CHUNKS 로 BM25 색인을 만든다. 같은 LAW_CHUNKS · 같은 색인 글 방식이면 만들어 둔 것을 다시 쓴다."""
    key = (tuple(core.LAW_CHUNKS), USE_SEARCH_TEXT) # 조문 번호 목록과 색인 글 방식이 같으면 같은 색인
    if _INDEX["key"] != key:                        # 처음이거나 조문 · 방식이 바뀌었으면 새로 만듦
        chunks = list(core.LAW_CHUNKS.values())
        bm = None
        if chunks:
            from rank_bm25 import BM25Okapi         # BM25 색인 만드는 도구 (rank_bm25 패키지)
            docs = [_tok(_doc_text(c)) for c in chunks]
            bm = BM25Okapi(docs)                    # 그 같만들로 색인을 만듦
        _INDEX.update(key=key, chunks=chunks, bm=bm)# 이름표·조문 목록·색인을 보관함에 넣음
    return _INDEX["chunks"], _INDEX["bm"]

# %% 5. 보조 함수
def _field_of() -> dict:
    """분류 코드 → 분야 이름 (categories.csv 의 field 열). '공통'·OTHER 는 넣지 않음. 파일이 없으면 빈 표."""
    path = Path(core.__file__).resolve().parent / "common" / "tables" / "categories.csv"
    try:
        with open(path, encoding="utf-8-sig") as f:
            return {row["code"]: row["field"] for row in csv.DictReader(f)
                    if row.get("field") and row["field"] != "공통"}
    except (OSError, KeyError):
        return {}

def _case_field(events, fields: dict) -> str:
    """사례의 분야: 분류가 있는 사건들이 모두 같은 분야면 그 분야, 섞였거나 없으면 ""."""
    found = {fields[e.category] for e in events if e.category in fields}
    return found.pop() if len(found) == 1 else ""

def _query(e) -> str:
    """사건 하나에서 검색 질의 글을 만든다: 요약 + 분류 + 행동 종류 + 사실 값들."""
    parts = [*[e.summary] * SUMMARY_WEIGHT, e.category, *e.act_types]   # 요약(SUMMARY_WEIGHT번)·분류·행동 종류
    parts += [str(f.value) for f in e.facts.values() if f.value]        # 사실 값 더하기 (빈 값은 뺌)
    text = " ".join(p for p in parts if p)                              # 한 문장으로 이음
    extra = [law for law, n in _extras(e, weighted=True) for _ in range(n)]   # 법률용어를 정한 횟수만큼 반복(예: "협박" 3번)
    return " ".join([text, *extra])

def _extras(e, weighted: bool = False) -> list:
    """사건 글에 일상어가 있으면 낱말 확장 표(QUERY_EXPAND)에서 법률용어를 골라 온다.
    예: "욕" → "모욕", "가만 안" → "협박" """
    head = _head(e)    # 요약·분류·행동 종류만 봄
    out = []           # 표를 한 줄씩
    for row in QUERY_EXPAND:
        lives, law = row[0], row[1]     # 일상어들, 붙일 법률용어
        if EXPAND_STEM_ALL and law in STEM_ADD:   # v0.5: 같은 줄에 어간 · 활용형 더함 (무게는 그대로) — 두 목록 줄은 마지막 목록에 더함
            lives = ([*lives[:-1], [*lives[-1], *STEM_ADD[law]]] if lives and isinstance(lives[0], list) else [*lives, *STEM_ADD[law]])
        n = row[2] if len(row) > 2 else EXPAND_WEIGHT   # 반복 횟수: 표에 적혀 있으면 그 수, 없으면 3(EXPAND_WEIGHT)
        groups = lives if lives and isinstance(lives[0], list) else [lives]   # 정리 작업
        if all(any(w in head for w in g) for g in groups):   # 사건 글에 그 일상어가 있으면
            out.append((law, n) if weighted else law)   # 법률용어를 붙임
    return out

def _head(e) -> str:
    """낱말 확장 표·분야 힌트용 질의 글: 요약 · 분류 · 행동 종류만(일상어 찾기)
    세부 내용(facts)은 뺌: "파손이나 흔적이 확인되지 않음"처럼 '없다'는 문장이 많은데,
    컴퓨터는 "파손" 글자만 보고 재물손괴 조문을 1등으로 뽑았음 (시험 사건 PARK-02, 11/17)"""
    return " ".join(p for p in [e.summary, e.category, *e.act_types] if p)

def _hint_prefixes(query: str) -> list[str]:
    """검색어 글에 분야 낱말이 있으면 → 가산점 줄 조문 번호 앞부분 목록. 예: "협박" → ["형법-283"]
    이 앞부분으로 시작하는 조문은 나중에 보너스 점수(HINT_BONUS)를 받음."""
    words = set(re.findall(r"[가-힣A-Za-z0-9]+", query))     # 검색어 글을 낱말로 자름
    out = []
    for h in FIELD_HINTS:   # 분야 힌트 표를 한 줄 씩
        # 낱말이 그대로 있거나, 조사가 붙어 있어도 (예: "흡연을" → "흡연") 해당
        if any(w in words or any(q.startswith(w) for q in words) for w in h["words"]):
            out += h["prefixes"]  # 그 줄의 조문 번호 앞 부분을 모음
    return out

def _has_prefix(chunk_id: str, prefixes: list[str]) -> bool:
    """조문 번호(chunk_id)가 앞부분 목록에 해당하나? 예: ["형법-283"] → "형법-283-1" 예 · "형법-2831" 아니오
    '앞부분-'까지 보는 이유: "형법-28"로 찾을 때 다른 조문인 "형법-283-1"이 걸리지 않게"""
    return any(chunk_id == p or chunk_id.startswith(p + "-") for p in prefixes)

def _follow_adjust(scores: list, chunks: list) -> list:
    """"제1항의 죄"처럼 다른 항을 가리키는 항(2-7)은 점수를 절반으로 깎고, 같은 조 ①항은 그 점수까지 올림.
    이유: 본문은 ①항인데, ②·③항이 "제1항의 죄"란 말 때문에 더 높게 나올 때가 있어서.
    예) 형법 283조: ① 5점, ② 8점, ③ 7점 → ① 8점, ② 4점, ③ 3.5점"""
    pos = {c["chunk_id"]: i for i, c in enumerate(chunks)}          # 조문 번호 → 몇 번째 자리
    out = list(scores)                                              # 원래 점수를 복사해서 고침
    for i, c in enumerate(chunks):                                  # 조문을 하나씩 봄
        if scores[i] <= 0 or not FOLLOW_RE.search(c.get("text", "")):
            continue                                                # 다른 항을 가리키지 않으면 그대로
        base = pos.get(c["chunk_id"].rsplit("-", 1)[0] + "-1")      # 같은 조의 ①항 자리 (형법-283-3 → 형법-283-1)
        if base is not None and base != i:
            out[base] = max(out[base], scores[i])                   # ①항을 이 항의 원래 점수까지 올림
        out[i] = scores[i] * FOLLOW_PENALTY                         # 다른 항을 가리키는 항은 절반으로 깎음
    return out

def _dense_ranks(query: str, chunks: list):
    """임베딩 검색(2-9)으로 조문 순위를 매김 → {조문 번호: 순위(1부터)}.
    스위치가 꺼져 있으면 None → BM25만 씀.chroma가 안 되면로 다시 찾음."""
    mode = _dense_mode()                       # 스위치 값: off · chroma · numpy
    if mode == "off":
        _USED["dense"] = "off"
        return None                            # 꺼짐 → 임베딩 검색 안 함
    if mode == "chroma":
        ranks = _chroma_ranks(query, chunks)   # Chroma로 찾기
        if ranks:
            _USED["dense"] = "chroma"          # v0.5: 실제로 쓴 방식 기록 (run.json)
            return ranks                       # 잘 되면 그대로 돌려줌
    ranks = _numpy_ranks(query, chunks)        # numpy로 찾기 (Chroma가 안 되면)
    _USED["dense"] = "numpy" if ranks else "off"   # v0.5: Chroma 가 안 열려 numpy 로 바뀌었거나, 둘 다 안 되면 off
    return ranks

def _dense_mode() -> str:
    """임베딩 검색 방식을 정함: "off" · "numpy" · "chroma".
    환경 변수 HOMELEARN_DENSE(core.DENSE)를 읽고, core에 없으면 2-9의 USE_DENSE 를 씀. 모르는 값은 끔."""
    mode = str(getattr(core, "DENSE", None) or ("numpy" if USE_DENSE else "off")).strip().lower()   # 값 읽기 (빈칸 지우고 소문자로)
    return mode if mode in ("numpy", "chroma") else "off"           # 모르는 값은 끔

def _dense_on() -> bool:
    """임베딩 검색색이 켜져 있나? numpy · chroma면 예, off면 아니오. (시험 파일 test_evidence.py에서 씀)"""
    return _dense_mode() != "off"

def _chroma_ranks(query: str, chunks: list):
    """Chroma(2-9-1)에 검색어를 물어 조문 순위를 매김  → {조문 번호: 순위(1부터)}. 안 되면 None → numpy로 찾음.
    검색어 벡터는 조문을 저장할 때와 같은 모델(bge-m3, 같은 판)로 만들어야 비교가 됨."""
    col = _chroma_collection(chunks)   # Chroma 조문 모음 열기
    if col is None:
        return None                    # 없으면 numpy로
    try:
        from common.laws.dense_search import _load_index, _get_model
        model = _get_model(_load_index()[0])                         # 조문 저장 때와 같은 모델 불러오기 (처음 한 번만)
        q = model.encode([query], normalize_embeddings=True, convert_to_numpy=True)[0] # 검색어 → 벡터(숫자 1024개)
        hit = col.query(query_embeddings=[q.astype("float32").tolist()], n_results=col.count(),
                        include=["distances"])                       # 모든 조문을 가까운 순으로 받기 (거리 작을수록 가까움)
    except Exception as e:
        _warn_once("chroma-query", f"Chroma 검색이 안 돼서 numpy 로 찾아요 ({type(e).__name__})")
        return None                                                  # 오류 나면 numpy로
    ids, dist = hit["ids"][0], hit["distances"][0]
    order = sorted(range(len(ids)), key=lambda i: (dist[i], ids[i]))  # 가까운 순, 거리가 같으면 번호 순 (매번 같은 결과, numpy 와 같은 규칙)
    return {ids[i]: r for r, i in enumerate(order, 1)}                # {조문 번호: 순위}

_CHROMA = {"col": None}                                             # Chroma 조문 모음을 한 번 열면 넣어 두는 곳 (다음부터 다시 안 열고 꺼내 씀)

def _chroma_collection(chunks: list):
    """Chroma 모음(2-9-1)을 열어 돌려줌. 하나라도 안 맞으면 경고 한 번 띄우고 None → numpy 로 찾음.
    확인 순서: 1 chromadb 설치 · 2 폴더 있음 · 3 모음 열림 · 4 개수 = 조문 줄 수 · 5 자료 지문 = 지금 조문 파일 지문"""
    if _CHROMA["col"] is None:   # 1~3은 처음 한 번 만 
        try:
            import chromadb                                         # 1. chromadb 설치 확인
            from chromadb.config import Settings
        except ImportError:
            _warn_once("chroma-import", "chromadb 가 설치돼 있지 않아 numpy 색인으로 벡터 검색을 해요")
            return None
        if not CHROMA_DIR.exists():                                 # 2. 폴더 있나 (없으면 Chroma가 빈 폴더를 만들어 버려서 먼저 봄)
            _warn_once("chroma-dir", f"Chroma 폴더가 없어 numpy 색인으로 벡터 검색을 해요 ({CHROMA_DIR})")
            return None
        try:
            client = chromadb.PersistentClient(path=str(CHROMA_DIR), settings=Settings(anonymized_telemetry=False))
            _CHROMA["col"] = client.get_collection(CHROMA_COLLECTION)   # 3. 모음 열기 → 넣어 둠
        except Exception as e:
            _warn_once("chroma-open", f"Chroma 모음 {CHROMA_COLLECTION} 을 못 열어 numpy 로 찾아요 ({type(e).__name__})")
            return None
    col = _CHROMA["col"]
    if col.count() != len(chunks):                                  # 4. 개수가 다르면 옛날 버전
        _warn_once("chroma-count", f"Chroma 모음 {CHROMA_COLLECTION} 은 {col.count()}개인데 자료는 {len(chunks)}줄이라 numpy 로 찾아요")
        return None
    try:                                                           # 5. 모음을 만든 자료 지문 = 지금 numpy 색인의 자료 지문인지
        from common.laws.dense_search import index_status, _load_index
        ok, _ = index_status()
        same = ok and (col.metadata or {}).get("law_chunks_sha256") == _load_index()[0].get("law_chunks_sha256")
    except Exception as e:                                          # 확인하다 난 오류도 종류를 알림
        _warn_once("chroma-check", f"Chroma 모음 {CHROMA_COLLECTION} 이 지금 자료와 맞는지 확인하지 못해 numpy 로 찾아요 "
                   f"({type(e).__name__})")
        return None
    if not same:
        _warn_once("chroma-sha", f"Chroma 모음 {CHROMA_COLLECTION} 이 지금 자료로 만든 것이 아니라 numpy 로 찾아요")
        return None
    return col

def _numpy_ranks(query: str, chunks: list):
    """numpy 색인 파일(index/embeddings.npy)로 임베딩 검색 → {조문 번호: 순위(1부터)}. 안되면 None → BM25만 씀.
    안 될 때는 경고를 한 번 띄움"""
    import warnings
    try:
        with warnings.catch_warnings(record=True) as caught:        # search_dense가 남기는 경고 글을 받아 둠(이유를 알림에 넣으려고)
            warnings.simplefilter("always")
            from common.laws.dense_search import search_dense       # 무거운 프로그램이라 켤 때만 불러옴
            hits = search_dense(query, k=len(chunks))               # 모든 조문을 가까운 순으로(같으면 번호 순)
    except ImportError as e:                                        # ① 프로그램 설치가 빠짐 (numpy · torch · sentence-transformers 등)
        _warn_once("numpy-import", "⚠ 벡터 검색(numpy 색인)을 못 써서 낱말 검색만으로 찾아요 — "
                   f"프로그램 설치가 빠짐: {type(e).__name__} ({e.name or e}). requirements_index.txt 를 설치해 주세요")
        return None
    except Exception as e:                                          # ② 그 밖의 오류 (색인 파일 깨짐 · 모델 못 받음 등)
        _warn_once("numpy-error", "⚠ 벡터 검색(numpy 색인)을 못 써서 낱말 검색만으로 찾아요 — "
                   f"오류: {type(e).__name__} ({str(e)[:80]})")
        return None
    if not hits:                                                    # ③ 오류는 아닌데 결과가 빔 (색인 없음 · 낡음 · 임베딩 패키지 없음)
        why = "; ".join(str(w.message) for w in caught)[:200] or "검색 결과가 비어 있음"
        _warn_once("numpy-empty", f"⚠ 벡터 검색(numpy 색인)을 못 써서 낱말 검색만으로 찾아요 — 까닭: {why}")
        return None
    return {cid: r for r, (cid, _) in enumerate(hits, 1)}           # 1등부터 순위 매김

_WARNED = set()                                                     # 이미 띄운 경고 이름을 적어 두는 곳(같은 경고는 한 번만)

def _warn_once(key: str, msg: str):
    """같은 알림은 한 번만 보여 줌 (사건마다 반복해서 찍히지 않게)."""
    if key not in _WARNED:
        _WARNED.add(key)
        print(f"[근거 찾기] {msg}")

def _is_precedent(c) -> bool:
    """이 조문이 판례인가 (authority 가 "판례")."""
    return c.get("authority") == "판례"

def _precedent_ok(chunk_id: str, head: str, field: str, picked_ids: list[str]) -> bool:
    """이 판례를 이 사건에 붙여도 되나? 판례 주제 표(2-12)의 조건을 모두 통과하면 True. 표에 없는 판례는 False.
    head: 사건 요약·분류·행동 글 / field: 사건 분야 / picked_ids: 이 사건에서 뽑힌 조문 번호(보류 제외)"""
    for t in PRECEDENT_TOPICS:                                      # 판례 주제 표를 한칸씩 봄
        if not _has_prefix(chunk_id, t["prefixes"]):
            continue                                                # 이 판례가 적힌 칸이 아니면 다음 칸 
        if "statutes" in t and not any(_has_prefix(cid, t["statutes"]) for cid in picked_ids):
            return False                                            # 같이 뽑혀야 할 조문이 없음(예: 협박 판례인데 협박 조문이 없음)
        if "fields" in t and field not in t["fields"]:
            return False                                            # 사건 분야가 다름(예: 소음 판례인데 주차 사건)
        if "words" in t and not any(w in head for w in t["words"]):
            return False
        if PREC_COND and t["prefixes"][0] in PREC_COND_WORDS and not any(w in head for w in PREC_COND_WORDS[t["prefixes"][0]]):
            return False                                            # v0.5 판례 조건(2-17)의 낱말이 사건에 없음                                            # 여러 사람 앞 낱말이 없음
        return True
    return False

def _quote(text: str) -> str:
    """근거 카드에 넣을 조문 원문. 짧으면 전체, 길면 400글자 안에서 마지막 "다."까지 (문장 중간에서 안 자름)."""
    if len(text) <= QUOTE_MAX:
        return text                                                 # 400글자 이하면 전체
    ends = [m.end() for m in re.finditer(r"다\.", text) if m.end() <= QUOTE_MAX]   # "다."로 끝나는 자리들 (400글자 안에 있는 것만)
    return text[:ends[-1]] if ends else text                        # 400글자 안의 마지막 "다."까지 자름, 400글자 안에 "다."가 없으면 전체

def _supports(e, c) -> str:
    """근거 카드 설명 한 줄: 어떤 사건에 어떤 조문을 검토하는지 (판정 단계 AI가 그대로 읽음).
    예) E1: 옆집이 겁줬다 → 협박(제283조) 검토"""
    summary = e.summary if len(e.summary) <= 40 else e.summary[:40] + "…"     # 요약이 40글자 넘으면 앞 40글자 + "…"
    return f"{e.event_id}: {summary} → {c.get('title', '')}({c.get('section', '')}) 검토"   # 사건 번호: 요약 → 조문 제목(조 번호) 검토

# %% 5-1. v0.5 보조 함수 (2-17 설정에서 씀)
_USED = {"dense": None, "fusion": None, "rerank": None}   # 이번 실행에서 실제로 쓴 것 → work.notes["rag"] (6절 끝)

def _minmax(v: list) -> list:
    """점수들을 0~1 로 맞춤 (가장 낮은 것 0 · 가장 높은 것 1). 모두 같으면 0."""
    lo, hi = min(v), max(v)
    return [(x - lo) / (hi - lo) if hi > lo else 0.0 for x in v]

def _dense_scores(query: str, chunks: list) -> dict:
    """벡터 유사도 점수 {조문 번호: 점수} (numpy 색인). 결합 비율(CC_ALPHA)에서 씀. 안 되면 빈 표."""
    try:
        from common.laws.dense_search import search_dense
        return {cid: s for cid, s in (search_dense(query, k=len(chunks)) or [])}
    except Exception as e:
        _warn_once("cc-scores", f"벡터 점수를 못 받아 결합 비율에서 낱말 점수만 써요 ({type(e).__name__})")
        return {}

_RR = {"m": None, "fail": False}
def _rerank(query: str, idxs: list, chunks: list, sc0: list) -> list:
    """재정렬(2-17): 위 RERANK_N 개를 재정렬 모델로 다시 매겨 지금 점수와 RERANK_MIX 비율로 결합. 모델을 못 쓰면 그대로."""
    if not RERANK_N or len(idxs) < 2 or _RR["fail"]:
        return idxs
    if _RR["m"] is None:
        try:
            from sentence_transformers import CrossEncoder
            _RR["m"] = CrossEncoder(RERANK_MODEL, revision=RERANK_REV, max_length=512)
        except Exception as e:
            _RR["fail"] = True
            _warn_once("rerank-load", f"⚠ 재정렬 모델을 못 불러와 재정렬 없이 찾아요 ({type(e).__name__}: {str(e)[:80]})")
            return idxs
    head, tail = idxs[:RERANK_N], idxs[RERANK_N:]
    docs = [chunks[i].get("search_text") or chunks[i].get("text", "") for i in head]
    sc = _RR["m"].predict([(query, d) for d in docs], batch_size=16, show_progress_bar=False)
    _USED["rerank"] = True
    if not RERANK_MIX:                                              # 0 = 재정렬 순서로 통째로 바꿈
        return [i for _, i in sorted(zip(sc, head), key=lambda x: -float(x[0]))] + tail
    cur, rr = _minmax([float(sc0[i]) for i in head]), _minmax([float(x) for x in sc])
    mix = [(1 - RERANK_MIX) * a + RERANK_MIX * b for a, b in zip(cur, rr)]
    return [i for _, i in sorted(zip(mix, head), key=lambda x: -x[0])] + tail

_PET_W = ("개가", "개를", "개는", "개와", "개 ", "강아지", "고양이", "반려", "목줄", "입마개", "배설물", "배변", "산책")   # "개" 한 글자는 "덮개 · 개념 · 두 개"에도 걸려서 뺌
def _rule_out(chunk_id: str, field: str, head: str) -> bool:
    """'안 되는 법'(2-17 RULE_A · C · F)에 걸려 이 사건에서 빼야 하나?"""
    if RULE_C and chunk_id.startswith("동물보호법") and not any(w in head for w in _PET_W):
        return True                                                 # C: 반려동물 말이 없는데 동물보호법
    if RULE_F and (chunk_id.startswith("규약-서울준칙-5-") or chunk_id.startswith("집합건물법-2-")):
        return True                                                 # F: 뜻만 정한 조문
    if not RULE_A or not field or field == "소음":
        return False
    if chunk_id.startswith("공주법-20의2"):
        return field != "흡연"                                      # A: 간접흡연 조문은 '흡연' 분야면 남김
    return chunk_id.startswith(("공주법-20-", "층간소음규칙")) or any(chunk_id.startswith(f"규약-서울준칙-{n}-") for n in (98, 99, 100, 101))

_REQ_LINK = {"map": None}
def _req_linked(category: str) -> set:
    """메타데이터 연결: 사건 분류 → 분류표(categories.csv groups) → 요건표(elements.json chunk_ids) 조문 모음. 없으면 빈 모음."""
    if _REQ_LINK["map"] is None:
        import json
        root = Path(core.__file__).resolve().parent / "common" / "tables"
        groups = {}
        try:
            for el in json.loads((root / "elements.json").read_text(encoding="utf-8"))["elements"]:
                groups.setdefault(el.get("group", ""), set()).update(c for c in el.get("chunk_ids", []) if c not in LINK_SKIP)
            with open(root / "categories.csv", encoding="utf-8-sig") as f:
                _REQ_LINK["map"] = {row["code"]: set().union(*[groups.get(g.strip(), set()) for g in (row.get("groups") or "").split("|")])
                                    for row in csv.DictReader(f)}
        except (OSError, KeyError, ValueError) as e:
            _warn_once("req-link", f"요건표 연결을 못 읽어 연결 낮추기 없이 찾아요 ({type(e).__name__})")
            _REQ_LINK["map"] = {}
    return _REQ_LINK["map"].get(category or "", set())

def _in_linked(chunk_id: str, linked: set) -> bool:
    """연결 조문 모음에 있나? 옛 이름 아래 조각(예: 83-0-1 → 83-0-1-다-2)도 연결로 봄."""
    return chunk_id in linked or any(chunk_id.startswith(x + "-") for x in linked)

_COND = {"path": None, "table": {}}
def _cond_ok(chunk_id: str, head: str) -> bool:
    """조건부 필터(2-17 COND_TABLE): 표에 있는 조문 · 판례면 사건 글에 그 낱말이 하나라도 있어야 True. 표에 없으면 True."""
    if not COND_TABLE:
        return True
    if _COND["path"] != COND_TABLE:
        import json
        f = Path(COND_TABLE)
        if not f.is_absolute():
            f = Path(core.__file__).resolve().parent / f
        try:
            _COND["table"] = json.loads(f.read_text(encoding="utf-8"))["conditions"]
        except (OSError, KeyError, ValueError) as e:
            _warn_once("cond-table", f"조건 표({COND_TABLE})를 못 읽어 조건부 필터 없이 찾아요 ({type(e).__name__})")
            _COND["table"] = {}
        _COND["path"] = COND_TABLE
    for key, v in _COND["table"].items():
        if chunk_id == key or chunk_id.startswith(key + "-"):
            return any(w in head for w in v["words"])
    return True

def _article_key(cid: str) -> str:
    """조문 번호 → 조 단위 이름. 규약-서울주차-14-3 → 규약-서울주차-14 · 형법-283-1 → 형법-283"""
    parts = cid.split("-")
    return "-".join(parts[:3] if cid.startswith("규약-") else parts[:2])

def _record(work: CaseWork):
    """기록 두 가지
    1) 설정 값 → core.register_switch → run.json switches (실행마다 같은 값이라 섞이지 않음, 시은 PR 63)
    2) 실제로 쓴 것 → work.notes["rag"] (실행마다 새로 · 근거 찾기까지 안 간 실행에는 안 생김)
       이름은 dense_used · fusion · rerank_used — run.json rag 칸의 dense(설정한 방식)를 덮지 않게 (시은 12/17)"""
    work.notes["rag"] = {"dense_used": _USED["dense"], "fusion": _USED["fusion"], "rerank_used": bool(_USED["rerank"])}
    reg = getattr(core, "register_switch", None)
    if reg is None:
        return
    for k, v in (("rag_version", EVIDENCE_VERSION), ("rag_preset", RAG_PRESET), ("rag_gate_score", GATE_SCORE),
                 ("rag_hold_ratio", HOLD_RATIO), ("rag_same_article_max", SAME_ARTICLE_MAX), ("rag_prec_cond", PREC_COND),
                 ("rag_req_link_demote", REQ_LINK_DEMOTE), ("rag_rules", "".join(n for n, on in (("A", RULE_A), ("C", RULE_C), ("F", RULE_F)) if on)),
                 ("rag_cc_alpha", CC_ALPHA), ("rag_expand_stem", EXPAND_STEM_ALL), ("rag_rerank_n", RERANK_N),
                 ("rag_rerank_mix", RERANK_MIX), ("rag_gap_cut", GAP_CUT), ("rag_cond_table", COND_TABLE or None)):
        reg(k, v)

# %% 6. 본 함수
def step_evidence(work: CaseWork) -> CaseWork:
    """사건마다 조문 점수를 매겨 상위 TOP_K(3)개 + 판례 1개로 근거 카드를 만든다 (모델 호출 없음).
    순서: ① 질의 글 만들기 → ② BM25 점수 매기기 → ③ 분야 보너스 점수 → ④ 다른 항 가리키는 항 점수 조정
    → ⑤ 주제 낱말 없는 사건이면 그 주제 조문 점수 0 → ⑥ 점수 높은 순으로 정렬 → ⑦ TOP_K 개만 골라 근거 카드 만들기"""

    # 준비: 근거 카드 목록 초기화, 버전 기록, 사건 → [(조문 번호, 점수)] 기록
    r = work.result
    r.evidence_cards = []    # 근거 카드 목록 비우기(질문 뒤 다시 불려도 새로 만듦)
    work.notes.setdefault("prompts", {})["step_evidence"] = EVIDENCE_VERSION    # 버전 기록
    picked_log = {}   # 사건마다 [(chunk_id, 점수)] 기록
    work.notes["evidence"] = picked_log
    _USED.update(dense=None, fusion=None, rerank=None)   # v0.5: 이번 실행에서 실제로 쓴 것을 새로 셈

    chunks, bm = _index()            # 조문 목록, BM25 색인
    if not chunks or not r.events:   # 조문이나 사건이 없으면 카드 없이 끝
        _record(work)                                               # v0.5: 아무것도 안 씀으로 기록
        return work

    fields = _field_of()                        # 분류 코드 → 분야 표 (주차·소음·흡연 …)
    case_field = _case_field(r.events, fields)  # 사례 전체 분야 (공통·OTHER 사건이 빌려 씀)

    # 사건마다 질의 글 만들기
    for e in r.events:
        # ① 질의 글 만들기: 요약 + 분류 + 행동 종류 + 세부 내용 + 법률 용어(2-3)
        query = _query(e)
        q_tokens = _tok(query)
        if not q_tokens:    # 질의 글이 비면 이 사건은 건너뜀
            picked_log[e.event_id] = []
            continue

        # ② BM25 점수 매기기: 조문마다 점수 → 점수 높은 순으로 정렬 → TOP_K 개만 골라 근거 카드 만들기
        base = list(bm.get_scores(q_tokens))     # 모든 조문의 점수
        top = max(base)                          # 1등 점수
        if top <= 0:                             # 겹치는 낱말이 하나도 없으면 건너띔
            picked_log[e.event_id] = []
            continue

        # ③ 분야 보너스 점수: 사건 요약·분류·행동(+법률 말)에서 분야 낱말이 나오면, 그 분야 조문에 1등 점수의 25%를 더함
        prefixes = _hint_prefixes(" ".join([_head(e), *_extras(e)]))
        # 분류의 분야 이름으로도 가산점을 켬(분류가 OTHER면 사례 분야를 빌림)
        # 분야 이름을 질의 글에 넣지 않는 이유: "복도·계단", "엘리베이터"를 넣었더니
        # 그 낱말이 있는 엉뚱한 조문(과외·합숙소, 동물보호법)이 올라옴 (11/17, 직접 쓴 문장 20개로 비교)
        # 사례 분야는 분류가 OTHER(또는 빈칸)일 때만 빌림. DISPUTE_SPEECH 같은 '공통' 분류는 빌리지 않음
        # (협박 사건이 사례 분야 '소음'을 빌려 층간소음 조문·판결이 붙었음, NOISE-01 11/24 실행)
        field = fields.get(e.category) or (case_field if e.category in ("", "OTHER") else "")
        if field:
            prefixes = prefixes + _hint_prefixes(field)
        scores = [s + (HINT_BONUS * top if prefixes and _has_prefix(c["chunk_id"], prefixes) else 0)
                  for s, c in zip(base, chunks)]                    # 분야 조문에 1등 점수의 25%를 더함
        
        # ④ "제1항의 죄"처럼 다른 항을 가리키는 항은 깎고, 같은 조 ①항은 올림(2-7_)
        scores = _follow_adjust(scores, chunks)

        # ⑤ 주제 낱말(소방·흡연)이 없는 사건이면 그 주제 조문은 점수 0 → 안 뽑힘(2-8)
        head = _head(e)
        for words, gate, keep_field in TOPIC_GATES:
            if not any(w in head for w in words) and not (keep_field and field == keep_field):
                scores = [0 if _has_prefix(c["chunk_id"], gate) else s for s, c in zip(scores, chunks)]

        # ⑥ 점수 높은 순으로 줄 세우기 (점수가 같으면 조문 번호 순 → 늘 같은 순서)
        order = sorted(range(len(chunks)), key=lambda i: (-scores[i], chunks[i]["chunk_id"]))

        # ⑦ 임베딩 섞기 (2-9, 기본 끔). 켜져 있으면 v0.5 = 점수 가중합(CC_ALPHA) · v0.4 = BM25 순위와 RRF로 합침
        bm_scores = list(scores)               # v0.5: 벡터 섞기 전 낱말(BM25) 쪽 점수를 따로 둠 (GATE_SCORE="bm25" 기준에 씀)
        dense = _dense_ranks(query, chunks)    # 끔이면 None
        if dense and CC_ALPHA > 0:             # v0.5 결합 비율: α × 벡터 점수 + (1-α) × 낱말 점수 (둘 다 0~1)
            ds = _dense_scores(query, chunks)
            bn, dn = _minmax(list(scores)), _minmax([ds.get(c["chunk_id"], 0.0) for c in chunks])
            scores = [CC_ALPHA * d + (1 - CC_ALPHA) * b for b, d in zip(bn, dn)]
            order = sorted(range(len(chunks)), key=lambda i: (-scores[i], chunks[i]["chunk_id"]))
            _USED["fusion"] = "cc"
        elif dense:
            bm_rank = {i: r for r, i in enumerate(order, 1)}
            scores = [1 / (RRF_K + bm_rank[i]) + 1 / (RRF_K + dense.get(c["chunk_id"], len(chunks)))
                      for i, c in enumerate(chunks)]
            order = sorted(range(len(chunks)), key=lambda i: (-scores[i], chunks[i]["chunk_id"]))
            _USED["fusion"] = "rrf"

        # ⑦-1 v0.5 메타데이터: 요건표에 걸린 조문 밖(판례 제외)은 점수를 낮춤 (REQ_LINK_DEMOTE)
        linked = _req_linked(e.category)
        if REQ_LINK_DEMOTE < 1 and linked:
            for i, c in enumerate(chunks):
                if not _is_precedent(c) and not _in_linked(c["chunk_id"], linked):
                    scores[i] *= REQ_LINK_DEMOTE
                    bm_scores[i] *= REQ_LINK_DEMOTE
            order = sorted(range(len(chunks)), key=lambda i: (-scores[i], chunks[i]["chunk_id"]))

        # ⑧ 순위 목록을 조문(법령·규약)과 판례로 나눔 → 판례가 조문 자리를 차지하지 않게
        law_order = [i for i in order if not _is_precedent(chunks[i])
                     and (RULE_SLOT or not _rule_out(chunks[i]["chunk_id"], field, head))]   # v0.5 '안 되는 법' (자리 차지면 ⑨ 뒤에 뺌)
        law_order = _rerank(e.summary, law_order, chunks, scores)   # v0.5 재정렬 (끄면 그대로)
        prec_order = [i for i in order if _is_precedent(chunks[i])]
        if not law_order or scores[law_order[0]] <= 0:              # 점수 있는 조문이 없으면 건너뜀
            picked_log[e.event_id] = []
            continue

        # ⑨ 조문: 위에서부터 TOP_K(3)개 고르기(2-10 · 2-11)
        best = scores[law_order[0]]  # 조문 1등 점수
        # v0.5: 버림 · 보류 · 판례 기준을 GATE_SCORE 점수로 잼. "bm25" = 벡터 섞기 전 낱말 점수 (순서는 섞은 순서 그대로, 1등은 늘 씀)
        gate = bm_scores if GATE_SCORE == "bm25" else scores
        gbest = max((gate[i] for i in law_order if scores[i] > 0), default=0) if GATE_SCORE == "bm25" else best
        allow = None                                                # v0.5 Top-k 자동 조정: 위 GAP_N 개 중 가장 크게 떨어지는 곳 위만
        if GAP_CUT:
            top = [i for i in law_order if scores[i] > 0][:GAP_N]
            if len(top) >= 2:
                gaps = [scores[top[j]] - scores[top[j + 1]] for j in range(len(top) - 1)]
                allow = set(top[:gaps.index(max(gaps)) + 1])
        picked = []
        for i in law_order:
            if GATE_SCORE == "bm25":
                if len(picked) >= TOP_K or scores[i] <= 0:          # 3개 찼으면 멈춤
                    break
                if picked and gate[i] < MIN_RATIO * gbest:          # 낱말 점수로 약하면 건너뜀 (1등은 늘 씀)
                    continue
            elif len(picked) >= TOP_K or scores[i] < MIN_RATIO * best:  # 3개 찼거나 1등의 30%보다 낮으면 멈춤
                break
            if allow is not None and i not in allow:                # v0.5 Top-k 조정: 떨어지는 곳 아래는 멈춤
                break
            if chunks[i]["chunk_id"] in {chunks[j]["chunk_id"] for j in picked}:   # 같은 조문은 한 번만
                continue
            if SAME_ARTICLE_MAX and sum(_article_key(chunks[j]["chunk_id"]) == _article_key(chunks[i]["chunk_id"])
                                        for j in picked) >= SAME_ARTICLE_MAX:   # v0.5 같은 조는 N장까지
                continue
            if not _cond_ok(chunks[i]["chunk_id"], head):           # v0.5 조건부 필터: 조건 낱말이 사건에 없음
                continue
            picked.append(i)
        if RULE_SLOT:                                               # v0.5 '안 되는 법': 자리는 차지한 채로 뽑은 뒤에 뺌
            picked = [i for i in picked if not _rule_out(chunks[i]["chunk_id"], field, head)]
            if not picked:
                picked_log[e.event_id] = []
                continue

        # ⑩ 판례: 주제 표(2-12) 조건을 통과하고 점수가 기준(2-13) 이상인 것 중 1등 하나만
        held = lambda i: gate[i] < HOLD_RATIO * gbest               # 보류인가 (2-16 · v0.5 는 GATE_SCORE 점수로)
        kept_ids = [chunks[i]["chunk_id"] for i in picked
                    if i == picked[0] or not held(i)]               # 보류가 아닌 조문만 조건에 씀
        prec = next((i for i in prec_order
                     if gate[i] >= PREC_MIN_RATIO * gbest and scores[i] > 0
                     and _precedent_ok(chunks[i]["chunk_id"], head, field, kept_ids)
                     and _cond_ok(chunks[i]["chunk_id"], head)), None)
        picked_log[e.event_id] = [(chunks[i]["chunk_id"], round(float(scores[i]), 2))
                                  for i in picked + ([prec] if prec is not None else [])]

        # ⑪ 고른 조문(+판례 1장)으로 근거 카드 만들기
        for rank, i in enumerate(picked + ([prec] if prec is not None else [])):   # rank: 0 = 1등, 1 = 2등, 2 = 3등, 판례는 맨 뒤
            c = chunks[i]
            authority = c.get("authority", "참고")
            r.evidence_cards.append(EvidenceCard(
                card_id=f"C{len(r.evidence_cards) + 1}",
                chunk_id=c["chunk_id"],
                authority=authority if authority in AUTHORITY_OK else "참고",
                base_date=c.get("base_date", ""),
                synthetic=c.get("synthetic", False),
                quote=_quote(c.get("text", "")),
                supports=_supports(e, c),
                event_id=e.event_id,
                relevance=("참고" if i == prec                         # 판례 = 참고 (조건을 이미 통과함)
                           else "가능성" if rank == 0                  # 조문 1등 = 가능성
                           else "보류" if held(i)                       # 1등의 HOLD_RATIO 보다 낮으면 보류(2-16 · 2-17)
                           else "참고"),  # 나머지 = 참고
            ))
    _record(work)                                                   # v0.5: 설정 → switches · 실제로 쓴 것 → notes["rag"]
    return work
