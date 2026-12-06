from contextlib import contextmanager
from datetime import datetime

from sqlalchemy import func, select, text

from app.db import SessionLocal
from models.AdministrativeStaff import AdministrativeStaff
from models.ClassRegistration import class_registration
from models.GroupClass import GroupClass
from models.Member import Member
from models.PrivateSession import PrivateSession
from models.Room import Room
from models.RoomBooking import RoomBooking
from models.Trainer import Trainer
from models.TrainerAvailability import TrainerAvailability

# Every scheduling operation uses this key so conflicting requests run in order.
SCHEDULING_LOCK_KEY = 3005
SCHEDULED = "scheduled"
CANCELLED = "cancelled"


class SchedulingError(ValueError):
    """The requested change would violate a scheduling rule."""


# ------------------------------------------------
# Lock management
# ------------------------------------------------
def lock_scheduling(session):
    """Hold the shared scheduling lock until the transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(:key)"),
        {"key": SCHEDULING_LOCK_KEY},
    )

@contextmanager
def scheduling_transaction():
    """Commit the scheduling change on success or roll it back on error."""
    with SessionLocal.begin() as session:
        lock_scheduling(session)
        # Callers check the schedule and save changes while the lock is held.
        yield session

# ------------------------------------------------
# Helper functions for scheduling operations
# ------------------------------------------------

def _get_required(session, model, row_id):
    """ Get a row by primary key or raise a SchedulingError if it does not exist. """
    row = session.get(model, row_id)
    if row is None:
        raise SchedulingError(f"{model.__name__} {row_id} was not found.")
    return row


def _validate_interval(start, end):
    """ Raise a SchedulingError if the interval is invalid. """
    # The database columns store timestamps without a time zone.
    for timestamp in (start, end):
        if not isinstance(timestamp, datetime) or timestamp.utcoffset() is not None:
            raise SchedulingError("Supply local start and end times.")
    if start >= end:
        raise SchedulingError("End time must be after start time.")


def _scheduled_bookings(activity):
    """ Return a query for the booking IDs of scheduled activities of the given type. """
    # A booking blocks time when both the activity and its room booking
    # are scheduled. Use the same filter for sessions and classes.
    return (
        select(RoomBooking.booking_id)
        .select_from(activity)
        .join(RoomBooking, RoomBooking.booking_id == activity.booking_id)
        .where(
            activity.status == SCHEDULED,
            RoomBooking.status == SCHEDULED,
        )
    )

def _has_overlap(session, query, start, end, *, ignore_booking_id=None):
    """ Return True if the query has any rows that overlap the given interval. """
    # Allow one booking to start as soon as another ends.
    query = query.where(
        RoomBooking.start_time < end,
        RoomBooking.end_time > start,
    )
    # Ignore the old slot when validating a move for an existing booking.
    if ignore_booking_id is not None:
        query = query.where(RoomBooking.booking_id != ignore_booking_id)
    return session.scalar(query.limit(1)) is not None


def _check_trainer(session, trainer_id, start, end, ignore_booking_id):
    """ Raise a SchedulingError if the trainer is unavailable or has an overlapping activity. """
    # Check trainer availability for the whole interval
    available = session.scalar(
        select(TrainerAvailability.trainer_availability_id)
        .where(
            TrainerAvailability.trainer_id == trainer_id,
            TrainerAvailability.start_time <= start,
            TrainerAvailability.end_time >= end,
        )
        .limit(1)
    )
    if available is None:
        raise SchedulingError("The trainer is unavailable for the full interval.")

    # Check that the trainer is not already booked for the whole interval
    for activity in (PrivateSession, GroupClass):
        query = _scheduled_bookings(activity).where(
            activity.trainer_id == trainer_id
        )
        if _has_overlap(
            session, query, start, end, ignore_booking_id=ignore_booking_id
        ):
            raise SchedulingError("The trainer already has an overlapping activity.")


def _check_member(session, member_id, start, end, ignore_booking_id=None):
    """ Raise a SchedulingError if the member has an overlapping activity. """

    private_sessions = _scheduled_bookings(PrivateSession).where(
        PrivateSession.member_id == member_id
    )

    # The registration table identifies the classes this member attends.
    classes = (
        _scheduled_bookings(GroupClass)
        .join(
            class_registration,
            class_registration.c.ClassID == GroupClass.class_id,
        )
        .where(class_registration.c.MemberID == member_id)
    )

    # Check both types of activity for overlaps with the given interval.
    for query in (private_sessions, classes):
        if _has_overlap(
            session, query, start, end, ignore_booking_id=ignore_booking_id
        ):
            raise SchedulingError(
                f"Member {member_id} already has an overlapping activity."
            )


def _check_room(session, room_id, start, end, ignore_booking_id):
    """ Raise a SchedulingError if the room has an overlapping booking. """
    # Include standalone room reservations as well as bookings tied to activities.
    query = select(RoomBooking.booking_id).where(
        RoomBooking.room_id == room_id,
        RoomBooking.status == SCHEDULED,
    )
    if _has_overlap(
        session, query, start, end, ignore_booking_id=ignore_booking_id
    ):
        raise SchedulingError("The room already has an overlapping booking.")


def _require_scheduled(activity, booking):
    """ Raise a SchedulingError if the activity or its booking is not scheduled. """
    if activity.status != SCHEDULED or booking.status != SCHEDULED:
        raise SchedulingError("The activity and its booking must be scheduled.")


def _new_booking(session, *, staff_id, booking_type):
    """ Create a new RoomBooking row with the given staff and type. """
    _get_required(session, AdministrativeStaff, staff_id)
    return RoomBooking(
        staff_id=staff_id,
        booking_type=booking_type,
        status=SCHEDULED,
    )

def _set_slot(booking, room_id, start, end):
    """ Set the room and time interval for a RoomBooking row. """
    booking.room_id = room_id
    booking.start_time = start
    booking.end_time = end

def _open_private_slots():
    """ Return future scheduled private-session room bookings with no linked session."""
    return select(RoomBooking).where(
        RoomBooking.booking_type == "private_session",
        RoomBooking.status == SCHEDULED,
        RoomBooking.start_time > datetime.now(),
        ~RoomBooking.private_session.has(),
    )

def _existing_private_session(session, member_id, session_id):
    """ Return the member's scheduled session when a session ID is supplied."""
    if session_id is None:
        return None

    private_session = _get_required(session, PrivateSession, session_id)
    if private_session.member_id != member_id:
        raise SchedulingError("This session belongs to another member.")

    _require_scheduled(private_session, private_session.room_booking)
    return private_session


