"""Module 3 data: edge chamfers can be done on a lathe (Module 4 change C1)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-23 12:00:00.000000+05:30

The tooling seed is loaded by tools/tooling_db/load_seed.py, not by a migration, and a
database whose shops hold user data cannot simply be reloaded (`load --reset` refuses, or
with --force deletes that data). This migration brings an already loaded database to the
seed of 23 Dec 2026 (generate_seed.py; agreed K1b, K2a):

- operation_types: CHAMFER_EDGE machine_kind milling -> both, and its description now
  names the lathe as well;
- operation_tool_types for CHAMFER_EDGE: CHAMFER_MILL 1 (unchanged), TURN_INSERT_POS 2,
  TURN_INSERT_NEG 3 (new, note "on a lathe"), COUNTERSINK 2 -> 4;
- machine_type_operations: CNC_LATHE_2AX -> CHAMFER_EDGE (new; TURN_MILL already has it).

On a database where the seed is not loaded yet (a fresh `alembic upgrade head`), every
statement changes nothing; loading the seed afterwards gives the same rows. Each statement
only acts on the old values, so running it on a database loaded with the new seed changes
nothing either. The downgrade puts the old rows back.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LATHE_INSERTS = (("TURN_INSERT_POS", 2), ("TURN_INSERT_NEG", 3))
OLD_DESCRIPTION = "Chamfer outside edges with a chamfer mill."
NEW_DESCRIPTION = "Chamfer outside edges with a chamfer mill, or on a lathe with a turning insert."


def upgrade() -> None:
    op.execute(
        "UPDATE operation_types SET machine_kind = 'both' "
        "WHERE operation = 'CHAMFER_EDGE' AND machine_kind = 'milling'"
    )
    op.execute(
        f"UPDATE operation_types SET description = '{NEW_DESCRIPTION}' "
        f"WHERE operation = 'CHAMFER_EDGE' AND description = '{OLD_DESCRIPTION}'"
    )
    op.execute(
        "UPDATE operation_tool_types SET preference = 4 "
        "WHERE operation = 'CHAMFER_EDGE' AND tool_type = 'COUNTERSINK' AND preference = 2"
    )
    for tool_type, preference in LATHE_INSERTS:
        op.execute(
            "INSERT INTO operation_tool_types (operation, tool_type, preference, note) "
            f"SELECT 'CHAMFER_EDGE', '{tool_type}', {preference}, 'on a lathe' "
            "WHERE EXISTS (SELECT 1 FROM operation_types WHERE operation = 'CHAMFER_EDGE') "
            f"AND EXISTS (SELECT 1 FROM tool_types WHERE tool_type = '{tool_type}') "
            "ON CONFLICT DO NOTHING"
        )
    op.execute(
        "INSERT INTO machine_type_operations (machine_type, operation) "
        "SELECT 'CNC_LATHE_2AX', 'CHAMFER_EDGE' "
        "WHERE EXISTS (SELECT 1 FROM operation_types WHERE operation = 'CHAMFER_EDGE') "
        "AND EXISTS (SELECT 1 FROM machine_types WHERE machine_type = 'CNC_LATHE_2AX') "
        "ON CONFLICT DO NOTHING"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM machine_type_operations "
        "WHERE machine_type = 'CNC_LATHE_2AX' AND operation = 'CHAMFER_EDGE'"
    )
    op.execute(
        "DELETE FROM operation_tool_types WHERE operation = 'CHAMFER_EDGE' "
        "AND tool_type IN ('TURN_INSERT_POS', 'TURN_INSERT_NEG')"
    )
    op.execute(
        "UPDATE operation_tool_types SET preference = 2 "
        "WHERE operation = 'CHAMFER_EDGE' AND tool_type = 'COUNTERSINK' AND preference = 4"
    )
    op.execute(
        "UPDATE operation_types SET machine_kind = 'milling' "
        "WHERE operation = 'CHAMFER_EDGE' AND machine_kind = 'both'"
    )
    op.execute(
        f"UPDATE operation_types SET description = '{OLD_DESCRIPTION}' "
        f"WHERE operation = 'CHAMFER_EDGE' AND description = '{NEW_DESCRIPTION}'"
    )
