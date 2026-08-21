from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlmodel import Session, select

from app.db import get_session
from app.models import Account, Currency, User, UserPublic
from app.security.auth import get_current_user
from app.security.passwords import hash_password

# Signup is public — a real user-facing signup form can't require knowing an
# internal service secret. BACKEND_API_KEY remains for trusted internal
# services (temporal_worker, mcp_server), not end users.
router = APIRouter(prefix="/users", tags=["users"])


class CreateUserRequest(BaseModel):
    full_name: str
    email: EmailStr
    password: str = Field(min_length=8)
    initial_deposit: int = Field(default=0, ge=0)


class CreateUserResponse(BaseModel):
    user: UserPublic
    account: Account


@router.post("", response_model=CreateUserResponse)
def create_user(
    payload: CreateUserRequest, session: Session = Depends(get_session)
) -> CreateUserResponse:
    existing = session.exec(select(User).where(User.email == payload.email)).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="email already registered")

    user = User(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    session.add(user)
    session.flush()

    account = Account(
        owner_id=user.id, currency=Currency.USD, balance=payload.initial_deposit
    )
    session.add(account)
    session.commit()
    session.refresh(user)
    session.refresh(account)
    return CreateUserResponse(user=user, account=account)


@router.get("/me", response_model=UserPublic)
def get_my_profile(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.get("/me/accounts", response_model=list[Account])
def get_my_accounts(
    current_user: User = Depends(get_current_user), session: Session = Depends(get_session)
) -> list[Account]:
    return list(
        session.exec(select(Account).where(Account.owner_id == current_user.id)).all()
    )
