from db import get_session_maker
from db.mail import list_members
from fastapi import APIRouter

from api.mail_schemas import MemberOut

router = APIRouter()


@router.get("", operation_id="list_mail_members")
async def get_members() -> list[MemberOut]:
    async with get_session_maker()() as session:
        members = await list_members(session)
    return [MemberOut.model_validate(member) for member in members]
