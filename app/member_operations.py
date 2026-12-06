from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from models.ClassRegistration import class_registration
from models.FitnessGoal import FitnessGoal
from models.GroupClass import GroupClass
from models.HealthMetric import HealthMetric
from models.Member import Member
from models.RoomBooking import RoomBooking

from .scheduling import (
    SCHEDULED,
    cancel_private_session,
    register_for_class,
    save_private_session,
)


def _required_text(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 100:
        raise ValueError(f"{label} must contain 1 to 100 characters.")
    return value.strip()


def _profile_fields(first_name, last_name, email, birth_date):
    email = _required_text(email, "Email").lower()
    local, separator, domain = email.partition("@")
    if not (separator and local and domain) or "@" in domain or any(
        character.isspace() for character in email
    ):
        raise ValueError("Enter a valid email address.")
    if type(birth_date) is not date or birth_date > date.today():
        raise ValueError("Enter a birth date that is today or earlier.")
    return {
        "first_name": _required_text(first_name, "First name"),
        "last_name": _required_text(last_name, "Last name"),
        "email": email,
        "birth_date": birth_date,
    }


def _check_email(session, email, member_id=None):
    query = select(Member.member_id).where(func.lower(Member.email) == email)
    if member_id is not None:
        query = query.where(Member.member_id != member_id)
    if session.scalar(query.limit(1)) is not None:
        raise ValueError("Email is already in use.")


def _handle_email_error(error):
    # Handle a concurrent insert or update rejected by PostgreSQL.
    if getattr(error.orig, "sqlstate", None) == "23505":
        raise ValueError("Email is already in use.") from error
    raise error


def _member(session, member_id):
    member = session.get(Member, member_id)
    if member is None:
        raise LookupError("Member not found.")
    return member


def _positive_decimal(value, label):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{label} must be a positive number.") from None
    if not number.is_finite() or number <= 0:
        raise ValueError(f"{label} must be a positive number.")
    return number


# M1 - Register a member and return the new member ID.
def register_member(
    session: Session, *, first_name: str, last_name: str, email: str, birth_date: date
) -> int:
    fields = _profile_fields(first_name, last_name, email, birth_date)
    try:
        _check_email(session, fields["email"])
        member = Member(**fields)
        session.add(member)
        session.flush()
        return member.member_id
    except IntegrityError as error:
        _handle_email_error(error)


# M2 - Get a member's profile and udpate it, as well as add fitness goals
def get_profile(session: Session, member_id: int) -> Member:
    member = session.get(
        Member, member_id, options=[selectinload(Member.fitness_goals)],
        populate_existing=True,
    )
    if member is None:
        raise LookupError("Member not found.")
    return member


def update_profile(
    session: Session, member_id: int, *, first_name: str, last_name: str, email: str, birth_date: date
) -> None:
    fields = _profile_fields(first_name, last_name, email, birth_date)
    try:
        member = _member(session, member_id)
        _check_email(session, fields["email"], member_id)
        for name, value in fields.items():
            setattr(member, name, value)
        session.flush()
    except IntegrityError as error:
        _handle_email_error(error)


def save_fitness_goal(
    session: Session, member_id: int, *, goal_type: str, target_value: Decimal,
    status: str, goal_id: int | None = None
) -> int:
    goal_type = _required_text(goal_type, "Goal type")
    target_value = _positive_decimal(target_value, "Target value")
    status = _required_text(status, "Status")
    member = _member(session, member_id)
    if goal_id is None:
        goal = FitnessGoal(member=member)
        session.add(goal)
    else:
        goal = session.scalar(select(FitnessGoal).where(
            FitnessGoal.goal_id == goal_id, FitnessGoal.member_id == member_id
        ))
        if goal is None:
            raise LookupError("Fitness goal not found for this member.")
    goal.goal_type = goal_type
    goal.target_value = target_value
    goal.status = status
    session.flush()
    return goal.goal_id

# M2/M3 - Record a health metric for a member and return the new metric ID
def record_health_metric(
    session: Session, member_id: int, *, weight: Decimal, height: Decimal, heart_rate: int,
    metric_date: datetime
) -> int:
    weight = _positive_decimal(weight, "Weight")
    height = _positive_decimal(height, "Height")
    if type(heart_rate) is not int or not 0 < heart_rate <= 2_147_483_647:
        raise ValueError("Heart rate must be a positive whole number in the supported range.")
    if not isinstance(metric_date, datetime) or metric_date.utcoffset() is not None:
        raise ValueError("Supply a local date and time for the measurement.")
    metric = HealthMetric(
        member=_member(session, member_id), weight=weight, height=height,
        heart_rate=heart_rate, metric_date=metric_date,
    )
    session.add(metric)
    session.flush()
    return metric.metric_id


def get_health_history(session: Session, member_id: int) -> list[HealthMetric]:
    _member(session, member_id)
    return list(session.scalars(select(HealthMetric).where(
        HealthMetric.member_id == member_id
    ).order_by(HealthMetric.metric_date, HealthMetric.metric_id)))


# M4 - Schedule a private session for a member with a trainer and return the new session ID
def book_private_session(
    *, member_id: int, trainer_id: int, room_id: int, staff_id: int,
    start: datetime, end: datetime,
) -> int:
    return save_private_session(
        member_id=member_id, trainer_id=trainer_id, room_id=room_id,
        staff_id=staff_id, start=start, end=end,
    )


def reschedule_private_session(
    *, member_id: int, session_id: int, trainer_id: int, room_id: int,
    start: datetime, end: datetime,
) -> int:
    return save_private_session(
        member_id=member_id, session_id=session_id, trainer_id=trainer_id,
        room_id=room_id, start=start, end=end,
    )


# M5 - Show upcoming classes with open seats that this member hasn't joined
# register_for_class checks capacity and conflicts again under the scheduling lock.
def list_available_classes(session: Session, member_id: int) -> list[GroupClass]:
    _member(session, member_id)
    registration_count = (
        select(func.count())
        .select_from(class_registration)
        .where(class_registration.c.ClassID == GroupClass.class_id)
        .correlate(GroupClass)
        .scalar_subquery()
    )
    query = (
        select(GroupClass)
        .join(GroupClass.room_booking)
        .options(selectinload(GroupClass.room_booking))
        .where(
            GroupClass.status == SCHEDULED,
            RoomBooking.status == SCHEDULED,
            RoomBooking.start_time > datetime.now(),
            registration_count < GroupClass.class_capacity,
            ~GroupClass.members.any(Member.member_id == member_id),
        )
        .order_by(RoomBooking.start_time, GroupClass.class_id)
    )
    return list(session.scalars(query))
