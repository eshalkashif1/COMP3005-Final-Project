import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import func, select

from app import scheduling
from app.member_operations import (
    book_private_session,
    cancel_private_session,
    get_health_history,
    get_profile,
    list_available_classes,
    record_health_metric,
    register_for_class,
    register_member,
    reschedule_private_session,
    save_fitness_goal,
    update_profile,
)
from app.trainer_operations import set_availability
from models.AdministrativeStaff import AdministrativeStaff
from models.GroupClass import GroupClass
from models.PrivateSession import PrivateSession
from models.Room import Room
from models.RoomBooking import RoomBooking
from models.Trainer import Trainer
from tests.test_database import temporary_test_sessions


class MemberOperationsTest(unittest.TestCase):
    def setUp(self):
        sessions = self.enterContext(temporary_test_sessions())
        self.session = self.enterContext(sessions())
        # Default profike
        self.profile = {
            "first_name": "Avery", "last_name": "Chen",
            "email": "avery@example.com", "birth_date": date(1999, 4, 1),
        }

    def test_registration(self):
        member_id = register_member(self.session, **self.profile)
        self.session.commit()
        # Assert member is created
        self.assertEqual(get_profile(self.session, member_id).email, self.profile["email"])
        # Assert duplicate email raises error
        with self.assertRaisesRegex(ValueError, "already in use"):
            register_member(self.session, **(self.profile | {"email": "AVERY@example.com"}))
        # Assert invalid first name (a space) raises error
        with self.assertRaisesRegex(ValueError, "First name"):
            register_member(self.session, **(self.profile | {"first_name": " "}))

    def test_profile_and_goal_management(self):
        # Register two members 
        member_id = register_member(self.session, **self.profile)
        other_id = register_member(self.session, **(self.profile | {"email": "other@example.com"}))
        # Update and assert the first member's name and assert the other member's name is unchanged
        update_profile(self.session, member_id, **(self.profile | {"first_name": "Alex"}))
        self.assertEqual(get_profile(self.session, member_id).first_name, "Alex")
        self.assertEqual(get_profile(self.session, other_id).first_name, "Avery")
        # Assert updating the first member's email to the other member's email raises an error
        with self.assertRaisesRegex(ValueError, "already in use"):
            update_profile(self.session, member_id, **(self.profile | {"email": "other@example.com"}))
        # Create goal for the first member
        goal = {"goal_type": "Weight", "target_value": Decimal("70"), "status": "active"}
        goal_id = save_fitness_goal(self.session, member_id, **goal)
        update = goal | {"goal_id": goal_id, "target_value": Decimal("72")}
        # Assert updating the previously created goal for the other member raises an error
        with self.assertRaises(LookupError):
            save_fitness_goal(self.session, other_id, **update)
        save_fitness_goal(self.session, member_id, **update)
        goals = get_profile(self.session, member_id).fitness_goals
        # Assert the goal was updated
        self.assertEqual([(g.goal_id, g.target_value) for g in goals], [(goal_id, Decimal("72"))])

    def test_health_history(self):
        member_id = register_member(self.session, **self.profile)
        other_id = register_member(self.session, **(self.profile | {"email": "other@example.com"}))
        metric = {"weight": Decimal("75"), "height": Decimal("170"), "heart_rate": 72}
        later = datetime(2025, 3, 2, 9)
        earlier = datetime(2025, 3, 1, 9)
        record_health_metric(self.session, member_id, metric_date=later, **metric)
        record_health_metric(self.session, member_id, metric_date=earlier, **metric)
        record_health_metric(self.session, other_id, metric_date=earlier, **metric)
        # Assert that recording a health metric with an invalid weight raises an error
        with self.assertRaisesRegex(ValueError, "Weight"):
            record_health_metric(
                self.session, member_id, metric_date=later, **(metric | {"weight": Decimal("NaN")})
            )
        history = get_health_history(self.session, member_id)
        # Assert the health history is sorted by date and only contains the first member's metrics
        self.assertEqual([entry.metric_date for entry in history], [earlier, later])
        self.assertTrue(all(entry.member_id == member_id for entry in history))


