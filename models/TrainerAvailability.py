from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .Base import Base

if TYPE_CHECKING:
    from .Trainer import Trainer


class TrainerAvailability(Base):
    # Specify table name
    __tablename__ = "TrainerAvailability"

    # Define database columns
    trainer_availability_id: Mapped[int] = mapped_column(
        "TrainerAvailabilityID", Integer, primary_key=True
    )

    trainer_id: Mapped[int] = mapped_column(
        "TrainerID", Integer, ForeignKey("Trainer.TrainerID"), nullable=False
    )

    start_time: Mapped[datetime] = mapped_column(
        "StartTime", DateTime, nullable=False
    )

    end_time: Mapped[datetime] = mapped_column(
        "EndTime", DateTime, nullable=False
    )

    # Ensure that the end time is after the start time
    __table_args__ = (
        CheckConstraint(
            '"EndTime" > "StartTime"',
            name="check_trainer_availability_time"
        ),
    )

    # Each availability period belongs to exactly one trainer
    trainer: Mapped["Trainer"] = relationship(
        "Trainer", back_populates="availability_periods"
    )
