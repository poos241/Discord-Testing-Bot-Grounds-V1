"""Postgres storage for the Minecraft relay (built 2026-11-19, v1).

Three tables (see web/blueprints/minecraft.py for the HTTP side):
  - mc_chat_log: every relayed chat line, all three sources.
  - mc_relay_queue: Discord/web -> MC messages the plugin polls for.
  - mc_relay_settings: per-guild relay channel + enabled flag, plus
    the plugin heartbeat (last_poll_at + last_online). Round 2 adds
    link/status-board columns (link_channel_id, report_channel_id,
    report_role_id, status_channel_id, status_interval_minutes,
    status_message_id, status_enabled, max_players).
Round 2 also adds:
  - mc_link_accounts: one Discord <-> Minecraft link per user.
  - mc_link_reports: reports filed against a linked account.
Round 3 (2026-11-21) also adds:
  - mc_whitelist_seen: UUIDs seen online (the only whitelist
    signal -- see record_poll).
Havenly Nexus 1.3.0 (2026-12-02) also adds:
  - mc_regions: protected rectangles + per-action toggles.
  - mc_locks: locked containers + member lists.
  - mc_hopper_links: hoppers feeding locked containers.
  MC permission nodes live in the existing command_permissions
  table (see MC_PERMISSION_NODES below) -- no new table.
Schematics (2026-12-12) also add:
  - mc_schematics: WorldEdit .schem files shared between the
    Minecraft page and the mod. Files live on disk under
    web/uploads/mc_schematics; the row stores the filename only.
    This table is NOT in _TABLE_DDL: it is created by the manual
    DDL in web/services/mc_schematics.sql, and every schematic
    method degrades with SchematicTableMissing until it exists.

Connection model: same as cogs/Sticky/database.py -- one lazily
created psycopg connection, serialised by a threading.Lock. The
schema is created once on first use (CREATE TABLE IF NOT EXISTS),
and the live tables were also created explicitly with psql at
deploy time -- new tables do NOT auto-create on boot
(setup_database() is never called anywhere). The matching
SQLAlchemy tables live in data/DB/models.py (schema parity only).

Retention: mc_chat_log rows older than 7 days are pruned on insert
(cheap DELETE on created_at); delivered queue rows older than 24 h
are pruned on poll.
"""

import datetime
import json
import os
import re
import threading
import uuid

import psycopg
from psycopg.rows import dict_row

from data.DB.db import get_psycopg_conninfo

RETENTION_CHAT_DAYS = 7
RETENTION_QUEUE_HOURS = 24

