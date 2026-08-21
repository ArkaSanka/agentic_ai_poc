from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.db import get_session
from app.models import Account, Entry, User
from app.security.auth import require_service_or_user

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("/{account_id}")
def get_account(
    account_id: int,
    session: Session = Depends(get_session),
    current_user: User | None = Depends(require_service_or_user),
) -> dict:
    account = session.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="account not found")
    # current_user is None for a trusted service caller (mcp_server/temporal_worker,
    # e.g. Slack — no per-user login there); a real user session is scoped to its own accounts.
    if current_user is not None and account.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="not your account")
    entries = session.exec(
        select(Entry).where(Entry.account_id == account_id).order_by(Entry.created_at)
    ).all()
    return {"account": account, "ledger": entries}
