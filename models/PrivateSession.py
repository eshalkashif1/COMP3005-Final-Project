from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .Base import Base

if TYPE_CHECKING:
    from .Member import Member
    from .RoomBooking import RoomBooking
    from .Trainer import Trainer


class PrivateSession(Base):
    # Specify table name
    __tablename__ = "PrivateSession"

    # Define database columns
    session_id: Mapped[int] = mapped_column(
        "SessionID", Integer, primary_key=True
    )

    member_id: Mapped[int] = mapped_column(
        "MemberID", Integer, ForeignKey("Member.MemberID"), nullable=False
    )

    trainer_id: Mapped[int] = mapped_column(
        "TrainerID", Integer, ForeignKey("Trainer.TrainerID"), nullable=False
    )

    booking_id: Mapped[int] = mapped_column(
        "BookingID", Integer, ForeignKey("RoomBooking.BookingID"),
        nullable=False, unique=True
    )

    status: Mapped[str] = mapped_column(
        "Status", String(100), nullable=False
    )

    __table_args__ = (
        # Ensure that the status is either 'scheduled' or 'cancelled'   
        CheckConstraint(
            '"Status" IN (\'scheduled\', \'cancelled\')',
            name="check_private_session_status",
        ),
    )

    # Each private session belongs to exactly one member
    member: Mapped["Member"] = relationship(
        "Member", back_populates="private_sessions"
    )

    # Each private session is conducted by exactly one trainer
    trainer: Mapped["Trainer"] = relationship(
        "Trainer", back_populates="private_sessions"
    )

    # Each private session uses exactly one room booking
    room_booking: Mapped["RoomBooking"] = relationship(
        "RoomBooking", back_populates="private_session"
    )

    def cancel(self) -> None:
        self.status = "cancelled"
        self.room_booking.status = "cancelled"
