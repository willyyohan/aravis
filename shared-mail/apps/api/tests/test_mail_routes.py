import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from api.mail_auth import get_current_user, require_caller
from api.routers.api.v1 import threads as threads_module
from conftest import build_app
from db import dispose_engine, get_session_maker
from db.mail import GmailMessageInput, GmailThreadInput, save_gmail_thread
from db.models.mail_event import MailEvent
from db.models.mail_member import MailMember
from db.models.mail_message import MailMessage
from db.models.mail_note import MailNote
from db.models.mail_thread import MailThread
from httpx import ASGITransport, AsyncClient
from mistralai.client import models
from mistralai_capabilities.workflows.client import WorkflowRun
from sqlalchemy import delete, select
from utils.mistral import install_caller_credentials


@pytest.fixture(autouse=True)
async def reset_engine() -> AsyncIterator[None]:
    await dispose_engine()
    yield
    await dispose_engine()


@pytest.fixture
def identity() -> models.UserIdentity:
    return models.UserIdentity(
        id="user-1",
        email="user@example.com",
        first_name="Test",
        last_name="User",
    )


@pytest.fixture
async def client(identity: models.UserIdentity):
    app = build_app()
    app.dependency_overrides[require_caller] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: identity
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as value:
        yield value


@pytest.fixture
async def mail_thread():
    suffix = uuid.uuid4().hex
    owner_id = f"owner-{suffix}"
    data = GmailThreadInput(
        id=f"gmail-thread-{suffix}",
        messages=[
            GmailMessageInput(
                id=f"gmail-message-{suffix}",
                subject=f"Sujet {suffix}",
                sender="client@example.com",
                to_recipients=["team@example.com"],
                date=datetime.now(UTC),
                snippet="Bonjour",
                plaintext_body="Bonjour",
            )
        ],
    )
    async with get_session_maker()() as session:
        await save_gmail_thread(
            session, owner_id=owner_id, account_email="team@example.com", data=data
        )
        thread_id = await session.scalar(
            select(MailThread.id).where(MailThread.owner_id == owner_id)
        )
        assert thread_id is not None
        yield thread_id, data.id, data.messages[0].id
        await session.rollback()
        for model in (MailEvent, MailNote, MailMessage):
            await session.execute(delete(model).where(model.thread_id == thread_id))
        await session.execute(delete(MailThread).where(MailThread.id == thread_id))
        await session.commit()


async def test_routes_refuse_an_anonymous_caller() -> None:
    install_caller_credentials(None)
    app = build_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/threads")
    assert response.status_code == 401


async def test_tracking_notes_and_detail(
    client: AsyncClient, mail_thread: tuple
) -> None:
    thread_id, _, _ = mail_thread
    response = await client.patch(
        f"/api/v1/threads/{thread_id}",
        json={"status": "done", "assigned_to": "agent@example.com"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "done"
    assert response.json()["assigned_to"] == "agent@example.com"
    response = await client.post(
        f"/api/v1/threads/{thread_id}/notes", json={"body": "Note interne"}
    )
    assert response.status_code == 201
    response = await client.get(f"/api/v1/threads/{thread_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["notes"][0]["body"] == "Note interne"
    assert {event["action"] for event in data["events"]} == {
        "thread_updated",
        "note_added",
    }


async def test_sync_uses_the_authenticated_identity(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = []

    async def fake_start(
        workflow_class, workflow_input, *, wait_for_result, timeout_seconds
    ):
        captured.append(workflow_input)
        return WorkflowRun(
            execution_id="execution-1", result={"threads": 2, "messages": 3}
        )

    monkeypatch.setattr(threads_module, "start_workflow", fake_start)
    response = await client.post(
        "/api/v1/threads/sync", json={"query": "in:inbox", "max_threads": 50}
    )
    assert response.status_code == 200
    assert response.json() == {
        "execution_id": "execution-1",
        "threads": 2,
        "messages": 3,
    }
    assert captured[0].owner_id == "user-1"
    assert captured[0].account_email == "user@example.com"


async def test_send_checks_the_message_and_uses_the_authenticated_identity(
    client: AsyncClient,
    mail_thread: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread_id, _, message_id = mail_thread
    captured = []

    async def fake_start(
        workflow_class, workflow_input, *, wait_for_result, timeout_seconds
    ):
        captured.append(workflow_input)
        return WorkflowRun(
            execution_id="execution-2",
            result={"gmail_message_id": "sent-1", "gmail_thread_id": "gmail-thread-1"},
        )

    monkeypatch.setattr(threads_module, "start_workflow", fake_start)
    response = await client.post(
        f"/api/v1/threads/{thread_id}/send",
        json={
            "reply_to_message_id": message_id,
            "to": ["client@example.com"],
            "cc": [],
            "subject": "Re: Bonjour",
            "body": "Réponse",
        },
    )
    assert response.status_code == 200
    assert response.json()["gmail_message_id"] == "sent-1"
    assert captured[0].actor_id == "user-1"
    assert captured[0].reply_to_message_id == message_id


async def test_send_rejects_an_unknown_message(
    client: AsyncClient, mail_thread: tuple
) -> None:
    thread_id, _, _ = mail_thread
    response = await client.post(
        f"/api/v1/threads/{thread_id}/send",
        json={
            "reply_to_message_id": "unknown",
            "to": ["client@example.com"],
            "subject": "Re: Bonjour",
            "body": "Réponse",
        },
    )
    assert response.status_code == 404


async def test_me_updates_the_member_directory(client: AsyncClient) -> None:
    try:
        response = await client.get("/api/v1/me")
        assert response.status_code == 200
        assert response.json()["display_name"] == "Test User"
        response = await client.get("/api/v1/members")
        assert response.status_code == 200
        assert any(member["id"] == "user-1" for member in response.json())
    finally:
        async with get_session_maker()() as session:
            await session.execute(delete(MailMember).where(MailMember.id == "user-1"))
            await session.commit()