_TABLE_DDL = (
    """
    CREATE TABLE IF NOT EXISTS mc_chat_log (
        id BIGSERIAL PRIMARY KEY,
        event_id TEXT UNIQUE NOT NULL,
        source TEXT NOT NULL,
        author_name TEXT NOT NULL,
        author_discord_id BIGINT,
        player_uuid UUID,
        message TEXT NOT NULL,
        sent_at TIMESTAMPTZ NOT NULL,
        relayed_to_discord BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mc_relay_queue (
        id BIGSERIAL PRIMARY KEY,
        event_id TEXT UNIQUE NOT NULL,
        source TEXT NOT NULL,
        author_name TEXT NOT NULL,
        author_discord_id BIGINT,
        message TEXT NOT NULL,
        sent_at TIMESTAMPTZ NOT NULL,
        delivered BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mc_relay_settings (
        guild_id BIGINT PRIMARY KEY,
        channel_id BIGINT,
        enabled BOOLEAN NOT NULL DEFAULT TRUE,
        last_poll_at TIMESTAMPTZ,
        last_online JSONB,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    # Round 2 (2026-11-19): linking + status-board columns on
    # mc_relay_settings. ALTER ... ADD COLUMN IF NOT EXISTS, same
    # pattern as sticky -- never drop/recreate the table.
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS link_channel_id BIGINT
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS report_channel_id BIGINT
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS report_role_id BIGINT
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS status_channel_id BIGINT
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS status_interval_minutes INT
    DEFAULT 5
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS status_message_id BIGINT
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS status_enabled BOOLEAN
    DEFAULT FALSE
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS max_players INT
    """,
    # Section 7 (2026-11-21): the merged plugin v1.2.0 heartbeat
    # also reports its own player count, the server version and
    # the uptime, so the status board can show them. NULL = no
    # v1.2.0 plugin has ever reported (v1.1.0 on Apex sends none
    # of these). Same ALTERs in the Helper cog (cogs/MCRelay.py).
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS player_count INT
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS server_version TEXT
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS uptime_seconds BIGINT
    """,
    # Item 5 (2026-11-21): whitelisted + banned lists reported by
    # plugin v1.2.0+ in the poll heartbeat, so the /userinfo panel
    # can show true whitelist/ban status. NULL = never reported
    # (old plugin); an empty list = reported, nobody on it. The
    # main bot's admin_cog carries the same ALTERs; IF NOT EXISTS
    # keeps both sides idempotent. Never drop/recreate the table.
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS whitelisted JSONB
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS banned_players JSONB
    """,
    # Sections 3 + 6 (2026-11-21): the unlink-request role (a NEW
    # setting -- never silently reuse the report role) and the done
    # channel reports are copied to when marked done. Same ALTERs
    # in cogs/MCRelay.py; the live columns were also added
    # explicitly with psql at deploy time.
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS unlink_request_role_id BIGINT
    """,
    """
    ALTER TABLE mc_relay_settings
    ADD COLUMN IF NOT EXISTS done_channel_id BIGINT
    """,
    # Section 6 (2026-11-21): reports get a done state, so they
    # can move to the done list (web UI + done channel + this
    # column). Same ALTERs in cogs/MCRelay.py.
    """
    ALTER TABLE mc_link_reports
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'open'
    """,
    """
    ALTER TABLE mc_link_reports
    ADD COLUMN IF NOT EXISTS done_at TIMESTAMPTZ
    """,
    """
    ALTER TABLE mc_link_reports
    ADD COLUMN IF NOT EXISTS done_by BIGINT
    """,
    """
    ALTER TABLE mc_link_reports
    ADD COLUMN IF NOT EXISTS done_by_name TEXT
    """,
    # Round 2: Discord <-> Minecraft account links, one row per
    # Discord user (a UUID can only be linked to one user).
    """
    CREATE TABLE IF NOT EXISTS mc_link_accounts (
        guild_id BIGINT NOT NULL,
        discord_id BIGINT NOT NULL,
        mc_uuid UUID NOT NULL,
        mc_name TEXT NOT NULL,
        linked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (guild_id, discord_id),
        UNIQUE (mc_uuid)
    )
    """,
    # Round 2: reports filed against a linked account (from the
    # report channel / link flow; staff review on the webUI).
    """
    CREATE TABLE IF NOT EXISTS mc_link_reports (
        id BIGSERIAL PRIMARY KEY,
        guild_id BIGINT NOT NULL,
        discord_id BIGINT NOT NULL,
        discord_name TEXT,
        mc_name TEXT,
        reason TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    # Round 3 (2026-11-21): UUIDs seen online on the server, as
    # reported by the plugin's poll. Whitelist is ON, so a player
    # who got in must be whitelisted (or an op) -- this is the
    # only whitelist signal the system has: the plugin never sends
    # the whitelist itself, and no whitelist table exists
    # anywhere else. The Helper cog reads it (is_known_whitelisted)
    # to decide whether to ask a player about the whitelist after
    # a name update. Same DDL as cogs/MCRelay.py; the live table
    # was also created explicitly with psql at deploy time.
    """
    CREATE TABLE IF NOT EXISTS mc_whitelist_seen (
        guild_id BIGINT NOT NULL,
        mc_uuid UUID NOT NULL,
        mc_name TEXT NOT NULL,
        first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (guild_id, mc_uuid)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_mc_chat_log_created
    ON mc_chat_log(created_at)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_mc_relay_queue_delivered
    ON mc_relay_queue(delivered, id)
    """,
    # Havenly Nexus 1.3.0 (2026-12-02): protected regions, locked
    # containers, hopper links. Regions/locks are server-wide (one
    # MC server), so no guild_id column; the poll returns all rows.
    # Toggles live in one JSONB column; the service normalises the
    # four keys to booleans (missing = false) on every read.
    """
    CREATE TABLE IF NOT EXISTS mc_regions (
        id BIGSERIAL PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        world TEXT NOT NULL,
        min_x INT NOT NULL,
        min_y INT NOT NULL,
        min_z INT NOT NULL,
        max_x INT NOT NULL,
        max_y INT NOT NULL,
        max_z INT NOT NULL,
        toggles JSONB NOT NULL DEFAULT '{}'::jsonb,
        build_permission TEXT NOT NULL
            DEFAULT 'havenly.mc.region.build',
        created_by_uuid UUID,
        created_by_name TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mc_locks (
        world TEXT NOT NULL,
        x INT NOT NULL,
        y INT NOT NULL,
        z INT NOT NULL,
        owner_uuid UUID NOT NULL,
        owner_name TEXT NOT NULL,
        members JSONB NOT NULL DEFAULT '[]'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (world, x, y, z)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mc_hopper_links (
        hopper_world TEXT NOT NULL,
        hopper_x INT NOT NULL,
        hopper_y INT NOT NULL,
        hopper_z INT NOT NULL,
        container_world TEXT NOT NULL,
        container_x INT NOT NULL,
        container_y INT NOT NULL,
        container_z INT NOT NULL,
        owner_uuid UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (hopper_world, hopper_x, hopper_y, hopper_z)
    )
    """,
)

# Havenly Nexus 1.3.0 permission nodes. Stored as `command` values
# in the existing command_permissions table (see below) -- the
# column is plain TEXT, so the dotted names fit with no schema
# change. They are NOT Discord commands, so they stay out of
# GRANTABLE_COMMANDS / the /perm pickers; the Minecraft page and
# the in-game grant command manage them.
MC_PERMISSION_NODES = (
    "havenly.mc.region.build",
    "havenly.mc.region.manage",
    "havenly.mc.lock.bypass",
    "havenly.mc.edit",
    "havenly.mc.fly",
    "havenly.mc.vanish",
    "havenly.mc.haven",
)
MC_REGION_BUILD = "havenly.mc.region.build"
MC_REGION_MANAGE = "havenly.mc.region.manage"
MC_LOCK_BYPASS = "havenly.mc.lock.bypass"
MC_EDIT = "havenly.mc.edit"
MC_FLY = "havenly.mc.fly"
MC_VANISH = "havenly.mc.vanish"
MC_HAVEN = "havenly.mc.haven"

# Region-manager seed: Emily + the Little Haven owner, on both
# guilds (the only live link row is in the test guild, and perms
# resolve through the link's guild). Same pair as the game-DB /
# dbtool-head seeds.
SEED_MC_MANAGERS = (287282266261159937, 762550157765902356)
SEED_MC_MANAGER_GUILDS = (1318042499784249415, 557680433245061130)

_TOGGLE_KEYS = (
    "allow_doors", "allow_buttons",
    "allow_containers", "allow_levers",
    "allow_mobs", "allow_lightning",
)

_CHAT_COLS = (
    "id, event_id, source, author_name, author_discord_id,"
    " player_uuid, message,"
    " (extract(epoch from sent_at) * 1000)::bigint AS sent_at_ms,"
    " relayed_to_discord,"
    " (extract(epoch from created_at) * 1000)::bigint AS created_at_ms"
)


_SETTINGS_COLS = (
    "guild_id, channel_id, enabled,"
    " link_channel_id, report_channel_id, report_role_id,"
    " unlink_request_role_id, done_channel_id,"
    " status_channel_id, status_interval_minutes,"
    " status_message_id, status_enabled, max_players,"
    " player_count, server_version, uptime_seconds,"
    " whitelisted, banned_players,"
    " (extract(epoch from last_poll_at) * 1000)::bigint"
    "   AS last_poll_at_ms,"
    " last_online,"
    " (extract(epoch from updated_at) * 1000)::bigint"
    "   AS updated_at_ms"
)


_REPORT_COLS = (
    "id, guild_id, discord_id, discord_name, mc_name, reason,"
    " status,"
    " (extract(epoch from done_at) * 1000)::bigint AS done_at_ms,"
    " done_by, done_by_name,"
    " (extract(epoch from created_at) * 1000)::bigint"
    "   AS created_at_ms"
)


def _row_to_settings(row):
    """One mc_relay_settings row as JSON (IDs as strings, counts
    as ints). New round-2 columns may be NULL on old rows."""
    if row is None:
        return None
    out = dict(row)
    out["guild_id"] = str(out["guild_id"])
    for key in ("channel_id", "link_channel_id",
                "report_channel_id", "report_role_id",
                "unlink_request_role_id", "done_channel_id",
                "status_channel_id", "status_message_id"):
        out[key] = (
            str(out[key]) if out.get(key) is not None else None)
    out["enabled"] = bool(out["enabled"])
    out["status_enabled"] = bool(out.get("status_enabled"))
    out["status_interval_minutes"] = (
        int(out["status_interval_minutes"])
        if out.get("status_interval_minutes") is not None else None)
    out["max_players"] = (
        int(out["max_players"])
        if out.get("max_players") is not None else None)
    out["player_count"] = (
        int(out["player_count"])
        if out.get("player_count") is not None else None)
    out["uptime_seconds"] = (
        int(out["uptime_seconds"])
        if out.get("uptime_seconds") is not None else None)
    out["server_version"] = out.get("server_version") or None
    out["last_poll_at_ms"] = (
        int(out["last_poll_at_ms"])
        if out["last_poll_at_ms"] is not None else None)
    out["last_online"] = out["last_online"] or []
    out["updated_at_ms"] = int(out["updated_at_ms"])
    return out


def _row_to_link(row):
    """One mc_link_accounts row as JSON (IDs as strings)."""
    if row is None:
        return None
    out = dict(row)
    out["guild_id"] = str(out["guild_id"])
    out["discord_id"] = str(out["discord_id"])
    out["mc_uuid"] = str(out["mc_uuid"])
    out["linked_at_ms"] = int(out["linked_at_ms"])
    out["updated_at_ms"] = int(out["updated_at_ms"])
    return out


def _row_to_report(row):
    """One mc_link_reports row as JSON (IDs as strings)."""
    if row is None:
        return None
    out = dict(row)
    out["id"] = int(out["id"])
    out["guild_id"] = str(out["guild_id"])
    out["discord_id"] = str(out["discord_id"])
    out["created_at_ms"] = int(out["created_at_ms"])
    out["done_at_ms"] = (
        int(out["done_at_ms"])
        if out.get("done_at_ms") is not None else None)
    out["done_by"] = (
        str(out["done_by"])
        if out.get("done_by") is not None else None)
    out["status"] = out.get("status") or "open"
    return out


def _row_to_chat(row):
    """One mc_chat_log row as JSON (all IDs as strings)."""
    if row is None:
        return None
    out = dict(row)
    out["id"] = int(out["id"])
    out["author_discord_id"] = (
        str(out["author_discord_id"])
        if out["author_discord_id"] is not None else None)
    out["player_uuid"] = (
        str(out["player_uuid"])
        if out["player_uuid"] is not None else None)
    out["sent_at_ms"] = int(out["sent_at_ms"])
    out["created_at_ms"] = int(out["created_at_ms"])
    out["relayed_to_discord"] = bool(out["relayed_to_discord"])
    return out


def _clean_toggles(raw):
    """A toggles dict with every toggle key as a boolean.
    Missing or non-boolean values read as False (the mod's
    default)."""
    toggles = raw if isinstance(raw, dict) else {}
    return {key: bool(toggles.get(key)) for key in _TOGGLE_KEYS}


_REGION_COLS = (
    "id, name, world, min_x, min_y, min_z, max_x, max_y, max_z,"
    " toggles, build_permission,"
    " created_by_uuid, created_by_name,"
    " (extract(epoch from created_at) * 1000)::bigint"
    "   AS created_at_ms,"
    " (extract(epoch from updated_at) * 1000)::bigint"
    "   AS updated_at_ms"
)


def _row_to_region(row):
    """One mc_regions row as JSON (the poll's region shape)."""
    if row is None:
        return None
    out = dict(row)
    out["id"] = int(out["id"])
    out["toggles"] = _clean_toggles(out.get("toggles"))
    out["created_by_uuid"] = (
        str(out["created_by_uuid"])
        if out.get("created_by_uuid") is not None else None)
    out["created_at_ms"] = int(out["created_at_ms"])
    out["updated_at_ms"] = int(out["updated_at_ms"])
    return out


_LOCK_COLS = (
    "world, x, y, z, owner_uuid, owner_name, members,"
    " (extract(epoch from created_at) * 1000)::bigint"
    "   AS created_at_ms,"
    " (extract(epoch from updated_at) * 1000)::bigint"
    "   AS updated_at_ms"
)


def _row_to_lock(row):
    """One mc_locks row as JSON (the poll's lock shape)."""
    if row is None:
        return None
    out = dict(row)
    out["owner_uuid"] = str(out["owner_uuid"])
    members = out.get("members") or []
    out["members"] = [str(m) for m in members]
    out["created_at_ms"] = int(out["created_at_ms"])
    out["updated_at_ms"] = int(out["updated_at_ms"])
    return out


_HOPPER_COLS = (
    "hopper_world, hopper_x, hopper_y, hopper_z,"
    " container_world, container_x, container_y, container_z,"
    " owner_uuid,"
    " (extract(epoch from created_at) * 1000)::bigint"
    "   AS created_at_ms"
)


def _row_to_hopper(row):
    """One mc_hopper_links row as JSON (the poll's hopper
    shape)."""
    if row is None:
        return None
    out = dict(row)
    out["owner_uuid"] = str(out["owner_uuid"])
    out["created_at_ms"] = int(out["created_at_ms"])
    return out


# Schematics: 16 MB cap on the decoded .schem file, both the
# web upload and the mod save. Files live under
# web/uploads/mc_schematics, named <uuid4 hex>.schem; the DB
# row stores that filename only, never a user-supplied path
# (same pattern as game-item photos in web/services/game_db.py).
SCHEMATIC_MAX_BYTES = 16 * 1024 * 1024
SCHEMATIC_NAME_MAX = 128
_BOT_DIR = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCHEMATIC_DIR = os.path.join(
    _BOT_DIR, "web", "uploads", "mc_schematics")

_SCHEMATIC_NAME_RE = re.compile(r"^[A-Za-z0-9 _.\-]+$")


class SchematicTableMissing(Exception):
    """mc_schematics has not been created yet (manual DDL in
    web/services/mc_schematics.sql). Callers turn this into a
    clear 503 instead of crashing the page."""


class SchematicOwnerConflict(Exception):
    """A schematic name is already taken by someone else."""


def sanitize_schematic_name(raw):
    """(name, error) -- a schematic name with any trailing
    .schem stripped. Only letters, numbers, spaces, dots,
    dashes and underscores; no path separators, no leading
    dot, at least one letter or number, max 128 chars."""
    if not isinstance(raw, str):
        return None, "Schematic name is required."
    name = raw.strip()
    if "/" in name or "\\" in name:
        return None, (
            "Schematic names cannot contain path separators.")
    if name.lower().endswith(".schem"):
        name = name[:-len(".schem")].strip()
    if not name:
        return None, "Schematic name is required."
    if len(name) > SCHEMATIC_NAME_MAX:
        return None, (
            "Schematic name is too long: %d characters, the"
            " limit is %d." % (len(name), SCHEMATIC_NAME_MAX))
    if not _SCHEMATIC_NAME_RE.match(name):
        return None, (
            "Schematic names may only use letters, numbers,"
            " spaces, dots, dashes and underscores.")
    if name.startswith(".") or not any(
            ch.isalnum() for ch in name):
        return None, "That is not a usable schematic name."
    return name, None


_SCHEMATIC_COLS = (
    "id, name, filename, size_bytes,"
    " uploaded_by_discord_id, uploaded_by_mc_uuid,"
    " uploaded_by_name, source,"
    " (extract(epoch from created_at) * 1000)::bigint"
    "   AS created_at_ms,"
    " (extract(epoch from updated_at) * 1000)::bigint"
    "   AS updated_at_ms"
)


def _row_to_schematic(row):
    """One mc_schematics row as JSON. name has no .schem
    extension; size is bytes; created_at is ISO 8601 UTC and
    created_at_ms the same instant in millis."""
    if row is None:
        return None
    out = dict(row)
    out["id"] = int(out["id"])
    out["size"] = int(out["size_bytes"])
    out["size_bytes"] = int(out["size_bytes"])
    out["uploaded_by"] = out.get("uploaded_by_name") or ""
    out["uploaded_by_discord_id"] = (
        str(out["uploaded_by_discord_id"])
        if out.get("uploaded_by_discord_id") is not None
        else None)
    out["uploaded_by_mc_uuid"] = (
        str(out["uploaded_by_mc_uuid"])
        if out.get("uploaded_by_mc_uuid") is not None else None)
    out["created_at_ms"] = int(out["created_at_ms"])
    out["updated_at_ms"] = int(out["updated_at_ms"])
    out["created_at"] = datetime.datetime.fromtimestamp(
        out["created_at_ms"] / 1000,
        datetime.timezone.utc).isoformat()
    return out


def schematic_file_path(filename):
    """Full path of a stored schematic file, or None when the
    stored filename would escape SCHEMATIC_DIR."""
    base = os.path.basename(str(filename or ""))
    if not base or base in (".", ".."):
        return None
    resolved_dir = os.path.realpath(SCHEMATIC_DIR)
    resolved = os.path.realpath(os.path.join(resolved_dir, base))
    if os.path.commonpath([resolved, resolved_dir]) != resolved_dir:
        return None
    return resolved


class MinecraftRelayDatabase:
    """Thread-safe wrapper around the mc_* tables."""

    def __init__(self):
        self._lock = threading.Lock()
        self._conn = None
        self._ready = False

    def _ensure(self):
        """Return a live connection, creating it (and the schema) on
        first use. Caller must hold self._lock."""
        if self._conn is None or self._conn.closed:
            self._conn = psycopg.connect(
                get_psycopg_conninfo(), row_factory=dict_row,
                autocommit=True,
            )
            self._ready = False
        if not self._ready:
            cur = self._conn.cursor()
            for ddl in _TABLE_DDL:
                cur.execute(ddl)
            # Nexus 1.3.0 seed: Emily + the LH owner hold
            # region.manage on both guilds. ON CONFLICT DO
            # NOTHING keeps staff-added rows untouched, and the
            # seed re-applies on a fresh connection, so the two
            # seed holders always hold region.manage -- a
            # permanent floor, same as the web bypass list.
            # (The live rows were also inserted by explicit psql.)
            for guild_id in SEED_MC_MANAGER_GUILDS:
                for discord_id in SEED_MC_MANAGERS:
                    cur.execute(
                        "INSERT INTO command_permissions"
                        " (guild_id, command, target_type,"
                        "  target_id, allowed, created_by)"
                        " VALUES (%s, %s, 'user', %s, 1, %s)"
                        " ON CONFLICT (guild_id, command,"
                        "  target_type, target_id) DO NOTHING",
                        (str(guild_id), MC_REGION_MANAGE,
                         str(discord_id), str(SEED_MC_MANAGERS[0])),
                    )
            cur.close()
            self._ready = True
        return self._conn

    # ----- chat log -----

    def insert_chat(self, event_id, source, author_name,
                    author_discord_id, player_uuid, message,
                    sent_at_ms, relayed_to_discord=False):
        """Insert one chat line. Returns the row dict, or None when
        event_id was already seen (dedup -- the caller answers 409).
        Prunes log rows older than 7 days on the same call."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "INSERT INTO mc_chat_log"
                " (event_id, source, author_name, author_discord_id,"
                "  player_uuid, message, sent_at, relayed_to_discord)"
                " VALUES (%s, %s, %s, %s, %s, %s,"
                "         to_timestamp(%s / 1000.0), %s)"
                " ON CONFLICT (event_id) DO NOTHING"
                " RETURNING " + _CHAT_COLS,
                (event_id, source, author_name, author_discord_id,
                 player_uuid, message, int(sent_at_ms),
                 bool(relayed_to_discord)),
            ).fetchone()
            conn.execute(
                "DELETE FROM mc_chat_log WHERE created_at <"
                " now() - (%s || ' days')::interval",
                (str(RETENTION_CHAT_DAYS),),
            )
            return _row_to_chat(row) if row else None

    def event_seen(self, event_id):
        """True when event_id is already in mc_chat_log."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "SELECT 1 FROM mc_chat_log WHERE event_id = %s",
                (event_id,),
            ).fetchone()
            return row is not None

    def mark_relayed(self, log_id, relayed=True):
        """Set relayed_to_discord on a chat-log row."""
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "UPDATE mc_chat_log SET relayed_to_discord = %s"
                " WHERE id = %s",
                (bool(relayed), log_id),
            )

    def get_chat(self, after=0, limit=50):
        """Chat lines in id order. after=0 returns the most recent
        ``limit`` lines (the page's first paint); after>0 returns
        only lines with id > after (live polling)."""
        limit = max(1, min(int(limit or 50), 200))
        with self._lock:
            conn = self._ensure()
            if int(after or 0) > 0:
                rows = conn.execute(
                    "SELECT " + _CHAT_COLS +
                    " FROM mc_chat_log WHERE id > %s"
                    " ORDER BY id ASC LIMIT %s",
                    (int(after), limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM (SELECT " + _CHAT_COLS +
                    " FROM mc_chat_log ORDER BY id DESC LIMIT %s)"
                    " AS recent ORDER BY id ASC",
                    (limit,),
                ).fetchall()
            return [_row_to_chat(r) for r in rows]

    # ----- queue (Discord/web -> MC) -----

    def insert_queue(self, event_id, source, author_name,
                     author_discord_id, message, sent_at_ms):
        """Insert one queue row. Returns the queue id, or None when
        event_id was already queued (dedup)."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "INSERT INTO mc_relay_queue"
                " (event_id, source, author_name, author_discord_id,"
                "  message, sent_at)"
                " VALUES (%s, %s, %s, %s, %s,"
                "         to_timestamp(%s / 1000.0))"
                " ON CONFLICT (event_id) DO NOTHING RETURNING id",
                (event_id, source, author_name, author_discord_id,
                 message, int(sent_at_ms)),
            ).fetchone()
            return int(row["id"]) if row else None

    def queue_seen(self, event_id):
        """True when event_id is already in mc_relay_queue."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "SELECT 1 FROM mc_relay_queue WHERE event_id = %s",
                (event_id,),
            ).fetchone()
            return row is not None

    def poll_queue(self, after=0):
        """Rows with id > after, oldest first, marked delivered so
        they are never re-sent. Delivered rows older than 24 h are
        pruned on the same call."""
        with self._lock:
            conn = self._ensure()
            rows = conn.execute(
                "SELECT id, event_id, source, author_name,"
                " author_discord_id, message,"
                " (extract(epoch from sent_at) * 1000)::bigint"
                "   AS sent_at_ms"
                " FROM mc_relay_queue"
                " WHERE id > %s AND delivered = FALSE"
                " ORDER BY id ASC",
                (int(after or 0),),
            ).fetchall()
            out = []
            for r in rows:
                out.append({
                    "id": int(r["id"]),
                    "event_id": r["event_id"],
                    "source": r["source"],
                    "author_name": r["author_name"],
                    "author_discord_id": (
                        str(r["author_discord_id"])
                        if r["author_discord_id"] is not None
                        else None),
                    "message": r["message"],
                    "sent_at": int(r["sent_at_ms"]),
                })
            if out:
                conn.execute(
                    "UPDATE mc_relay_queue SET delivered = TRUE"
                    " WHERE id = ANY(%s)",
                    ([r["id"] for r in out],),
                )
            conn.execute(
                "DELETE FROM mc_relay_queue WHERE delivered = TRUE"
                " AND created_at < now() - (%s || ' hours')::interval",
                (str(RETENTION_QUEUE_HOURS),),
            )
            return out

    # ----- settings + heartbeat -----

    def get_settings(self, guild_id):
        """The mc_relay_settings row for a guild, or None."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "SELECT " + _SETTINGS_COLS +
                " FROM mc_relay_settings WHERE guild_id = %s",
                (int(guild_id),),
            ).fetchone()
            return _row_to_settings(row)

    def get_settings_with_channel(self):
        """First settings row that has a channel set (the guild the
        relay actually serves), or None. The MC plugin never sends a
        guild id, so the webUI resolves the guild this way."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "SELECT " + _SETTINGS_COLS +
                " FROM mc_relay_settings"
                " WHERE channel_id IS NOT NULL"
                " ORDER BY guild_id LIMIT 1",
            ).fetchone()
            return _row_to_settings(row)

    def get_all_settings(self):
        """Every mc_relay_settings row, for the Portal status page."""
        with self._lock:
            conn = self._ensure()
            rows = conn.execute(
                "SELECT " + _SETTINGS_COLS +
                " FROM mc_relay_settings ORDER BY guild_id",
            ).fetchall()
            return [_row_to_settings(r) for r in rows]

    _UNSET = object()

    def upsert_settings(self, guild_id, channel_id=_UNSET,
                        enabled=None, link_channel_id=_UNSET,
                        report_channel_id=_UNSET,
                        report_role_id=_UNSET,
                        unlink_request_role_id=_UNSET,
                        done_channel_id=_UNSET,
                        status_channel_id=_UNSET,
                        status_interval_minutes=_UNSET,
                        status_message_id=_UNSET,
                        status_enabled=_UNSET,
                        max_players=_UNSET):
        """Create or update the settings row. Only fields that are
        passed are touched -- a field that was not in the request is
        never cleared. channel_id is the one exception to the old
        shape: passing channel_id=None explicitly still clears the
        channel (relay paused), exactly as v1 did; omitting it
        leaves the stored channel alone. enabled=None leaves the
        flag alone. Passing None for a passed round-2 field clears
        that field."""
        new_fields = []
        for name, value in (
                ("link_channel_id", link_channel_id),
                ("report_channel_id", report_channel_id),
                ("report_role_id", report_role_id),
                ("unlink_request_role_id", unlink_request_role_id),
                ("done_channel_id", done_channel_id),
                ("status_channel_id", status_channel_id),
                ("status_interval_minutes", status_interval_minutes),
                ("status_message_id", status_message_id),
                ("status_enabled", status_enabled),
                ("max_players", max_players)):
            if value is not self._UNSET:
                if name in ("status_interval_minutes", "max_players"):
                    value = (
                        int(value) if value is not None else None)
                elif name == "status_enabled":
                    value = (
                        bool(value) if value is not None else None)
                elif value is not None:
                    value = int(value)
                new_fields.append((name, value))
        with self._lock:
            conn = self._ensure()
            insert_cols = ["guild_id"]
            insert_vals = [int(guild_id)]
            updates = []
            update_params = []
            if channel_id is not self._UNSET:
                insert_cols.append("channel_id")
                insert_vals.append(
                    int(channel_id)
                    if channel_id is not None else None)
                updates.append("channel_id = EXCLUDED.channel_id")
            insert_cols.append("enabled")
            insert_vals.append(
                True if enabled is None else bool(enabled))
            updates.append(
                "enabled = COALESCE(%s, mc_relay_settings.enabled)")
            update_params.append(enabled)
            for name, value in new_fields:
                insert_cols.append(name)
                insert_vals.append(value)
                updates.append("%s = EXCLUDED.%s" % (name, name))
            updates.append("updated_at = now()")
            conn.execute(
                "INSERT INTO mc_relay_settings (%s)"
                " VALUES (%s)"
                " ON CONFLICT (guild_id) DO UPDATE SET %s"
                % (", ".join(insert_cols),
                   ", ".join(["%s"] * len(insert_vals)),
                   ", ".join(updates)),
                tuple(insert_vals) + tuple(update_params),
            )
            row = conn.execute(
                "SELECT " + _SETTINGS_COLS +
                " FROM mc_relay_settings WHERE guild_id = %s",
                (int(guild_id),),
            ).fetchone()
            return _row_to_settings(row)

    def record_poll(self, guild_id, online, max_players=None,
                    whitelisted=None, banned=None,
                    player_count=None, server_version=None,
                    uptime_seconds=None):
        """Heartbeat: stamp last_poll_at and the online list on the
        guild's settings row (creating it when there is none).
        max_players (the plugin's player cap, when it reports one)
        is stored alongside; None leaves the stored value alone.

        Round 3: every online player with a UUID is also recorded
        in mc_whitelist_seen (upsert -- first_seen_at is kept from
        the first sighting, last_seen_at and the name refresh).
        Whitelist is ON, so a player who got in must be whitelisted
        (or an op); the Helper cog uses this as its only whitelist
        signal. Entries without a usable UUID are skipped, never
        allowed to fail the heartbeat.

        Item 5 (2026-11-21): whitelisted / banned (plugin v1.2.0+
        heartbeat lists) work like max_players: a reported list --
        even an empty one -- replaces the stored value, None leaves
        it alone, so NULL always means "no v1.2.0 plugin has ever
        reported".

        Section 7 (2026-11-21): player_count / server_version /
        uptime_seconds (merged plugin v1.2.0 heartbeat fields)
        work the same way -- reported replaces, None (v1.1.0
        sends none of them) leaves the stored value alone, so a
        v1.1.0 heartbeat never wipes a v1.2.0 value and NULL
        always means "never reported"."""
        with self._lock:
            conn = self._ensure()
            # Columns actually being written this poll; a list the
            # plugin did not send (None) is left out entirely, so
            # the stored value is untouched.
            cols = ["guild_id", "last_poll_at", "last_online"]
            vals_sql = ["%s", "now()", "%s::jsonb"]
            params = [int(guild_id), json.dumps(online or [])]
            sets = ["last_poll_at = now(),",
                    "last_online = EXCLUDED.last_online,"]
            if max_players is not None:
                cols.append("max_players")
                vals_sql.append("%s")
                params.append(int(max_players))
                sets.append("max_players = EXCLUDED.max_players,")
            if whitelisted is not None:
                cols.append("whitelisted")
                vals_sql.append("%s::jsonb")
                params.append(json.dumps(whitelisted))
                sets.append("whitelisted = EXCLUDED.whitelisted,")
            if banned is not None:
                cols.append("banned_players")
                vals_sql.append("%s::jsonb")
                params.append(json.dumps(banned))
                sets.append(
                    "banned_players = EXCLUDED.banned_players,")
            if player_count is not None:
                cols.append("player_count")
                vals_sql.append("%s")
                params.append(int(player_count))
                sets.append("player_count = EXCLUDED.player_count,")
            if server_version is not None:
                cols.append("server_version")
                vals_sql.append("%s")
                params.append(server_version)
                sets.append(
                    "server_version = EXCLUDED.server_version,")
            if uptime_seconds is not None:
                cols.append("uptime_seconds")
                vals_sql.append("%s")
                params.append(int(uptime_seconds))
                sets.append(
                    "uptime_seconds = EXCLUDED.uptime_seconds,")
            conn.execute(
                "INSERT INTO mc_relay_settings"
                " (%s) VALUES (%s)"
                " ON CONFLICT (guild_id) DO UPDATE SET %s"
                " updated_at = now()"
                % (", ".join(cols), ", ".join(vals_sql),
                   " ".join(sets)),
                params,
            )
            for entry in (online or []):
                if not isinstance(entry, dict):
                    continue
                name = entry.get("name")
                raw_uuid = entry.get("uuid")
                if not isinstance(name, str) or not name.strip():
                    continue
                if not isinstance(raw_uuid, str):
                    continue
                try:
                    player_uuid = uuid.UUID(raw_uuid)
                except (ValueError, AttributeError, TypeError):
                    continue
                conn.execute(
                    "INSERT INTO mc_whitelist_seen"
                    " (guild_id, mc_uuid, mc_name)"
                    " VALUES (%s, %s, %s)"
                    " ON CONFLICT (guild_id, mc_uuid) DO UPDATE"
                    " SET mc_name = EXCLUDED.mc_name,"
                    " last_seen_at = now()",
                    (int(guild_id), player_uuid, name.strip()),
                )

    # ----- account links + reports (round 2) -----

    def get_link(self, discord_id, guild_id):
        """The linked account for one Discord user, or None."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "SELECT guild_id, discord_id, mc_uuid, mc_name,"
                " (extract(epoch from linked_at) * 1000)::bigint"
                "   AS linked_at_ms,"
                " (extract(epoch from updated_at) * 1000)::bigint"
                "   AS updated_at_ms"
                " FROM mc_link_accounts"
                " WHERE guild_id = %s AND discord_id = %s",
                (int(guild_id), int(discord_id)),
            ).fetchone()
            return _row_to_link(row)

    def get_link_by_uuid(self, mc_uuid):
        """The linked account for one Minecraft UUID, or None."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "SELECT guild_id, discord_id, mc_uuid, mc_name,"
                " (extract(epoch from linked_at) * 1000)::bigint"
                "   AS linked_at_ms,"
                " (extract(epoch from updated_at) * 1000)::bigint"
                "   AS updated_at_ms"
                " FROM mc_link_accounts WHERE mc_uuid = %s::uuid",
                (str(mc_uuid),),
            ).fetchone()
            return _row_to_link(row)

    def get_links(self, guild_id, limit=100):
        """Linked accounts in a guild, most recent first."""
        limit = max(1, min(int(limit or 100), 200))
        with self._lock:
            conn = self._ensure()
            rows = conn.execute(
                "SELECT guild_id, discord_id, mc_uuid, mc_name,"
                " (extract(epoch from linked_at) * 1000)::bigint"
                "   AS linked_at_ms,"
                " (extract(epoch from updated_at) * 1000)::bigint"
                "   AS updated_at_ms"
                " FROM mc_link_accounts WHERE guild_id = %s"
                " ORDER BY linked_at DESC LIMIT %s",
                (int(guild_id), limit),
            ).fetchall()
            return [_row_to_link(r) for r in rows]

    def upsert_link(self, guild_id, discord_id, mc_uuid, mc_name):
        """Link (or re-link) a Discord user to a Minecraft account.
        One Discord user has one link; one UUID belongs to one user,
        so a UUID linked elsewhere in this guild is freed first."""
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "DELETE FROM mc_link_accounts"
                " WHERE guild_id = %s AND mc_uuid = %s::uuid"
                " AND discord_id <> %s",
                (int(guild_id), str(mc_uuid), int(discord_id)),
            )
            row = conn.execute(
                "INSERT INTO mc_link_accounts"
                " (guild_id, discord_id, mc_uuid, mc_name)"
                " VALUES (%s, %s, %s::uuid, %s)"
                " ON CONFLICT (guild_id, discord_id) DO UPDATE SET"
                " mc_uuid = EXCLUDED.mc_uuid,"
                " mc_name = EXCLUDED.mc_name,"
                " updated_at = now()"
                " RETURNING guild_id, discord_id, mc_uuid, mc_name,"
                " (extract(epoch from linked_at) * 1000)::bigint"
                "   AS linked_at_ms,"
                " (extract(epoch from updated_at) * 1000)::bigint"
                "   AS updated_at_ms",
                (int(guild_id), int(discord_id), str(mc_uuid),
                 mc_name),
            ).fetchone()
            return _row_to_link(row)

    def get_link_reports(self, guild_id, limit=50, status=None):
        """Link reports in a guild, newest first. status filters
        to 'open' or 'done' when given (the links page shows the
        open list and the done list separately); None returns all.
        """
        limit = max(1, min(int(limit or 50), 200))
        with self._lock:
            conn = self._ensure()
            if status in ("open", "done"):
                rows = conn.execute(
                    "SELECT " + _REPORT_COLS +
                    " FROM mc_link_reports"
                    " WHERE guild_id = %s AND status = %s"
                    " ORDER BY id DESC LIMIT %s",
                    (int(guild_id), status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT " + _REPORT_COLS +
                    " FROM mc_link_reports WHERE guild_id = %s"
                    " ORDER BY id DESC LIMIT %s",
                    (int(guild_id), limit),
                ).fetchall()
            return [_row_to_report(r) for r in rows]

    def get_link_report(self, guild_id, report_id):
        """One mc_link_reports row, or None."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "SELECT " + _REPORT_COLS +
                " FROM mc_link_reports"
                " WHERE guild_id = %s AND id = %s",
                (int(guild_id), int(report_id)),
            ).fetchone()
            return _row_to_report(row)

    def mark_report_done(self, guild_id, report_id, done_by,
                         done_by_name):
        """Mark an open report done (section 6). Only an open
        report changes -- returns the updated row, or None when
        the report is missing or already done."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "UPDATE mc_link_reports "
                "SET status = 'done', done_at = now(), "
                "    done_by = %s, done_by_name = %s "
                "WHERE guild_id = %s AND id = %s "
                "  AND status = 'open' "
                "RETURNING " + _REPORT_COLS,
                (done_by, done_by_name, int(guild_id),
                 int(report_id)),
            ).fetchone()
            return _row_to_report(row)

    def delete_link(self, guild_id, discord_id):
        """Delete one user's link row (section 3, staff unlink
        from the web UI). Returns the deleted row, or None when
        the user had no link."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "DELETE FROM mc_link_accounts "
                "WHERE guild_id = %s AND discord_id = %s "
                "RETURNING guild_id, discord_id, mc_uuid, mc_name,"
                " (extract(epoch from linked_at) * 1000)::bigint"
                "   AS linked_at_ms,"
                " (extract(epoch from updated_at) * 1000)::bigint"
                "   AS updated_at_ms",
                (int(guild_id), int(discord_id)),
            ).fetchone()
            return _row_to_link(row)

    def insert_link_report(self, guild_id, discord_id, discord_name,
                           mc_name, reason):
        """File one report against a linked account."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "INSERT INTO mc_link_reports"
                " (guild_id, discord_id, discord_name, mc_name,"
                "  reason)"
                " VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (int(guild_id), int(discord_id), discord_name,
                 mc_name, reason),
            ).fetchone()
            report_id = int(row["id"])
            row = conn.execute(
                "SELECT " + _REPORT_COLS +
                " FROM mc_link_reports WHERE id = %s",
                (report_id,),
            ).fetchone()
            return _row_to_report(row)

    # ----- Havenly Nexus 1.3.0: regions, locks, hopper links -----

    def list_regions(self):
        """All protected regions, by id."""
        with self._lock:
            conn = self._ensure()
            rows = conn.execute(
                "SELECT " + _REGION_COLS +
                " FROM mc_regions ORDER BY id",
            ).fetchall()
            return [_row_to_region(r) for r in rows]

    def get_region(self, region_id=None, name=None):
        """One region by id (preferred) or name, or None."""
        with self._lock:
            conn = self._ensure()
            if region_id is not None:
                row = conn.execute(
                    "SELECT " + _REGION_COLS +
                    " FROM mc_regions WHERE id = %s",
                    (int(region_id),),
                ).fetchone()
            elif name:
                row = conn.execute(
                    "SELECT " + _REGION_COLS +
                    " FROM mc_regions WHERE name = %s",
                    (str(name),),
                ).fetchone()
            else:
                row = None
            return _row_to_region(row)

    def create_region(self, name, world, min_x, min_y, min_z,
                      max_x, max_y, max_z, created_by_uuid=None,
                      created_by_name=None, toggles=None):
        """Insert one region. Returns the row, or None when the
        name is already taken."""
        if self.get_region(name=name) is not None:
            return None
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "INSERT INTO mc_regions"
                " (name, world, min_x, min_y, min_z,"
                "  max_x, max_y, max_z, toggles,"
                "  created_by_uuid, created_by_name)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s,"
                "  %s::jsonb, %s::uuid, %s)"
                " RETURNING " + _REGION_COLS,
                (str(name), str(world), int(min_x), int(min_y),
                 int(min_z), int(max_x), int(max_y), int(max_z),
                 json.dumps(_clean_toggles(toggles)),
                 (str(created_by_uuid)
                  if created_by_uuid else None),
                 created_by_name),
            ).fetchone()
            return _row_to_region(row)

    def delete_region(self, region_id):
        """Delete one region. Returns the deleted row, or None."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "DELETE FROM mc_regions WHERE id = %s"
                " RETURNING " + _REGION_COLS,
                (int(region_id),),
            ).fetchone()
            return _row_to_region(row)

    def update_region_toggles(self, region_id, toggles):
        """Merge the given toggles into one region's stored
        toggles. Keys not sent keep their current value; unknown
        keys are ignored. Returns the row, or None when the
        region is gone."""
        with self._lock:
            conn = self._ensure()
            current = conn.execute(
                "SELECT toggles FROM mc_regions WHERE id = %s",
                (int(region_id),),
            ).fetchone()
            if current is None:
                return None
            stored = current["toggles"]
            if isinstance(stored, str):
                try:
                    stored = json.loads(stored)
                except ValueError:
                    stored = {}
            merged = _clean_toggles(stored)
            if isinstance(toggles, dict):
                for key in _TOGGLE_KEYS:
                    if key in toggles:
                        merged[key] = bool(toggles[key])
            row = conn.execute(
                "UPDATE mc_regions SET toggles = %s::jsonb,"
                " updated_at = now() WHERE id = %s"
                " RETURNING " + _REGION_COLS,
                (json.dumps(merged),
                 int(region_id)),
            ).fetchone()
            return _row_to_region(row)

    def list_locks(self):
        """All locked containers."""
        with self._lock:
            conn = self._ensure()
            rows = conn.execute(
                "SELECT " + _LOCK_COLS +
                " FROM mc_locks ORDER BY world, x, y, z",
            ).fetchall()
            return [_row_to_lock(r) for r in rows]

    def get_lock(self, world, x, y, z):
        """The lock on one block, or None."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "SELECT " + _LOCK_COLS +
                " FROM mc_locks"
                " WHERE world = %s AND x = %s"
                "   AND y = %s AND z = %s",
                (str(world), int(x), int(y), int(z)),
            ).fetchone()
            return _row_to_lock(row)

    def lock_container(self, world, x, y, z, owner_uuid,
                       owner_name):
        """Lock (or re-lock) one container for an owner. A
        re-lock by the same owner refreshes the name; a lock
        held by someone else is only overwritten when the
        caller already passed the owner/bypass check."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "INSERT INTO mc_locks"
                " (world, x, y, z, owner_uuid, owner_name)"
                " VALUES (%s, %s, %s, %s, %s::uuid, %s)"
                " ON CONFLICT (world, x, y, z) DO UPDATE SET"
                " owner_uuid = EXCLUDED.owner_uuid,"
                " owner_name = EXCLUDED.owner_name,"
                " updated_at = now()"
                " RETURNING " + _LOCK_COLS,
                (str(world), int(x), int(y), int(z),
                 str(owner_uuid), str(owner_name)),
            ).fetchone()
            return _row_to_lock(row)

    def unlock_container(self, world, x, y, z):
        """Delete one lock (and any hopper links pointing at
        that container). Returns the deleted row, or None."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "DELETE FROM mc_locks"
                " WHERE world = %s AND x = %s"
                "   AND y = %s AND z = %s"
                " RETURNING " + _LOCK_COLS,
                (str(world), int(x), int(y), int(z)),
            ).fetchone()
            conn.execute(
                "DELETE FROM mc_hopper_links"
                " WHERE container_world = %s"
                "   AND container_x = %s"
                "   AND container_y = %s AND container_z = %s",
                (str(world), int(x), int(y), int(z)),
            )
            return _row_to_lock(row)

    def add_lock_member(self, world, x, y, z, member_uuid):
        """Add one UUID to a lock's member list. Returns the
        row, or None when the block is not locked."""
        lock = self.get_lock(world, x, y, z)
        if lock is None:
            return None
        members = list(lock["members"] or [])
        member_uuid = str(member_uuid)
        if member_uuid not in members:
            members.append(member_uuid)
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "UPDATE mc_locks SET members = %s::jsonb,"
                " updated_at = now()"
                " WHERE world = %s AND x = %s"
                "   AND y = %s AND z = %s"
                " RETURNING " + _LOCK_COLS,
                (json.dumps(members), str(world), int(x),
                 int(y), int(z)),
            ).fetchone()
            return _row_to_lock(row)

    def remove_lock_member(self, world, x, y, z, member_uuid):
        """Remove one UUID from a lock's member list. Returns
        the row, or None when the block is not locked."""
        lock = self.get_lock(world, x, y, z)
        if lock is None:
            return None
        members = [m for m in (lock["members"] or [])
                   if m != str(member_uuid)]
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "UPDATE mc_locks SET members = %s::jsonb,"
                " updated_at = now()"
                " WHERE world = %s AND x = %s"
                "   AND y = %s AND z = %s"
                " RETURNING " + _LOCK_COLS,
                (json.dumps(members), str(world), int(x),
                 int(y), int(z)),
            ).fetchone()
            return _row_to_lock(row)

    def list_hopper_links(self):
        """All hopper -> container links."""
        with self._lock:
            conn = self._ensure()
            rows = conn.execute(
                "SELECT " + _HOPPER_COLS +
                " FROM mc_hopper_links"
                " ORDER BY hopper_world, hopper_x,"
                " hopper_y, hopper_z",
            ).fetchall()
            return [_row_to_hopper(r) for r in rows]

    def link_hopper(self, hopper_world, hopper_x, hopper_y,
                    hopper_z, container_world, container_x,
                    container_y, container_z, owner_uuid):
        """Point one hopper at one container (one link per
        hopper -- re-linking moves it). Returns the row."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "INSERT INTO mc_hopper_links"
                " (hopper_world, hopper_x, hopper_y, hopper_z,"
                "  container_world, container_x, container_y,"
                "  container_z, owner_uuid)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s,"
                "  %s::uuid)"
                " ON CONFLICT (hopper_world, hopper_x,"
                "  hopper_y, hopper_z) DO UPDATE SET"
                " container_world = EXCLUDED.container_world,"
                " container_x = EXCLUDED.container_x,"
                " container_y = EXCLUDED.container_y,"
                " container_z = EXCLUDED.container_z,"
                " owner_uuid = EXCLUDED.owner_uuid"
                " RETURNING " + _HOPPER_COLS,
                (str(hopper_world), int(hopper_x), int(hopper_y),
                 int(hopper_z), str(container_world),
                 int(container_x), int(container_y),
                 int(container_z), str(owner_uuid)),
            ).fetchone()
            return _row_to_hopper(row)

    # ----- schematics (.schem files, web page + mod) -----

    def _schematic_query(self, conn, sql, params=()):
        """conn.execute for mc_schematics, turning a missing
        table into SchematicTableMissing. Caller holds the
        lock and passes a live connection."""
        try:
            return conn.execute(sql, params)
        except Exception as exc:
            if (getattr(exc, "sqlstate", None) == "42P01"
                    or type(exc).__name__ == "UndefinedTable"):
                raise SchematicTableMissing(
                    "Schematic storage is not set up yet -- the"
                    " mc_schematics table has not been created.")
            raise

    def list_schematics(self):
        """All stored schematics, by name (case-insensitive)."""
        with self._lock:
            conn = self._ensure()
            rows = self._schematic_query(
                conn,
                "SELECT " + _SCHEMATIC_COLS +
                " FROM mc_schematics ORDER BY lower(name)",
            ).fetchall()
            return [_row_to_schematic(r) for r in rows]

    def get_schematic(self, name):
        """One schematic by name (case-insensitive), or None.
        name must already be sanitized."""
        with self._lock:
            conn = self._ensure()
            row = self._schematic_query(
                conn,
                "SELECT " + _SCHEMATIC_COLS +
                " FROM mc_schematics WHERE name_key = %s",
                (str(name).lower(),),
            ).fetchone()
            return _row_to_schematic(row)

    def save_schematic(self, name, data, uploaded_by_discord_id,
                       uploaded_by_mc_uuid, uploaded_by_name,
                       source):
        """Store one .schem file under a sanitized name. The
        same owner (same Discord id or same MC UUID) may
        overwrite their own schematic; a name owned by someone
        else raises SchematicOwnerConflict. Returns the row."""
        with self._lock:
            conn = self._ensure()
            existing = self._schematic_query(
                conn,
                "SELECT " + _SCHEMATIC_COLS +
                " FROM mc_schematics WHERE name_key = %s",
                (str(name).lower(),),
            ).fetchone()
            existing = _row_to_schematic(existing)
            if existing is not None:
                same_discord = (
                    existing["uploaded_by_discord_id"] is not None
                    and uploaded_by_discord_id is not None
                    and existing["uploaded_by_discord_id"]
                    == str(uploaded_by_discord_id))
                same_uuid = (
                    existing["uploaded_by_mc_uuid"] is not None
                    and uploaded_by_mc_uuid is not None
                    and existing["uploaded_by_mc_uuid"].lower()
                    == str(uploaded_by_mc_uuid).lower())
                if not (same_discord or same_uuid):
                    raise SchematicOwnerConflict(
                        "A schematic named %s already exists and"
                        " belongs to %s. Pick a different name."
                        % (existing["name"],
                           existing["uploaded_by"] or "someone else"))
            os.makedirs(SCHEMATIC_DIR, exist_ok=True)
            filename = uuid.uuid4().hex + ".schem"
            path = os.path.join(SCHEMATIC_DIR, filename)
            with open(path, "wb") as handle:
                handle.write(data)
            try:
                row = self._schematic_query(
                    conn,
                    "INSERT INTO mc_schematics"
                    " (name, name_key, filename, size_bytes,"
                    "  uploaded_by_discord_id,"
                    "  uploaded_by_mc_uuid, uploaded_by_name,"
                    "  source)"
                    " VALUES (%s, %s, %s, %s, %s, %s::uuid, %s, %s)"
                    " ON CONFLICT (name_key) DO UPDATE SET"
                    " name = EXCLUDED.name,"
                    " filename = EXCLUDED.filename,"
                    " size_bytes = EXCLUDED.size_bytes,"
                    " uploaded_by_discord_id ="
                    "  EXCLUDED.uploaded_by_discord_id,"
                    " uploaded_by_mc_uuid ="
                    "  EXCLUDED.uploaded_by_mc_uuid,"
                    " uploaded_by_name ="
                    "  EXCLUDED.uploaded_by_name,"
                    " source = EXCLUDED.source,"
                    " updated_at = now()"
                    " RETURNING " + _SCHEMATIC_COLS,
                    (str(name), str(name).lower(), filename,
                     len(data),
                     (int(uploaded_by_discord_id)
                      if uploaded_by_discord_id is not None
                      else None),
                     (str(uploaded_by_mc_uuid)
                      if uploaded_by_mc_uuid else None),
                     str(uploaded_by_name or ""),
                     str(source)),
                ).fetchone()
            except Exception:
                try:
                    os.remove(path)
                except OSError:
                    pass
                raise
            if existing is not None:
                old_path = schematic_file_path(
                    existing["filename"])
                if old_path and old_path != path:
                    try:
                        os.remove(old_path)
                    except OSError:
                        pass
            return _row_to_schematic(row)

    def delete_schematic(self, name):
        """Delete one schematic row and its file. Returns the
        deleted row, or None. Ownership is checked by the
        caller before this runs."""
        with self._lock:
            conn = self._ensure()
            row = self._schematic_query(
                conn,
                "DELETE FROM mc_schematics WHERE name_key = %s"
                " RETURNING " + _SCHEMATIC_COLS,
                (str(name).lower(),),
            ).fetchone()
            deleted = _row_to_schematic(row)
            if deleted is not None:
                path = schematic_file_path(deleted["filename"])
                if path:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            return deleted

    def read_schematic_bytes(self, schematic):
        """The stored file's bytes, or None when the file is
        missing on disk."""
        path = schematic_file_path(
            (schematic or {}).get("filename"))
        if path is None or not os.path.isfile(path):
            return None
        with open(path, "rb") as handle:
            return handle.read()

    # ----- Nexus permission nodes on command_permissions -----

    def get_mc_grants(self, guild_id, command):
        """All command_permissions rows for one MC node in one
        guild: [{target_type, target_id, allowed}]. The table is
        the same one /perm manages -- the node is just a new
        `command` value (plain TEXT, so the dotted name fits)."""
        with self._lock:
            conn = self._ensure()
            rows = conn.execute(
                "SELECT target_type, target_id, allowed"
                " FROM command_permissions"
                " WHERE guild_id = %s AND command = %s",
                (str(guild_id), str(command)),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_mc_permissions_for_user(self, guild_id, discord_id,
                                    role_ids=(), is_admin=False):
        """MC nodes granted to one Discord user, using the
        custom system's precedence (utils/permissions.py):
        server admin always passes; then user deny, user allow,
        role deny, role allow. No rules for a node means no
        grant -- MC nodes have no Discord default check to
        fall back to, so the default is deny."""
        if is_admin:
            return list(MC_PERMISSION_NODES)
        role_ids = {str(r) for r in (role_ids or [])}
        user_id = str(discord_id)
        granted = []
        for node in MC_PERMISSION_NODES:
            grants = self.get_mc_grants(guild_id, node)
            if not grants:
                continue
            decision = None
            for grant in grants:
                if (grant.get("target_type") == "user"
                        and str(grant.get("target_id")) == user_id
                        and not grant.get("allowed")):
                    decision = False
                    break
            if decision is None:
                for grant in grants:
                    if (grant.get("target_type") == "user"
                            and str(grant.get("target_id"))
                            == user_id
                            and grant.get("allowed")):
                        decision = True
                        break
            if decision is None:
                for grant in grants:
                    if (grant.get("target_type") == "role"
                            and str(grant.get("target_id"))
                            in role_ids
                            and not grant.get("allowed")):
                        decision = False
                        break
            if decision is None:
                for grant in grants:
                    if (grant.get("target_type") == "role"
                            and str(grant.get("target_id"))
                            in role_ids
                            and grant.get("allowed")):
                        decision = True
                        break
            if decision is True:
                granted.append(node)
        return granted

    def grant_mc_permission(self, guild_id, discord_id, command,
                            created_by=""):
        """Grant one MC node to one Discord user (user allow).
        Upsert -- re-granting refreshes created_by."""
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "INSERT INTO command_permissions"
                " (guild_id, command, target_type, target_id,"
                "  allowed, created_by)"
                " VALUES (%s, %s, 'user', %s, 1, %s)"
                " ON CONFLICT (guild_id, command, target_type,"
                "  target_id) DO UPDATE SET allowed = 1,"
                " created_by = EXCLUDED.created_by",
                (str(guild_id), str(command), str(discord_id),
                 str(created_by or "")),
            )

    def revoke_mc_permission(self, guild_id, discord_id,
                             command):
        """Delete one user's grant for one MC node. Returns
        True when a row was deleted."""
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "DELETE FROM command_permissions"
                " WHERE guild_id = %s AND command = %s"
                "   AND target_type = 'user'"
                "   AND target_id = %s"
                " RETURNING command",
                (str(guild_id), str(command), str(discord_id)),
            ).fetchone()
            return row is not None

    def list_mc_permission_holders(self, guild_id):
        """Every MC-node user grant in one guild, for the web
        UI: [{discord_id, permission}]. Deny rows are listed
        too -- the page shows them as denied, not granted."""
        with self._lock:
            conn = self._ensure()
            rows = conn.execute(
                "SELECT target_id AS discord_id,"
                " command AS permission, allowed"
                " FROM command_permissions"
                " WHERE guild_id = %s"
                "   AND command LIKE %s"
                " ORDER BY command, target_id",
                (str(guild_id), "havenly.mc.%"),
            ).fetchall()
            return [{
                "discord_id": str(r["discord_id"]),
                "permission": r["permission"],
                "allowed": bool(r["allowed"]),
            } for r in rows]

    def resolve_uuid_by_mc_name(self, mc_name):
        """A player's UUID by Minecraft name, from the link
        table first, then UUIDs seen online. None when the
        name is unknown to the server."""
        if not isinstance(mc_name, str) or not mc_name.strip():
            return None
        name = mc_name.strip()
        with self._lock:
            conn = self._ensure()
            row = conn.execute(
                "SELECT mc_uuid FROM mc_link_accounts"
                " WHERE lower(mc_name) = lower(%s) LIMIT 1",
                (name,),
            ).fetchone()
            if row is not None:
                return str(row["mc_uuid"])
            row = conn.execute(
                "SELECT mc_uuid FROM mc_whitelist_seen"
                " WHERE lower(mc_name) = lower(%s) LIMIT 1",
                (name,),
            ).fetchone()
            if row is not None:
                return str(row["mc_uuid"])
            return None


mc_db = MinecraftRelayDatabase()
