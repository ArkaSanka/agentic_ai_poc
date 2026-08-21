from datetime import UTC, datetime
from enum import Enum

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class Currency(str, Enum):
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"


class EntryDirection(str, Enum):
    DEBIT = "debit"
    CREDIT = "credit"


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    full_name: str
    email: str = Field(unique=True, index=True)
    password_hash: str
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utcnow)


class UserPublic(SQLModel):
    """Read schema — omits password_hash. Use as response_model anywhere a
    User is returned to a client."""

    id: int
    full_name: str
    email: str
    is_active: bool
    created_at: datetime


class Account(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="user.id", index=True)
    currency: Currency = Field(default=Currency.USD)
    is_active: bool = Field(default=True)
    balance: int = Field(default=0)  # minor units (cents) — money is never a float
    created_at: datetime = Field(default_factory=utcnow)


class Transfer(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    from_account_id: int = Field(foreign_key="account.id", index=True)
    to_account_id: int = Field(foreign_key="account.id", index=True)
    amount: int  # minor units
    created_at: datetime = Field(default_factory=utcnow)


class Entry(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id", index=True)
    transfer_id: int = Field(foreign_key="transfer.id", index=True)
    direction: EntryDirection
    amount: int  # minor units, always positive
    created_at: datetime = Field(default_factory=utcnow)
