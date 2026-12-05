from typing import TYPE_CHECKING

from sqlalchemy import Integer, String, ForeignKey, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .Base import Base
from .ClassRegistration import class_registration

if TYPE_CHECKING:
    from .Trainer import Trainer
    from .RoomBooking import RoomBooking
    from .Member import Member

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

    __table_args__ = (
        # Class capacity must be greater than 0
        CheckConstraint(
            '"ClassCapacity" > 0',
            name="check_class_capacity_positive"
        ),

        # Ensure that the status is either 'scheduled' or 'cancelled'
        CheckConstraint(
            '"Status" IN (\'scheduled\', \'cancelled\')',
            name="check_group_class_status",
        ),
    )

    # Define relationships to other tables (1:N for Trainer, RoomBooking; N:M for Member via ClassRegistration)
    trainer: Mapped["Trainer"] = relationship(
        "Trainer",
        back_populates="group_classes"
    )

    room_booking: Mapped["RoomBooking"] = relationship(
        "RoomBooking",
        back_populates="group_class"
    )

    # A group class can have zero or many members through the ClassRegistration association table
    members: Mapped[list["Member"]] = relationship(
        "Member",
        secondary=class_registration,
        back_populates="group_classes",
    )

    def cancel(self) -> None:
        self.status = "cancelled"
        self.room_booking.status = "cancelled"
