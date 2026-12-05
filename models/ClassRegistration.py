from sqlalchemy import Column, ForeignKey, Integer, Table

from .Base import Base

# Define the association table for the many-to-many relationship between Member and GroupClass
class_registration = Table(
    "ClassRegistration",
    Base.metadata,
    Column(
        "MemberID",
        Integer,
        ForeignKey("Member.MemberID"),
        primary_key=True,
    ),
    Column(
        "ClassID",
        Integer,
        ForeignKey("GroupClass.ClassID"),
        primary_key=True,
    ),
)