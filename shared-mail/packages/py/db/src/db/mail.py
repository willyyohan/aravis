import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from . import metadata
from .models._time import utcnow
from .models.mail_event import MailEvent
from .models.mail_member import MailMember
from .models.mail_message import MailMessage
from .models.mail_note import MailNote
from .models.mail_thread import MailThread


class GmailMessageInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    subject: str | None = None
    sender: str | None = None
    to_recipients: list[str] = Field(
        default_factory=list, validation_alias="toRecipients"
    )
    cc_recipients: list[str] = Field(
        default_factory=list, validation_alias="ccRecipients"
    )
    date: datetime | None = None
    snippet: str | None = None
    plaintext_body: str | None = Field(default=None, validation_alias="plaintextBody")
    attachments: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("to_recipients", "cc_recipients", "attachments", mode="before")
    @classmethod
    def empty_list(cls, value: Any) -> Any:
        return [] if value is None else value

    @field_validator("date")
    @classmethod
    def normalize_date(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class GmailThreadInput(BaseModel):
    id: str
    messages: list[GmailMessageInput] = Field(default_factory=list)

    @field_validator("messages", mode="before")
    @classmethod
    def empty_messages(cls, value: Any) -> Any:
        return [] if value is None else value


async def save_gmail_thread(
    session: AsyncSession,
    *,
    owner_id: str,
    account_email: str,
    data: GmailThreadInput,
) -> None:
    now = utcnow()
    dates = [message.date for message in data.messages if message.date is not None]
    last_message_at = max(dates) if dates else None
    subject = next(
        (message.subject for message in reversed(data.messages) if message.subject), ""
    )
    snippet = next(
        (message.snippet for message in reversed(data.messages) if message.snippet), ""
    )
    update_values: dict[str, Any] = {"account_email": account_email, "updated_at": now}
    if subject:
        update_values["subject"] = subject
    if snippet:
        update_values["snippet"] = snippet
    if last_message_at is not None:
        update_values["last_message_at"] = last_message_at
    statement = (
        pg_insert(MailThread)
        .values(
            owner_id=owner_id,
            account_email=account_email,
            gmail_thread_id=data.id,
            subject=subject,
            snippet=snippet,
            last_message_at=last_message_at,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            constraint="uq_mail_threads_owner_gmail", set_=update_values
        )
        .returning(metadata.tables["mail_threads"].c.id)
    )
    thread_id = (await session.execute(statement)).scalar_one()
    for message in data.messages:
        message_statement = (
            pg_insert(MailMessage)
            .values(
                thread_id=thread_id,
                owner_id=owner_id,
                gmail_message_id=message.id,
                sender=message.sender,
                subject=message.subject or "",
                to_recipients=message.to_recipients,
                cc_recipients=message.cc_recipients,
                message_date=message.date,
                snippet=message.snippet or "",
                plaintext_body=message.plaintext_body,
                attachments=message.attachments,
                created_at=now,
            )
            .on_conflict_do_update(
                constraint="uq_mail_messages_owner_gmail",
                set_={
                    "thread_id": thread_id,
                    "sender": message.sender,
                    "subject": message.subject or "",
                    "to_recipients": message.to_recipients,
                    "cc_recipients": message.cc_recipients,
                    "message_date": message.date,
                    "snippet": message.snippet or "",
                    "plaintext_body": message.plaintext_body,
                    "attachments": message.attachments,
                },
            )
        )
        await session.execute(message_statement)
    await session.commit()


async def list_threads(
    session: AsyncSession,
    *,
    query: str | None,
    status: str | None,
    assigned_to: str | None,
    limit: int,
    offset: int,
) -> tuple[list[MailThread], int]:
    thread_columns = metadata.tables["mail_threads"].c
    message_columns = metadata.tables["mail_messages"].c
    filters: list[ColumnElement[bool]] = []
    if query:
        pattern = f"%{query}%"
        message_match = exists().where(
            message_columns.thread_id == thread_columns.id,
            or_(
                message_columns.sender.ilike(pattern),
                message_columns.subject.ilike(pattern),
            ),
        )
        filters.append(
            or_(
                thread_columns.subject.ilike(pattern),
                thread_columns.snippet.ilike(pattern),
                message_match,
            )
        )
    if status:
        filters.append(thread_columns.status == status)
    if assigned_to:
        filters.append(thread_columns.assigned_to == assigned_to)
    total = await session.scalar(
        select(func.count()).select_from(MailThread).where(*filters)
    )
    result = await session.execute(
        select(MailThread)
        .where(*filters)
        .order_by(
            thread_columns.last_message_at.desc().nullslast(),
            thread_columns.updated_at.desc(),
        )
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all()), total or 0


async def get_thread_bundle(
    session: AsyncSession,
    thread_id: uuid.UUID,
) -> tuple[MailThread, list[MailMessage], list[MailNote], list[MailEvent]] | None:
    thread = await session.get(MailThread, thread_id)
    if thread is None:
        return None
    message_columns = metadata.tables["mail_messages"].c
    note_columns = metadata.tables["mail_notes"].c
    event_columns = metadata.tables["mail_events"].c
    messages = list(
        (
            await session.execute(
                select(MailMessage)
                .where(message_columns.thread_id == thread_id)
                .order_by(message_columns.message_date)
            )
        )
        .scalars()
        .all()
    )
    notes = list(
        (
            await session.execute(
                select(MailNote)
                .where(note_columns.thread_id == thread_id)
                .order_by(note_columns.created_at)
            )
        )
        .scalars()
        .all()
    )
    events = list(
        (
            await session.execute(
                select(MailEvent)
                .where(event_columns.thread_id == thread_id)
                .order_by(event_columns.created_at)
            )
        )
        .scalars()
        .all()
    )
    return thread, messages, notes, events


async def update_thread(
    session: AsyncSession,
    *,
    thread_id: uuid.UUID,
    actor_id: str,
    actor_email: str | None,
    status: str | None,
    assigned_to: str | None,
    assign: bool,
) -> MailThread | None:
    thread = await session.get(MailThread, thread_id)
    if thread is None:
        return None
    if status is not None:
        thread.status = status
    if assign:
        thread.assigned_to = assigned_to
    thread.updated_at = utcnow()
    session.add(thread)
    session.add(
        MailEvent(
            thread_id=thread.id,
            actor_id=actor_id,
            actor_email=actor_email,
            action="thread_updated",
            detail={"status": thread.status, "assigned_to": thread.assigned_to},
        )
    )
    await session.commit()
    return thread


async def add_note(
    session: AsyncSession,
    *,
    thread_id: uuid.UUID,
    author_id: str,
    author_email: str | None,
    body: str,
) -> MailNote | None:
    if await session.get(MailThread, thread_id) is None:
        return None
    note = MailNote(
        thread_id=thread_id, author_id=author_id, author_email=author_email, body=body
    )
    session.add(note)
    await session.flush()
    session.add(
        MailEvent(
            thread_id=thread_id,
            actor_id=author_id,
            actor_email=author_email,
            action="note_added",
            detail={"note_id": str(note.id)},
        )
    )
    await session.commit()
    return note


async def record_event(
    session: AsyncSession,
    *,
    event_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor_id: str,
    actor_email: str | None,
    action: str,
    detail: dict[str, Any],
) -> None:
    statement = (
        pg_insert(MailEvent)
        .values(
            id=event_id,
            thread_id=thread_id,
            actor_id=actor_id,
            actor_email=actor_email,
            action=action,
            detail=detail,
            created_at=utcnow(),
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
    await session.execute(statement)
    await session.commit()


async def upsert_member(
    session: AsyncSession,
    *,
    member_id: str,
    email: str | None,
    display_name: str,
) -> None:
    statement = (
        pg_insert(MailMember)
        .values(
            id=member_id, email=email, display_name=display_name, last_seen_at=utcnow()
        )
        .on_conflict_do_update(
            index_elements=["id"],
            set_={
                "email": email,
                "display_name": display_name,
                "last_seen_at": utcnow(),
            },
        )
    )
    await session.execute(statement)
    await session.commit()


async def list_members(session: AsyncSession) -> list[MailMember]:
    result = await session.execute(
        select(MailMember).order_by(metadata.tables["mail_members"].c.display_name)
    )
    return list(result.scalars().all())
