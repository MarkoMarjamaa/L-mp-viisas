# -*- coding: utf-8 -*-
"""SQLite-tietokanta ja versioitu siirtymäkehys.

Taulu db_version sisältää tiedon kannan versiosta; avauksen yhteydessä
kanta päivitetään automaattisesti uusimpaan versioon siirtymäfunktioiden
(pyydä -> koodata, jos uusia versioita tarvitaan) avulla.
"""

import os
import sqlite3

DB_PATH = os.environ.get(
    'LAMPOVIISAS_DB',
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lampoviisas.db'))


def _v1(conn):
    """Versio 1: materiaalipuu (materiaali + osamateriaaliviitteet)."""
    conn.executescript("""
    CREATE TABLE material (
        id            TEXT PRIMARY KEY,
        name          TEXT NOT NULL,
        kind          TEXT NOT NULL DEFAULT 'simple' CHECK (kind IN ('simple','composite')),
        price_m2      REAL,               -- suora hinta €/m2 (manual)
        price_kpl     REAL,               -- hinta €/kpl
        m2_kpl        REAL,               -- m2 / kpl
        u_direct      REAL,               -- suora U-arvo W/m2K
        lambda_       REAL,               -- lämmönjohtavuus W/mK
        thickness_mm  REAL,               -- paksuus mm
        rsi           REAL,               -- yhdistelmän sisäpintavastus (oletus 0,13)
        rse           REAL,               -- yhdistelmän ulkopintavastus (oletus 0,04)
        notes         TEXT,
        created_at    TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE component (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        parent_id  TEXT NOT NULL REFERENCES material(id) ON DELETE CASCADE,
        child_id   TEXT NOT NULL REFERENCES material(id),
        layer      INTEGER NOT NULL DEFAULT 1,   -- kerros: sama kerros = rinnakkain,
                                                -- eri kerrokset = peräkkäin
        share      REAL NOT NULL DEFAULT 1.0,    -- osuus (f) kerroksen sisällä
        position   INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX idx_component_parent ON component(parent_id);
    """)


def _v2(conn):
    """Versio 2: asunnot = pinnat (materiaali + koot + alapinnat +/-)."""
    conn.executescript("""
    CREATE TABLE surface (
        id           TEXT PRIMARY KEY,
        name         TEXT NOT NULL,
        material_id  TEXT REFERENCES material(id),  -- NULL = pelkkä kokoelma (talo)
        notes        TEXT,
        created_at   TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at   TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE surface_size (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        surface_id  TEXT NOT NULL REFERENCES surface(id) ON DELETE CASCADE,
        x           REAL NOT NULL,
        y           REAL NOT NULL,
        kpl         INTEGER NOT NULL DEFAULT 1
    );
    CREATE INDEX idx_size_surface ON surface_size(surface_id);

    CREATE TABLE surface_part (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        parent_id   TEXT NOT NULL REFERENCES surface(id) ON DELETE CASCADE,
        child_id    TEXT NOT NULL REFERENCES surface(id),
        sign        INTEGER NOT NULL DEFAULT 1 CHECK (sign IN (1,-1)),
        position    INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX idx_part_parent ON surface_part(parent_id);
    """)


def _v3(conn):
    """Versio 3: kustannusrivit (pinta + Keskiarvo K + COP + c/kWh)."""
    conn.executescript("""
    CREATE TABLE cost_row (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        surface_id    TEXT NOT NULL REFERENCES surface(id) ON DELETE CASCADE,
        keskiarvo_k   REAL NOT NULL DEFAULT 0,   -- vuosikeskiarvoinen lämpötilaero K
        cop           REAL NOT NULL DEFAULT 1,   -- lämpöpumpun COP (1 = suorasähkö)
        c_kwh         REAL NOT NULL DEFAULT 0,   -- sähkön kokonaishinta c/kWh (incl. siirto)
        position      INTEGER NOT NULL DEFAULT 0
    );
    """)


# Versio -> siirtymäfunktio. Lisää uusi versio: {3: _v3, ...}
MIGRATIONS = {1: _v1, 2: _v2, 3: _v3}
LATEST_VERSION = max(MIGRATIONS)


def get_current_version(conn):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='db_version'"
    ).fetchone()
    if not row:
        return 0
    return conn.execute("SELECT MAX(version) FROM db_version").fetchone()[0] or 0


def migrate(conn):
    """Päivittää kannan automaattisesti uusimpaan versioon."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS db_version (
            version    INTEGER NOT NULL,
            applied_at TEXT NOT NULL DEFAULT (datetime('now')),
            description TEXT
        )
    """)
    current = get_current_version(conn)
    applied = []
    for ver in sorted(MIGRATIONS):
        if ver > current:
            MIGRATIONS[ver](conn)
            conn.execute(
                "INSERT INTO db_version (version, description) VALUES (?, ?)",
                (ver, f"schema v{ver}"))
            applied.append(ver)
    conn.commit()
    return applied


def get_conn(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    return conn
