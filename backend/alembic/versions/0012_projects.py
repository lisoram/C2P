"""Projects: folders of drawings, each owned by one user

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-26 21:00:00.000000+05:30

projects
    One user's folder of drawings. Names need not be unique.
drawings.project_id
    The folder the drawing is in. A drawing with an owner is always in one of that owner's
    projects: the foreign key covers (project_id, owner_id), and the check keeps the two
    set or empty together. A drawing with no owner (from before 0011) is in no project
    until scripts/assign_existing_data.py gives it to an account.

Every user's existing drawings go into one project named "Earlier drawings". The downgrade
keeps the drawings and forgets the projects.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    op.create_table(
        "projects",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("owner_id", uuid, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_projects_name"),
        # what drawings' foreign key points at
        sa.UniqueConstraint("id", "owner_id", name="uq_projects_id_owner"),
    )
    op.create_index("ix_projects_owner", "projects", ["owner_id"])
    op.add_column("drawings", sa.Column("project_id", uuid, nullable=True))

    op.execute("""
        INSERT INTO projects (id, owner_id, name, created_at, updated_at)
        SELECT gen_random_uuid(), owner_id, 'Earlier drawings', min(created_at), max(created_at)
        FROM drawings WHERE owner_id IS NOT NULL GROUP BY owner_id
    """)
    # the table is new, so each owner has exactly the one project made above
    op.execute("""
        UPDATE drawings d SET project_id = p.id FROM projects p WHERE p.owner_id = d.owner_id
    """)

    op.create_foreign_key(
        "fk_drawings_project_owner", "drawings", "projects",
        ["project_id", "owner_id"], ["id", "owner_id"],
    )
    op.create_check_constraint(
        "ck_drawings_project_with_owner", "drawings",
        "(project_id IS NULL) = (owner_id IS NULL)",
    )
    op.create_index("ix_drawings_project_created", "drawings", ["project_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_drawings_project_created", table_name="drawings")
    op.drop_constraint("ck_drawings_project_with_owner", "drawings", type_="check")
    op.drop_constraint("fk_drawings_project_owner", "drawings", type_="foreignkey")
    op.drop_column("drawings", "project_id")
    op.drop_table("projects")
