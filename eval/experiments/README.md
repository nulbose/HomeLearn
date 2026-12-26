# eval/experiments — 근거 찾기 실험 재현용 (12/24)

- `evidence_exp.py` = **실험 재현용 사본** (12/16 v0.5 실험). 앱 · 그래프는 `steps/evidence.py` 를 써요. **고치지 마세요** (지문이 실험 기록과 맞아야 해요).
- `chunk_conditions_v0.2b.json` = 판례 조건표 (v0.5 의 `COND_TABLE`).
- 돌리는 도구: `eval/replay_evidence.py` (저장된 실행으로 근거 찾기만 다시 돌림, 모델 호출 없음) · `common/laws/check/compare_editions_search.py` (두 법령 판 비교)
- 저장된 train · dev 실행 폴더와 실험 기록(log.csv · .md)은 저장소에 올리지 않아요 (실행 폴더는 시은 님 실험 폴더 · 결과는 Drive 03_eval).
