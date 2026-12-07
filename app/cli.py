"""Terminal menus for demonstrating the club's database operations."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from models.AdministrativeStaff import AdministrativeStaff
from models.GroupClass import GroupClass
from models.Member import Member
from models.PrivateSession import PrivateSession
from models.Room import Room
from models.RoomBooking import RoomBooking
from models.Trainer import Trainer
from models.TrainerAvailability import TrainerAvailability

from . import member_operations as member
from . import scheduling
from . import trainer_operations as trainer
from .db import SessionLocal


class BackToMenu(Exception):
    """Return from a record selection to the current menu."""

# Print a menu of options, prompt for a choice, and call the corresponding function
def prompt(message):
    return input(f"\n{message}")


def menu(title, options, back="Back"):
    while True:
        print(f"\n{title}")
        for number, (label, _) in enumerate(options, 1):
            print(f"{number}. {label}")
        print(f"0. {back}")

        choice = prompt("Choice: ").strip()
        if choice == "0":
            return
        actions = {str(number): action for number, (_, action) in enumerate(options, 1)}
        if choice not in actions:
            print("Choose a number from the menu.")
            continue

        try:
            actions[choice]()
        except BackToMenu:
            continue
        except (ValueError, LookupError, InvalidOperation) as error:
            print(f"Could not complete operation: {error}")
        except IntegrityError as error:
            constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            print(f"Database rule rejected the change ({constraint or 'integrity constraint'}).")
        except SQLAlchemyError:
            print("Database operation failed. Check the connection and database setup.")


def name(person):
    return f"{person.first_name} {person.last_name}"


def show_records(records):
    if not records:
        print("No records found.")
    for row_id, description in records:
        print(f"{row_id}. {description}")


def choose_record(records, label):
    show_records(records)
    if not records:
        raise BackToMenu()
    choice = prompt(f"{label} ID (0 to go back): ").strip()
    if choice == "0":
        raise BackToMenu()
    choices = dict(records)
    if not choice.isdecimal() or int(choice) not in choices:
        raise ValueError("Choose an ID from the list.")
    return int(choice), choices[int(choice)]


def choose_person(model, id_column, label):
    with SessionLocal() as session:
        people = session.scalars(select(model).order_by(model.last_name, model.first_name, id_column))
        records = [(getattr(person, id_column.key), name(person)) for person in people]
    return choose_record(records, label)


def find_account_by_email(model, id_column, label):
    email = prompt(f"{label} email (blank to go back): ").strip().lower()
    if not email:
        raise BackToMenu()
    with SessionLocal() as session:
        accounts = session.scalars(
            select(model).where(func.lower(model.email) == email).limit(2)
        ).all()
        if len(accounts) != 1:
            raise LookupError("Could not find a unique account for that email in this role.")
        account = accounts[0]
        return getattr(account, id_column.key), name(account)


def timestamp(label):
    return datetime.strptime(prompt(f"{label} (YYYY-MM-DD HH:MM): ").strip(), "%Y-%m-%d %H:%M")


def profile_fields():
    print("\nEnter 0 at any prompt to go back.")

    def profile_prompt(message):
        value = prompt(message).strip()
        if value == "0":
            raise BackToMenu()
        return value

    return {
        "first_name": profile_prompt("First name: "),
        "last_name": profile_prompt("Last name: "),
        "email": profile_prompt("Email: "),
        "birth_date": date.fromisoformat(profile_prompt("Birth date (YYYY-MM-DD): ")),
    }


def register():
    fields = profile_fields()
    with SessionLocal.begin() as session:
        member_id = member.register_member(session, **fields)
    print(f"Member registered with ID {member_id}.")
    member_menu(member_id, f"{fields['first_name'].strip()} {fields['last_name'].strip()}")


def show_profile(member_id):
    with SessionLocal() as session:
        profile = member.get_profile(session, member_id)
        print(f"{name(profile)} | {profile.email} | Born {profile.birth_date}")
        show_records([(goal.goal_id, goal_description(goal)) for goal in profile.fitness_goals])


def update_profile(member_id):
    fields = profile_fields()
    with SessionLocal.begin() as session:
        member.update_profile(session, member_id, **fields)
    print("Profile updated.")


def goal_description(goal):
    return f"{goal.goal_type}: {goal.target_value} ({goal.status})"


def save_goal(member_id, *, edit=False):
    goal_id = None
    if edit:
        with SessionLocal() as session:
            goals = member.get_profile(session, member_id).fitness_goals
            records = [(goal.goal_id, goal_description(goal)) for goal in goals]
        goal_id, _ = choose_record(records, "Goal")

    goal_type = prompt("Goal type: ")
    target = prompt("Target value (units optional): ")
    status = prompt("Status (active, completed, cancelled): ").strip().lower()
    if status not in {"active", "completed", "cancelled"}:
        raise ValueError("Choose active, completed, or cancelled.")
    with SessionLocal.begin() as session:
        goal_id = member.save_fitness_goal(
            session, member_id, goal_type=goal_type, target_value=target,
            status=status, goal_id=goal_id,
        )
    print(f"Fitness goal {goal_id} saved.")


def record_reading(member_id):
    weight = Decimal(prompt("Weight (kg): ").strip())
    height = Decimal(prompt("Height (cm): ").strip())
    heart_rate = int(prompt("Heart rate (bpm): ").strip())
    measured_at = timestamp("Measurement time")
    with SessionLocal.begin() as session:
        member.record_health_metric(
            session, member_id, weight=weight, height=height,
            heart_rate=heart_rate, metric_date=measured_at,
        )
    print("Health reading recorded.")


def show_health_history(member_id):
    with SessionLocal() as session:
        history = member.get_health_history(session, member_id)
        show_records([
            (metric.metric_id, f"{metric.metric_date} | {metric.weight} kg | "
             f"{metric.height} cm | {metric.heart_rate} bpm")
            for metric in history
        ])


def booking_description(booking):
    return (
        f"{booking.start_time:%Y-%m-%d %H:%M} to {booking.end_time:%Y-%m-%d %H:%M}"
        f" | {booking.room.room_name}"
    )


def private_sessions(member_id, *, scheduled_only=False):
    query = (
        select(PrivateSession)
        .join(PrivateSession.room_booking)
        .where(PrivateSession.member_id == member_id)
        .order_by(RoomBooking.start_time, PrivateSession.session_id)
    )
    if scheduled_only:
        query = query.where(
            PrivateSession.status == scheduling.SCHEDULED,
            RoomBooking.status == scheduling.SCHEDULED,
        )
    with SessionLocal() as session:
        return [
            (item.session_id, f"{name(item.trainer)} | {booking_description(item.room_booking)}"
             f" | {item.status}")
            for item in session.scalars(query)
        ]


def choose_trainer():
    print("\nTrainers")
    trainer_id, _ = choose_person(Trainer, Trainer.trainer_id, "Trainer")
    return trainer_id


def scheduling_fields():
    trainer_id = choose_trainer()
    with SessionLocal() as session:
        rooms = session.scalars(select(Room).order_by(Room.room_name, Room.room_id))
        records = [(room.room_id, f"{room.room_name} (capacity {room.room_capacity})") for room in rooms]
    print("\nRooms")
    room_id, _ = choose_record(records, "Room")
    return {
        "trainer_id": trainer_id, "room_id": room_id,
        "start": timestamp("Start"), "end": timestamp("End"),
    }


def save_private_session(member_id, *, edit=False):
    session_id = None
    if edit:
        # Allow member to select a previously scheduled session to reschedule
        session_id, _ = choose_record(
            private_sessions(member_id, scheduled_only=True), "Session"
        )

    # Allow member to select a trainer for PT session
    trainer_id = choose_trainer()

    with SessionLocal() as session:
        # Show the available private session slots for this member and trainer, excluding the existing session if rescheduling
        slots = scheduling.list_private_session_slots(
            session, member_id=member_id, trainer_id=trainer_id,
            session_id=session_id,
        )
        records = [
            (slot.booking_id, booking_description(slot))
            for slot in slots
        ]

    if not records:
        print("There are no open slots for this trainer that fit your schedule.")
        return

    print("\nAvailable PT slots")
    booking_id, _ = choose_record(records, "Slot")

    if edit:
        session_id = member.reschedule_private_session(
            member_id=member_id, session_id=session_id,
            trainer_id=trainer_id, booking_id=booking_id,
        )
    else:
        session_id = member.book_private_session(
            member_id=member_id, trainer_id=trainer_id, booking_id=booking_id,
        )

    print(f"Private session {session_id} saved.")


def cancel_private_session(member_id):
    session_id, _ = choose_record(private_sessions(member_id, scheduled_only=True), "Session")
    member.cancel_private_session(member_id=member_id, session_id=session_id)
    print("Private session cancelled.")


def join_class(member_id):
    with SessionLocal() as session:
        records = [
            (item.class_id, f"{item.class_name} | {booking_description(item.room_booking)}")
            for item in member.list_available_classes(session, member_id)
        ]
    class_id, _ = choose_record(records, "Class")
    member.register_for_class(member_id=member_id, class_id=class_id)
    print("Class registration saved.")


def member_menu(member_id, display_name):
    menu(f"Member menu | {display_name}", [
        ("My profile", lambda: menu("My profile", [
            ("View profile and goals", lambda: show_profile(member_id)),
            ("Update personal details", lambda: update_profile(member_id)),
            ("Add a fitness goal", lambda: save_goal(member_id)),
            ("Update a fitness goal", lambda: save_goal(member_id, edit=True)),
        ])),
        ("Health history", lambda: menu("Health history", [
            ("Record a health reading", lambda: record_reading(member_id)),
            ("View readings in date order", lambda: show_health_history(member_id)),
        ])),
        ("Personal training", lambda: menu("Personal training", [
            ("View my private sessions", lambda: show_records(private_sessions(member_id))),
            ("Book a session", lambda: save_private_session(member_id)),
            ("Reschedule a session", lambda: save_private_session(member_id, edit=True)),
            ("Cancel a session", lambda: cancel_private_session(member_id)),
        ])),
        ("Group classes", lambda: menu("Group classes", [
            ("View available classes and register", lambda: join_class(member_id)),
        ])),
    ], back="Back to main menu")


def availability(trainer_id):
    with SessionLocal() as session:
        periods = session.scalars(select(TrainerAvailability).where(
            TrainerAvailability.trainer_id == trainer_id
        ).order_by(TrainerAvailability.start_time, TrainerAvailability.trainer_availability_id))
        return [
            (period.trainer_availability_id, f"{period.start_time} to {period.end_time}")
            for period in periods
        ]


def save_availability(trainer_id, *, edit=False):
    period_id = None
    if edit:
        period_id, _ = choose_record(availability(trainer_id), "Availability")
    start = timestamp("Start")
    end = timestamp("End")
    with SessionLocal.begin() as session:
        trainer.set_availability(
            session, trainer_id, start_time=start, end_time=end, availability_id=period_id
        )
    print("Availability saved.")


def show_schedule(trainer_id):
    with SessionLocal() as session:
        schedule = trainer.get_schedule(session, trainer_id)
    show_records([
        (item.activity_id, f"{item.activity_name} | {item.start_time} to {item.end_time}"
         f" | {item.room_name} | {item.status} (booking: {item.booking_status})")
        for item in schedule
    ])


def find_assigned_member(trainer_id):
    search = prompt("Member name: ")
    with SessionLocal() as session:
        matches = trainer.lookup_members(session, trainer_id, search)
    if not matches:
        print("No assigned members matched.")
    for result in matches:
        print(f"{result['first_name']} {result['last_name']} | {result['email']}"
              f" | Born {result['birth_date']}")
        goals = ", ".join(goal_description(goal) for goal in result["active_goals"])
        print(f"Active goals: {goals or 'None'}")
        if result["metric_date"] is None:
            print("Latest health reading: None")
        else:
            print(f"Latest health reading: {result['metric_date']} | {result['weight']} kg"
                  f" | {result['height']} cm | {result['heart_rate']} bpm")


def trainer_menu(trainer_id, display_name):
    menu(f"Trainer menu | {display_name}", [
        ("Manage my availability", lambda: menu("Manage my availability", [
            ("View my availability", lambda: show_records(availability(trainer_id))),
            ("Add a time slot", lambda: save_availability(trainer_id)),
            ("Update a time slot", lambda: save_availability(trainer_id, edit=True)),
        ])),
        ("View my schedule", lambda: show_schedule(trainer_id)),
        ("Look up an assigned member", lambda: find_assigned_member(trainer_id)),
    ], back="Back to main menu")


def group_classes(*, scheduled_only=False):
    query = (
        select(GroupClass)
        .join(GroupClass.room_booking)
        .order_by(RoomBooking.start_time, GroupClass.class_id)
    )
    if scheduled_only:
        query = query.where(
            GroupClass.status == scheduling.SCHEDULED,
            RoomBooking.status == scheduling.SCHEDULED,
        )
    with SessionLocal() as session:
        return [
            (item.class_id, f"{item.class_name} | {booking_description(item.room_booking)}"
             f" | {len(item.members)}/{item.class_capacity} registered | {item.status}")
            for item in session.scalars(query)
        ]


def save_group_class(staff_id, *, edit=False):
    class_id = None
    if edit:
        class_id, _ = choose_record(group_classes(scheduled_only=True), "Class")
    class_name = prompt("Class name: ").strip()
    if not class_name or len(class_name) > 100:
        raise ValueError("Class name must contain 1 to 100 characters.")
    capacity = int(prompt("Class capacity: ").strip())
    class_id = scheduling.save_group_class(
        staff_id=staff_id, class_id=class_id, class_name=class_name,
        class_capacity=capacity, **scheduling_fields()
    )
    print(f"Group class {class_id} saved.")


def cancel_group_class():
    class_id, _ = choose_record(group_classes(scheduled_only=True), "Class")
    scheduling.cancel_group_class(class_id=class_id)
    print("Group class cancelled.")

def open_private_session_slot(staff_id):
    with SessionLocal() as session:
        rooms = session.scalars(
            select(Room).order_by(Room.room_name, Room.room_id)
        )
        records = [(room.room_id, room.room_name) for room in rooms]

    room_id, _ = choose_record(records, "Room")
    booking_id = scheduling.create_private_session_slot(
        staff_id=staff_id,
        room_id=room_id,
        start=timestamp("Start"),
        end=timestamp("End"),
    )
    print(f"Private-session slot {booking_id} opened.")

def admin_menu(staff_id, display_name):
    menu(f"Admin menu | {display_name}", [
        ("Manage room bookings", lambda: menu("Manage room bookings", [
            ("Open a private-session slot", lambda: open_private_session_slot(staff_id)),
        ])),
        ("Manage group classes", lambda: menu("Manage group classes", [
            ("View classes", lambda: show_records(group_classes())),
            ("Create a class", lambda: save_group_class(staff_id)),
            ("Update a class", lambda: save_group_class(staff_id, edit=True)),
            ("Cancel a class", cancel_group_class),
        ])),
    ], back="Back to main menu")


def main():
    try:
        menu("Health and Fitness Club", [
            ("Register as a new member", register),
            ("Continue as a member", lambda: member_menu(
                *find_account_by_email(Member, Member.member_id, "Member")
            )),
            ("Continue as a trainer", lambda: trainer_menu(
                *find_account_by_email(Trainer, Trainer.trainer_id, "Trainer")
            )),
            ("Continue as an admin", lambda: admin_menu(
                *find_account_by_email(AdministrativeStaff, AdministrativeStaff.staff_id, "Staff")
            )),
        ], back="Exit")
    except (EOFError, KeyboardInterrupt):
        print()


if __name__ == "__main__":
    main()
