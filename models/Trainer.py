from typing import TYPE_CHECKING

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .Base import Base

if TYPE_CHECKING:
    from .GroupClass import GroupClass
    from .PrivateSession import PrivateSession
    from .TrainerAvailability import TrainerAvailability


class Trainer(Base):
    # Specify table name
    __tablename__ = "Trainer"

    # Define database columns
    trainer_id: Mapped[int] = mapped_column(
        "TrainerID", Integer, primary_key=True
    )

    email: Mapped[str] = mapped_column(
        "Email", String(100), nullable=False, unique=True
    )

    first_name: Mapped[str] = mapped_column(
        "FirstName", String(100), nullable=False
    )

    last_name: Mapped[str] = mapped_column(
        "LastName", String(100), nullable=False
    )

    # A trainer can conduct zero or many private sessions
    private_sessions: Mapped[list["PrivateSession"]] = relationship(
        "PrivateSession", back_populates="trainer"
    )

    # A trainer can teach zero or many group classes
    group_classes: Mapped[list["GroupClass"]] = relationship(
        "GroupClass", back_populates="trainer"
    )

    # A trainer can set zero or many availability periods
    availability_periods: Mapped[list["TrainerAvailability"]] = relationship(
        "TrainerAvailability", back_populates="trainer"
    )

    # A trainer can have zero or many group classes
    group_classes: Mapped[list["GroupClass"]] = relationship(
        "GroupClass", back_populates="trainer"
    )
