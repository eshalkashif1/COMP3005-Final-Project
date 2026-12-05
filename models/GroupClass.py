from typing import TYPE_CHECKING

from sqlalchemy import Integer, String, ForeignKey, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .Base import Base

if TYPE_CHECKING:
    from .Trainer import Trainer
    from .RoomBooking import RoomBooking
    from .ClassRegistration import ClassRegistration

class GroupClass(Base):
    # Specify table name
    __tablename__ = "GroupClass"

    # Define database columns
    class_id: Mapped[int] = mapped_column(
        "ClassID", Integer, primary_key=True
    )

    trainer_id: Mapped[int] = mapped_column(
        "TrainerID",
        Integer,
        ForeignKey("Trainer.TrainerID"),
        nullable=False
    )

    booking_id: Mapped[int] = mapped_column(
        "BookingID",
        Integer,
        ForeignKey("RoomBooking.BookingID"),
        nullable=False,
        unique=True
    )

    class_name: Mapped[str] = mapped_column(
        "ClassName", String(100), nullable=False
    )

    class_capacity: Mapped[int] = mapped_column(
        "ClassCapacity", Integer, nullable=False
    )

    status: Mapped[str] = mapped_column(
        "Status", String(100), nullable=False
    )

    # Class capacity must be greater than 0
    __table_args__ = (
        CheckConstraint(
            '"ClassCapacity" > 0',
            name="check_class_capacity_positive"
        ),
    )

    # Define relationships to other tables (1:N for Trainer, RoomBooking; N:M for Member via ClassRegistration)
    trainer: Mapped["Trainer"] = relationship(
        "Trainer",
        back_populates="group_classes"
    )

    booking: Mapped["RoomBooking"] = relationship(
        "RoomBooking",
        back_populates="group_class"
    )

    registrations: Mapped[list["ClassRegistration"]] = relationship(
        "ClassRegistration", 
        back_populates="group_class"
    )
