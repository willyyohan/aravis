from types import SimpleNamespace

import pytest
from mistralai.client import models

from api import mail_auth


async def test_current_identity_uses_the_beta_users_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = models.UserIdentity(
        id="user-1",
        email="user@example.com",
        first_name="Test",
        last_name="User",
    )
    calls = []

    class Users:
        async def get_identity_async(self, *, security):
            calls.append(security)
            return identity

    security = object()
    client = SimpleNamespace(
        sdk_configuration=SimpleNamespace(security=lambda: security),
        beta=SimpleNamespace(users=Users()),
    )
    monkeypatch.setattr(
        mail_auth, "caller_mistral_client", lambda *, require_caller: client
    )
    request = SimpleNamespace(state=SimpleNamespace())
    assert await mail_auth.get_current_user(request) == identity
    assert calls == [security]
    assert await mail_auth.get_current_user(request) == identity
    assert calls == [security]
