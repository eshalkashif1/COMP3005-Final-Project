from sqlalchemy import column, table
from sqlalchemy.engine import Connection


# A queryable view reference kept separate from the ORM table metadata.
trainer_schedule = table(
    "trainer_schedule",
    column("trainer_id"),
    column("activity_type"),
    column("activity_id"),
    column("activity_name"),
    column("status"),
    column("booking_status"),
    column("start_time"),
    column("end_time"),
    column("room_name"),
)


def install_trainer_schedule(connection: Connection) -> None:
    connection.exec_driver_sql("""
        CREATE OR REPLACE VIEW trainer_schedule AS
        SELECT
            session."TrainerID" AS trainer_id,
            'private_session' AS activity_type,
            session."SessionID" AS activity_id,
            'Private session' AS activity_name,
            session."Status" AS status,
            booking."Status" AS booking_status,
            booking."StartTime" AS start_time,
            booking."EndTime" AS end_time,
            room."RoomName" AS room_name
        FROM "PrivateSession" AS session
        JOIN "RoomBooking" AS booking ON booking."BookingID" = session."BookingID"
        JOIN "Room" AS room ON room."RoomID" = booking."RoomID"

        UNION ALL

        SELECT
            class."TrainerID",
            'group_class',
            class."ClassID",
            class."ClassName",
            class."Status",
            booking."Status",
            booking."StartTime",
            booking."EndTime",
            room."RoomName"
        FROM "GroupClass" AS class
        JOIN "RoomBooking" AS booking ON booking."BookingID" = class."BookingID"
        JOIN "Room" AS room ON room."RoomID" = booking."RoomID"
    """)
