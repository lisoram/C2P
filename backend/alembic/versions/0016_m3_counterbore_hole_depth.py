"""Module 3 data: a counterbored hole has its own hole depth and a through flag

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-27 12:00:00.000000+05:30

Module 2.5 Phase D. A counterbored hole had one depth, the counterbore's (cbore_depth), so
the depth of the narrow hole had nowhere to go. COUNTERBORED_HOLE's optional attributes gain
`hole_depth` and `through` (a through hole has no depth to write down).

The tooling seed is loaded by tools/tooling_db/load_seed.py, not by a migration, so this
brings an already loaded database to the new seed (as 0009 does). On a database where the
seed is not loaded yet it changes nothing, and each statement only acts when the value is
missing, so running it on a database loaded with the new seed changes nothing either. Part
models are not touched.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADDED = ("hole_depth", "through")


def upgrade() -> None:
    for attribute in ADDED:
        op.execute(
            "UPDATE feature_types "
            f"SET optional_attributes = array_append(optional_attributes, '{attribute}') "
            "WHERE feature_type = 'COUNTERBORED_HOLE' "
            f"AND NOT ('{attribute}' = ANY(optional_attributes))"
        )


def downgrade() -> None:
    for attribute in ADDED:
        op.execute(
            "UPDATE feature_types "
            f"SET optional_attributes = array_remove(optional_attributes, '{attribute}') "
            "WHERE feature_type = 'COUNTERBORED_HOLE'"
        )