class MemberSchedulingTest(unittest.TestCase):
    def setUp(self):
        self.sessions = self.enterContext(temporary_test_sessions())
        self.enterContext(patch.object(scheduling, "SessionLocal", self.sessions))
        self.start = datetime.now().replace(minute=0, second=0, microsecond=0) + timedelta(days=1)
        self.end = self.start + timedelta(hours=1)
        with self.sessions.begin() as session:
            profile = dict(first_name="Lee", last_name="Park", birth_date=date(1999, 5, 2))
            self.member_id = register_member(session, email="lee@example.com", **profile)
            self.other_id = register_member(session, email="other@example.com", **profile)
            trainer = Trainer(first_name="Tess", last_name="Wong", email="tess@example.com")
            staff = AdministrativeStaff(first_name="Ana", last_name="Silva", email="ana@example.com")
            room = Room(room_name="Cedar Studio", room_capacity=10)
            session.add_all([trainer, staff, room])
            session.flush()
            self.trainer_id = trainer.trainer_id
            self.staff_id = staff.staff_id
            self.room_id = room.room_id
            set_availability(session, self.trainer_id, start_time=self.start,
                             end_time=self.start + timedelta(hours=4))

    def test_book_reschedule_and_cancel(self):
        slot_fields = dict(staff_id=self.staff_id, room_id=self.room_id)

        first_slot_id = scheduling.create_private_session_slot(
            **slot_fields, start=self.start, end=self.end,
        )
        new_end = self.end + timedelta(hours=1)
        second_slot_id = scheduling.create_private_session_slot(
            **slot_fields, start=self.end, end=new_end,
        )
        unavailable_slot_id = scheduling.create_private_session_slot(
            **slot_fields,
            start=self.start - timedelta(hours=1),
            end=self.start,
        )

        # Only the slots fully covered by the trainer's availability are listed.
        with self.sessions() as session:
            slots = scheduling.list_private_session_slots(
                session, member_id=self.member_id, trainer_id=self.trainer_id,
            )
            self.assertEqual(
                [slot.booking_id for slot in slots],
                [first_slot_id, second_slot_id],
            )

        session_id = book_private_session(
            member_id=self.member_id,
            trainer_id=self.trainer_id,
            booking_id=first_slot_id,
        )

        # A claimed slot does not appear for other members
        with self.sessions() as session:
            appointment = session.get(PrivateSession, session_id)
            self.assertEqual(appointment.booking_id, first_slot_id)
            slots = scheduling.list_private_session_slots(
                session, member_id=self.other_id, trainer_id=self.trainer_id,
            )
            self.assertEqual([slot.booking_id for slot in slots], [second_slot_id])

        # Attempting to book a claimed slot raises an error
        with self.assertRaisesRegex(scheduling.SchedulingError, "no longer open"):
            book_private_session(
                member_id=self.other_id,
                trainer_id=self.trainer_id,
                booking_id=first_slot_id,
            )
        with self.assertRaisesRegex(scheduling.SchedulingError, "unavailable"):
            book_private_session(
                member_id=self.other_id,
                trainer_id=self.trainer_id,
                booking_id=unavailable_slot_id,
            )
        with self.assertRaisesRegex(scheduling.SchedulingError, "another member"):
            reschedule_private_session(
                member_id=self.other_id,
                session_id=session_id,
                trainer_id=self.trainer_id,
                booking_id=second_slot_id,
            )

        # Assert that rescheduling the session to a new slot keeps the same session ID
        moved_session_id = reschedule_private_session(
            member_id=self.member_id,
            session_id=session_id,
            trainer_id=self.trainer_id,
            booking_id=second_slot_id,
        )
        self.assertEqual(moved_session_id, session_id)
        with self.sessions() as session:
            appointment = session.get(PrivateSession, session_id)
            old_booking = session.get(RoomBooking, first_slot_id)
            self.assertEqual(appointment.booking_id, second_slot_id)
            self.assertEqual(appointment.room_booking.end_time, new_end)
            self.assertEqual(old_booking.status, scheduling.CANCELLED)

        # Assert that cancelling the session updates its status and the linked booking's status
        cancel_private_session(member_id=self.member_id, session_id=session_id)
        with self.sessions() as session:
            appointment = session.get(PrivateSession, session_id)
            self.assertEqual(appointment.status, scheduling.CANCELLED)
            self.assertEqual(appointment.room_booking.status, scheduling.CANCELLED)
            
    def test_list_and_register_for_class(self):
        class_id = scheduling.save_group_class(
            trainer_id=self.trainer_id, room_id=self.room_id, staff_id=self.staff_id,
            start=self.start, end=self.end, class_name="Mobility", class_capacity=1,
        )
        with self.sessions() as session:
            # Assert that the first member sees the class as available
            self.assertEqual([c.class_id for c in list_available_classes(session, self.member_id)],
                             [class_id])

        register_for_class(member_id=self.member_id, class_id=class_id)
        # Assert that the first member no longer sees the class as available
        with self.assertRaisesRegex(scheduling.SchedulingError, "already registered"):
            register_for_class(member_id=self.member_id, class_id=class_id)
        # Assert that the second member cannot register for the class because it is full
        with self.assertRaisesRegex(scheduling.SchedulingError, "full"):
            register_for_class(member_id=self.other_id, class_id=class_id)
        with self.sessions() as session:
            # Assert that the second member does not see the class as available
            self.assertEqual(list_available_classes(session, self.other_id), [])
            # Assert that the first member is registered for the class
            self.assertEqual([m.member_id for m in session.get(GroupClass, class_id).members],
                             [self.member_id])
