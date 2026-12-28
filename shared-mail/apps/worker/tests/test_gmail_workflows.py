import asyncio
import uuid
from datetime import timedelta
from typing import Any

import mistralai.workflows as workflows
import pytest
from db.mail import GmailMessageInput, GmailThreadInput
from mistralai.workflows.testing import create_test_worker
from worker.gmail import tool_data
from worker.workflows import gmail_send, gmail_sync


def message(message_id: str) -> GmailMessageInput:
    return GmailMessageInput(
        id=message_id, subject="Sujet", sender="client@example.com"
    )


def send_input() -> gmail_send.GmailSendInput:
    return gmail_send.GmailSendInput(
        event_id=uuid.uuid4(),
        thread_id=uuid.uuid4(),
        owner_id="owner-1",
        account_email="team@example.com",
        actor_id="user-1",
        actor_email="user@example.com",
        gmail_thread_id="gmail-thread-1",
        reply_to_message_id="gmail-message-1",
        to=["client@example.com"],
        cc=[],
        subject="Re: Sujet",
        body="Bonjour",
    )


def test_tool_data_reads_the_mcp_text_payload() -> None:
    result = {"content": [{"type": "text", "text": '{"threads": []}'}]}
    assert tool_data(result) == {"threads": []}


async def test_sync_workflow_imports_each_valid_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved = []

    async def fake_search(query: str, max_threads: int):
        assert query == "in:inbox"
        assert max_threads == 3
        return {"threads": [{"id": "thread-1"}, {"id": None}, {"id": "thread-2"}]}

    async def fake_get(thread_id: str) -> GmailThreadInput:
        return GmailThreadInput(
            id=thread_id, messages=[message(f"message-{thread_id}")]
        )

    async def fake_save(
        owner_id: str, account_email: str, data: GmailThreadInput
    ) -> None:
        saved.append((owner_id, account_email, data.id))

    monkeypatch.setattr(gmail_sync, "search_threads", fake_search)
    monkeypatch.setattr(gmail_sync, "get_thread", fake_get)
    monkeypatch.setattr(gmail_sync, "save_thread", fake_save)
    result = await gmail_sync.GmailSyncWorkflow().run(
        gmail_sync.GmailSyncInput(
            owner_id="owner-1", account_email="team@example.com", max_threads=3
        )
    )
    assert result == {"threads": 2, "messages": 2}
    assert saved == [
        ("owner-1", "team@example.com", "thread-1"),
        ("owner-1", "team@example.com", "thread-2"),
    ]


async def test_send_workflow_records_only_after_the_send(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    input = send_input()
    result = gmail_send.GmailSendResult(
        gmail_message_id="sent-1", gmail_thread_id="gmail-thread-1"
    )

    async def fake_send(value: gmail_send.GmailSendInput):
        calls.append("send")
        return result

    async def fake_record(
        value: gmail_send.GmailSendInput, sent: gmail_send.GmailSendResult
    ) -> None:
        calls.append("record")

    monkeypatch.setattr(gmail_send, "send_reply", fake_send)
    monkeypatch.setattr(gmail_send, "record_sent_event", fake_record)
    assert await gmail_send.GmailSendWorkflow().run(input) == result.model_dump()
    assert calls == ["send", "record"]


def test_reply_access_refuses_a_message_outside_the_accessible_thread() -> None:
    thread = GmailThreadInput(
        id="gmail-thread-1", messages=[message("gmail-message-1")]
    )
    gmail_send.validate_reply_thread(thread, "gmail-message-1")
    with pytest.raises(ValueError, match="pas accessible"):
        gmail_send.validate_reply_thread(thread, "another-message")


async def test_sync_workflow_runs_on_the_test_worker(temporal_env) -> None:
    @workflows.activity(name="gmail-sync-search")
    async def fake_search(query: str, max_threads: int) -> dict[str, Any]:
        return {"threads": [{"id": "thread-1"}]}

    @workflows.activity(name="gmail-sync-get-thread")
    async def fake_get(thread_id: str) -> GmailThreadInput:
        return GmailThreadInput(id=thread_id, messages=[message("message-1")])

    @workflows.activity(name="gmail-sync-save-thread")
    async def fake_save(
        owner_id: str, account_email: str, data: GmailThreadInput
    ) -> None:
        return None

    async with create_test_worker(
        temporal_env,
        workflows=[gmail_sync.GmailSyncWorkflow],
        activities=[fake_search, fake_get, fake_save],
    ):
        handle = await temporal_env.client.start_workflow(
            "gmail-sync",
            {
                "owner_id": "owner-1",
                "account_email": "team@example.com",
                "query": "in:inbox",
                "max_threads": 1,
            },
            id=f"test-sync-{uuid.uuid4()}",
            task_queue="test-task-queue",
            execution_timeout=timedelta(seconds=10),
        )
        result = await asyncio.wait_for(handle.result(), timeout=15)
    assert result == {"threads": 1, "messages": 1}


async def test_send_workflow_runs_on_the_test_worker(temporal_env) -> None:
    @workflows.activity(name="gmail-send-reply")
    async def fake_send(input: gmail_send.GmailSendInput) -> gmail_send.GmailSendResult:
        return gmail_send.GmailSendResult(
            gmail_message_id="sent-1", gmail_thread_id=input.gmail_thread_id
        )

    @workflows.activity(name="gmail-send-record-event")
    async def fake_record(
        input: gmail_send.GmailSendInput, result: gmail_send.GmailSendResult
    ) -> None:
        return None

    input = send_input()
    async with create_test_worker(
        temporal_env,
        workflows=[gmail_send.GmailSendWorkflow],
        activities=[fake_send, fake_record],
    ):
        handle = await temporal_env.client.start_workflow(
            "gmail-send",
            input.model_dump(mode="json"),
            id=f"test-send-{uuid.uuid4()}",
            task_queue="test-task-queue",
            execution_timeout=timedelta(seconds=10),
        )
        result = await asyncio.wait_for(handle.result(), timeout=15)
    assert result == {
        "gmail_message_id": "sent-1",
        "gmail_thread_id": input.gmail_thread_id,
    }
