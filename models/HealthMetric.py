from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint, 
    DateTime, 
    ForeignKey, 
    Integer, 
    Numeric,
    Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .Base import Base

if TYPE_CHECKING:
    from .Member import Member


class HealthMetric(Base):
    # Specify table name
    __tablename__ = "HealthMetric"

    # Define database columns
    metric_id: Mapped[int] = mapped_column(
        "MetricID", Integer, primary_key=True
    )

    member_id: Mapped[int] = mapped_column(
        "MemberID", Integer, ForeignKey("Member.MemberID"), nullable=False
    )

    weight: Mapped[Decimal] = mapped_column(
        "Weight", Numeric, nullable=False
    )

    height: Mapped[Decimal] = mapped_column(
        "Height", Numeric, nullable=False
    )

    heart_rate: Mapped[int] = mapped_column(
        "HeartRate", Integer, nullable=False
    )

    metric_date: Mapped[datetime] = mapped_column(
        "MetricDate", DateTime, nullable=False
    )

    # Ensure that all three measurements are positive.
    __table_args__ = (
        CheckConstraint('"Weight" > 0', name="check_health_metric_weight_positive"),
        CheckConstraint('"Height" > 0', name="check_health_metric_height_positive"),
        CheckConstraint('"HeartRate" > 0', name="check_health_metric_heart_rate_positive"),
        Index("ix_health_metric_member_date_id", "MemberID", "MetricDate", "MetricID"),
    )

    # Each health metric entry belongs to exactly one member.
    member: Mapped["Member"] = relationship(
        "Member", back_populates="health_metrics"
    )
