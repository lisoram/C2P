"""Per-user data: owners on drawings and shops

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-26 18:00:00.000000+05:30

drawings.owner_id
    Who uploaded it. Extractions, verifications, part models and process plans hang off a
    drawing, so they follow its owner and need no column of their own.
shops.owner_id
    Whose shop it is; at most one shop per user. Every existing account gets an empty one.
machines.owner_shop_code
    Set only for machines a shop entered itself (origin 'user_entered'). No foreign key,
    for the reason 0008 gives for process_plans.shop_code.

The owner columns are nullable: rows from before this migration have no owner until
scripts/assign_existing_data.py gives them to an account. A row with no owner belongs to
nobody.

part_models and process_plans are not touched: their triggers refuse updates to confirmed
and approved rows.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _owner() -> sa.Column:
    return sa.Column(
        "owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True
    )


def upgrade() -> None:
    op.add_column("drawings", _owner())
    op.create_index("ix_drawings_owner_created", "drawings", ["owner_id", "created_at"])

    op.add_column("shops", _owner())
    op.create_index(
        "ux_shops_owner",
        "shops",
        ["owner_id"],
        unique=True,
        postgresql_where=sa.text("owner_id IS NOT NULL"),
    )

    op.add_column("machines", sa.Column("owner_shop_code", sa.Text(), nullable=True))
    op.execute("""
        UPDATE machines m SET owner_shop_code = COALESCE(
          (SELECT s.shop_code FROM shop_machines s
            WHERE s.machine_code = m.machine_code ORDER BY s.created_at LIMIT 1),
          (SELECT e.shop_code FROM inventory_events e
            WHERE e.item_kind = 'machine' AND e.item_code = m.machine_code
            ORDER BY e.changed_at LIMIT 1))
        WHERE m.origin = 'user_entered'
    """)

    # ON CONFLICT: a used shop that survived a downgrade goes back to its user
    op.execute("""
        INSERT INTO shops (shop_code, name, owner_id)
        SELECT 'U-' || replace(id::text, '-', ''), 'My shop', id FROM users
        ON CONFLICT (shop_code) DO UPDATE SET owner_id = EXCLUDED.owner_id
    """)


def downgrade() -> None:
    # only the shops nobody has used; a shop with anything in it stays
    op.execute("""
        DELETE FROM shops s WHERE s.shop_code LIKE 'U-%'
          AND NOT EXISTS (SELECT 1 FROM shop_tool_inventory x WHERE x.shop_code = s.shop_code)
          AND NOT EXISTS (SELECT 1 FROM shop_machines x WHERE x.shop_code = s.shop_code)
          AND NOT EXISTS (SELECT 1 FROM inventory_events x WHERE x.shop_code = s.shop_code)
          AND NOT EXISTS (SELECT 1 FROM tool_requests x WHERE x.shop_code = s.shop_code)
          AND NOT EXISTS (SELECT 1 FROM process_plans x WHERE x.shop_code = s.shop_code)
    """)
    op.drop_column("machines", "owner_shop_code")
    op.drop_index("ux_shops_owner", table_name="shops")
    op.drop_column("shops", "owner_id")
    op.drop_index("ix_drawings_owner_created", table_name="drawings")
    op.drop_column("drawings", "owner_id")
