import unittest
from datetime import date, datetime, timedelta

from sqlalchemy import inspect, select, text

from app.scheduling import SCHEDULING_LOCK_KEY
from app.trainer_operations import get_schedule, lookup_members, set_availability
from models.AdministrativeStaff import AdministrativeStaff
from models.FitnessGoal import FitnessGoal
from models.GroupClass import GroupClass
from models.HealthMetric import HealthMetric
from models.Member import Member
from models.PrivateSession import PrivateSession
from models.Room import Room
from models.RoomBooking import RoomBooking
from models.Trainer import Trainer
from tests.test_database import temporary_test_sessions


class TrainerOperationsTest(unittest.TestCase):
    def setUp(self):
        sessions = self.enterContext(temporary_test_sessions())
        self.session = self.enterContext(sessions())
        self.start = datetime(2030, 4, 1, 9)
        self.end = self.start + timedelta(hours=4)
        self.trainer = Trainer(first_name="Mina", last_name="Bell", email="mina@example.com")
        self.other = Trainer(first_name="Owen", last_name="Cole", email="owen@example.com")
        self.session.add_all([self.trainer, self.other])
        self.session.flush()

    def add_schedule(self):
        staff = AdministrativeStaff(first_name="Eli", last_name="Day", email="eli@example.com")
        room = Room(room_name="Oak Studio", room_capacity=10)
        private_member, class_member, unrelated = [
            Member(first_name=name, last_name="Reed", email=f"{name.lower()}@example.com",
                   birth_date=date(1998, 1, 2))
            for name in ("Sam", "Jo", "Kai")
        ]
        private_booking = RoomBooking(
            staff=staff, room=room, start_time=self.start + timedelta(hours=1),
            end_time=self.start + timedelta(hours=2), booking_type="private_session",
            status="scheduled",
        )
        class_booking = RoomBooking(
            staff=staff, room=room, start_time=self.start + timedelta(hours=2),
            end_time=self.start + timedelta(hours=3), booking_type="group_class",
            status="scheduled",
        )
        self.session.add_all([
            GroupClass(trainer=self.trainer, room_booking=class_booking,
                       class_name="Mobility", class_capacity=5, status="scheduled",
                       members=[class_member]),
            PrivateSession(trainer=self.trainer, member=private_member,
                           room_booking=private_booking, status="scheduled"),
            unrelated,
        ])
        return private_member

    def test_set_availability(self):
        trainer_id = self.trainer.trainer_id
        period_id = set_availability(self.session, trainer_id, start_time=self.start, end_time=self.end)
        # Assert set_availability acquired the same PostgreSQL lock that booking changes use
        self.assertTrue(self.session.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM pg_locks
                WHERE pid = pg_backend_pid() AND locktype = 'advisory'
                  AND classid = 0 AND objid = :key AND objsubid = 1
                  AND mode = 'ExclusiveLock' AND granted
            )
        """), {"key": SCHEDULING_LOCK_KEY}))
        self.add_schedule()
        set_availability(self.session, trainer_id, availability_id=period_id,
                         start_time=self.start, end_time=self.end + timedelta(hours=1))
        # Assert overlapping availability raises an error
        with self.assertRaisesRegex(ValueError, "overlaps"):
            set_availability(self.session, trainer_id, start_time=self.start, end_time=self.end)
         # Assert start time must be before end time
        with self.assertRaisesRegex(ValueError, "after"):
            set_availability(self.session, trainer_id, start_time=self.end, end_time=self.start)
        # Assert changing availability to leave a scheduled appointment uncovered raises an error
        with self.assertRaisesRegex(ValueError, "uncovered"):
            set_availability(self.session, trainer_id, availability_id=period_id,
                             start_time=self.start, end_time=self.start + timedelta(minutes=30))
        # Assert other trainer's availability cannot be changed by this trainer
        with self.assertRaises(LookupError):
            set_availability(self.session, self.other.trainer_id, availability_id=period_id,
                             start_time=self.start, end_time=self.end)

    def test_get_schedule(self):
        self.add_schedule()
        self.assertIn("trainer_schedule", inspect(self.session.connection()).get_view_names())
        schedule = get_schedule(self.session, self.trainer.trainer_id)
        self.assertEqual([item.activity_type for item in schedule], ["private_session", "group_class"])
        self.assertEqual([item.room_name for item in schedule], ["Oak Studio", "Oak Studio"])
        self.assertEqual([item.status for item in schedule], ["scheduled", "scheduled"])
        self.assertEqual(get_schedule(self.session, self.other.trainer_id), [])
        room = self.session.scalar(select(Room))
        room.room_name = "Elm Studio"
        self.session.flush()
        self.assertEqual(
            [item.room_name for item in get_schedule(self.session, self.trainer.trainer_id)],
            ["Elm Studio", "Elm Studio"],
        )
        with self.assertRaises(LookupError):
            get_schedule(self.session, -1)

    def test_lookup_members(self):
        member = self.add_schedule()
        self.session.add_all([
            FitnessGoal(member=member, goal_type="Weight", target_value="70 kg", status="active"),
            FitnessGoal(member=member, goal_type="Weight", target_value="75 kg", status="completed"),
            HealthMetric(member=member, weight=73, height=170, heart_rate=70, metric_date=self.start),
            HealthMetric(member=member, weight=72, height=170, heart_rate=69, metric_date=self.end),
        ])
        results = lookup_members(self.session, self.trainer.trainer_id, "rEeD")
        self.assertEqual([result["first_name"] for result in results], ["Jo", "Sam"])
        self.assertEqual(results[1]["weight"], 72)
        self.assertEqual([goal.target_value for goal in results[1]["active_goals"]], ["70 kg"])
        self.assertEqual(lookup_members(self.session, self.other.trainer_id, "Reed"), [])
        with self.assertRaises(ValueError):
            lookup_members(self.session, self.trainer.trainer_id, " ")
