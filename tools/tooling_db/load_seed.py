"""
Load the C2P tooling reference data into PostgreSQL.

    pip install "psycopg[binary]"
    python scripts/load_seed.py --dsn "postgresql://user:pass@localhost:5432/c2p" [--schema-file schema/001_tooling_reference.sql] [--reset]

* Without --schema-file the tables must already exist (e.g. created by your Alembic migration).
* --reset truncates the tooling tables first (all of them, in reverse load order) so the load is repeatable.
  It REFUSES if a non-sample shop (e.g. DEV-SHARED) has user inventory, unless --force is given,
  because truncating the catalogue cascades into the shop tables.
* Files in seed/ are loaded in their numeric order (01_ ... 27_), which respects foreign keys.
* Each CSV is loaded with COPY; empty cells become NULL.
"""
import argparse, glob, os, re, sys
import psycopg

ap = argparse.ArgumentParser()
ap.add_argument("--dsn", required=True)
ap.add_argument("--seed-dir", default=os.path.join(os.path.dirname(__file__), "..", "seed"))
ap.add_argument("--schema-file")
ap.add_argument("--reset", action="store_true")
ap.add_argument("--force", action="store_true", help="allow --reset even when non-sample shops hold user data")
args = ap.parse_args()

files = sorted(glob.glob(os.path.join(args.seed_dir, "[0-9][0-9]_*.csv")))
if not files:
    sys.exit(f"no seed files found in {args.seed_dir}")
tables = [re.sub(r"^\d\d_", "", os.path.basename(f))[:-4] for f in files]

with psycopg.connect(args.dsn) as conn:
    with conn.cursor() as cur:
        if args.schema_file:
            cur.execute(open(args.schema_file, encoding="utf-8").read())
        if args.reset:
            cur.execute("""SELECT count(*) FROM shop_tool_inventory i JOIN shops s USING (shop_code) WHERE NOT s.is_sample""")
            user_rows = cur.fetchone()[0]
            if user_rows and not args.force:
                sys.exit(f"refusing --reset: {user_rows} user inventory rows exist in non-sample shops (e.g. DEV-SHARED); "
                         "--reset would delete them. Re-run with --force if that is really intended.")
            cur.execute("TRUNCATE " + ", ".join(reversed(tables)) + " CASCADE")
        for path, table in zip(files, tables):
            with open(path, encoding="utf-8") as f:
                header = f.readline().strip()
                cols = ", ".join(header.split(","))
                with cur.copy(f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv)") as copy:
                    for chunk in iter(lambda: f.read(1 << 16), ""):
                        copy.write(chunk)
            cur.execute(f"SELECT count(*) FROM {table}")
            print(f"{table:32s} {cur.fetchone()[0]:>7d} rows")
    conn.commit()
print("done")
