import unittest
from datetime import date, datetime, timedelta
from unittest.mock import patch

from sqlalchemy import func, select, text

from app import scheduling
from models.AdministrativeStaff import AdministrativeStaff
from models.GroupClass import GroupClass
from models.Member import Member
from models.PrivateSession import PrivateSession
from models.Room import Room
from models.RoomBooking import RoomBooking
from models.Trainer import Trainer
from models.TrainerAvailability import TrainerAvailability
from tests.test_database import temporary_test_sessions


class StaffOperationsTest(unittest.TestCase):
    def setUp(self):
        self.sessions = self.enterContext(temporary_test_sessions())
        # Patch the scheduling module to use the test sessions for database access.
        self.enterContext(patch.object(scheduling, "SessionLocal", self.sessions))
        self.start = datetime(2030, 4, 1, 9)
        self.end = self.start + timedelta(hours=1)
        self.later = self.end + timedelta(hours=1)

        # Save the shared records before calling any scheduling operation.
        with self.sessions.begin() as session:
            staff = AdministrativeStaff(
                first_name="Eli", last_name="Day", email="eli@example.com"
            )
            member = Member(
                first_name="Sam", last_name="Reed", email="sam@example.com",
                birth_date=date(1998, 1, 2),
            )
            trainer = Trainer(first_name="Mina", last_name="Bell", email="mina@example.com")
            other = Trainer(first_name="Owen", last_name="Cole", email="owen@example.com")
            room = Room(room_name="Sky Studio", room_capacity=10)
            smaller_room = Room(room_name="Woody Studio", room_capacity=4)
            session.add_all([staff, member, trainer, other, room, smaller_room])
            session.add_all([
                TrainerAvailability(trainer=person, start_time=self.start, end_time=self.later)
                for person in (trainer, other)
            ])
            session.flush()
            self.staff_id = staff.staff_id
            self.member_id = member.member_id
            self.trainer_id = trainer.trainer_id
            self.other_trainer_id = other.trainer_id
            self.room_id = room.room_id
            self.smaller_room_id = smaller_room.room_id

    # Default class details that each test can adjust.
    def class_fields(self):
        return dict(
            staff_id=self.staff_id, trainer_id=self.trainer_id, room_id=self.room_id,
            start=self.start, end=self.end, class_name="Mobility", class_capacity=5,
        )

    def test_room_booking(self):
        # Test administrative staff's room booking operations
        private_fields = dict(
            staff_id=self.staff_id, member_id=self.member_id, trainer_id=self.other_trainer_id,
            room_id=self.room_id, start=self.start, end=self.end,
        )
        session_id = scheduling.save_private_session(**private_fields)
        class_fields = self.class_fields()

        # Assert that the private session and class cannot overlap in the same room.
        with self.assertRaisesRegex(scheduling.SchedulingError, "room already has"):
            scheduling.save_group_class(**class_fields)

        # A class can start as soon as the private session ends.
        class_fields.update(start=self.end, end=self.later)
        class_id = scheduling.save_group_class(**class_fields)
        # Assert that overlapping bookings are rejected.
        private_fields.update(start=self.end, end=self.later)
        with self.assertRaisesRegex(scheduling.SchedulingError, "room already has"):
            scheduling.save_private_session(**private_fields)

        with self.sessions() as session:
            private_session = session.get(PrivateSession, session_id)
            group_class = session.get(GroupClass, class_id)
            # Assert that the two bookings have distinct IDs and the expected attributes.
            self.assertNotEqual(private_session.booking_id, group_class.booking_id)
            for activity, booking_type, start, end in (
                (private_session, "private_session", self.start, self.end),
                (group_class, "group_class", self.end, self.later),
            ):
                booking = activity.room_booking
                self.assertEqual(booking.staff_id, self.staff_id)
                self.assertEqual(booking.room_id, self.room_id)
                self.assertEqual(booking.booking_type, booking_type)
                self.assertEqual(booking.status, "scheduled")
                self.assertEqual((booking.start_time, booking.end_time), (start, end))
            # Rejected attempts should leave no extra booking rows.
            self.assertEqual(session.scalar(select(func.count()).select_from(RoomBooking)), 2)

    def test_class_management(self):
        # Test administrative staff's group class management operations
        fields = self.class_fields()
        class_id = scheduling.save_group_class(**fields)
        with self.sessions() as session:
            group_class = session.get(GroupClass, class_id)
            booking_id = group_class.booking_id
            self.assertEqual(group_class.class_name, "Mobility")
            self.assertEqual(group_class.class_capacity, 5)
            self.assertEqual(group_class.trainer_id, self.trainer_id)
            self.assertEqual(group_class.status, "scheduled")

        # Move the class to a smaller room and adjust its capacity to fit.
        fields.update(
            trainer_id=self.other_trainer_id, room_id=self.smaller_room_id,
            start=self.end, end=self.later, class_name="Stretch", class_capacity=4,
        )
        self.assertEqual(scheduling.save_group_class(class_id=class_id, **fields), class_id)
        with self.sessions() as session:
            group_class = session.get(GroupClass, class_id)
            # Rescheduling edits the booking while keeping its ID.
            self.assertEqual(group_class.booking_id, booking_id)
            self.assertEqual(group_class.trainer_id, self.other_trainer_id)
            self.assertEqual(group_class.class_name, "Stretch")
            self.assertEqual(group_class.class_capacity, 4)
            booking = group_class.room_booking
            self.assertEqual(booking.room_id, self.smaller_room_id)
            self.assertEqual((booking.start_time, booking.end_time), (self.end, self.later))

        scheduling.cancel_group_class(class_id=class_id)
        with self.sessions() as session:
            # Assert that cancelling a group class also cancels its room booking
            # Force postgreSQL to run the deferred status check
            session.execute(text("SET CONSTRAINTS booking_status_consistency IMMEDIATE"))
            group_class = session.get(GroupClass, class_id)
            self.assertEqual(group_class.status, "cancelled")
            self.assertEqual(group_class.room_booking.status, "cancelled")

        # Assert that cancelling frees the room and trainer for this time slot.
        replacement_id = scheduling.save_group_class(**fields)
        self.assertNotEqual(replacement_id, class_id)

    def test_class_rejects_invalid_capacity_and_schedule(self):
        # Test that group class creation rejects invalid capacities and scheduling conflicts
        fields = self.class_fields()
        # Check both the positive minimum and the room capacity limit.
        for capacity in (0, 11):
            with self.subTest(capacity=capacity):
                with self.assertRaisesRegex(scheduling.SchedulingError, "capacity"):
                    scheduling.save_group_class(**(fields | {"class_capacity": capacity}))

        # Assert that we reject a class scheduled outside the trainer's availability
        with self.assertRaisesRegex(scheduling.SchedulingError, "unavailable"):
            scheduling.save_group_class(
                **(fields | {"start": self.later, "end": self.later + timedelta(hours=1)})
            )

        # Assert that we can't book a trainer to teach two classes at the same time.
        scheduling.save_group_class(**fields)
        with self.assertRaisesRegex(scheduling.SchedulingError, "trainer already has"):
            scheduling.save_group_class(**(fields | {"room_id": self.smaller_room_id,
                                                     "class_capacity": 4}))
