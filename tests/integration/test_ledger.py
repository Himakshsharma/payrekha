"""The database itself must refuse bad ledger writes."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from core.ledger import service as ledger
from tests.conftest import assert_healthy, make_world

ENTRY = "INSERT INTO journal_entries (kind) VALUES ('FUNDS_ADDED') RETURNING id"
LINE = ("INSERT INTO journal_lines (entry_id, account_id, side, amount_paise) "
        "VALUES (:entry, :account, :side, :amount)")


async def account(session, world, kind):
    found = await ledger.lock_accounts(session, world.user_id, (kind,))
    return found[kind].id


async def test_unbalanced_entry_is_rejected_at_commit(db):
    world = await make_world(db)
    with pytest.raises(DBAPIError, match="not balanced"):
        async with db.sessions() as session, session.begin():
            entry = await session.scalar(text(ENTRY))
            for kind, side, amount in ((ledger.WALLET, "CREDIT", 100), (ledger.BANK, "DEBIT", 99)):
                await session.execute(text(LINE), {
                    "entry": entry, "account": await account(session, world, kind),
                    "side": side, "amount": amount})
    assert await world.wallet() == 1_000_000


async def test_entry_without_lines_is_rejected(db):
    await make_world(db)
    with pytest.raises(DBAPIError, match="not balanced"):
        async with db.sessions() as session, session.begin():
            await session.execute(text(ENTRY))


async def test_closed_entry_takes_no_more_lines(db):
    world = await make_world(db)
    with pytest.raises(DBAPIError, match="is closed"):
        async with db.sessions() as session, session.begin():
            old = await session.scalar(text("SELECT min(id) FROM journal_entries"))
            await session.execute(text(LINE), {
                "entry": old, "account": await account(session, world, ledger.WALLET),
                "side": "CREDIT", "amount": 1})


@pytest.mark.parametrize("statement", [
    "UPDATE journal_lines SET amount_paise = 1", "DELETE FROM journal_lines",
    "UPDATE journal_entries SET memo = 'x'", "DELETE FROM journal_entries",
    "UPDATE audit_events SET type = 'x'", "DELETE FROM audit_events",
    "UPDATE mandate_versions SET limits = '{}'", "TRUNCATE journal_lines"])
async def test_history_is_append_only_even_for_the_owner(db, owner_db, statement):
    await make_world(db)
    with pytest.raises(DBAPIError, match="append-only"):
        async with owner_db.engine.begin() as connection:
            await connection.execute(text(statement))


@pytest.mark.parametrize("statement", [
    "UPDATE ledger_accounts SET balance_paise = 999999", "DELETE FROM payments",
    "UPDATE journal_lines SET amount_paise = 1", "DROP TABLE payments"])
async def test_app_role_has_only_the_rights_it_needs(db, statement):
    with pytest.raises(DBAPIError, match=r"permission denied|must be owner"):
        async with db.engine.begin() as connection:
            await connection.execute(text(statement))


async def test_wallet_cannot_go_negative(db):
    world = await make_world(db, funds=1)
    with pytest.raises(DBAPIError, match="account_never_negative"):
        async with db.sessions() as session, session.begin():
            await ledger.post(session, "PAYMENT_AUTHORIZED", world.user_id, 101)
    await assert_healthy(db)


async def test_models_match_the_migration(owner_db):
    """Columns in the ORM and in the database are the same set."""
    from core.models import Base

    async with owner_db.engine.connect() as connection:
        rows = await connection.execute(text(
            "SELECT table_name, column_name, is_nullable = 'YES' FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"))
        actual = {tuple(row) for row in rows}
    expected = {(t.name, c.name, bool(c.nullable)) for t in Base.metadata.tables.values()
                for c in t.columns}
    assert actual == expected
