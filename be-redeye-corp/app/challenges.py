"""Only draw the current round's data, after the previous answer has been stored."""

from secrets import randbelow
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints
from sqlalchemy import text

Nonempty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    metric: Nonempty
    value: FiniteFloat
    unit: Nonempty


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: UUID
    previous_result_id: UUID
    decision: Nonempty
    change: Literal["INITIAL", "KEEP", "REVISE"]
    evidence: list[Evidence] = Field(min_length=1, max_length=32)
    reason: Nonempty
    limitation_or_next: Nonempty


def material(db, pid, number):
    if number == 1:
        return {
            "prompt": "디스원 주문 방식 A·B의 평균 완료 시간 비교 및 표본 한계 설명",
            "mean_seconds": {"A": 75 + randbelow(11), "B": 95 + randbelow(11)},
            "orders": {"A": 8, "B": 8},
            "rounding": "중간 반올림 없이 최종 수치만 소수 둘째 자리까지 반올림",
        }
    if number == 2:
        return {
            "prompt": "A에서 빠진 주문을 합산해 평균을 다시 계산하고 이전 판단 재검토",
            "missing_A_seconds": [65 + randbelow(176) for _ in range(2)],
        }
    if number == 3:
        first, second = db.scalars(
            text("""
            SELECT material FROM tasks WHERE participant_id=:pid AND round IN (1,2) ORDER BY round
        """),
            {"pid": pid},
        )
        orders = first["orders"]
        return {
            "prompt": "보정 표본 기준 오주문율을 계산하고 속도와 정확도의 관계 설명",
            "orders": {"A": orders["A"] + len(second["missing_A_seconds"]), "B": orders["B"]},
            "wrong_orders": {"A": randbelow(3), "B": randbelow(3)},
        }
    if number == 4:
        return {
            "prompt": "방식별 허용 오주문율 이하인지와 판단 변화 설명",
            "max_error_percent": 5 * (1 + randbelow(4)),
        }
    if number == 5:
        return {
            "prompt": "전체 근거와 추가 주문 한도를 반영한 최종 판단 및 후속 실험 제안",
            "additional_order_limit": 10 + randbelow(31),
        }
    raise ValueError("Unknown round")
