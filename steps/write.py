"""판정(C: _judge) + 결과 작성(D: _compose) 을 이어 붙임. (담당 A · 고치지 않음)

담당자 함수가 아직 없으면(NotImplementedError) 임시 단순 버전(steps/simple.py)을 대신 쓴다.
"""
from steps.judge import _judge
from steps.compose import _compose
from steps import simple


def step_write(work):
    try:
        work = _judge(work)
    except NotImplementedError:
        work.notes.setdefault("임시버전", []).append("_judge")
        work = simple.simple_judge(work)
    try:
        work = _compose(work)
    except NotImplementedError:
        work.notes.setdefault("임시버전", []).append("_compose")
        work = simple.simple_compose(work)
    return work