def _check_private_slot(session, booking, member_id, trainer_id, ignore_booking_id):
    """ Raise a SchedulingError if the slot is not available for the member and trainer. """
    _check_trainer(
        session, trainer_id, booking.start_time, booking.end_time,
        ignore_booking_id,
    )
    _check_member(
        session, member_id, booking.start_time, booking.end_time,
        ignore_booking_id,
    )

# ------------------------------------------------
# API functions for scheduling operations
# ------------------------------------------------

def list_private_session_slots(session, *, member_id, trainer_id, session_id=None):
    """ Return the available room bookings for a member and trainer. """
    # Used by members to see which private sessions slots are available for booking with a given trainer.
    _get_required(session, Member, member_id)
    _get_required(session, Trainer, trainer_id)
    private_session = _existing_private_session(session, member_id, session_id)
    ignore_booking_id = private_session.booking_id if private_session else None

    query = _open_private_slots().order_by(
        RoomBooking.start_time, RoomBooking.booking_id
    )

    available_slots = []
    for booking in session.scalars(query):
        try:
            _check_private_slot(
                session, booking, member_id, trainer_id, ignore_booking_id
            )
        except SchedulingError:
            continue
        available_slots.append(booking)

    return available_slots

def create_private_session_slot(*, staff_id, room_id, start, end):
    """ Create a room booking for a private session without assigning a member or trainer."""
    # Used by administrative staff to create private session slots for members to book
    _validate_interval(start, end)

    with scheduling_transaction() as session:
        if start <= datetime.now():
            raise SchedulingError("The slot must start in the future.")

        _get_required(session, Room, room_id)
        _check_room(session, room_id, start, end, ignore_booking_id=None)

        booking = _new_booking(
            session, staff_id=staff_id, booking_type="private_session"
        )
        _set_slot(booking, room_id, start, end)
        session.add(booking)
        session.flush()
        return booking.booking_id

