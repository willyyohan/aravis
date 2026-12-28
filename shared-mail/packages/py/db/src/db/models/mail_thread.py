import uuid
from datetime import datetime

from sqlalchemy import Column, DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel

from ._time import utcnow


class MailThread(SQLModel, table=True):
    __tablename__ = "mail_threads"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "gmail_thread_id", name="uq_mail_threads_owner_gmail"
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: str = Field(index=True)
    account_email: str = Field(index=True)
    gmail_thread_id: str
    subject: str = ""
    snippet: str = ""
    status: str = Field(default="new", index=True)
    assigned_to: str | None = Field(default=None, index=True)
    last_message_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    created_at: datetime = Field(
        default_factory=utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
