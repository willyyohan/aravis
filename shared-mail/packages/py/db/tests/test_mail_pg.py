import os
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from db import dispose_engine, get_session_maker
from db.mail import (
    GmailMessageInput,
    GmailThreadInput,
    add_note,
    get_thread_bundle,
    list_members,
    list_threads,
    record_event,
    save_gmail_thread,
    update_thread,
    upsert_member,
)
from db.models.mail_event import MailEvent
from db.models.mail_member import MailMember
from db.models.mail_message import MailMessage
from db.models.mail_note import MailNote
from db.models.mail_thread import MailThread
from sqlalchemy import delete, func, select

pytestmark = pytest.mark.skipif(
    not os.getenv("RUN_PG_CONTRACT"), reason="RUN_PG_CONTRACT is not set"
)


@pytest.fixture(autouse=True)
async def reset_engine() -> AsyncIterator[None]:
    await dispose_engine()
    yield
    await dispose_engine()


def thread_input(suffix: str, snippet: str) -> GmailThreadInput:
    return GmailThreadInput(
        id=f"gmail-thread-{suffix}",
        messages=[
            GmailMessageInput(
                id=f"gmail-message-{suffix}",
                subject=f"Sujet {suffix}",
                sender="client@example.com",
                to_recipients=["team@example.com"],
                cc_recipients=[],
                date=datetime.now(UTC),
                snippet=snippet,
                plaintext_body="Bonjour",
                attachments=[],
            )
        ],
    )


async def test_sync_is_idempotent_and_preserves_tracking() -> None:
    suffix = uuid.uuid4().hex
    owner_id = f"owner-{suffix}"
    thread_id = None
    async with get_session_maker()() as session:
        try:
            await save_gmail_thread(
                session,
                owner_id=owner_id,
                account_email="team@example.com",
                data=thread_input(suffix, "Premier"),
            )
            await save_gmail_thread(
                session,
                owner_id=owner_id,
                account_email="team@example.com",
                data=thread_input(suffix, "Premier"),
            )
            thread_id = await session.scalar(
                select(MailThread.id).where(MailThread.owner_id == owner_id)
            )
            assert thread_id is not None
            await update_thread(
                session,
                thread_id=thread_id,
                actor_id="user-1",
                actor_email="user@example.com",
                status="in_progress",
                assigned_to="agent@example.com",
                assign=True,
            )
            await save_gmail_thread(
                session,
                owner_id=owner_id,
                account_email="team@example.com",
                data=thread_input(suffix, "Mis à jour"),
            )
            thread_count = await session.scalar(
                select(func.count())
                .select_from(MailThread)
                .where(MailThread.owner_id == owner_id)
            )
            message_count = await session.scalar(
                select(func.count())
                .select_from(MailMessage)
                .where(MailMessage.owner_id == owner_id)
            )
            assert thread_count == 1
            assert message_count == 1
            bundle = await get_thread_bundle(session, thread_id)
            assert bundle is not None
            thread, _, _, _ = bundle
            assert thread.status == "in_progress"
            assert thread.assigned_to == "agent@example.com"
            assert thread.snippet == "Mis à jour"
            await add_note(
                session,
                thread_id=thread_id,
                author_id="user-1",
                author_email="user@example.com",
                body="À vérifier",
            )
            event_id = uuid.uuid4()
            for _ in range(2):
                await record_event(
                    session,
                    event_id=event_id,
                    thread_id=thread_id,
                    actor_id="user-1",
                    actor_email="user@example.com",
                    action="email_sent",
                    detail={"gmail_message_id": "sent-1"},
                )
            bundle = await get_thread_bundle(session, thread_id)
            assert bundle is not None
            _, _, notes, events = bundle
            assert len(notes) == 1
            assert [event.action for event in events].count("email_sent") == 1
            threads, total = await list_threads(
                session,
                query=suffix,
                status="in_progress",
                assigned_to="agent@example.com",
                limit=50,
                offset=0,
            )
            assert total == 1
            assert threads[0].id == thread_id
        finally:
            await session.rollback()
            if thread_id is not None:
                for model in (MailEvent, MailNote, MailMessage):
                    await session.execute(
                        delete(model).where(model.thread_id == thread_id)
                    )
                await session.execute(
                    delete(MailThread).where(MailThread.id == thread_id)
                )
                await session.commit()


async def test_member_upsert_updates_the_display_name() -> None:
    member_id = f"member-{uuid.uuid4().hex}"
    async with get_session_maker()() as session:
        try:
            await upsert_member(
                session,
                member_id=member_id,
                email="member@example.com",
                display_name="Avant",
            )
            await upsert_member(
                session,
                member_id=member_id,
                email="member@example.com",
                display_name="Après",
            )
            members = await list_members(session)
            member = next(member for member in members if member.id == member_id)
            assert member.display_name == "Après"
        finally:
            await session.rollback()
            await session.execute(delete(MailMember).where(MailMember.id == member_id))
            await session.commit()
