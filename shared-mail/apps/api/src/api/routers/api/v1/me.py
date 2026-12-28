from db import get_session_maker
from db.mail import upsert_member
from fastapi import APIRouter

from api.mail_auth import CurrentUser, display_name
from api.mail_schemas import MemberOut

router = APIRouter()


@router.get("", operation_id="get_me")
async def get_me(user: CurrentUser) -> MemberOut:
    name = display_name(user)
    async with get_session_maker()() as session:
        await upsert_member(
            session, member_id=user.id, email=user.email, display_name=name
        )
    return MemberOut(id=user.id, email=user.email, display_name=name)
