-- Havenly Nexus schematics (2026-12-12): WorldEdit .schem files
-- shared between the Minecraft page and the mod.
-- Apply manually with psql against the live Postgres database,
-- then restart kushweb. Until this table exists the schematic
-- endpoints answer 503 and the Minecraft page shows a
-- "not set up yet" note in the Schematics card; nothing else
-- on the page is affected.
-- Files live on disk under web/uploads/mc_schematics, named
-- <uuid4 hex>.schem; filename stores that name only.
-- name is the sanitized display name (no .schem extension);
-- name_key is lower(name) and carries the uniqueness, so
-- names are unique case-insensitively.

CREATE TABLE IF NOT EXISTS mc_schematics (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    size_bytes BIGINT NOT NULL,
    uploaded_by_discord_id BIGINT,
    uploaded_by_mc_uuid UUID,
    uploaded_by_name TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('web', 'mod')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
