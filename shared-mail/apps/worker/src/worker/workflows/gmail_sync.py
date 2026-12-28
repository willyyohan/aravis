from typing import Any

import mistralai.workflows as workflows
from mistralai.workflows import Depends
from mistralai.workflows.plugins.mistralai.connectors import (
    ConnectorClient,
    uses_connectors,
)
from pydantic import BaseModel, Field

from worker.gmail import gmail, tool_data

with workflows.workflow.unsafe.imports_passed_through():
    from db import get_session_maker
    from db.mail import GmailThreadInput, save_gmail_thread


class GmailSyncInput(BaseModel):
    owner_id: str = Field(min_length=1)
    account_email: str = ""
    query: str = Field(default="in:inbox", min_length=1)
    max_threads: int = Field(default=50, ge=1, le=50)


class GmailSyncResult(BaseModel):
    threads: int
    messages: int


@workflows.activity(name="gmail-sync-search", retry_policy_max_attempts=3)
async def search_threads(
    query: str,
    max_threads: int,
    client: ConnectorClient = Depends(gmail),
) -> dict[str, Any]:
    result = await client.call_tool(
        tool_name="search_threads",
        arguments={"query": query, "pageSize": max_threads, "includeTrash": False},
    )
    return tool_data(result)


@workflows.activity(name="gmail-sync-get-thread", retry_policy_max_attempts=3)
async def get_thread(
    thread_id: str,
    client: ConnectorClient = Depends(gmail),
) -> GmailThreadInput:
    result = await client.call_tool(
        tool_name="get_thread",
        arguments={"threadId": thread_id, "messageFormat": "FULL_CONTENT"},
    )
    return GmailThreadInput.model_validate(tool_data(result))


@workflows.activity(name="gmail-sync-save-thread", retry_policy_max_attempts=3)
async def save_thread(
    owner_id: str, account_email: str, data: GmailThreadInput
) -> None:
    async with get_session_maker()() as session:
        await save_gmail_thread(
            session, owner_id=owner_id, account_email=account_email, data=data
        )


@workflows.workflow.define(name="gmail-sync", on_behalf_of=True)
@uses_connectors(gmail)
class GmailSyncWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: GmailSyncInput) -> GmailSyncResult:
        summary = await search_threads(input.query, input.max_threads)
        candidates = summary.get("threads") or []
        imported = 0
        message_count = 0
        for candidate in candidates[: input.max_threads]:
            if not isinstance(candidate, dict) or not isinstance(
                candidate.get("id"), str
            ):
                continue
            thread = await get_thread(candidate["id"])
            await save_thread(input.owner_id, input.account_email, thread)
            imported += 1
            message_count += len(thread.messages)
        return GmailSyncResult(threads=imported, messages=message_count)
