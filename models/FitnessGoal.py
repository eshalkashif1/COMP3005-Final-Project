from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .Base import Base

if TYPE_CHECKING:
    from .Member import Member


class FitnessGoal(Base):
    # Specify table name
    __tablename__ = "FitnessGoal"

    # Define database columns
    goal_id: Mapped[int] = mapped_column(
        "GoalID", Integer, primary_key=True
    )

    member_id: Mapped[int] = mapped_column(
        "MemberID", Integer, ForeignKey("Member.MemberID"), nullable=False
    )

    goal_type: Mapped[str] = mapped_column(
        "GoalType", String(100), nullable=False
    )

    target_value: Mapped[Decimal] = mapped_column(
        "TargetValue", Numeric, nullable=False
    )

    status: Mapped[str] = mapped_column(
        "Status", String(100), nullable=False
    )

    # Each fitness goal belongs to exactly one member
    member: Mapped["Member"] = relationship(
        "Member", back_populates="fitness_goals"
    )
