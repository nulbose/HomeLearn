"""판정(C) + 결과 작성(D)을 이어 붙임. 고치지 않음."""
from steps.judge import _judge
from steps.compose import _compose

def step_write(work):
    return _compose(_judge(work))
