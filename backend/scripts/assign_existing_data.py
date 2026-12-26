"""
Give the data from before per-user ownership to one account: every drawing with no owner
(into the account's "Earlier drawings" project), and the DEV-SHARED shop (saved process
plans name it, and approved ones can't be changed), which is renamed "My shop".

    cd backend
    uv run python scripts/assign_existing_data.py name@example.com --dry-run
    uv run python scripts/assign_existing_data.py name@example.com

Sign the account up first. The database and the Qdrant collection are the ones in
backend/.env (or the environment variables). Safe to run again for the same account.

The account's own shop is replaced by DEV-SHARED, only if nothing was ever put in it;
otherwise nothing at all is changed.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import Connection, create_engine, text  # noqa: E402

from app.models.project import EARLIER_DRAWINGS  # noqa: E402

SHARED_SHOP = "DEV-SHARED"
# the seed's name for it, which stops being true once one account has it
SEED_NAME_START = "Shared development shop"

# anything here means the shop has been used
SHOP_CONTENTS = (
    ("shop_tool_inventory", "shop_code"),
    ("shop_machines", "shop_code"),
    ("inventory_events", "shop_code"),
    ("tool_requests", "shop_code"),
    ("process_plans", "shop_code"),
    ("machines", "owner_shop_code"),
)


class Refused(Exception):
    """Nothing was changed; the message says why."""


@dataclass
class Result:
    drawings: int  # drawings that had no owner
    shop: str  # what happens to DEV-SHARED, in words
    drawing_ids: list[str]  # every drawing of the account, for the knowledge base


def assign(db: Connection, email: str) -> Result:
    """Everything in the caller's transaction, so the caller can roll it back (dry run)."""
    user_id = db.scalar(
        text("SELECT id FROM users WHERE lower(email) = lower(:email)"), {"email": email}
    )
    if user_id is None:
        raise Refused(f"No account has the email {email}. Sign up first.")

    shop = _give_shared_shop(db, user_id)
    renamed = db.execute(
        text("UPDATE shops SET name = 'My shop' WHERE shop_code = :s AND name LIKE :old"),
        {"s": SHARED_SHOP, "old": SEED_NAME_START + "%"},
    ).rowcount
    if renamed:
        shop += ', and is renamed "My shop"'
    drawings = _give_drawings(db, user_id)
    ids = db.scalars(
        text("SELECT id::text FROM drawings WHERE owner_id = :u ORDER BY created_at"),
        {"u": user_id},
    ).all()
    return Result(drawings, shop, list(ids))


def _give_drawings(db: Connection, user_id) -> int:
    """Every drawing with no owner, into the account's "Earlier drawings" project."""
    if not db.scalar(text("SELECT 1 FROM drawings WHERE owner_id IS NULL LIMIT 1")):
        return 0
    project = db.scalar(
        text("SELECT id FROM projects WHERE owner_id = :u AND name = :n"
             " ORDER BY created_at LIMIT 1"),
        {"u": user_id, "n": EARLIER_DRAWINGS},
    )
    if project is None:
        project = db.scalar(
            text("INSERT INTO projects (id, owner_id, name)"
                 " VALUES (gen_random_uuid(), :u, :n) RETURNING id"),
            {"u": user_id, "n": EARLIER_DRAWINGS},
        )
    # owner and project together: the database refuses one without the other
    return db.execute(
        text("UPDATE drawings SET owner_id = :u, project_id = :p WHERE owner_id IS NULL"),
        {"u": user_id, "p": project},
    ).rowcount


def _give_shared_shop(db: Connection, user_id) -> str:
    found = db.execute(
        text("SELECT owner_id FROM shops WHERE shop_code = :s FOR UPDATE"), {"s": SHARED_SHOP}
    ).first()
    if found is None:
        return f"there is no {SHARED_SHOP} shop in this database"
    if found.owner_id == user_id:
        return f"{SHARED_SHOP} already belongs to this account"
    if found.owner_id is not None:
        raise Refused(f"{SHARED_SHOP} already belongs to another account. Nothing was changed.")

    own = db.scalar(
        text("SELECT shop_code FROM shops WHERE owner_id = :u FOR UPDATE"), {"u": user_id}
    )
    if own is not None:
        used = [
            table
            for table, column in SHOP_CONTENTS
            if db.scalar(text(f"SELECT 1 FROM {table} WHERE {column} = :s LIMIT 1"), {"s": own})
        ]
        if used:
            raise Refused(
                f"This account's shop {own} is already in use ({', '.join(used)}), so "
                f"{SHARED_SHOP} can't replace it. Nothing was changed."
            )
        db.execute(text("DELETE FROM shops WHERE shop_code = :s"), {"s": own})
    db.execute(
        text("UPDATE shops SET owner_id = :u WHERE shop_code = :s"),
        {"u": user_id, "s": SHARED_SHOP},
    )
    removed = f" (its empty shop {own} is removed)" if own else ""
    return f"{SHARED_SHOP} goes to this account{removed}"


def tag_knowledge_base(client, collection: str, email_owner: str, ids: list[str], write: bool) -> int:
    """Put the owner on the knowledge-base entries of these drawings; returns how many."""
    from qdrant_client.models import FieldCondition, Filter, MatchAny

    if not ids or not client.collection_exists(collection):
        return 0
    mine = Filter(must=[FieldCondition(key="drawing_id", match=MatchAny(any=ids))])
    found = client.count(collection_name=collection, count_filter=mine, exact=True).count
    if found and write:
        client.set_payload(
            collection_name=collection, payload={"owner_id": email_owner}, points=mine, wait=True
        )
    return found


def main(argv: list[str]) -> int:
    from qdrant_client import QdrantClient

    from app.core.config import settings

    dry_run = "--dry-run" in argv
    args = [a for a in argv if a != "--dry-run"]
    if len(args) != 1 or args[0].startswith("-"):
        print(
            "Usage: uv run python scripts/assign_existing_data.py <email> [--dry-run]",
            file=sys.stderr,
        )
        return 2
    email = args[0]
    print(f"Database: {settings.POSTGRES_DB} on {settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}")
    print(f"Knowledge base collection: {settings.QDRANT_COLLECTION}")

    engine = create_engine(settings.postgres_dsn_sync)
    try:
        with engine.connect() as db:
            transaction = db.begin()
            try:
                result = assign(db, email)
                owner = db.scalar(
                    text("SELECT id::text FROM users WHERE lower(email) = lower(:e)"), {"e": email}
                )
            except Refused as exc:
                transaction.rollback()
                print(exc, file=sys.stderr)
                return 1
            transaction.rollback() if dry_run else transaction.commit()
    finally:
        engine.dispose()

    print(f"Drawings without an owner: {result.drawings}")
    print(f"Shop: {result.shop}")

    try:
        client = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT, timeout=10)
        entries = tag_knowledge_base(
            client, settings.QDRANT_COLLECTION, owner, result.drawing_ids, write=not dry_run
        )
    except Exception as exc:  # the database is done; running again finishes this part
        print(
            f"The knowledge base could not be updated ({type(exc).__name__}: {exc}). "
            "Start Qdrant and run the same command again.",
            file=sys.stderr,
        )
        return 1
    print(f"Knowledge-base entries of this account: {entries}")
    print("Dry run: nothing was changed." if dry_run else "Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
