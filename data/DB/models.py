import sqlalchemy
from datetime import datetime
from sqlalchemy.sql import func

metadata = sqlalchemy.MetaData()

def timestamp_column():
    return sqlalchemy.Column("updated_at", sqlalchemy.DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

# Table definitions based on your JSON files

welcome_data = sqlalchemy.Table(
    "welcome_data", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("guild_name", sqlalchemy.String),
    sqlalchemy.Column("welcome_channel_id", sqlalchemy.String),
    sqlalchemy.Column("welcome_image_url", sqlalchemy.String),
    sqlalchemy.Column("welcome_embed_title", sqlalchemy.String),
    sqlalchemy.Column("welcome_message", sqlalchemy.String),
    sqlalchemy.Column("auto_role_id", sqlalchemy.String),
    sqlalchemy.Column("auto_role_name", sqlalchemy.String),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, nullable=False, server_default=func.now()),
    timestamp_column()
)

main_vc_map = sqlalchemy.Table(
    "main_vc_map", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("guild_name", sqlalchemy.String),
    sqlalchemy.Column("main_vc_id", sqlalchemy.String),
    sqlalchemy.Column("main_category_id", sqlalchemy.String),
    sqlalchemy.Column("message_channel", sqlalchemy.String),
    sqlalchemy.Column("dm_users", sqlalchemy.Boolean),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, nullable=False, server_default=func.now()),
    timestamp_column()
)

xp_timestamps = sqlalchemy.Table(
    "xp_timestamps", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("data", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, nullable=False, server_default=func.now()),
    timestamp_column()
)



threads_settings = sqlalchemy.Table(
    "threads_settings",
    metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("config", sqlalchemy.JSON),
    ##sqlalchemy.Column("thread_name_format", sqlalchemy.String),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, nullable=False, server_default=func.now()),
    timestamp_column()
    # Add other settings columns here
)


