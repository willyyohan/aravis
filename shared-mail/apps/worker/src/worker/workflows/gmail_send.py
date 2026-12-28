import uuid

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
    from db.mail import GmailThreadInput, record_event


class GmailSendInput(BaseModel):
    event_id: uuid.UUID
    thread_id: uuid.UUID
    owner_id: str = Field(min_length=1)
    account_email: str = ""
    actor_id: str = Field(min_length=1)
    actor_email: str | None = None
    gmail_thread_id: str = Field(min_length=1)
    reply_to_message_id: str = Field(min_length=1)
    to: list[str] = Field(min_length=1)
    cc: list[str] = Field(default_factory=list)
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)


class GmailSendResult(BaseModel):
    gmail_message_id: str
    gmail_thread_id: str


def validate_reply_thread(thread: GmailThreadInput, reply_to_message_id: str) -> None:
    if not any(message.id == reply_to_message_id for message in thread.messages):
        raise ValueError(
            "Le message auquel répondre n’est pas accessible dans ce compte Gmail"
        )


@workflows.activity(name="gmail-send-reply", retry_policy_max_attempts=1)
async def send_reply(
    input: GmailSendInput,
    client: ConnectorClient = Depends(gmail),
) -> GmailSendResult:
    original = await client.call_tool(
        tool_name="get_thread",
        arguments={"threadId": input.gmail_thread_id, "messageFormat": "MINIMAL"},
    )
    thread = GmailThreadInput.model_validate(tool_data(original))
    validate_reply_thread(thread, input.reply_to_message_id)
    sent = await client.call_tool(
        tool_name="send_email",
        arguments={
            "to": input.to,
            "cc": input.cc,
            "subject": input.subject,
            "body": input.body,
            "replyToMessageId": input.reply_to_message_id,
        },
    )
    data = tool_data(sent)
    message_id = data.get("id")
    thread_id = data.get("threadId")
    if not isinstance(message_id, str) or not isinstance(thread_id, str):
        raise TypeError("Gmail n’a pas confirmé l’envoi")
    return GmailSendResult(gmail_message_id=message_id, gmail_thread_id=thread_id)


@workflows.activity(name="gmail-send-record-event", retry_policy_max_attempts=3)
async def record_sent_event(input: GmailSendInput, result: GmailSendResult) -> None:
    async with get_session_maker()() as session:
        await record_event(
            session,
            event_id=input.event_id,
            thread_id=input.thread_id,
            actor_id=input.actor_id,
            actor_email=input.actor_email,
            action="email_sent",
            detail={
                "gmail_message_id": result.gmail_message_id,
                "gmail_thread_id": result.gmail_thread_id,
                "to": input.to,
                "cc": input.cc,
            },
        )


@workflows.workflow.define(name="gmail-send", on_behalf_of=True)
@uses_connectors(gmail)
class GmailSendWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: GmailSendInput) -> GmailSendResult:
        result = await send_reply(input)
        await record_sent_event(input, result)
        return result
