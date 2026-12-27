"""
SQLAlchemy Core descriptions of the tooling tables Module 3 reads and writes.

The tables themselves are created by app/db/sql/001_tooling_reference.sql (migration
0005); this file only describes them for queries, on its own MetaData (never
Base.metadata), so nothing here creates or alters a table. Names must match the SQL
exactly: tests/integration/test_tooling_tables.py compares every column with the
real database. Generated from the seeded database, 9 Dec 2026.
"""

from sqlalchemy import (
    ARRAY,
    Boolean,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Table,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

tooling_metadata = MetaData()

data_sources = Table(
    "data_sources", tooling_metadata,
    Column("source_id", Text, primary_key=True),
    Column("title", Text),
    Column("publisher", Text),
    Column("url", Text),
    Column("source_kind", Text),
    Column("accessed_on", Date),
    Column("notes", Text),
)

tool_types = Table(
    "tool_types", tooling_metadata,
    Column("tool_type", Text, primary_key=True),
    Column("name", Text),
    Column("category", Text),
    Column("machine_kind", Text),
    Column("is_insert", Boolean),
    Column("is_holder", Boolean),
    Column("standard_refs", Text),
    Column("key_params", ARRAY(Text)),
    Column("cutting_family", Text),
    Column("description", Text),
)

tools = Table(
    "tools", tooling_metadata,
    Column("tool_code", Text, primary_key=True),
    Column("tool_type", Text),
    Column("name", Text),
    Column("origin", Text),
    Column("vendor", Text),
    Column("vendor_ordering_code", Text),
    Column("product_family", Text),
    Column("generic_equivalent", Text),
    Column("standard_ref", Text),
    Column("substrate_code", Text),
    Column("coating", Text),
    Column("grade_class", Text),
    Column("dc_mm", Numeric),
    Column("dc_max_mm", Numeric),
    Column("lu_mm", Numeric),
    Column("apmx_mm", Numeric),
    Column("oal_mm", Numeric),
    Column("dcon_mm", Numeric),
    Column("nof", SmallInteger),
    Column("re_mm", Numeric),
    Column("sig_deg", Numeric),
    Column("kapr_deg", Numeric),
    Column("depth_ratio_max", Numeric),
    Column("hole_tol_capability", Text),
    Column("thread_designation", Text),
    Column("tp_mm", Numeric),
    Column("thread_class", Text),
    Column("min_thread_d_mm", Numeric),
    Column("hole_type", Text),
    Column("insert_iso_code", Text),
    Column("insert_interface", Text),
    Column("chipbreaker_class", Text),
    Column("cw_mm", Numeric),
    Column("hand", String(1)),
    Column("shank_h_mm", Numeric),
    Column("shank_b_mm", Numeric),
    Column("min_bore_mm", Numeric),
    Column("machine_interface", Text),
    Column("clamp_min_mm", Numeric),
    Column("clamp_max_mm", Numeric),
    Column("coolant_through", Boolean),
    Column("dimension_basis", Text),
    Column("params", JSONB),
    Column("source_id", Text),
    Column("source_page", Text),
    Column("is_active", Boolean),
)

tool_material_suitability = Table(
    "tool_material_suitability", tooling_metadata,
    Column("tool_code", Text, primary_key=True),
    Column("iso_group", String(1), primary_key=True),
    Column("rating", Text),
)

operation_types = Table(
    "operation_types", tooling_metadata,
    Column("operation", Text, primary_key=True),
    Column("name", Text),
    Column("machine_kind", Text),
    Column("outsourced_by_default", Boolean),
    Column("description", Text),
)

operation_tool_types = Table(
    "operation_tool_types", tooling_metadata,
    Column("operation", Text, primary_key=True),
    Column("tool_type", Text, primary_key=True),
    Column("preference", SmallInteger),
    Column("note", Text),
)

machine_types = Table(
    "machine_types", tooling_metadata,
    Column("machine_type", Text, primary_key=True),
    Column("name", Text),
    Column("machine_kind", Text),
    Column("description", Text),
)

machine_type_operations = Table(
    "machine_type_operations", tooling_metadata,
    Column("machine_type", Text, primary_key=True),
    Column("operation", Text, primary_key=True),
)

machines = Table(
    "machines", tooling_metadata,
    Column("machine_code", Text, primary_key=True),
    Column("machine_type", Text),
    Column("origin", Text),
    Column("make", Text),
    Column("model", Text),
    Column("is_generic_profile", Boolean),
    Column("controller", Text),
    Column("axes", SmallInteger),
    Column("spindle_interface", Text),
    Column("max_rpm", Integer),
    Column("spindle_power_kw", Numeric),
    Column("x_travel_mm", Integer),
    Column("y_travel_mm", Integer),
    Column("z_travel_mm", Integer),
    Column("table_l_mm", Integer),
    Column("table_w_mm", Integer),
    Column("max_table_load_kg", Integer),
    Column("atc_capacity", SmallInteger),
    Column("max_tool_dia_mm", Integer),
    Column("max_tool_len_mm", Integer),
    Column("through_spindle_coolant", Boolean),
    Column("chuck_size_mm", Integer),
    Column("max_turning_dia_mm", Integer),
    Column("max_turning_len_mm", Integer),
    Column("bar_capacity_mm", Integer),
    Column("turret_stations", SmallInteger),
    Column("tool_shank_mm", Text),
    Column("max_boring_bar_mm", Integer),
    Column("live_tooling", Boolean),
    Column("positioning_accuracy_mm", Numeric),
    Column("source_id", Text),
    Column("note", Text),
    Column("owner_shop_code", Text),
)

shops = Table(
    "shops", tooling_metadata,
    Column("shop_code", Text, primary_key=True),
    Column("name", Text),
    Column("city", Text),
    Column("is_sample", Boolean),
    Column("is_default", Boolean),
    Column("created_at", DateTime(timezone=True)),
    Column("owner_id", UUID(as_uuid=True)),
)

shop_tool_inventory = Table(
    "shop_tool_inventory", tooling_metadata,
    Column("shop_code", Text, primary_key=True),
    Column("tool_code", Text, primary_key=True),
    Column("qty_owned", Integer),
    Column("qty_available", Integer),
    Column("unavailable_reason", Text),
    Column("location", Text),
    Column("note", Text),
    Column("availability_updated_at", DateTime(timezone=True)),
    Column("availability_updated_by", Text),
    Column("created_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True)),
)

shop_machines = Table(
    "shop_machines", tooling_metadata,
    Column("shop_code", Text, primary_key=True),
    Column("machine_code", Text, primary_key=True),
    Column("qty_owned", SmallInteger),
    Column("qty_available", SmallInteger),
    Column("unavailable_reason", Text),
    Column("note", Text),
    Column("availability_updated_at", DateTime(timezone=True)),
    Column("availability_updated_by", Text),
    Column("created_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True)),
)

inventory_events = Table(
    "inventory_events", tooling_metadata,
    Column("event_id", UUID(as_uuid=True), primary_key=True),
    Column("shop_code", Text),
    Column("item_kind", Text),
    Column("item_code", Text),
    Column("action", Text),
    Column("old_value", JSONB),
    Column("new_value", JSONB),
    Column("changed_by", Text),
    Column("changed_at", DateTime(timezone=True)),
)

starter_kits = Table(
    "starter_kits", tooling_metadata,
    Column("kit_code", Text, primary_key=True),
    Column("name", Text),
    Column("description", Text),
    Column("source_id", Text),
)

starter_kit_tools = Table(
    "starter_kit_tools", tooling_metadata,
    Column("kit_code", Text, primary_key=True),
    Column("tool_code", Text, primary_key=True),
    Column("qty", Integer),
)

starter_kit_machines = Table(
    "starter_kit_machines", tooling_metadata,
    Column("kit_code", Text, primary_key=True),
    Column("machine_code", Text, primary_key=True),
    Column("qty", SmallInteger),
)

# A view (read-only): owned inserts without holders, holders without inserts, tools
# whose machine kind no owned machine provides.
shop_inventory_warnings = Table(
    "shop_inventory_warnings", tooling_metadata,
    Column("shop_code", Text),
    Column("warning", Text),
    Column("tool_code", Text),
    Column("name", Text),
    Column("message", Text),
)
