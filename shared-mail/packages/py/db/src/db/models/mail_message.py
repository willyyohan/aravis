import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Column, DateTime, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from ._time import utcnow


class MailMessage(SQLModel, table=True):
    __tablename__ = "mail_messages"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "gmail_message_id", name="uq_mail_messages_owner_gmail"
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    thread_id: uuid.UUID = Field(foreign_key="mail_threads.id", index=True)
    owner_id: str = Field(index=True)
    gmail_message_id: str
    sender: str | None = None
    subject: str = ""
    to_recipients: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    cc_recipients: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    message_date: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    snippet: str = ""
    plaintext_body: str | None = Field(
        default=None, sa_column=Column(Text, nullable=True)
    )
    attachments: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    created_at: datetime = Field(
        default_factory=utcnow,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