def save_private_session(*, member_id, trainer_id, booking_id, session_id=None):
    """ Create or update a private session for a member and trainer. """
    # Used by members to book or reschedule a private session with a given trainer
    with scheduling_transaction() as session:
        _get_required(session, Member, member_id)
        _get_required(session, Trainer, trainer_id)
        private_session = _existing_private_session(session, member_id, session_id)

        booking = session.scalar(
            _open_private_slots().where(RoomBooking.booking_id == booking_id)
        )
        if booking is None:
            raise SchedulingError("This slot is no longer open. Choose another slot.")

        ignore_booking_id = private_session.booking_id if private_session else None
        _check_private_slot(
            session, booking, member_id, trainer_id, ignore_booking_id
        )

        if private_session is None:
            private_session = PrivateSession(
                member_id=member_id,
                status=SCHEDULED,
            )
            session.add(private_session)
        else:
            private_session.room_booking.status = CANCELLED

        private_session.trainer_id = trainer_id
        private_session.room_booking = booking
        session.flush()
        return private_session.session_id

def save_group_class(
    *,
    trainer_id,
    room_id,
    start,
    end,
    class_name,
    class_capacity,
    staff_id=None,
    class_id=None,
):
    """ Create or update a group class and its room booking. """
    # Used by administrative staff to schedule or reschedule a group class with a given trainer and room.
    _validate_interval(start, end)

    with scheduling_transaction() as session:
        # Check that the trainer and room exist
        _get_required(session, Trainer, trainer_id)
        room = _get_required(session, Room, room_id)
        if not 1 <= class_capacity <= room.room_capacity:
            raise SchedulingError("Class capacity must fit the selected room.")

        # An existing class keeps its booking ID when rescheduled.
        if class_id is None:
            group_class = None
            booking = None
        else:
            # Load and validate the existing class and its booking
            group_class = _get_required(session, GroupClass, class_id)
            booking = group_class.room_booking
            _require_scheduled(group_class, booking)
            if class_capacity < len(group_class.members):
                raise SchedulingError("The class already has more registrations.")

        # Ignore the old booking when checking for overlaps with the new interval (for reschedule).
        ignore_id = booking.booking_id if booking is not None else None

        # Check that the trainer and room are available for the new interval
        _check_trainer(session, trainer_id, start, end, ignore_id)
        _check_room(session, room_id, start, end, ignore_id)

        if group_class is None:
            booking = _new_booking(
                session, staff_id=staff_id, booking_type="group_class"
            )
            group_class = GroupClass(status=SCHEDULED, room_booking=booking)
            session.add(group_class)
        else:
            # Moving the class also moves it on each registered member’s schedule.
            for member in group_class.members:
                _check_member(session, member.member_id, start, end, ignore_id)

        group_class.trainer_id = trainer_id
        group_class.class_name = class_name
        group_class.class_capacity = class_capacity
        _set_slot(booking, room_id, start, end)
        session.flush()
        return group_class.class_id

def register_for_class(*, member_id, class_id):
    """ Register a member for a group class. """
    with scheduling_transaction() as session:
        # Load and validate the member and class, and check that the class is scheduled
        member = _get_required(session, Member, member_id)
        group_class = _get_required(session, GroupClass, class_id)
        booking = group_class.room_booking
        _require_scheduled(group_class, booking)

        if booking.start_time <= datetime.now():
            raise SchedulingError("Registration closes when the class starts.")

        if group_class in member.group_classes:
            raise SchedulingError("The member is already registered.")

        # Count registrations while holding the same lock used for class edits.
        count = session.scalar(
            select(func.count())
            .select_from(class_registration)
            .where(class_registration.c.ClassID == class_id)
        )
        if count >= group_class.class_capacity:
            raise SchedulingError("The class is full.")

        _check_member(session, member_id, booking.start_time, booking.end_time)
        member.group_classes.append(group_class)

def cancel_private_session(*, member_id, session_id):
    """ Cancel a private session. """
    with scheduling_transaction() as session:
        private_session = _get_required(session, PrivateSession, session_id)
        if private_session.member_id != member_id:
            raise SchedulingError("This session belongs to another member.")

        # The model updates both the session and its booking.
        private_session.cancel()

def cancel_group_class(*, class_id):
    """ Cancel a group class. """
    with scheduling_transaction() as session:
        group_class = _get_required(session, GroupClass, class_id)
        # Saving both statuses together frees the slot for future bookings.
        group_class.cancel()