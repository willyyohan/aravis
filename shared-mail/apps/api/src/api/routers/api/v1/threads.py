import uuid
from typing import Annotated, Literal

from db import get_session_maker
from db.mail import add_note, get_thread_bundle, list_threads, update_thread
from fastapi import APIRouter, HTTPException, Path, Query
from mistralai.client.errors import MistralError
from mistralai_capabilities.workflows.client import start_workflow
from worker.workflows.gmail_send import (
    GmailSendInput,
    GmailSendResult,
    GmailSendWorkflow,
)
from worker.workflows.gmail_sync import (
    GmailSyncInput,
    GmailSyncResult,
    GmailSyncWorkflow,
)

from api.mail_auth import CurrentUser
from api.mail_schemas import (
    EventOut,
    MessageOut,
    NoteOut,
    NoteRequest,
    SendOut,
    SendRequest,
    SyncOut,
    SyncRequest,
    ThreadDetailOut,
    ThreadListOut,
    ThreadOut,
    ThreadUpdateRequest,
)

router = APIRouter()


@router.get("", operation_id="list_mail_threads")
async def get_threads(
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[Literal["new", "in_progress", "done"] | None, Query()] = None,
    assigned_to: Annotated[str | None, Query(max_length=320)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ThreadListOut:
    async with get_session_maker()() as session:
        threads, total = await list_threads(
            session,
            query=q,
            status=status,
            assigned_to=assigned_to,
            limit=limit,
            offset=offset,
        )
    return ThreadListOut(
        items=[ThreadOut.model_validate(thread) for thread in threads],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/sync", operation_id="sync_gmail_threads")
async def sync_threads(request: SyncRequest, user: CurrentUser) -> SyncOut:
    workflow_input = GmailSyncInput(
        owner_id=user.id,
        account_email=user.email or "",
        query=request.query,
        max_threads=request.max_threads,
    )
    try:
        run = await start_workflow(
            GmailSyncWorkflow, workflow_input, wait_for_result=True, timeout_seconds=300
        )
        result = GmailSyncResult.model_validate(run.result)
    except (MistralError, ValueError, TypeError) as error:
        raise HTTPException(
            status_code=502, detail="La synchronisation Gmail n’a pas abouti"
        ) from error
    return SyncOut(
        execution_id=run.execution_id, threads=result.threads, messages=result.messages
    )


@router.get("/{thread_id}", operation_id="get_mail_thread")
async def get_thread(thread_id: Annotated[uuid.UUID, Path()]) -> ThreadDetailOut:
    async with get_session_maker()() as session:
        bundle = await get_thread_bundle(session, thread_id)
    if bundle is None:
        raise HTTPException(status_code=404, detail="Fil introuvable")
    thread, messages, notes, events = bundle
    return ThreadDetailOut(
        **ThreadOut.model_validate(thread).model_dump(),
        messages=[MessageOut.model_validate(message) for message in messages],
        notes=[NoteOut.model_validate(note) for note in notes],
        events=[EventOut.model_validate(event) for event in events],
    )


@router.patch("/{thread_id}", operation_id="update_mail_thread")
async def patch_thread(
    thread_id: Annotated[uuid.UUID, Path()],
    request: ThreadUpdateRequest,
    user: CurrentUser,
) -> ThreadOut:
    async with get_session_maker()() as session:
        thread = await update_thread(
            session,
            thread_id=thread_id,
            actor_id=user.id,
            actor_email=user.email,
            status=request.status,
            assigned_to=str(request.assigned_to)
            if request.assigned_to is not None
            else None,
            assign="assigned_to" in request.model_fields_set,
        )
    if thread is None:
        raise HTTPException(status_code=404, detail="Fil introuvable")
    return ThreadOut.model_validate(thread)


@router.post("/{thread_id}/notes", operation_id="add_mail_note", status_code=201)
async def post_note(
    thread_id: Annotated[uuid.UUID, Path()],
    request: NoteRequest,
    user: CurrentUser,
) -> NoteOut:
    async with get_session_maker()() as session:
        note = await add_note(
            session,
            thread_id=thread_id,
            author_id=user.id,
            author_email=user.email,
            body=request.body,
        )
    if note is None:
        raise HTTPException(status_code=404, detail="Fil introuvable")
    return NoteOut.model_validate(note)


@router.post("/{thread_id}/send", operation_id="send_mail_reply")
async def send_reply(
    thread_id: Annotated[uuid.UUID, Path()],
    request: SendRequest,
    user: CurrentUser,
) -> SendOut:
    async with get_session_maker()() as session:
        bundle = await get_thread_bundle(session, thread_id)
    if bundle is None:
        raise HTTPException(status_code=404, detail="Fil introuvable")
    thread, messages, _, _ = bundle
    if not any(
        message.gmail_message_id == request.reply_to_message_id for message in messages
    ):
        raise HTTPException(
            status_code=404, detail="Message Gmail introuvable dans ce fil"
        )
    workflow_input = GmailSendInput(
        event_id=uuid.uuid4(),
        thread_id=thread_id,
        owner_id=user.id,
        account_email=user.email or "",
        actor_id=user.id,
        actor_email=user.email,
        gmail_thread_id=thread.gmail_thread_id,
        reply_to_message_id=request.reply_to_message_id,
        to=[str(recipient) for recipient in request.to],
        cc=[str(recipient) for recipient in request.cc],
        subject=request.subject,
        body=request.body,
    )
    try:
        run = await start_workflow(
            GmailSendWorkflow, workflow_input, wait_for_result=True, timeout_seconds=90
        )
        result = GmailSendResult.model_validate(run.result)
    except (MistralError, ValueError, TypeError) as error:
        raise HTTPException(
            status_code=502, detail="L’envoi Gmail n’a pas abouti"
        ) from error
    return SendOut(
        execution_id=run.execution_id,
        gmail_message_id=result.gmail_message_id,
        gmail_thread_id=result.gmail_thread_id,
    )
