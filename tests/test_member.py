import unittest
from datetime import date, datetime
from decimal import Decimal

from app.member_operations import (
    get_health_history,
    get_profile,
    record_health_metric,
    register_member,
    save_fitness_goal,
    update_profile,
)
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
