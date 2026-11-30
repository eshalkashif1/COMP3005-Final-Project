from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .Base import Base

if TYPE_CHECKING:
    from .FitnessGoal import FitnessGoal
    from .GroupClass import GroupClass
    from .HealthMetric import HealthMetric
    from .PrivateSession import PrivateSession


class Member(Base):
    # Specify table name
    __tablename__ = "Member"

    # Define data base columns
    member_id: Mapped[int] = mapped_column(
        "MemberID", Integer, primary_key=True
    )

    email: Mapped[str] = mapped_column(
        "Email", String(100), nullable=False, unique=True
    )

    first_name: Mapped[str] = mapped_column(
        "FirstName", String(100), nullable=False
    )

    last_name: Mapped[str] = mapped_column(
        "LastName", String(100), nullable=False
    )

    birth_date: Mapped[date] = mapped_column(
        "BirthDate", Date, nullable=False
    )

    # Define relationships to other tables (1:N for FitnessGoal, HealthMetric, PrivateSession; N:M for GroupClass)
    fitness_goals: Mapped[list["FitnessGoal"]] = relationship(
        "FitnessGoal", back_populates="member"
    )

    health_metrics: Mapped[list["HealthMetric"]] = relationship(
        "HealthMetric", back_populates="member"
    )

    private_sessions: Mapped[list["PrivateSession"]] = relationship(
        "PrivateSession", back_populates="member"
    )

    group_classes: Mapped[list["GroupClass"]] = relationship(
        "GroupClass", secondary="ClassRegistration", back_populates="members"
    )
