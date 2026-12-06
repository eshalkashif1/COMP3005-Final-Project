import os
from contextlib import nullcontext
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection
from sqlalchemy.orm import sessionmaker

from app.booking_constraints import (
    install_booking_exclusivity,
    install_booking_status_consistency,
)
from app.trainer_schedule import install_trainer_schedule

# Import model modules so their tables are registered with Base.
from models import (
    AdministrativeStaff,
    ClassRegistration,
    FitnessGoal,
    GroupClass,
    HealthMetric,
    Member,
    PrivateSession,
    Room,
    RoomBooking,
    Trainer,
    TrainerAvailability,
)
from models.Base import Base

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

database_url = os.getenv("DATABASE_URL")
if not database_url:
    raise RuntimeError("Set DATABASE_URL in your environment or local .env file.")

engine = create_engine(database_url)
SessionLocal = sessionmaker(bind=engine)


def init_db(connection: Connection | None = None) -> None:
    # Create missing tables and preserve existing tables and data.
    with (engine.begin() if connection is None else nullcontext(connection)) as connection:
        Base.metadata.create_all(connection)

        # Install booking triggers
        install_booking_exclusivity(connection)
        install_booking_status_consistency(connection)
        install_trainer_schedule(connection)


if __name__ == "__main__":
    init_db()
