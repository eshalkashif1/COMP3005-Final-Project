
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Integer,
    String,
    DateTime,
    ForeignKey,
    CheckConstraint
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .Base import Base

if TYPE_CHECKING:
    from .AdministrativeStaff import AdministrativeStaff
    from .PrivateSession import PrivateSession
    from .Room import Room
    from .GroupClass import GroupClass

class RoomBooking(Base):
    # Specify table name
    __tablename__ = "RoomBooking"

    # Define data base columns
    booking_id: Mapped[int] = mapped_column(
        "BookingID", Integer, primary_key=True
    )

    staff_id: Mapped[int] = mapped_column(
        "StaffID",
        Integer,
        ForeignKey("AdministrativeStaff.StaffID"),
        nullable=False
    )

    room_id: Mapped[int] = mapped_column(
        "RoomID",
        Integer,
        ForeignKey("Room.RoomID"),
        nullable=False
    )

    start_time: Mapped[datetime] = mapped_column(
        "StartTime", DateTime, nullable=False
    )

    end_time: Mapped[datetime] = mapped_column(
        "EndTime", DateTime, nullable=False
    )

    booking_type: Mapped[str] = mapped_column(
        "BookingType", String(100), nullable=False
    )

    status: Mapped[str] = mapped_column(
        "Status", String(100), nullable=False
    )

    __table_args__ = (
        # Ensure that the end time is after the start time
        CheckConstraint(
            '"EndTime" > "StartTime"',
            name="check_booking_time"
        ),

        # Ensure that the booking type is either 'private_session' or 'group_class'
        CheckConstraint(
            '"BookingType" IN (\'private_session\', \'group_class\')',
            name="check_room_booking_type",
        ),

        # Ensure that the status is either 'scheduled' or 'cancelled'
        CheckConstraint(
            '"Status" IN (\'scheduled\', \'cancelled\')',
            name="check_room_booking_status",
        ),
    )

    # Define relationships to AdministrativeStaff (N:1)
    staff: Mapped["AdministrativeStaff"] = relationship(
        "AdministrativeStaff",
        back_populates="room_bookings"
    )

    # Define relationships to Room (N:1)
    room: Mapped["Room"] = relationship(
        "Room",
        back_populates="room_bookings"
    )

    # Define relationships to PrivateSession (1:1)
    private_session: Mapped["PrivateSession | None"] = relationship(
        "PrivateSession", back_populates="room_booking"
    )

    # Define relationships to GroupClass (1:1)
    group_class: Mapped["GroupClass | None"] = relationship(
        "GroupClass",
        back_populates="room_booking",
        uselist=False
    )
