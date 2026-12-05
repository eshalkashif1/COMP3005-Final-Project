from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from models.FitnessGoal import FitnessGoal
from models.GroupClass import GroupClass
from models.HealthMetric import HealthMetric
from models.Member import Member
from models.PrivateSession import PrivateSession
from models.RoomBooking import RoomBooking
from models.Trainer import Trainer
from models.TrainerAvailability import TrainerAvailability

from .scheduling import lock_scheduling
from .trainer_schedule import trainer_schedule


def _require_trainer(session: Session, trainer_id: int) -> None:
    if session.get(Trainer, trainer_id) is None:
        raise LookupError("Trainer not found.")


# T1 - Set a trainer's availability for a given time period, creating or updating a record in the TrainerAvailability table
def set_availability(
    session: Session, trainer_id: int, *, start_time: datetime, end_time: datetime,
    availability_id: int | None = None,
) -> int:
    for timestamp in (start_time, end_time):
        if not isinstance(timestamp, datetime) or timestamp.utcoffset() is not None:
            raise ValueError("Supply local start and end times.")
    if end_time <= start_time:
        raise ValueError("End time must be after start time.")

    # Check availability while holding the same lock as booking changes.
    lock_scheduling(session)
    _require_trainer(session, trainer_id)
    # Load all availability slots for this trainer
    periods = list(session.scalars(select(TrainerAvailability).where(
        TrainerAvailability.trainer_id == trainer_id
    )))
    # Find slot whos ID matches availbility_id, otherwise None
    period = next(
        (item for item in periods if item.trainer_availability_id == availability_id),
        None,
    )
    if availability_id is not None and period is None:
        raise LookupError("Availability period not found for this trainer.")
    # Check for overlaps with other availability periods
    other_periods = [item for item in periods if item is not period]
    if any(item.start_time < end_time and item.end_time > start_time for item in other_periods):
        raise ValueError("Availability overlaps an existing period.")

    # Make sure existing appointments are still covered by the new availability period
    if period is not None:
        schedule = trainer_schedule
        affected = session.execute(select(schedule.c.start_time, schedule.c.end_time).where(
            schedule.c.trainer_id == trainer_id,
            schedule.c.status == "scheduled", schedule.c.booking_status == "scheduled",
            schedule.c.start_time >= period.start_time, schedule.c.end_time <= period.end_time,
        ))
        windows = [(start_time, end_time)] + [
            (item.start_time, item.end_time) for item in other_periods
        ]
        for start, end in affected:
            if not any(window_start <= start and end <= window_end for window_start, window_end in windows):
                raise ValueError("Availability change would leave a scheduled appointment uncovered.")
    else:
        period = TrainerAvailability(trainer_id=trainer_id)
        session.add(period)

    period.start_time = start_time
    period.end_time = end_time
    session.flush()
    return period.trainer_availability_id


# T2 Read the trainer's activities from the PostgreSQL view
def get_schedule(session: Session, trainer_id: int):
    _require_trainer(session, trainer_id)
    columns = trainer_schedule.c
    query = select(
        columns.activity_type, columns.activity_id, columns.activity_name,
        columns.status, columns.booking_status, columns.start_time,
        columns.end_time, columns.room_name,
    ).where(columns.trainer_id == trainer_id).order_by(
        columns.start_time, columns.activity_type, columns.activity_id
    )
    return session.execute(query).all()


# T3 - Lookup members assigned to a trainer, filtering by name and returning their active fitness goals
def lookup_members(session: Session, trainer_id: int, name: str):
    _require_trainer(session, trainer_id)
    name = name.strip()
    if not name:
        raise ValueError("Enter a member name.")

    assigned_private = Member.private_sessions.any(
        (PrivateSession.trainer_id == trainer_id)
        & (PrivateSession.status == "scheduled")
        & PrivateSession.room_booking.has(RoomBooking.status == "scheduled")
    )
    assigned_class = Member.group_classes.any(
        (GroupClass.trainer_id == trainer_id)
        & (GroupClass.status == "scheduled")
        & GroupClass.room_booking.has(RoomBooking.status == "scheduled")
    )
    # Find members with same name assigned to trainer and include their latest health metric if available
    newest = aliased(HealthMetric)
    latest_metric_id = select(newest.metric_id).where(
        newest.member_id == Member.member_id
    ).order_by(newest.metric_date.desc(), newest.metric_id.desc()).limit(1).correlate(Member)
    members = session.execute(select(
        Member.member_id, Member.first_name, Member.last_name, Member.email, Member.birth_date,
        HealthMetric.weight, HealthMetric.height, HealthMetric.heart_rate, HealthMetric.metric_date,
    ).outerjoin(HealthMetric, HealthMetric.metric_id == latest_metric_id.scalar_subquery()).where(
        assigned_private | assigned_class,
        (Member.first_name + " " + Member.last_name).icontains(name, autoescape=True),
    ).order_by(Member.last_name, Member.first_name, Member.member_id)).all()
    # Get members' active fitness goals and group them by member_id
    goals = session.execute(select(
        FitnessGoal.member_id, FitnessGoal.goal_type, FitnessGoal.target_value, FitnessGoal.status,
    ).where(
        FitnessGoal.member_id.in_([member.member_id for member in members]),
        FitnessGoal.status == "active",
    ).order_by(FitnessGoal.goal_id))
    goals_by_member = {member.member_id: [] for member in members}
    for goal in goals:
        goals_by_member[goal.member_id].append(goal)

    # Return data for display without exposing editable ORM objects
    return [
        {**member._mapping, "active_goals": goals_by_member[member.member_id]}
        for member in members
    ]
