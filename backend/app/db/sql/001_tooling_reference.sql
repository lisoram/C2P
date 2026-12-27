-- =====================================================================
-- C2P — Module 3 tooling reference database (PostgreSQL 14+)
-- ---------------------------------------------------------------------
-- Layers (load order):
--   A. Provenance ............ data_sources
--   B. Workpiece materials ... iso_material_groups, vdi_material_groups,
--                              materials, material_aliases
--   C. Standards lookups ..... iso13399_parameters, metric_threads,
--                              fastener_holes, ream_allowances
--   D. Tools ................. tool_substrates, tool_types, tools,
--                              tool_material_suitability
--   E. Process knowledge ..... feature_types, operation_types,
--                              operation_tool_types, process_capability,
--                              feature_operation_rules, rule_operations
--   F. Cutting data .......... material_cutting_classes, cutting_data
--   G. Machines & shop ....... machine_types, machine_type_operations,
--                              machines, shops, shop_machines,
--                              shop_tool_inventory, inventory_events,
--                              starter_kits (+ _tools, _machines), tool_requests
--
-- Key conventions
--   * Reference tables use short, human-readable TEXT primary keys
--     (e.g. tool_code 'DRL-HM-5XD-06.80'), so seed files stay readable
--     and AI-generated code can refer to rows without UUID lookups.
--   * Shop / transactional tables (inventory) use UUID primary keys.
--   * All lengths in mm, angles in degrees, speeds in m/min, feeds in
--     mm/rev or mm/tooth. Column names follow ISO 13399 symbols where
--     one exists (dc_mm = DC, lu_mm = LU, oal_mm = OAL ...).
--   * Every row carries source_id -> data_sources so the system can
--     explain WHERE a number came from (C2P's "explainable" goal).
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid()

-- ---------------------------------------------------------------------
-- A. Provenance
-- ---------------------------------------------------------------------
CREATE TABLE data_sources (
    source_id       TEXT PRIMARY KEY,               -- 'SANDVIK-2026-02'
    title           TEXT NOT NULL,
    publisher       TEXT,
    url             TEXT,
    source_kind     TEXT NOT NULL CHECK (source_kind IN
                    ('standard','vendor_catalog','vendor_guidance','handbook','public_listing','derived_rule','c2p_assumption')),
    accessed_on     DATE,
    notes           TEXT
);

-- ---------------------------------------------------------------------
-- B. Workpiece materials
-- ---------------------------------------------------------------------
CREATE TABLE iso_material_groups (               -- ISO 513 main groups
    iso_group       CHAR(1) PRIMARY KEY CHECK (iso_group IN ('P','M','K','N','S','H')),
    name            TEXT NOT NULL,
    description     TEXT NOT NULL,
    color_hex       TEXT NOT NULL,
    source_id       TEXT NOT NULL REFERENCES data_sources
);

CREATE TABLE vdi_material_groups (               -- VDI 3323 sub-groups 1..41
    vdi_group       NUMERIC(4,1) PRIMARY KEY,
    iso_group       CHAR(1) NOT NULL REFERENCES iso_material_groups,
    description     TEXT NOT NULL,
    condition       TEXT,
    tensile_mpa     INTEGER,
    hardness_hb     INTEGER,
    hardness_hrc    INTEGER,
    source_id       TEXT NOT NULL REFERENCES data_sources
);

CREATE TABLE materials (                         -- concrete workpiece grades
    material_code   TEXT PRIMARY KEY,            -- 'EN8_C45'
    common_name     TEXT NOT NULL,               -- 'EN8 / C45 medium carbon steel'
    category        TEXT NOT NULL,               -- 'carbon_steel','alloy_steel','stainless_austenitic',...
    vdi_group       NUMERIC(4,1) NOT NULL REFERENCES vdi_material_groups,
    iso_group       CHAR(1) NOT NULL REFERENCES iso_material_groups,
    condition       TEXT NOT NULL,               -- 'annealed','normalized','Q&T','as_cast','T6',...
    hardness_hb_typ INTEGER,
    hardness_hrc_typ INTEGER,
    tensile_mpa_typ INTEGER,
    en_number       TEXT,                        -- '1.0503'
    en_name         TEXT,                        -- 'C45'
    aisi_sae        TEXT,                        -- '1045'
    bs970_old       TEXT,                        -- 'EN8'
    is_designation  TEXT,                        -- Indian Standard designation, e.g. '40C8 (IS 1570)'
    jis             TEXT,
    uns             TEXT,
    equivalence_confidence TEXT NOT NULL CHECK (equivalence_confidence IN ('verified','nearest_equivalent','needs_verification')),
    machinability_note TEXT,
    source_id       TEXT NOT NULL REFERENCES data_sources
);

-- Free-text names Module 1 extraction may produce ("EN 8", "C45", "SAE1045", "MS")
CREATE TABLE material_aliases (
    alias_normalized TEXT PRIMARY KEY,           -- upper-case, spaces/hyphens/dots removed: 'EN8','C45','SAE1045'
    alias_display   TEXT NOT NULL,
    material_code   TEXT NOT NULL REFERENCES materials ON DELETE CASCADE,
    alias_kind      TEXT NOT NULL CHECK (alias_kind IN ('bs970','en_name','en_number','aisi_sae','is','jis','uns','trade','shop_floor'))
);

-- ---------------------------------------------------------------------
-- C. Standards lookups
-- ---------------------------------------------------------------------
CREATE TABLE iso13399_parameters (
    symbol          TEXT PRIMARY KEY,            -- 'DC','LU','APMX'
    definition      TEXT NOT NULL,
    source_id       TEXT NOT NULL REFERENCES data_sources
);

CREATE TABLE metric_threads (                    -- ISO 261 / ISO 262 selected sizes
    designation     TEXT PRIMARY KEY,            -- 'M8', 'M10x1.25'
    nominal_d_mm    NUMERIC(6,2) NOT NULL,
    pitch_mm        NUMERIC(5,2) NOT NULL,
    series          TEXT NOT NULL CHECK (series IN ('coarse','fine')),
    tap_drill_cut_mm  NUMERIC(6,2) NOT NULL,     -- D - P  (cutting tap)
    tap_drill_form_mm NUMERIC(6,2) NOT NULL,     -- D - P/2 (forming tap), rounded to 0.05
    internal_class  TEXT NOT NULL DEFAULT '6H',
    source_id       TEXT NOT NULL REFERENCES data_sources
);

CREATE TABLE fastener_holes (                    -- ISO 273 clearance + ISO 4762 counterbores
    thread          TEXT PRIMARY KEY REFERENCES metric_threads(designation),
    clearance_fine_mm   NUMERIC(6,2) NOT NULL,
    clearance_medium_mm NUMERIC(6,2) NOT NULL,
    clearance_coarse_mm NUMERIC(6,2) NOT NULL,
    cbore_dia_mm    NUMERIC(6,2) NOT NULL,       -- for ISO 4762 socket head cap screw
    head_height_mm  NUMERIC(6,2) NOT NULL,       -- k (= d for ISO 4762); cbore depth ~ k + 0.4..0.6
    csk_dia_90deg_mm NUMERIC(6,2),               -- ISO 10642 countersunk head, approx. head dia
    source_id       TEXT NOT NULL REFERENCES data_sources
);

CREATE TABLE ream_allowances (                   -- stock left on diameter before reaming
    dia_over_mm     NUMERIC(6,2) NOT NULL,
    dia_upto_mm     NUMERIC(6,2) NOT NULL,
    material_scope  TEXT NOT NULL,               -- 'general' | 'hardened_H'
    allowance_min_mm NUMERIC(5,2) NOT NULL,
    allowance_max_mm NUMERIC(5,2) NOT NULL,
    source_id       TEXT NOT NULL REFERENCES data_sources,
    PRIMARY KEY (dia_over_mm, material_scope)
);

-- ---------------------------------------------------------------------
-- D. Tools
-- ---------------------------------------------------------------------
CREATE TABLE tool_substrates (
    substrate_code  TEXT PRIMARY KEY,            -- 'HSS','HSS-E','HSS-E-PM','HM','CERMET','CBN','PCD'
    name            TEXT NOT NULL,
    description     TEXT NOT NULL,
    iso513_code     TEXT                         -- 'HW','HC','HT','BN','DP' ...
);

CREATE TABLE tool_types (
    tool_type       TEXT PRIMARY KEY,            -- 'DRILL_SOLID_CARBIDE'
    name            TEXT NOT NULL,
    category        TEXT NOT NULL CHECK (category IN
                    ('holemaking','threading','milling','turning','grooving_parting','boring','insert','holding')),
    machine_kind    TEXT NOT NULL CHECK (machine_kind IN ('milling','turning','both')),
    is_insert       BOOLEAN NOT NULL DEFAULT FALSE,
    is_holder       BOOLEAN NOT NULL DEFAULT FALSE,   -- carries inserts or tools (turning holder, cutter body, chuck)
    standard_refs   TEXT,
    key_params      TEXT[] NOT NULL DEFAULT '{}',     -- ISO 13399 symbols that matter for selection
    cutting_family  TEXT,                             -- key into cutting_data.tool_family (null for holders)
    description     TEXT NOT NULL
);

CREATE TABLE tools (
    tool_code       TEXT PRIMARY KEY,            -- generic: 'DRL-HM-5XD-06.80' ; vendor: 'SV-462.1-0680-034A1-XM'
    tool_type       TEXT NOT NULL REFERENCES tool_types,
    name            TEXT NOT NULL,
    origin          TEXT NOT NULL CHECK (origin IN ('generic_standard','vendor')),
    vendor          TEXT,
    vendor_ordering_code TEXT,
    product_family  TEXT,
    generic_equivalent TEXT REFERENCES tools(tool_code),   -- vendor row -> matching generic row
    standard_ref    TEXT,                        -- 'DIN 338', 'DIN 6537 L', 'ISO 1832'
    substrate_code  TEXT REFERENCES tool_substrates,
    coating         TEXT,
    grade_class     TEXT,                        -- ISO 513 application class for inserts, e.g. 'P25'
    -- geometry (ISO 13399 symbols) ---------------------------------
    dc_mm           NUMERIC(7,3),                -- DC cutting diameter (null for inserts/holders)
    dc_max_mm       NUMERIC(7,3),                -- DCX for adjustable / range tools
    lu_mm           NUMERIC(7,2),                -- LU usable length (drills: max drilling depth)
    apmx_mm         NUMERIC(7,2),                -- APMX max depth of cut (end mills, inserts)
    oal_mm          NUMERIC(7,2),
    dcon_mm         NUMERIC(7,2),                -- DCONMS shank / connection diameter
    nof             SMALLINT,                    -- flute / tooth count
    re_mm           NUMERIC(5,2),                -- corner / nose radius
    sig_deg         NUMERIC(5,1),                -- point angle (drills, spot drills, countersinks)
    kapr_deg        NUMERIC(5,1),                -- entering angle (holders, face mills)
    depth_ratio_max NUMERIC(5,2),                -- LU/DC (drills, reamers)
    hole_tol_capability TEXT,                    -- TCHA: tolerance class the tool produces, e.g. 'H9','H7'
    -- threading ------------------------------------------------------
    thread_designation TEXT,                     -- 'M8' (taps), null for thread mills
    tp_mm           NUMERIC(5,2),                -- thread pitch
    thread_class    TEXT,                        -- '6H','6HX'
    min_thread_d_mm NUMERIC(6,2),                -- thread mills / threading inserts: smallest thread they can cut
    hole_type       TEXT CHECK (hole_type IN ('through','blind','both')),
    -- inserts & holders ---------------------------------------------
    insert_iso_code TEXT,                        -- 'CNMG120408'  (ISO 1832, no spaces)
    insert_interface TEXT,                       -- matching key between inserts and holders: 'C-N-12'
    chipbreaker_class TEXT CHECK (chipbreaker_class IN ('F','M','R')),
    cw_mm           NUMERIC(5,2),                -- cutting width (grooving / parting)
    hand            CHAR(1) CHECK (hand IN ('R','L','N')),
    shank_h_mm      NUMERIC(5,1),                -- turning holder shank height x width
    shank_b_mm      NUMERIC(5,1),
    min_bore_mm     NUMERIC(6,2),                -- boring bars: smallest bore they enter
    -- holders on the machine side -------------------------------------
    machine_interface TEXT,                      -- 'BT40', 'VDI30', 'BMT55', '25x25'
    clamp_min_mm    NUMERIC(6,2),                -- collet / chuck clamping range
    clamp_max_mm    NUMERIC(6,2),
    coolant_through BOOLEAN,
    -- provenance -------------------------------------------------------
    dimension_basis TEXT NOT NULL CHECK (dimension_basis IN ('standard_table','vendor_catalog','nominal_rule')),
    params          JSONB NOT NULL DEFAULT '{}'::jsonb,   -- any other ISO 13399 values, as published
    source_id       TEXT NOT NULL REFERENCES data_sources,
    source_page     TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    CHECK (origin <> 'vendor' OR (vendor IS NOT NULL AND vendor_ordering_code IS NOT NULL))
);
CREATE INDEX idx_tools_type_dc     ON tools (tool_type, dc_mm);
CREATE INDEX idx_tools_thread      ON tools (thread_designation);
CREATE INDEX idx_tools_interface   ON tools (insert_interface);
CREATE INDEX idx_tools_vendor_code ON tools (vendor, vendor_ordering_code);

CREATE TABLE tool_material_suitability (
    tool_code       TEXT NOT NULL REFERENCES tools ON DELETE CASCADE,
    iso_group       CHAR(1) NOT NULL REFERENCES iso_material_groups,
    rating          TEXT NOT NULL CHECK (rating IN ('first_choice','good_choice','not_recommended')),
    PRIMARY KEY (tool_code, iso_group)
);

-- ---------------------------------------------------------------------
-- E. Process knowledge (drawing feature -> operations -> tool types)
-- ---------------------------------------------------------------------
CREATE TABLE feature_types (
    feature_type    TEXT PRIMARY KEY,            -- 'HOLE','THREADED_HOLE','OD_CYLINDER',...
    name            TEXT NOT NULL,
    domain          TEXT NOT NULL CHECK (domain IN ('prismatic','rotational','both')),
    required_attributes TEXT[] NOT NULL,         -- what Module 3 must read from verified data
    optional_attributes TEXT[] NOT NULL DEFAULT '{}',
    description     TEXT NOT NULL
);

CREATE TABLE operation_types (
    operation       TEXT PRIMARY KEY,            -- 'DRILL','REAM','TAP',...
    name            TEXT NOT NULL,
    machine_kind    TEXT NOT NULL CHECK (machine_kind IN ('milling','turning','both','external')),
    outsourced_by_default BOOLEAN NOT NULL DEFAULT FALSE,   -- grinding, honing: not done on our CNCs
    description     TEXT NOT NULL
);

CREATE TABLE operation_tool_types (               -- which tool types can perform an operation
    operation       TEXT NOT NULL REFERENCES operation_types,
    tool_type       TEXT NOT NULL REFERENCES tool_types,
    preference      SMALLINT NOT NULL,           -- 1 = preferred
    note            TEXT,
    PRIMARY KEY (operation, tool_type)
);

CREATE TABLE process_capability (                 -- what tolerance / finish an operation can hold
    operation       TEXT PRIMARY KEY REFERENCES operation_types,
    it_best         SMALLINT NOT NULL,            -- best IT grade under good conditions
    it_typical      SMALLINT NOT NULL,            -- normal production IT grade
    ra_best_um      NUMERIC(5,2),
    ra_typical_um   NUMERIC(5,2),
    note            TEXT,
    source_id       TEXT NOT NULL REFERENCES data_sources
);

-- Deterministic rule table. For a feature, rules are tested in priority
-- order (lowest number first); the FIRST rule whose conditions all hold wins.
-- conditions JSON keys (all optional, all must hold):
--   dia_min / dia_max            feature diameter D (mm), inclusive
--   depth_ratio_min / _max       L / D
--   it_min / it_max              tightest IT grade on the feature (smaller = tighter)
--   ra_min / ra_max              required Ra (um)
--   through                      true / false
--   thread_series                'coarse' | 'fine'
--   pitch_min / pitch_max        mm
--   iso_groups                   ["P","M"]  workpiece ISO group must be one of these
--   iso_groups_not               ["H"]
--   hardness_hrc_min             workpiece hardness
--   width_min / width_max        slot / groove width
--   flatness_min / flatness_max  flatness tolerance on a face (mm)
-- A feature with no tolerance is evaluated as IT 12 (general tolerance ISO 2768-m).
CREATE TABLE feature_operation_rules (
    rule_id         TEXT PRIMARY KEY,            -- 'HOLE-020'
    feature_type    TEXT NOT NULL REFERENCES feature_types,
    priority        SMALLINT NOT NULL,
    conditions      JSONB NOT NULL DEFAULT '{}'::jsonb,
    description     TEXT NOT NULL,
    source_id       TEXT NOT NULL REFERENCES data_sources,
    UNIQUE (feature_type, priority)
);

-- size_rule vocabulary (how to compute the tool size for that step):
--   'D'                 = feature diameter / width
--   'D_MINUS_P'         = tap drill for cutting tap (metric_threads.tap_drill_cut_mm)
--   'D_MINUS_HALF_P'    = tap drill for forming tap (metric_threads.tap_drill_form_mm)
--   'REAM_PREDRILL'     = D - ream_allowances (mid value), rounded down to 0.1
--   'BORE_PREDRILL'     = D - 2*size_param  (size_param = radial stock, mm)
--   'CLEARANCE_MEDIUM'  = fastener_holes.clearance_medium_mm
--   'CBORE_DIA'         = fastener_holes.cbore_dia_mm (or feature D if given)
--   'SPOT_FOR_D'        = smallest spot drill with dc >= D + 2*0.2 (chamfer) else largest <= 12
--   'CORNER_RADIUS_LIMIT' = end mill dc <= 2 * inner corner radius (0.8 factor), else feature D
--   'CSK_DIA'           = countersink dc >= countersink diameter on the drawing
--   'CONCAVE_RADIUS_LIMIT' = ball / tool radius <= smallest concave radius on the surface
--   'NOSE_RADIUS_LIMIT' = turning insert nose radius <= smallest inner radius on the profile
--   'WIDTH_FRACTION'    = end mill dc <= size_param * slot width (rough), finish with smaller tool
--   'PITCH'             = threading tool must match the feature pitch
--   'WIDTH_LE'          = grooving insert cw <= groove width
--   'PARTOFF_WIDTH'     = parting insert cw from bar dia: <=25 -> 2, <=50 -> 3, <=80 -> 4, else 5 mm
--   'ANY'               = size not constrained by the feature
CREATE TABLE rule_operations (
    rule_id         TEXT NOT NULL REFERENCES feature_operation_rules ON DELETE CASCADE,
    seq             SMALLINT NOT NULL,
    operation       TEXT NOT NULL REFERENCES operation_types,
    preferred_tool_type TEXT REFERENCES tool_types,   -- null = use operation_tool_types preference
    size_rule       TEXT NOT NULL,
    size_param      NUMERIC(6,3),
    optional        BOOLEAN NOT NULL DEFAULT FALSE,
    note            TEXT,
    PRIMARY KEY (rule_id, seq)
);

-- ---------------------------------------------------------------------
-- F. Cutting data (starting values for Module 4 time estimates)
-- ---------------------------------------------------------------------
CREATE TABLE material_cutting_classes (           -- groups of VDI groups that share cutting data
    cutting_class   TEXT PRIMARY KEY,             -- 'P_LOW','P_MED','M_AUST',...
    iso_group       CHAR(1) NOT NULL REFERENCES iso_material_groups,
    vdi_groups      NUMERIC(4,1)[] NOT NULL,
    description     TEXT NOT NULL
);

CREATE TABLE cutting_data (
    cutting_data_id TEXT PRIMARY KEY,
    tool_family     TEXT NOT NULL,               -- 'DRILL_CARBIDE','TAP_HSSE','TURN_INSERT',... (see docs)
    substrate_code  TEXT REFERENCES tool_substrates,
    cutting_class   TEXT NOT NULL REFERENCES material_cutting_classes,
    application     TEXT NOT NULL DEFAULT 'general',   -- 'general' | 'finish' | 'medium' | 'rough' | 'slot' | 'side'
    dia_over_mm     NUMERIC(6,2) NOT NULL DEFAULT 0,
    dia_upto_mm     NUMERIC(6,2) NOT NULL DEFAULT 9999,
    vc_min          NUMERIC(6,1) NOT NULL,       -- m/min
    vc_max          NUMERIC(6,1) NOT NULL,
    feed_kind       TEXT NOT NULL CHECK (feed_kind IN ('fn_mm_rev','fz_mm_tooth','pitch')),
    feed_min        NUMERIC(6,3),
    feed_max        NUMERIC(6,3),
    ap_min_mm       NUMERIC(6,2),
    ap_max_mm       NUMERIC(6,2),
    ae_note         TEXT,
    confidence      TEXT NOT NULL CHECK (confidence IN ('vendor_published','cross_checked_range','engineering_estimate')),
    source_id       TEXT NOT NULL REFERENCES data_sources,
    note            TEXT,
    CHECK (vc_min <= vc_max),
    CHECK (feed_min IS NULL OR feed_max IS NULL OR feed_min <= feed_max)
);
CREATE INDEX idx_cutting_lookup ON cutting_data (tool_family, cutting_class, application);

-- ---------------------------------------------------------------------
-- G. Machines & shop
-- ---------------------------------------------------------------------
CREATE TABLE machine_types (
    machine_type    TEXT PRIMARY KEY,            -- 'VMC_3AX','CNC_LATHE_2AX',...
    name            TEXT NOT NULL,
    machine_kind    TEXT NOT NULL CHECK (machine_kind IN ('milling','turning','both')),
    description     TEXT NOT NULL
);

CREATE TABLE machine_type_operations (
    machine_type    TEXT NOT NULL REFERENCES machine_types,
    operation       TEXT NOT NULL REFERENCES operation_types,
    PRIMARY KEY (machine_type, operation)
);

CREATE TABLE machines (
    machine_code    TEXT PRIMARY KEY,
    machine_type    TEXT NOT NULL REFERENCES machine_types,
    origin          TEXT NOT NULL DEFAULT 'catalogue' CHECK (origin IN ('catalogue','user_entered')),
    make            TEXT,
    model           TEXT,
    is_generic_profile BOOLEAN NOT NULL DEFAULT FALSE,   -- 'typical VMC' profile rather than a named model
    controller      TEXT,
    axes            SMALLINT,
    spindle_interface TEXT,                      -- 'BT40', 'A2-6'
    max_rpm         INTEGER,
    spindle_power_kw NUMERIC(5,1),
    -- milling machines
    x_travel_mm     INTEGER, y_travel_mm INTEGER, z_travel_mm INTEGER,
    table_l_mm      INTEGER, table_w_mm INTEGER, max_table_load_kg INTEGER,
    atc_capacity    SMALLINT,
    max_tool_dia_mm INTEGER,
    max_tool_len_mm INTEGER,
    through_spindle_coolant BOOLEAN,
    -- lathes
    chuck_size_mm   INTEGER,
    max_turning_dia_mm INTEGER,
    max_turning_len_mm INTEGER,
    bar_capacity_mm INTEGER,
    turret_stations SMALLINT,
    tool_shank_mm   TEXT,                        -- '25x25'
    max_boring_bar_mm INTEGER,
    live_tooling    BOOLEAN,
    positioning_accuracy_mm NUMERIC(6,4),
    source_id       TEXT NOT NULL REFERENCES data_sources,
    note            TEXT
);

-- Module 3 ("set up your shop"): two steps
--   Step 1  OWNED      : which tools / machines the shop owns      -> qty_owned
--   Step 2  FREE NOW   : how many of those are usable right now     -> qty_available (<= qty_owned)
-- Until user profiles exist, everybody works on ONE shared shop (shops.is_default = true, 'DEV-SHARED').
-- Later each user/company gets its own shops row; no table changes needed.
CREATE TABLE shops (
    shop_code       TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    city            TEXT,
    is_sample       BOOLEAN NOT NULL DEFAULT FALSE,     -- demo / test data
    is_default      BOOLEAN NOT NULL DEFAULT FALSE,     -- the shared dev shop the app opens by default
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX one_default_shop ON shops (is_default) WHERE is_default;

CREATE TABLE shop_machines (
    shop_code       TEXT NOT NULL REFERENCES shops ON DELETE CASCADE,
    machine_code    TEXT NOT NULL REFERENCES machines,
    qty_owned       SMALLINT NOT NULL DEFAULT 1 CHECK (qty_owned > 0),
    qty_available   SMALLINT NOT NULL DEFAULT 1 CHECK (qty_available >= 0),
    unavailable_reason TEXT CHECK (unavailable_reason IN ('running_job','maintenance','breakdown','other')),
    note            TEXT,
    availability_updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    availability_updated_by TEXT NOT NULL DEFAULT 'anonymous',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (shop_code, machine_code),
    CHECK (qty_available <= qty_owned)
);

CREATE TABLE shop_tool_inventory (
    shop_code       TEXT NOT NULL REFERENCES shops ON DELETE CASCADE,
    tool_code       TEXT NOT NULL REFERENCES tools,
    qty_owned       INTEGER NOT NULL DEFAULT 1 CHECK (qty_owned > 0),
    qty_available   INTEGER NOT NULL DEFAULT 1 CHECK (qty_available >= 0),
    unavailable_reason TEXT CHECK (unavailable_reason IN ('in_use','worn','regrind','lost','other')),
    location        TEXT,
    note            TEXT,
    availability_updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    availability_updated_by TEXT NOT NULL DEFAULT 'anonymous',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (shop_code, tool_code),
    CHECK (qty_available <= qty_owned)
);
CREATE INDEX idx_inventory_available ON shop_tool_inventory (shop_code) WHERE qty_available > 0;

-- Append-only log of every Module 3 change (shared editing without logins -> know who changed what)
CREATE TABLE inventory_events (
    event_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shop_code       TEXT NOT NULL REFERENCES shops ON DELETE CASCADE,
    item_kind       TEXT NOT NULL CHECK (item_kind IN ('tool','machine')),
    item_code       TEXT NOT NULL,
    action          TEXT NOT NULL CHECK (action IN ('added','removed','qty_owned_changed','availability_changed','kit_applied')),
    old_value       JSONB,
    new_value       JSONB,
    changed_by      TEXT NOT NULL DEFAULT 'anonymous',
    changed_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_inventory_events_shop_time ON inventory_events (shop_code, changed_at DESC);

-- Starter kits: one-click "typical shop" selections the user can apply, then adjust
CREATE TABLE starter_kits (
    kit_code        TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    description     TEXT NOT NULL,
    source_id       TEXT NOT NULL REFERENCES data_sources
);
CREATE TABLE starter_kit_tools (
    kit_code        TEXT NOT NULL REFERENCES starter_kits ON DELETE CASCADE,
    tool_code       TEXT NOT NULL REFERENCES tools,
    qty             INTEGER NOT NULL DEFAULT 1 CHECK (qty > 0),
    PRIMARY KEY (kit_code, tool_code)
);
CREATE TABLE starter_kit_machines (
    kit_code        TEXT NOT NULL REFERENCES starter_kits ON DELETE CASCADE,
    machine_code    TEXT NOT NULL REFERENCES machines,
    qty             SMALLINT NOT NULL DEFAULT 1 CHECK (qty > 0),
    PRIMARY KEY (kit_code, machine_code)
);

-- FUTURE SCOPE (table reserved now, no API in Module 3):
-- a user owns a tool that is not in the catalogue -> ticket for the C2P admin.
-- An AI assistant may pre-fill specs from the web; they stay 'unverified' until an admin approves,
-- and Module 4 must never rely on an unverified tool without warning the user.
CREATE TABLE tool_requests (
    request_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shop_code       TEXT NOT NULL REFERENCES shops ON DELETE CASCADE,
    requested_name  TEXT NOT NULL,
    vendor          TEXT,
    vendor_ordering_code TEXT,
    user_description TEXT,
    ai_filled_specs JSONB,                       -- what the assistant found (unverified)
    ai_source_urls  TEXT[],
    status          TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','verified','rejected')),
    verified_tool_code TEXT REFERENCES tools,    -- set when an admin adds it to the catalogue
    admin_note      TEXT,
    created_by      TEXT NOT NULL DEFAULT 'anonymous',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at     TIMESTAMPTZ
);

-- Warnings shown on the Module 3 setup screen (read-only view; the API just selects from it)
--   insert_without_holder : owned inserts with no owned holder / body that accepts them
--   holder_without_insert : owned holders / cutter bodies with no owned insert that fits
--   no_machine_for_tool   : owned tools whose machine kind (milling / turning) no owned machine provides
CREATE VIEW shop_inventory_warnings AS
WITH owned AS (
    SELECT i.shop_code, t.tool_code, t.name, t.tool_type, t.insert_interface, tt.is_insert, tt.is_holder, tt.machine_kind
    FROM shop_tool_inventory i JOIN tools t USING (tool_code) JOIN tool_types tt ON tt.tool_type = t.tool_type
),
shop_kinds AS (
    SELECT DISTINCT sm.shop_code, mt.machine_kind
    FROM shop_machines sm JOIN machines m USING (machine_code) JOIN machine_types mt ON mt.machine_type = m.machine_type
)
SELECT o.shop_code, 'insert_without_holder' AS warning, o.tool_code, o.name,
       'No owned holder accepts this insert (interface ' || o.insert_interface || ')' AS message
FROM owned o
WHERE o.is_insert AND o.insert_interface IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM owned h WHERE h.shop_code = o.shop_code AND h.is_holder AND h.insert_interface = o.insert_interface)
UNION ALL
SELECT o.shop_code, 'holder_without_insert', o.tool_code, o.name,
       'No owned insert fits this holder (interface ' || o.insert_interface || ')'
FROM owned o
WHERE o.is_holder AND o.insert_interface IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM owned i WHERE i.shop_code = o.shop_code AND i.is_insert AND i.insert_interface = o.insert_interface)
UNION ALL
SELECT o.shop_code, 'no_machine_for_tool', o.tool_code, o.name,
       'This is a ' || o.machine_kind || ' tool but no owned machine does ' || o.machine_kind
FROM owned o
WHERE o.machine_kind IN ('milling', 'turning')
  AND NOT EXISTS (SELECT 1 FROM shop_kinds k WHERE k.shop_code = o.shop_code AND k.machine_kind IN (o.machine_kind, 'both'));
