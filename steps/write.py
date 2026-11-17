"""판정(_judge)을 하고 이어서 결과 글(_compose)을 쓴다.

담당자 함수가 아직 없으면(NotImplementedError) steps/simple.py 의 임시 버전을 대신 쓴다.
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
