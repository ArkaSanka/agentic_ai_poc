from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlmodel import Session

from app.models import Account, Currency, User
from app.services.transfer_service import InsufficientFundsError, execute_transfer


def _make_account(session: Session, balance: int) -> Account:
    user = User(
        full_name="Test User",
        email=f"user-{id(object())}@example.com",
        password_hash="unused-in-this-test",
    )
    session.add(user)
    session.flush()
    account = Account(owner_id=user.id, currency=Currency.USD, balance=balance)
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


def test_transfer_moves_balance(session):
    a = _make_account(session, balance=10_000)
    b = _make_account(session, balance=0)

    execute_transfer(session, a.id, b.id, 2_500)

    session.refresh(a)
    session.refresh(b)
    assert a.balance == 7_500
    assert b.balance == 2_500


def test_transfer_rejects_insufficient_funds(session):
    a = _make_account(session, balance=100)
    b = _make_account(session, balance=0)

    try:
        execute_transfer(session, a.id, b.id, 1_000)
        raise AssertionError("expected InsufficientFundsError")
    except InsufficientFundsError:
        pass

    session.refresh(a)
    session.refresh(b)
    assert a.balance == 100
    assert b.balance == 0


def test_transfer_rejects_same_account(session):
    a = _make_account(session, balance=100)
    try:
        execute_transfer(session, a.id, a.id, 10)
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_concurrent_transfers_no_lost_updates(engine, session):
    """Proves SELECT ... FOR UPDATE row locking prevents lost updates under
    concurrent writers — the whole point of Phase 1's ACID requirement."""
    a = _make_account(session, balance=100_000)
    b = _make_account(session, balance=100_000)

    n_transfers = 40
    amount = 100

    def run_transfer():
        with Session(engine) as s:
            execute_transfer(s, a.id, b.id, amount)

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(run_transfer) for _ in range(n_transfers)]
        for f in as_completed(futures):
            f.result()

    with Session(engine) as s:
        a_final = s.get(Account, a.id)
        b_final = s.get(Account, b.id)

    assert a_final.balance == 100_000 - n_transfers * amount
    assert b_final.balance == 100_000 + n_transfers * amount
