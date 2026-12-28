from datetime import datetime

from sqlalchemy import Column, DateTime
from sqlmodel import Field, SQLModel

from ._time import utcnow


class MailMember(SQLModel, table=True):
    __tablename__ = "mail_members"

    id: str = Field(primary_key=True)
    email: str | None = Field(default=None, index=True)
    display_name: str
    last_seen_at: datetime = Field(
        default_factory=utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
