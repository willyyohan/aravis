import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class OutputModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class MemberOut(OutputModel):
    id: str
    email: str | None = None
    display_name: str
    last_seen_at: datetime | None = None


class MessageOut(OutputModel):
    id: uuid.UUID
    gmail_message_id: str
    sender: str | None = None
    subject: str
    to_recipients: list[str]
    cc_recipients: list[str]
    message_date: datetime | None = None
    snippet: str
    plaintext_body: str | None = None
    attachments: list[dict[str, Any]]


class NoteOut(OutputModel):
    id: uuid.UUID
    author_id: str
    author_email: str | None = None
    body: str
    created_at: datetime


class EventOut(OutputModel):
    id: uuid.UUID
    actor_id: str
    actor_email: str | None = None
    action: str
    detail: dict[str, Any]
    created_at: datetime


class ThreadOut(OutputModel):
    id: uuid.UUID
    owner_id: str
    account_email: str
    gmail_thread_id: str
    subject: str
    snippet: str
    status: Literal["new", "in_progress", "done"]
    assigned_to: str | None = None
    last_message_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ThreadDetailOut(ThreadOut):
    messages: list[MessageOut]
    notes: list[NoteOut]
    events: list[EventOut]


class ThreadListOut(BaseModel):
    items: list[ThreadOut]
    total: int
    limit: int
    offset: int


class SyncRequest(BaseModel):
    query: str = Field(default="in:inbox", min_length=1, max_length=200)
    max_threads: int = Field(default=50, ge=1, le=50)


class SyncOut(BaseModel):
    execution_id: str
    threads: int
    messages: int


class ThreadUpdateRequest(BaseModel):
    status: Literal["new", "in_progress", "done"] | None = None
    assigned_to: EmailStr | None = None

    @model_validator(mode="after")
    def require_change(self) -> "ThreadUpdateRequest":
        if self.status is None and "assigned_to" not in self.model_fields_set:
            raise ValueError("Indiquez un statut ou une assignation")
        return self


class NoteRequest(BaseModel):
    body: str = Field(min_length=1, max_length=20000)


class SendRequest(BaseModel):
    reply_to_message_id: str = Field(min_length=1)
    to: list[EmailStr] = Field(min_length=1)
    cc: list[EmailStr] = Field(default_factory=list)
    subject: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=50000)


class SendOut(BaseModel):
    execution_id: str
    gmail_message_id: str
    gmail_thread_id: str
