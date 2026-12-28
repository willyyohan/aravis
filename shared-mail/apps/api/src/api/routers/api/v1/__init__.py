from fastapi import Depends, params

from api.mail_auth import require_caller

dependencies: tuple[params.Depends, ...] = (Depends(require_caller),)
