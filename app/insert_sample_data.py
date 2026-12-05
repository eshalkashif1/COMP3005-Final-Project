from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import configure_mappers

from models.AdministrativeStaff import AdministrativeStaff
from models.FitnessGoal import FitnessGoal
from models.GroupClass import GroupClass
from models.HealthMetric import HealthMetric
from models.Member import Member
from models.PrivateSession import PrivateSession
from models.Room import Room
from models.RoomBooking import RoomBooking
from models.Trainer import Trainer
from models.TrainerAvailability import TrainerAvailability

from .db import SessionLocal


def insert_sample_data() -> bool:
    member_names = (("Avery", "Chen"), ("Morgan", "Patel"), ("Riley", "Brooks"))
    trainer_names = (("Jordan", "Reyes"), ("Casey", "Nguyen"), ("Taylor", "Bennett"))
    staff_names = (("Quinn", "Singh"), ("Robin", "Rivera"), ("Jamie", "Foster"))
    member_emails = [f"{first}.{last}@example.com".lower() for first, last in member_names]

    # Verify the model relationships before attempting any inserts.
    configure_mappers()
    with SessionLocal.begin() as session:
        if session.scalar(select(Member.member_id).where(
            Member.email == member_emails[0]
        )) is not None:
            return False

        members = []
        trainers = []
        staff = []
        rooms = []
        room_names = ("Maple Studio", "Cedar Studio", "Birch Studio")

        for index, (member_name, trainer_name, staff_name, room_name) in enumerate(
            zip(member_names, trainer_names, staff_names, room_names)
        ):
            member_first, member_last = member_name
            trainer_first, trainer_last = trainer_name
            staff_first, staff_last = staff_name
            members.append(Member(
                first_name=member_first,
                last_name=member_last,
                email=member_emails[index],
                birth_date=date(1995 + index, 5, 12),
            ))
            trainers.append(Trainer(
                first_name=trainer_first,
                last_name=trainer_last,
                email=f"{trainer_first}.{trainer_last}@example.com".lower(),
            ))
            staff.append(AdministrativeStaff(
                first_name=staff_first,
                last_name=staff_last,
                email=f"{staff_first}.{staff_last}@example.com".lower(),
            ))
            rooms.append(Room(room_name=room_name, room_capacity=12))

        session.add_all(members + trainers + staff + rooms)

        # Give each trainer one availability window and two distinct bookings.
        tomorrow = date.today() + timedelta(days=1)
        class_names = ("Mobility", "Strength Basics", "Stretch and Balance")
        for index, (member, trainer, administrator, room) in enumerate(
            zip(members, trainers, staff, rooms)
        ):
            morning = datetime.combine(tomorrow + timedelta(days=index), time(9))
            afternoon = morning + timedelta(hours=4)
            private_booking = RoomBooking(
                staff=administrator, room=room,
                start_time=morning, end_time=morning + timedelta(hours=1),
                booking_type="private_session", status="scheduled",
            )
            class_booking = RoomBooking(
                staff=administrator, room=room,
                start_time=afternoon, end_time=afternoon + timedelta(hours=1),
                booking_type="group_class", status="scheduled",
            )
            group_class = GroupClass(
                trainer=trainer, room_booking=class_booking,
                class_name=class_names[index], class_capacity=index + 1,
                status="scheduled",
            )
            # Register one member per class so the first class is full.
            group_class.members.append(member)
            session.add_all([
                TrainerAvailability(
                    trainer=trainer, start_time=morning,
                    end_time=afternoon + timedelta(hours=1),
                ),
                PrivateSession(
                    member=member, trainer=trainer, room_booking=private_booking,
                    status="scheduled",
                ),
                group_class,
                FitnessGoal(
                    member=member, goal_type="Weight",
                    target_value=Decimal("70.0") + index, status="active",
                ),
                HealthMetric(
                    member=member, weight=Decimal("73.5") + index,
                    height=Decimal("170.0") + index, heart_rate=70 + index,
                    metric_date=morning - timedelta(days=14),
                ),
            ])

        # Add a later entry so health history has two readings for one member.
        session.add(HealthMetric(
            member=members[0], weight=Decimal("72.8"), height=Decimal("170.0"),
            heart_rate=68,
            metric_date=datetime.combine(tomorrow - timedelta(days=2), time(9)),
        ))

    return True


if __name__ == "__main__":
    try:
        inserted = insert_sample_data()
    except InvalidRequestError as error:
        raise SystemExit(f"Could not configure the ORM models for data insertion: {error}") from None
    print("Demo data inserted." if inserted else "Demo data already exists.")
