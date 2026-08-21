from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.db import get_session
from app.models import Account, User
from app.security.auth import require_service_or_user
from app.security.rate_limit import enforce_rate_limit
from app.services.transfer_service import (
    AccountNotFoundError,
    InsufficientFundsError,
    execute_transfer,
)

router = APIRouter(
    prefix="/transfers",
    tags=["transfers"],
    dependencies=[Depends(enforce_rate_limit)],
)


class TransferRequest(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: int = Field(gt=0)


class TransferResponse(BaseModel):
    id: int
    from_account_id: int
    to_account_id: int
    amount: int


@router.post("", response_model=TransferResponse)
def create_transfer(
    payload: TransferRequest,
    session: Session = Depends(get_session),
    current_user: User | None = Depends(require_service_or_user),
) -> TransferResponse:
    # current_user is None for a trusted service caller (mcp_server/temporal_worker,
    # e.g. Slack — unrestricted, as before); a real user session may only move
    # money out of an account it owns.
    if current_user is not None:
        owns_from_account = session.exec(
            select(Account).where(
                Account.id == payload.from_account_id, Account.owner_id == current_user.id
            )
        ).first()
        if owns_from_account is None:
            raise HTTPException(status_code=403, detail="not your account")

    try:
        transfer = execute_transfer(
            session, payload.from_account_id, payload.to_account_id, payload.amount
        )
    except AccountNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InsufficientFundsError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return transfer
