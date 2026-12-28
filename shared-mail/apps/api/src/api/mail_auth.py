from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from mistralai.client import models
from mistralai.client.errors import MistralError
from utils.mistral import MistralNotConfiguredError, caller_mistral_client


def require_caller() -> None:
    try:
        caller_mistral_client(require_caller=True)
    except MistralNotConfiguredError as error:
        raise HTTPException(
            status_code=401, detail="Authentification requise"
        ) from error


async def get_current_user(request: Request) -> models.UserIdentity:
    cached = getattr(request.state, "mail_current_user", None)
    if isinstance(cached, models.UserIdentity):
        return cached
    try:
        client = caller_mistral_client(require_caller=True)
        configured = client.sdk_configuration.security
        security = configured() if callable(configured) else configured
        if security is None:
            raise MistralNotConfiguredError("No caller credential")
        identity = await client.beta.users.get_identity_async(
            security=cast(models.UsersAPIGetIdentitySecurity, security)
        )
    except MistralNotConfiguredError as error:
        raise HTTPException(
            status_code=401, detail="Authentification requise"
        ) from error
    except MistralError as error:
        raise HTTPException(status_code=401, detail="Session expirée") from error
    request.state.mail_current_user = identity
    return identity


CurrentUser = Annotated[models.UserIdentity, Depends(get_current_user)]


def display_name(identity: models.UserIdentity) -> str:
    full_name = " ".join(
        part for part in (identity.first_name, identity.last_name) if part
    ).strip()
    return full_name or identity.email or identity.id