levels = sqlalchemy.Table(
    "levels", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("guild_name", sqlalchemy.String),  # ✅ new
    sqlalchemy.Column("data", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)






ticket_config = sqlalchemy.Table(
    "ticket_config", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("guild_name", sqlalchemy.String),
    sqlalchemy.Column("config", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

active_tickets = sqlalchemy.Table(
    "active_tickets", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("guild_name", sqlalchemy.String),
    sqlalchemy.Column("active", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

ticket_records = sqlalchemy.Table(
    "ticket_records", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("records", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)








# Web dashboard user profiles (migrated from data/profiles.json).
# Scalar fields are real columns so they can be queried directly;
# socials/tags stay JSON because their shape is free-form.

profiles = sqlalchemy.Table(
    "profiles", metadata,
    sqlalchemy.Column("user_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("bio", sqlalchemy.String, default=""),
    sqlalchemy.Column("accent", sqlalchemy.String, default="#5865F2"),
    sqlalchemy.Column("banner", sqlalchemy.String, default=""),
    sqlalchemy.Column("status", sqlalchemy.String, default=""),
    sqlalchemy.Column("avatar_url", sqlalchemy.String, default=""),
    sqlalchemy.Column("background_url", sqlalchemy.String, default=""),
    sqlalchemy.Column("pronouns", sqlalchemy.String, default=""),
    sqlalchemy.Column("display_name", sqlalchemy.String, default=""),
    sqlalchemy.Column("featured_badge", sqlalchemy.String, default=""),
    sqlalchemy.Column("featured_stat", sqlalchemy.String, default=""),
    sqlalchemy.Column("public", sqlalchemy.Boolean, default=False),
    sqlalchemy.Column("show_roles", sqlalchemy.Boolean, default=False),
    sqlalchemy.Column("roles_guild_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("roles_position", sqlalchemy.String, default="bottom"),
    sqlalchemy.Column("timezone", sqlalchemy.String, default=""),
    sqlalchemy.Column("location", sqlalchemy.String, default=""),
    sqlalchemy.Column("country", sqlalchemy.String, default=""),
    sqlalchemy.Column("show_local_info", sqlalchemy.Boolean, default=False),
    sqlalchemy.Column("dm_status", sqlalchemy.String, default=""),
    sqlalchemy.Column("socials", sqlalchemy.JSON, default={}),
    sqlalchemy.Column("tags", sqlalchemy.JSON, default=[]),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)


# Per-user activity feed for profiles. `ts` is a unix epoch (UTC) so
# the frontend can render it in the viewer's timezone. `detail` is
# free-form per kind: level_up {level}, daily_claim {streak},
# game_round {food, verdict, voted, majority, points}.

profile_activity = sqlalchemy.Table(
    "profile_activity", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True, autoincrement=True),
    sqlalchemy.Column("user_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("kind", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("detail", sqlalchemy.JSON, default={}),
    sqlalchemy.Column("ts", sqlalchemy.Integer, nullable=False)
)


# Question of the Day (QOTD) tables. Questions live in one global pool;
# per-guild state (config, history, exclusions) is keyed by guild_id.
# New tables only — create_all() creates these on the next bot boot.

qotd_questions = sqlalchemy.Table(
    "qotd_questions", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True, autoincrement=True),
    sqlalchemy.Column("text", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("status", sqlalchemy.String, nullable=False, default="approved"),
    sqlalchemy.Column("active", sqlalchemy.Boolean, nullable=False, default=True),
    sqlalchemy.Column("source", sqlalchemy.String, nullable=False, default="seed"),
    sqlalchemy.Column("submitter_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("submitted_guild_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now())
)

qotd_config = sqlalchemy.Table(
    "qotd_config", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("channel_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("post_time", sqlalchemy.String, nullable=False, default="09:00"),
    sqlalchemy.Column("timezone", sqlalchemy.String, nullable=False, default="America/Chicago"),
    sqlalchemy.Column("enabled", sqlalchemy.Boolean, nullable=False, default=True)
)

qotd_history = sqlalchemy.Table(
    "qotd_history", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True, autoincrement=True),
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("question_id", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("posted_date", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("message_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("thread_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("skipped", sqlalchemy.Boolean, nullable=False, default=False)
)

qotd_guild_exclusions = sqlalchemy.Table(
    "qotd_guild_exclusions", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("question_id", sqlalchemy.Integer, primary_key=True)
)


# Support ticket system (built new 2026-10-27). Deliberately separate
# from the legacy ticket_config / active_tickets / ticket_records
# tables above, which belong to an earlier ticket attempt and are
# left untouched here. One row per ticket; per-guild settings live
# in ticket_guild_config. New tables only — create_all() creates
# these on the next bot boot.

ticket_guild_config = sqlalchemy.Table(
    "ticket_guild_config", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("staff_role_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("category_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("log_channel_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("panel_channel_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("panel_message_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("next_number", sqlalchemy.Integer, nullable=False, default=1),
    sqlalchemy.Column("enabled", sqlalchemy.Boolean, nullable=False, default=True),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

support_tickets = sqlalchemy.Table(
    "support_tickets", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True, autoincrement=True),
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("number", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("user_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("channel_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("status", sqlalchemy.String, nullable=False, default="open"),
    sqlalchemy.Column("topic", sqlalchemy.String, default=""),
    sqlalchemy.Column("claimed_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("closed_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("close_reason", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("closed_at", sqlalchemy.DateTime)
)


# Ban/timeout appeals + mod notes search (built 2026-10-27). Appeals
# live here, NOT in mod_data.json: they need listing, review state,
# and per-guild config, which the JSON user-record shape doesn't fit.
# The mod notes/warns/cases being searched still live in
# mod_data.json (written by the mod panel) — search reads that file,
# it does not move it. New tables only — create_all() creates these
# on the next bot boot.

appeal_guild_config = sqlalchemy.Table(
    "appeal_guild_config", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("appeals_channel_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("staff_role_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("enabled", sqlalchemy.Boolean, nullable=False, default=True),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

appeals = sqlalchemy.Table(
    "appeals", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True, autoincrement=True),
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("user_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("user_name", sqlalchemy.String, default=""),
    sqlalchemy.Column("appeal_type", sqlalchemy.String, nullable=False, default="ban"),
    sqlalchemy.Column("text", sqlalchemy.String, nullable=False, default=""),
    sqlalchemy.Column("status", sqlalchemy.String, nullable=False, default="pending"),
    sqlalchemy.Column("decided_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("decision_reason", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("decided_at", sqlalchemy.DateTime)
)

# JSON -> SQLite migration (built 2026-10-28). The remaining JSON
# stores moved here from data/*.json, following the profiles
# migration pattern and the levels JSON-blob precedent: one row per
# top-level key (guild_id, or channel_id for the per-channel
# eatyeet files), with the old file's subtree as JSON in `data`.
# The sync accessor is utils/json_sqlite_store.py (all callers are
# synchronous, so the async storage helpers are not used here).
# New tables only -- create_all() creates these on the next bot boot
# and never alters an existing table. The json_migrations table
# records each store's one-time import so the legacy JSON file is
# never re-imported after migration; the original JSON files stay
# on disk untouched as the rollback copy.

mod_data = sqlalchemy.Table(
    "mod_data", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("data", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

watchlist_data = sqlalchemy.Table(
    "watchlist_data", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("data", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

eatyeet_stats = sqlalchemy.Table(
    "eatyeet_stats", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("data", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

eatyeet_suggestions = sqlalchemy.Table(
    "eatyeet_suggestions", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("data", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

eatyeet_active = sqlalchemy.Table(
    "eatyeet_active", metadata,
    sqlalchemy.Column("channel_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("data", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

eatyeet_rematch = sqlalchemy.Table(
    "eatyeet_rematch", metadata,
    sqlalchemy.Column("channel_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("data", sqlalchemy.JSON),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

json_migrations = sqlalchemy.Table(
    "json_migrations", metadata,
    sqlalchemy.Column("store", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("source_sha256", sqlalchemy.String, default=""),
    sqlalchemy.Column("keys", sqlalchemy.Integer, default=0),
    sqlalchemy.Column("migrated_at", sqlalchemy.DateTime, server_default=func.now())
)

# Website friend system (built 2026-10-28). Mutual friendships only:
# one row per pair of users (requester/addressee record who started
# the current request). status is pending / accepted / declined. A
# declined row is kept and flipped back to pending if a new request
# is sent, so there is never more than one row per pair. Unfriend
# and cancel delete the row outright. created_ts / decided_ts are
# unix epochs (same convention as profile_activity.ts) so the
# notification bell can sort friend requests without parsing
# datetimes. friend_settings holds the "do not send me friend
# requests" opt-out (default allow); it is a separate table, not a
# profiles column, so create_all() creates it on the next bot boot
# with no ALTER TABLE migration for the existing profiles table.
# New tables only -- create_all() creates these on the next bot boot
# and never alters an existing table.

friendships = sqlalchemy.Table(
    "friendships", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True, autoincrement=True),
    sqlalchemy.Column("requester_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("addressee_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("status", sqlalchemy.String, nullable=False, default="pending"),
    sqlalchemy.Column("requester_name", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_ts", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("decided_ts", sqlalchemy.Integer)
)

friend_settings = sqlalchemy.Table(
    "friend_settings", metadata,
    sqlalchemy.Column("user_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("allow_requests", sqlalchemy.Boolean, nullable=False, default=True)
)

# Voice time XP + VC leaderboard (built 2026-10-28; see cogs/VoiceXP.py).
# Per-guild settings plus one row per member per guild: opt-in flag,
# banked totals, and today's XP toward the daily cap (xp_day is a
# UTC YYYY-MM-DD string; a row whose xp_day is not today counts as
# 0 toward today's cap). Unbanked sub-5-minute minutes live only in
# the cog's memory, never here. New tables only -- create_all()
# creates these on the next bot boot and never alters an existing
# table.

voice_xp_config = sqlalchemy.Table(
    "voice_xp_config", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("xp_per_minute", sqlalchemy.Integer, nullable=False, default=1),
    sqlalchemy.Column("daily_cap_xp", sqlalchemy.Integer, nullable=False, default=100),
    sqlalchemy.Column("enabled", sqlalchemy.Boolean, nullable=False, default=True),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

voice_xp_users = sqlalchemy.Table(
    "voice_xp_users", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("user_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("opted_in", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("display_name", sqlalchemy.String, default=""),
    sqlalchemy.Column("total_minutes", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("total_voice_xp", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("xp_today", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("xp_day", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now()),
    sqlalchemy.PrimaryKeyConstraint("guild_id", "user_id")
)

# Lockdown + slowmode (built 2026-10-28; see cogs/Lockdown.py).
# One row per channel the bot has locked. previous_send_messages
# records what @everyone send_messages was before the lock
# (1 = allowed, 0 = denied, -1 = unset) so unlocking restores
# exactly that state. unlock_at is epoch seconds, or NULL for a
# manual lock that only a mod clears; the 1-minute ticker in the
# cog auto-unlocks due rows, and rows survive a bot restart.
# New table only -- create_all() creates it on the next bot boot
# and never alters an existing table.

lockdown_channels = sqlalchemy.Table(
    "lockdown_channels", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("channel_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("previous_send_messages", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("locked_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("locked_at", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("unlock_at", sqlalchemy.Integer),
    sqlalchemy.Column("reason", sqlalchemy.String, default=""),
    sqlalchemy.Column("scope", sqlalchemy.String, default="channel"),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now()),
    sqlalchemy.PrimaryKeyConstraint("guild_id", "channel_id")
)

# Automod basics (built 2026-10-28; see cogs/Automod.py). One row per
# guild; every rule defaults to OFF, so a server that never touches
# /automod or the web Logger settings page gets no filtering at all.
# spam_threshold / spam_window_seconds are the only numeric settings
# (caps uses fixed 10-letter / 80%-uppercase thresholds in the cog).
# log_channel_id is the per-guild automod log channel (NULL = fall
# back to the Logger's moderation channel).
#
# NOTE: new tables/columns do NOT auto-create on boot --
# setup_database()/ensure_db_initialized() are never called anywhere
# (verified 2026-11-18). The live tables/columns are created with
# explicit psql DDL, and storage.ensure_automod_schema() re-runs the
# same DDL (CREATE TABLE IF NOT EXISTS / ADD COLUMN IF NOT EXISTS)
# on first use from the cog, so a fresh checkout heals itself.

automod_config = sqlalchemy.Table(
    "automod_config", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("spam_enabled", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("invites_enabled", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("external_links_enabled", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("caps_enabled", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("keywords_enabled", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("blocked_links_enabled", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("spam_threshold", sqlalchemy.Integer, nullable=False, default=5),
    sqlalchemy.Column("spam_window_seconds", sqlalchemy.Integer, nullable=False, default=10),
    sqlalchemy.Column("log_channel_id", sqlalchemy.String),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

# Automod keyword filter (2026-11-18). One row per (guild, keyword);
# keywords are stored lowercased by the cog/web before insert.
automod_keywords = sqlalchemy.Table(
    "automod_keywords", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("keyword", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("added_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.PrimaryKeyConstraint("guild_id", "keyword")
)

# Automod custom link block list (2026-11-18). One row per
# (guild, pattern); patterns are stored normalised by the cog/web
# (lowercased, scheme + www. stripped) before insert.
automod_blocked_links = sqlalchemy.Table(
    "automod_blocked_links", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("pattern", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("added_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.PrimaryKeyConstraint("guild_id", "pattern")
)

# Automod never-block allowlist (2026-11-18). Same shape as the
# block list; allowlist beats the block list and the external-links
# rule (see cogs/Automod.py).
automod_allowed_links = sqlalchemy.Table(
    "automod_allowed_links", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("pattern", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("added_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.PrimaryKeyConstraint("guild_id", "pattern")
)

# Automod per-user, per-filter bypass (2026-11-18). One row per
# (guild, user, rule); rule is one of the RULES keys in
# cogs/Automod.py (spam / invites / external_links / caps /
# keywords / blocked_links).
automod_bypass = sqlalchemy.Table(
    "automod_bypass", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("user_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("rule", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("added_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.PrimaryKeyConstraint("guild_id", "user_id", "rule")
)

# Auto-threads (built 2026-10-28; see cogs/AutoThreads.py). One row
# per designated channel: which text channels get an automatic
# discussion thread per message, how long until the thread
# auto-archives (Discord allows 60 / 1440 / 4320 / 10080 minutes),
# and an optional prefix put in front of every thread name in that
# channel. Deliberately separate from the legacy threads_settings
# table above (a per-guild JSON blob no code ever read). New table
# only -- create_all() creates it on the next bot boot and never
# alters an existing table.

auto_thread_channels = sqlalchemy.Table(
    "auto_thread_channels", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("channel_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("archive_minutes", sqlalchemy.Integer, nullable=False, default=1440),
    sqlalchemy.Column("name_prefix", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now()),
    sqlalchemy.PrimaryKeyConstraint("guild_id", "channel_id")
)


# Mod-awardable custom badges (built 2026-10-28; see cogs/CustomBadges.py).
# Mods create badge definitions per guild and award them to members;
# awarded badges show on the profile badge shelf next to the hard-coded
# BADGE_DEFS badges (see web/blueprints/profiles.py get_custom_badges).
# New tables only -- create_all() creates them on the next bot boot
# and never alters an existing table. Slugs are unique per guild so
# a badge is always addressable by (guild, slug); awards are unique
# per (badge, member) so a member cannot receive the same badge twice.

custom_badges = sqlalchemy.Table(
    "custom_badges", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True, autoincrement=True),
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("slug", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("name", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("icon", sqlalchemy.String, default=""),
    sqlalchemy.Column("description", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.UniqueConstraint("guild_id", "slug")
)

custom_badge_awards = sqlalchemy.Table(
    "custom_badge_awards", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True, autoincrement=True),
    sqlalchemy.Column("badge_id", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("user_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("awarded_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("awarded_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.UniqueConstraint("badge_id", "user_id")
)

ghlog_items = sqlalchemy.Table(
    "ghlog_items", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True, autoincrement=True),
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("user_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("display_name", sqlalchemy.String, default=""),
    sqlalchemy.Column("action", sqlalchemy.String, default=""),
    sqlalchemy.Column("item_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("draft_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("title", sqlalchemy.String, default=""),
    sqlalchemy.Column("body", sqlalchemy.String, default=""),
    sqlalchemy.Column("status", sqlalchemy.String, default=""),
    sqlalchemy.Column("tags", sqlalchemy.String, default=""),
    # Approval flow (built 2026-11-03): a new log posts with Status
    # "Needs approval" and approval "Needs approval"; intended_status is
    # the category the logger picked (where the log belongs once a second
    # staff member approves it with /log_approve). ticket is the support
    # ticket number for the log, if any. logged_by_id is the logger's
    # Discord user id (the approver must be someone else). approval ""
    # means a legacy row from before the approval flow (already final).
    # invoke_at is when the /banlog command ran (not when the row was
    # created on Post): the screenshot-collect flow only pulls
    # screenshots sent after the log started, so old images already in
    # the channel are never grabbed by mistake.
    sqlalchemy.Column("intended_status", sqlalchemy.String, default=""),
    sqlalchemy.Column("ticket", sqlalchemy.String, default=""),
    sqlalchemy.Column("approval", sqlalchemy.String, default=""),
    sqlalchemy.Column("logged_by_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("invoke_at", sqlalchemy.DateTime, nullable=True),
    sqlalchemy.Column("project_owner", sqlalchemy.String, default=""),
    sqlalchemy.Column("project_number", sqlalchemy.Integer, default=0),
    sqlalchemy.Column("logged_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
)

# Ban-log settings (built 2026-11-04): one row per guild holding the
# evidence channel -- the channel /banlog re-uploads attached
# screenshots to so the board links are permanent. Set with
# /ghlog_set_channel; /banlog's channel option overrides it for one
# log, and without either the bot uses the channel the command ran
# in. A new table, so create_all() makes it on the next bot boot.
ghlog_settings = sqlalchemy.Table(
    "ghlog_settings", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("evidence_channel_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("updated_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now()),
)

# Custom per-command permissions (built 2026-11-05; see
# utils/permissions.py and cogs/Permissions.py). One row per grant:
# which server, which command/action, whether the target is a role or
# a user, that target's id, and allow (1) or deny (0). A server admin
# grants a role a SET of commands (e.g. Trial Moderator can timeout
# but not ban); a per-user grant adds one command for one person
# (training override) without changing the whole role. The table is
# new, so metadata.create_all creates it on boot -- no migration
# needed. The website reads this same table from the database file,
# so it can enforce these rules even while the bot is offline.
command_permissions = sqlalchemy.Table(
    "command_permissions", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("command", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("target_type", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("target_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("allowed", sqlalchemy.Integer, default=1),
    sqlalchemy.Column("created_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
)

# Introduction tracking (built 2026-11-02; see cogs/Introduction.py).
# Ported from the Little Haven bot's introduction system. Per-guild
# config (which channel/role, which behaviours are on) plus one row
# per member per guild: whether they posted an introduction, when,
# and the link to the intro message. New tables only --
# create_all() creates these on the next bot boot and never alters
# an existing table.

introduction_status = sqlalchemy.Table(
    "introduction_status", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("user_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("has_introduced", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("introduced_at", sqlalchemy.DateTime),
    sqlalchemy.Column("message_url", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now()),
    sqlalchemy.PrimaryKeyConstraint("guild_id", "user_id")
)

introduction_config = sqlalchemy.Table(
    "introduction_config", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("channel_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("role_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("log_channel_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("auto_assign_role", sqlalchemy.Boolean, nullable=False, default=True),
    sqlalchemy.Column("auto_remove_role", sqlalchemy.Boolean, nullable=False, default=True),
    sqlalchemy.Column("scan_on_message", sqlalchemy.Boolean, nullable=False, default=True),
    sqlalchemy.Column("scan_limit", sqlalchemy.Integer, nullable=False, default=100),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

# Timeout tracker board (built 2026-11-02; see cogs/admin_cog.py).
# One row per guild: where the Active Timeouts board lives.
timeout_board_config = sqlalchemy.Table(
    "timeout_board_config", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("channel_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("message_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

# VRChat linking (migrated from Little Haven 2026-11-08; the linking feature
# itself comes later -- this table preserves the 373 linked accounts).
# One row per Discord user: their VRChat user id + name + group membership.
vrchat_accounts = sqlalchemy.Table(
    "vrchat_accounts", metadata,
    sqlalchemy.Column("user_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("vrc_user_id", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("username", sqlalchemy.String, default=""),
    sqlalchemy.Column("in_group", sqlalchemy.Boolean, default=False),
    sqlalchemy.Column("linked_at", sqlalchemy.DateTime),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now())
)

# Web permission system (built 2026-11-15; see utils/permissions.py
# web_default_check and bridge_api.py /bridge/guilds/{gid}/web_settings).
# One row per guild: the role id that marks a member "unverified" for
# the website gate (the website blocks members who still hold it).
# Empty string = no unverified role configured for that guild. A new
# table, so metadata.create_all creates it on the next bot boot.
web_guild_settings = sqlalchemy.Table(
    "web_guild_settings", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("unverified_role_id", sqlalchemy.String, default=""),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime, server_default=func.now(), onupdate=func.now()),
)

# Website bypass users (built 2026-11-16; see bridge_api.py
# /bridge/bypass and web/services/web_access.py is_owner_bypass).
# Global list of Discord user ids that may open any guild's website
# without needing any permission -- the editable form of the bypass
# the hardcoded WEB_BYPASS_USER_IDS used to give Emily + the LH
# owner. Seeded with those two ids. A new table, so
# metadata.create_all creates it on the next bot/website boot.
web_bypass_users = sqlalchemy.Table(
    "web_bypass_users", metadata,
    sqlalchemy.Column("user_id", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("added_by", sqlalchemy.String, default=""),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime, server_default=func.now()),
)

# Per-user website preferences (built 2026-11-19, item 1; see
# web/services/user_preferences.py). One row per (user, key);
# nav_mode ("tabs" | "sidebar") is the first key. Extensible:
# a new preference is one entry in that module's
# PREFERENCE_SPECS, no schema change.
#
# NOTE: this table does NOT auto-create on boot --
# setup_database()/ensure_db_initialized() are never called
# anywhere. The live table is created with explicit psql DDL, and
# web/services/user_preferences.py re-runs the same DDL
# (CREATE TABLE IF NOT EXISTS) on first use.
web_user_preferences = sqlalchemy.Table(
    "web_user_preferences", metadata,
    sqlalchemy.Column("user_id", sqlalchemy.BigInteger, primary_key=True),
    sqlalchemy.Column("pref_key", sqlalchemy.String, primary_key=True),
    sqlalchemy.Column("pref_value", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("updated_at", sqlalchemy.Float, nullable=False),
)

# Sticky Messages (built 2026-11-19; see cogs/Sticky/). One row per
# (guild, channel): the message the Helper keeps at the bottom of
# the channel, re-posted on a timer (interval_minutes, 1-1440), after
# a number of new messages (threshold, 2-100), or on whichever of
# the two hits first ("both" mode, 2026-11-19: both columns set).
# last_message_id / last_posted_at track the live copy (NULL =
# never posted / due now); messages_since counts new messages
# since the last post (count and mixed mode); enabled = paused or not.
#
# NOTE: this table does NOT auto-create on boot --
# setup_database()/ensure_db_initialized() are never called
# anywhere (verified 2026-11-18). The live table is created with
# explicit psql DDL, and cogs/Sticky/database.py re-runs the same
# DDL (CREATE TABLE IF NOT EXISTS) on first use.
sticky_messages = sqlalchemy.Table(
    "sticky_messages", metadata,
    sqlalchemy.Column("id", sqlalchemy.BigInteger, primary_key=True, autoincrement=True),
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("channel_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("content", sqlalchemy.Text, nullable=False),
    sqlalchemy.Column("mode", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("interval_minutes", sqlalchemy.Integer),
    sqlalchemy.Column("threshold", sqlalchemy.Integer),
    sqlalchemy.Column("last_message_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("last_posted_at", sqlalchemy.Float),
    sqlalchemy.Column("messages_since", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("enabled", sqlalchemy.Boolean, nullable=False, default=True),
    sqlalchemy.Column("created_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("created_at", sqlalchemy.Float, nullable=False),
    sqlalchemy.UniqueConstraint("guild_id", "channel_id"),
)

# Minecraft relay (built 2026-11-19, v1; see web/blueprints/
# minecraft.py and web/services/minecraft_db.py). One chat log for
# all three sources, one poll queue for Discord/web -> MC, one
# settings row per guild (relay channel + enabled + heartbeat).
# Round 2 (2026-11-19) adds link/status-board columns on the
# settings row, plus mc_link_accounts and mc_link_reports.
# Round 3 (2026-11-21) adds mc_whitelist_seen (UUIDs seen online,
# the only whitelist signal the system has).
#
# NOTE: these tables do NOT auto-create on boot --
# setup_database()/ensure_db_initialized() are never called
# anywhere (verified 2026-11-18). The live tables are created with
# explicit psql DDL, and web/services/minecraft_db.py re-runs the
# same DDL (CREATE TABLE IF NOT EXISTS) on first use. This block is
# schema parity / documentation only, same as sticky_messages.
# Havenly Nexus 1.3.0 (2026-12-02) adds mc_regions, mc_locks and
# mc_hopper_links below; the MC permission nodes live in the
# existing command_permissions table (no new table).
mc_chat_log = sqlalchemy.Table(
    "mc_chat_log", metadata,
    sqlalchemy.Column("id", sqlalchemy.BigInteger, primary_key=True, autoincrement=True),
    sqlalchemy.Column("event_id", sqlalchemy.String, nullable=False, unique=True),
    sqlalchemy.Column("source", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("author_name", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("author_discord_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("player_uuid", sqlalchemy.Uuid),
    sqlalchemy.Column("message", sqlalchemy.Text, nullable=False),
    sqlalchemy.Column("sent_at", sqlalchemy.DateTime(timezone=True), nullable=False),
    sqlalchemy.Column("relayed_to_discord", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
)

mc_relay_queue = sqlalchemy.Table(
    "mc_relay_queue", metadata,
    sqlalchemy.Column("id", sqlalchemy.BigInteger, primary_key=True, autoincrement=True),
    sqlalchemy.Column("event_id", sqlalchemy.String, nullable=False, unique=True),
    sqlalchemy.Column("source", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("author_name", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("author_discord_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("message", sqlalchemy.Text, nullable=False),
    sqlalchemy.Column("sent_at", sqlalchemy.DateTime(timezone=True), nullable=False),
    sqlalchemy.Column("delivered", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
)

mc_relay_settings = sqlalchemy.Table(
    "mc_relay_settings", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, primary_key=True),
    sqlalchemy.Column("channel_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("enabled", sqlalchemy.Boolean, nullable=False, default=True),
    sqlalchemy.Column("last_poll_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("last_online", sqlalchemy.JSON),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()),
    # Round 2 (2026-11-19): account linking + status board.
    sqlalchemy.Column("link_channel_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("report_channel_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("report_role_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("status_channel_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("status_interval_minutes", sqlalchemy.Integer, default=5),
    sqlalchemy.Column("status_message_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("status_enabled", sqlalchemy.Boolean, default=False),
    sqlalchemy.Column("max_players", sqlalchemy.Integer),
    # Item 5 (2026-11-21): whitelisted + banned lists reported by
    # plugin v1.2.0+ in the poll heartbeat. NULL = never reported.
    sqlalchemy.Column("whitelisted", sqlalchemy.JSON),
    sqlalchemy.Column("banned_players", sqlalchemy.JSON),
    # Section 7 (2026-11-21): player count, server version and
    # uptime from the merged plugin v1.2.0 heartbeat. NULL = no
    # v1.2.0 plugin has ever reported (v1.1.0 sends none of these).
    sqlalchemy.Column("player_count", sqlalchemy.Integer),
    sqlalchemy.Column("server_version", sqlalchemy.String),
    sqlalchemy.Column("uptime_seconds", sqlalchemy.BigInteger),
    # Sections 3 + 6 (2026-11-21): the unlink-request role (a NEW
    # setting, never the report role) and the done channel.
    sqlalchemy.Column("unlink_request_role_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("done_channel_id", sqlalchemy.BigInteger),
)

# Minecraft account links (round 2, 2026-11-19): one Discord user
# links to one Minecraft UUID; a UUID belongs to one user.
mc_link_accounts = sqlalchemy.Table(
    "mc_link_accounts", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("discord_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("mc_uuid", sqlalchemy.Uuid, nullable=False, unique=True),
    sqlalchemy.Column("mc_name", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("linked_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()),
)

# Reports filed against a linked Minecraft account (round 2).
# Section 6 (2026-11-21) adds the done state: status/done_at/
# done_by/done_by_name -- the done list in the web UI, the DB row
# and the done channel are all the same state.
mc_link_reports = sqlalchemy.Table(
    "mc_link_reports", metadata,
    sqlalchemy.Column("id", sqlalchemy.BigInteger, primary_key=True, autoincrement=True),
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("discord_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("discord_name", sqlalchemy.String),
    sqlalchemy.Column("mc_name", sqlalchemy.String),
    sqlalchemy.Column("reason", sqlalchemy.Text, nullable=False),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
    sqlalchemy.Column("status", sqlalchemy.String, nullable=False, default="open"),
    sqlalchemy.Column("done_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("done_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("done_by_name", sqlalchemy.String),
)

# UUIDs seen online on the server (round 3, 2026-11-21): written by
# web/services/minecraft_db.py record_poll from the plugin's online
# list. Whitelist is ON, so a player who got in must be whitelisted
# (or an op) -- this is the system's only whitelist signal.
mc_whitelist_seen = sqlalchemy.Table(
    "mc_whitelist_seen", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("mc_uuid", sqlalchemy.Uuid, nullable=False, primary_key=True),
    sqlalchemy.Column("mc_name", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("first_seen_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
    sqlalchemy.Column("last_seen_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Havenly Nexus 1.3.0 (2026-12-02): protected regions (one
# rectangle + per-action toggles), locked containers (owner +
# member UUIDs) and hopper links. Server-wide tables -- one MC
# server, so no guild_id column. Schema parity only; the live
# tables are created by web/services/minecraft_db.py DDL + psql.
mc_regions = sqlalchemy.Table(
    "mc_regions", metadata,
    sqlalchemy.Column("id", sqlalchemy.BigInteger, primary_key=True, autoincrement=True),
    sqlalchemy.Column("name", sqlalchemy.String, nullable=False, unique=True),
    sqlalchemy.Column("world", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("min_x", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("min_y", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("min_z", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("max_x", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("max_y", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("max_z", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("toggles", sqlalchemy.JSON, nullable=False),
    sqlalchemy.Column("build_permission", sqlalchemy.String, nullable=False, default="havenly.mc.region.build"),
    sqlalchemy.Column("created_by_uuid", sqlalchemy.Uuid),
    sqlalchemy.Column("created_by_name", sqlalchemy.String),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()),
)

mc_locks = sqlalchemy.Table(
    "mc_locks", metadata,
    sqlalchemy.Column("world", sqlalchemy.String, nullable=False, primary_key=True),
    sqlalchemy.Column("x", sqlalchemy.Integer, nullable=False, primary_key=True),
    sqlalchemy.Column("y", sqlalchemy.Integer, nullable=False, primary_key=True),
    sqlalchemy.Column("z", sqlalchemy.Integer, nullable=False, primary_key=True),
    sqlalchemy.Column("owner_uuid", sqlalchemy.Uuid, nullable=False),
    sqlalchemy.Column("owner_name", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("members", sqlalchemy.JSON, nullable=False),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()),
)

mc_hopper_links = sqlalchemy.Table(
    "mc_hopper_links", metadata,
    sqlalchemy.Column("hopper_world", sqlalchemy.String, nullable=False, primary_key=True),
    sqlalchemy.Column("hopper_x", sqlalchemy.Integer, nullable=False, primary_key=True),
    sqlalchemy.Column("hopper_y", sqlalchemy.Integer, nullable=False, primary_key=True),
    sqlalchemy.Column("hopper_z", sqlalchemy.Integer, nullable=False, primary_key=True),
    sqlalchemy.Column("container_world", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("container_x", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("container_y", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("container_z", sqlalchemy.Integer, nullable=False),
    sqlalchemy.Column("owner_uuid", sqlalchemy.Uuid, nullable=False),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Schematics (2026-12-12): WorldEdit .schem files shared between
# the Minecraft page and the mod. Files live on disk under
# web/uploads/mc_schematics; filename is the stored name only.
# name_key is lower(name) and unique, so names are unique
# case-insensitively. Schema parity only; the live table is
# created by the manual DDL in web/services/mc_schematics.sql.
mc_schematics = sqlalchemy.Table(
    "mc_schematics", metadata,
    sqlalchemy.Column("id", sqlalchemy.BigInteger, primary_key=True, autoincrement=True),
    sqlalchemy.Column("name", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("name_key", sqlalchemy.String, nullable=False, unique=True),
    sqlalchemy.Column("filename", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("size_bytes", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("uploaded_by_discord_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("uploaded_by_mc_uuid", sqlalchemy.Uuid),
    sqlalchemy.Column("uploaded_by_name", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("source", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()),
)

# Audit trail for /userinfo-panel Minecraft actions (item 5,
# 2026-11-21). One row per action; schema parity only -- the live
# table is created by admin_cog's _MCDB DDL at deploy time.
mc_mod_actions = sqlalchemy.Table(
    "mc_mod_actions", metadata,
    sqlalchemy.Column("id", sqlalchemy.BigInteger, primary_key=True, autoincrement=True),
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("discord_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("mc_name", sqlalchemy.String),
    sqlalchemy.Column("mc_uuid", sqlalchemy.Uuid),
    sqlalchemy.Column("action", sqlalchemy.String, nullable=False),
    sqlalchemy.Column("mod_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("mod_name", sqlalchemy.String),
    sqlalchemy.Column("reason", sqlalchemy.Text),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Archive scanner (built 2026-11-22, item A; see cogs/Archive/).
# The Helper scans every readable text channel and keeps a copy of
# each message (last 14 days on first backfill, then everything new
# after the per-channel watermark) in archived_messages. Edits and
# deletes found on a later pass are emitted to the Logger (item B).
# archive_channels holds the per-channel watermark + backfilled
# flag; archive_settings one row per guild (enabled, interval
# 5-1440 min, last run); archive_skip_channels the channels the
# scan skips; archive_banned_users the website ban path's record
# (with the evidence thread id, if one was posted).
# archive_wipe_log (2026-11-23) is the audit trail for owner-only
# archive wipes: who wiped which guild, when, and the counts.
#
# NOTE: these tables do NOT auto-create on boot --
# setup_database()/ensure_db_initialized() are never called
# anywhere (verified 2026-11-18). The live tables are created with
# explicit psql DDL, and cogs/Archive/database.py re-runs the same
# DDL (CREATE TABLE IF NOT EXISTS) on first use. This block is
# schema parity / documentation only, same as sticky_messages.
archived_messages = sqlalchemy.Table(
    "archived_messages", metadata,
    sqlalchemy.Column("message_id", sqlalchemy.BigInteger, primary_key=True),
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("channel_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("author_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("author_name", sqlalchemy.Text),
    sqlalchemy.Column("content", sqlalchemy.Text),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("edited_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("deleted_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("deleted", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("attachments", sqlalchemy.JSON, nullable=False, default=list),
    sqlalchemy.Index("idx_archived_guild_channel", "guild_id", "channel_id", "message_id"),
    sqlalchemy.Index("idx_archived_guild_author", "guild_id", "author_id"),
)

archive_channels = sqlalchemy.Table(
    "archive_channels", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("channel_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("last_message_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("last_scanned_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("backfilled", sqlalchemy.Boolean, nullable=False, default=False),
)

archive_settings = sqlalchemy.Table(
    "archive_settings", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, primary_key=True),
    sqlalchemy.Column("enabled", sqlalchemy.Boolean, nullable=False, default=False),
    sqlalchemy.Column("interval_minutes", sqlalchemy.Integer, nullable=False, default=15),
    # Retention (2026-11-22): archived messages older than this many
    # days are pruned by the scanner loop (default 90, per guild).
    sqlalchemy.Column("retention_days", sqlalchemy.Integer, nullable=False, default=90),
    sqlalchemy.Column("last_run_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("last_run_messages", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("total_archived", sqlalchemy.BigInteger, nullable=False, default=0),
)

archive_skip_channels = sqlalchemy.Table(
    "archive_skip_channels", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("channel_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("added_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
)

archive_banned_users = sqlalchemy.Table(
    "archive_banned_users", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("user_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("banned_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("reason", sqlalchemy.Text),
    sqlalchemy.Column("thread_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("source_message_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("case_number", sqlalchemy.Integer),
    sqlalchemy.Column("github_item_id", sqlalchemy.Text),
    sqlalchemy.Column("github_status", sqlalchemy.Text),
)

dbtool_heads = sqlalchemy.Table(
    "dbtool_heads", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("user_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("added_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("added_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
)

modscan_settings = sqlalchemy.Table(
    "modscan_settings", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("channel_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("set_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("set_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("last_scan_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("last_found", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("last_added", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("last_updated", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("last_skipped", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("last_messages_scanned", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("auto_interval_minutes", sqlalchemy.Integer),
    sqlalchemy.Column("last_pipeline_at", sqlalchemy.DateTime(timezone=True)),
    sqlalchemy.Column("last_banlist_found", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("last_banlist_added", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("last_banlist_updated", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("last_banlist_skipped", sqlalchemy.Integer, nullable=False, default=0),
)

game_rarities = sqlalchemy.Table(
    "game_rarities", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True),
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("name", sqlalchemy.Text, nullable=False),
    sqlalchemy.Column("xp", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("sort_order", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.UniqueConstraint("guild_id", "name"),
)

game_items = sqlalchemy.Table(
    "game_items", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True),
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("name", sqlalchemy.Text, nullable=False),
    sqlalchemy.Column("photo_path", sqlalchemy.Text),
    sqlalchemy.Column("rarity_id", sqlalchemy.Integer, sqlalchemy.ForeignKey("game_rarities.id", ondelete="SET NULL")),
    sqlalchemy.Column("created_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("created_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
    sqlalchemy.Column("updated_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
)

game_item_tags = sqlalchemy.Table(
    "game_item_tags", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True),
    sqlalchemy.Column("item_id", sqlalchemy.Integer, sqlalchemy.ForeignKey("game_items.id", ondelete="CASCADE"), nullable=False),
    sqlalchemy.Column("tag", sqlalchemy.Text, nullable=False),
    sqlalchemy.UniqueConstraint("item_id", "tag"),
)

game_db_access = sqlalchemy.Table(
    "game_db_access", metadata,
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("user_id", sqlalchemy.BigInteger, nullable=False, primary_key=True),
    sqlalchemy.Column("added_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("added_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Web auth sessions (Havenly Nexus Portal, 2026-12-07): server-side
# login sessions, so a kushweb restart no longer logs everyone out.
# One row per login; the Flask cookie only carries auth_sid.
# Created by explicit psql DDL at deploy time and by
# _ensure_web_auth_sessions_schema() on first use (new tables do
# not auto-create on boot).
web_auth_sessions = sqlalchemy.Table(
    "web_auth_sessions", metadata,
    sqlalchemy.Column("auth_sid", sqlalchemy.Text, primary_key=True),
    sqlalchemy.Column("user_id", sqlalchemy.BigInteger),
    sqlalchemy.Column("user_json", sqlalchemy.JSON),
    sqlalchemy.Column("access_token", sqlalchemy.Text, nullable=False),
    sqlalchemy.Column("csrf_token", sqlalchemy.Text, nullable=False),
    sqlalchemy.Column("created_at", sqlalchemy.Float, nullable=False),
    sqlalchemy.Column("last_seen", sqlalchemy.Float, nullable=False),
)


archive_wipe_log = sqlalchemy.Table(
    "archive_wipe_log", metadata,
    sqlalchemy.Column("id", sqlalchemy.Integer, primary_key=True),
    sqlalchemy.Column("guild_id", sqlalchemy.BigInteger, nullable=False),
    sqlalchemy.Column("wiped_by", sqlalchemy.BigInteger),
    sqlalchemy.Column("wiped_at", sqlalchemy.DateTime(timezone=True), nullable=False, server_default=func.now()),
    sqlalchemy.Column("messages_deleted", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("logged_changes_deleted", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("banned_users_deleted", sqlalchemy.Integer, nullable=False, default=0),
    sqlalchemy.Column("channels_reset", sqlalchemy.Integer, nullable=False, default=0),
)
