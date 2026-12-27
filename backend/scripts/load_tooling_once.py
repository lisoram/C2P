"""
Load the tooling catalogue if the database has none (first start on a server).
Never resets or changes a catalogue that is already there.
"""

import sys

import psycopg
from tooling_db import dsn_from_settings, run

if __name__ == "__main__":
    with psycopg.connect(dsn_from_settings()) as conn:
        loaded = conn.execute("SELECT EXISTS (SELECT 1 FROM tools)").fetchone()[0]
    if loaded:
        print("Tooling catalogue already loaded")
        sys.exit(0)
    sys.exit(run("load", []))
