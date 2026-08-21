from sqlmodel import Session, select

from app.models import Account, Entry, EntryDirection, Transfer


class InsufficientFundsError(Exception):
    pass


class AccountNotFoundError(Exception):
    pass


def execute_transfer(
    session: Session, from_account_id: int, to_account_id: int, amount: int
) -> Transfer:
    if amount <= 0:
        raise ValueError("amount must be positive")
    if from_account_id == to_account_id:
        raise ValueError("cannot transfer to the same account")

    # Lock both accounts in a deterministic order (lowest id first) so two
    # concurrent transfers moving money in opposite directions between the
    # same pair of accounts can't deadlock on each other's row locks.
    first_id, second_id = sorted((from_account_id, to_account_id))
    first = session.exec(
        select(Account).where(Account.id == first_id).with_for_update()
    ).one_or_none()
    if first is None:
        raise AccountNotFoundError(f"account {first_id} not found")
    second = session.exec(
        select(Account).where(Account.id == second_id).with_for_update()
    ).one_or_none()
    if second is None:
        raise AccountNotFoundError(f"account {second_id} not found")

    from_account = first if first.id == from_account_id else second
    to_account = second if first.id == from_account_id else first

    if from_account.balance < amount:
        raise InsufficientFundsError(
            f"account {from_account_id} has insufficient funds"
        )

    from_account.balance -= amount
    to_account.balance += amount

    transfer = Transfer(
        from_account_id=from_account_id, to_account_id=to_account_id, amount=amount
    )
    session.add(transfer)
    session.add(from_account)
    session.add(to_account)
    session.flush()  # populate transfer.id for the ledger entries below

    session.add(
        Entry(
            account_id=from_account_id,
            transfer_id=transfer.id,
            direction=EntryDirection.DEBIT,
            amount=amount,
        )
    )
    session.add(
        Entry(
            account_id=to_account_id,
            transfer_id=transfer.id,
            direction=EntryDirection.CREDIT,
            amount=amount,
        )
    )

    session.commit()
    session.refresh(transfer)
    return transfer
