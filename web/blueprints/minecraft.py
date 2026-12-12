"""Minecraft relay website API (built 2026-11-19, v1).

Bidirectional chat relay between the Paper MC server (Apex) and
Discord, with the website as the hub. Three legs:

  MC plugin -> webUI:  POST /api/internal/minecraft/events
  MC plugin polls:     POST /api/internal/minecraft/poll
  Discord cog -> webUI: POST /api/internal/minecraft/relay
  webUI -> Helper bot: bridge job ``mc_relay`` on the WORKER bridge
                       (127.0.0.1:5002 -- the relay runs on Havenly
                       Helper, NOT the main bot; see web/services/
                       bridge.run_job).

Browser side (staff-only while testing -- see the gate note below):
  GET  /api/minecraft/<gid>/chat    chat log + settings + channels
  GET  /api/minecraft/<gid>/status  server online/offline + players
  POST /api/minecraft/<gid>/send    web -> MC + Discord (CSRF-checked)
  POST /api/minecraft/<gid>/settings  relay channel picker + enabled
  POST /api/minecraft/<gid>/link-settings   linking channels + role
  POST /api/minecraft/<gid>/link-post       ask Helper to post the
                                            linking embed
  POST /api/minecraft/<gid>/status-settings status board channel,
                                            interval, enabled
  POST /api/minecraft/<gid>/status-post     ask Helper to post/refresh
                                            the status embed now
  GET  /api/minecraft/<gid>/links   linked accounts + link reports
                                            (open + done)
  POST /api/minecraft/<gid>/links/<discord_id>/unlink  staff unlink
  POST /api/minecraft/<gid>/reports/<report_id>/done   mark a report
                                            done (done list + done
                                            channel notice)

Round 2 (2026-11-19): web -> Discord too -- a message sent from
this page now also fires the bridge job ``mc_relay`` on the WORKER
bridge with tag "Server" (same event_id, so the Helper's dedup can
never double-post it), and the page gains the account-linking and
server-status-board cards. The Helper-side job handlers
(mc_link_post, mc_status_post, and the "Server" tag) are owned by
the bot worker; this file only calls them.

GATES (staff-only while testing): page + read/send APIs use the
existing web:manage_logs -- the same staff-level gate the Sticky
and Logger pages use. No new web:* key was invented (a new key
would need entries in both the website definitions and the bot-side
_WEB_ONLY_DEFAULTS or it silently defaults admin-only).
TO OPEN TO EVERYONE LATER: change the require_web_api_access /
require_web_access("web:manage_logs") calls in this file and the
page route in web/app.py to "web:view_dashboard", and change the
server_nav.html tab gate from web:manage_logs to
web:view_dashboard. Nothing else needs to change.

Loop guards (do not remove -- an echo loop is the failure mode):
  1. MC-originated events are NEVER inserted into mc_relay_queue.
  2. The bridge job is NEVER called for Discord-originated events
     (the /relay endpoint only inserts log + queue).
  3. Every message carries a UUID event_id end-to-end; both tables
     dedup on it (409 on a repeat POST).
  4. The Helper cog ignores bot authors, so its own relay posts
     never come back through /relay.

Havenly Nexus 1.3.0 (2026-12-02): the Forge mod's permissions +
protection + locks backend. The poll response also carries the
regions, locks, and hopper links (arrays, empty when none), and
three new internal endpoints let the mod check a player's MC
permission nodes (resolved through their live link row + the
custom command_permissions rows), manage locks/regions, and
grant/revoke nodes. The Minecraft page gains a Nexus card:
region managers + every MC-node grant, with remove/revoke.
MC nodes live in command_permissions as `command` values (see
web/services/minecraft_db.py) -- the same table /perm manages,
same precedence, no second system.

All JSON here is {ok: true/false, ...} (the design doc's envelope),
unlike the older {success: ...} browser APIs elsewhere.

Schematics (2026-12-12): WorldEdit .schem files shared between
the Minecraft page and the mod. Browser routes under
/api/minecraft/<gid>/schematics (list, upload, download,
delete) keep the page's web:manage_logs gate and additionally
require the havenly.mc.edit node for the logged-in Discord
account. Internal routes under
/api/internal/minecraft/schematics (list, fetch, save) use the
same X-MC-Relay-Secret check as the other internal endpoints
and require havenly.mc.edit on the caller's linked account.
Storage lives in web/services/minecraft_db.py (mc_schematics
table + web/uploads/mc_schematics on disk, 16 MB cap).
"""

from __future__ import annotations

import base64
import binascii
import os
import secrets
import threading
import time
import uuid

from flask import Blueprint, jsonify, request, send_file, session

from web.security.decorators import (
    require_web_api_access,
)
from web.services.minecraft_db import (
    MC_EDIT,
    MC_LOCK_BYPASS,
    MC_PERMISSION_NODES,
    MC_REGION_MANAGE,
    SCHEMATIC_MAX_BYTES,
    SEED_MC_MANAGERS,
    SchematicOwnerConflict,
    SchematicTableMissing,
    mc_db,
    sanitize_schematic_name,
    schematic_file_path,
)

minecraft_api = Blueprint("minecraft_api", __name__, url_prefix="/api")

# Little Haven -- the guild the single MC server relays for. The MC
# plugin never sends a guild id, so internal endpoints resolve the
# guild from the settings row when one has a channel, and fall back
# to this id for the heartbeat.
LH_GUILD_ID = 1318042499784249415

MAX_MESSAGE_LEN = 500
ONLINE_WINDOW_S = 60
# Channel types the picker offers: plain text + announcement
# (news) channels, same as the sticky picker.
_CHANNEL_TYPES = ("text", "news")


# ============================================================
# Helpers
# ============================================================

def _check_csrf():
    """CSRF check for the browser writes (same as sticky/logger)."""
    from web.blueprints.auth import get_csrf_token
    supplied = (
        request.headers.get("X-CSRF-Token")
        or request.headers.get("X-CSRFToken")
        or ""
    ).strip()
    expected = get_csrf_token()
    if not supplied or not secrets.compare_digest(supplied, expected):
        return "Invalid CSRF token."
    return None


def _mc_secret_check():
    """(error_response, status) or (None, None) for the MC plugin
    endpoints. Header X-MC-Relay-Secret vs MC_RELAY_SECRET from
    .env; missing/wrong -> 401, secret unset -> 503. Fail closed."""
    from web.security.secrets import check_header_secret

    message, status = check_header_secret(
        "X-MC-Relay-Secret", "MC_RELAY_SECRET")
    if message is not None:
        return jsonify({
            "ok": False,
            "error": message,
        }), status
    return None, None


def _bridge_secret_check():
    """Same shape, for the Discord cog: X-Bridge-Secret vs
    BRIDGE_SECRET (shared helper with server_home).
    """
    from web.security.secrets import check_header_secret

    message, status = check_header_secret(
        "X-Bridge-Secret", "BRIDGE_SECRET")
    if message is not None:
        return jsonify({
            "ok": False,
            "error": message,
        }), status
    return None, None


def _clean_message(raw):
    """(text, error) -- a relay message must be 1-500 chars."""
    if not isinstance(raw, str):
        return None, "Message must be text."
    text = raw.strip()
    if not text:
        return None, "Message is empty."
    if len(text) > MAX_MESSAGE_LEN:
        return None, (
            "Message is too long: %d characters, the limit is %d."
            % (len(text), MAX_MESSAGE_LEN))
    return text, None


def _clean_event_id(raw):
    """(event_id, error) -- a non-empty string, max 64 chars."""
    if not isinstance(raw, str):
        return None, "event_id is required."
    event_id = raw.strip()
    if not event_id or len(event_id) > 64:
        return None, "event_id is required."
    return event_id, None


def _sent_at_ms(raw):
    """Unix millis from a body value, or now when missing/invalid."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return int(time.time() * 1000)
    if value <= 0:
        return int(time.time() * 1000)
    return value


def _channels(guild_id):
    """[{id, name, type, category}, ...] text/news channels in this
    guild, via the main bot's bridge. None when the bridge cannot
    answer -- the caller then skips the membership check instead of
    failing the whole request (same as the sticky picker)."""
    try:
        from web.services import bridge
        channels = bridge.get_channels(int(guild_id))
    except Exception:
        return None
    if channels is None:
        return None
    picked = []
    for channel in channels:
        if (channel.get("type") or "") not in _CHANNEL_TYPES:
            continue
        picked.append({
            "id": str(channel.get("id")),
            "name": channel.get("name") or "",
            "type": channel.get("type"),
            "category": channel.get("category"),
        })
    picked.sort(key=lambda c: (c["category"] or "", c["name"].lower()))
    return picked


def _roles(guild_id):
    """[{id, name}, ...] roles in this guild, via the main bot's
    bridge. None when the bridge cannot answer -- the caller then
    skips the membership check instead of failing the whole request
    (same shape as _channels)."""
    try:
        from web.services import bridge
        roles = bridge.get_roles(int(guild_id))
    except Exception:
        return None
    if roles is None:
        return None
    picked = []
    for role in roles:
        picked.append({
            "id": str(role.get("id")),
            "name": role.get("name") or "",
        })
    return picked


def _optional_channel_id(raw, channels):
    """(channel_id, error) for an optional channel picker value:
    blank -> (None, None) meaning "clear it"; a digit that is a
    text/news channel in this guild -> (int, None). When channels
    is None (bridge could not answer) the membership check is
    skipped rather than failing the request."""
    if raw is None or str(raw).strip() == "":
        return None, None
    raw = str(raw).strip()
    if not raw.isdigit():
        return None, "Pick a channel from the list."
    if channels is not None:
        ids = {c["id"] for c in channels}
        if raw not in ids:
            return None, (
                "That channel is not a text channel in this server.")
    return int(raw), None


def _optional_role_id(raw, roles):
    """(role_id, error) -- same shape as _optional_channel_id,
    for an optional role picker value."""
    if raw is None or str(raw).strip() == "":
        return None, None
    raw = str(raw).strip()
    if not raw.isdigit():
        return None, "Pick a role from the list."
    if roles is not None:
        ids = {r["id"] for r in roles}
        if raw not in ids:
            return None, "That role is not in this server."
    return int(raw), None


def _run_bridge_job_or_503(job_name, body):
    """bridge.run_job for a Helper job, mapped to a (payload,
    status) error pair when the job is unknown or the bridge is
    down. Returns (result, None, None) on success, else
    (None, error_payload, status). The Helper worker implements
    the job; a 404 here means it has not been updated yet."""
    from web.services import bridge
    try:
        result = bridge.run_job(job_name, body)
    except bridge.BridgeError as exc:
        if exc.status == 404:
            return None, {
                "ok": False,
                "error": (
                    "The Helper bot does not know the %s job yet -- "
                    "it has not been updated. Try again once the "
                    "bot worker has the round-2 update."
                    % job_name),
            }, 503
        return None, {
            "ok": False,
            "error": "The Helper bot could not run %s: %s"
                     % (job_name, exc.message),
        }, 503
    except bridge.BridgeUnavailable as exc:
        return None, {
            "ok": False,
            "error": "The Helper bot is unreachable: %s" % exc,
        }, 503
    except Exception as exc:  # noqa: BLE001 - bridge down degrades
        return None, {
            "ok": False,
            "error": "The Helper bot could not run %s: %s"
                     % (job_name, type(exc).__name__),
        }, 503
    return result, None, None


def _relay_guild_settings():
    """Settings row for the guild the relay serves: prefer Little
    Haven when it has a channel, else any row with a channel, else
    None (no channel set anywhere -- relay paused)."""
    lh = mc_db.get_settings(LH_GUILD_ID)
    if lh and lh.get("channel_id"):
        return lh
    return mc_db.get_settings_with_channel()


def _fire_discord_relay_async(log_id, guild_id, channel_id,
                              author_name, message, event_id,
                              tag=None):
    """Send one chat line to Discord via the WORKER bridge job
    ``mc_relay`` -- in a daemon thread, so the caller's POST never
    waits on Discord. On success the log row is marked
    relayed_to_discord; on failure it stays false (the line is
    already stored and visible on the webUI) and the failure is
    logged. Never raises. ``tag`` (round 2) is passed through to the
    Helper when set: tag "Server" makes it post
    ``**[Server] <author>:** <message>``; without a tag the Helper
    keeps the Minecraft format."""
    def _run():
        try:
            from web.services import bridge
            body = {
                "guild_id": int(guild_id),
                "channel_id": int(channel_id),
                "author_name": author_name,
                "message": message,
                "event_id": event_id,
            }
            if tag is not None:
                body["tag"] = tag
            bridge.run_job("mc_relay", body)
        except Exception as exc:  # noqa: BLE001 - async leg, log only
            print("[MC Relay] bridge mc_relay failed for event %s: %r"
                  % (event_id, exc))
            return
        try:
            mc_db.mark_relayed(log_id, True)
        except Exception as exc:  # noqa: BLE001 - row already stored
            print("[MC Relay] mark_relayed failed for log %s: %r"
                  % (log_id, exc))

    thread = threading.Thread(target=_run, daemon=True,
                              name="mc-relay-discord")
    thread.start()


# ============================================================
# Browser APIs (staff-only while testing: web:manage_logs)
# ============================================================

@minecraft_api.get("/minecraft/<int:gid>/chat")
@require_web_api_access("web:manage_logs")
def minecraft_chat(gid):
    try:
        after = int(request.args.get("after") or 0)
    except ValueError:
        after = 0
    try:
        limit = int(request.args.get("limit") or 50)
    except ValueError:
        limit = 50
    try:
        messages = mc_db.get_chat(after=after, limit=limit)
        settings = mc_db.get_settings(gid) or {
            "guild_id": str(gid), "channel_id": None,
            "enabled": True, "last_poll_at_ms": None,
            "last_online": [],
        }
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not read the Minecraft chat log: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True,
        "guild_id": str(gid),
        "messages": messages,
        "settings": settings,
        "channels": _channels(gid) or [],
    })


@minecraft_api.get("/minecraft/<int:gid>/status")
@require_web_api_access("web:manage_logs")
def minecraft_status(gid):
    try:
        settings = mc_db.get_settings(gid)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not read the Minecraft relay status: %s"
                     % type(exc).__name__,
        }), 503
    now_ms = int(time.time() * 1000)
    last_poll = (
        settings.get("last_poll_at_ms") if settings else None)
    online = bool(
        last_poll is not None
        and (now_ms - int(last_poll)) < ONLINE_WINDOW_S * 1000)
    settings = settings or {}
    return jsonify({
        "ok": True,
        "guild_id": str(gid),
        "online": online,
        "last_poll_at": last_poll,
        "players": settings.get("last_online") or [],
        "max_players": settings.get("max_players"),
        "player_count": settings.get("player_count"),
        "server_version": settings.get("server_version"),
        "uptime_seconds": settings.get("uptime_seconds"),
        "channel_id": settings.get("channel_id"),
        "enabled": settings.get("enabled", True),
        "status_channel_id": settings.get("status_channel_id"),
        "status_interval_minutes":
            settings.get("status_interval_minutes") or 5,
        "status_enabled": settings.get("status_enabled", False),
        "link_channel_id": settings.get("link_channel_id"),
        "report_channel_id": settings.get("report_channel_id"),
        "report_role_id": settings.get("report_role_id"),
        "unlink_request_role_id":
            settings.get("unlink_request_role_id"),
        "done_channel_id": settings.get("done_channel_id"),
    })


@minecraft_api.post("/minecraft/<int:gid>/send")
@require_web_api_access("web:manage_logs")
def minecraft_send(gid):
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    data = request.get_json(silent=True) or {}
    text, error = _clean_message(data.get("message"))
    if error:
        return jsonify({"ok": False, "error": error}), 400
    user = session.get("user") or {}
    author_name = (
        user.get("global_name") or user.get("username") or "Web user")
    author_id = None
    if str(user.get("id") or "").isdigit():
        author_id = int(user.get("id"))
    event_id = str(uuid.uuid4())
    sent_at = int(time.time() * 1000)
    try:
        row = mc_db.insert_chat(
            event_id, "web", author_name, author_id, None,
            text, sent_at, relayed_to_discord=False)
        queue_id = mc_db.insert_queue(
            event_id, "web", author_name, author_id, text, sent_at)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not send that message: %s"
                     % type(exc).__name__,
        }), 503
    if row is None or queue_id is None:
        return jsonify({
            "ok": False, "error": "That message was already sent.",
        }), 409
    # Discord leg (round 2): the same message also goes to the
    # relay channel, tagged [Server]. Same event_id as the queue
    # row -- the Helper's event_id dedup means it can never post
    # twice, and no second queue row is inserted here. Only when a
    # channel is set and the relay is on; without a channel the
    # message stays web + in-game only (relayed_to_discord stays
    # false). The bridge call runs in a daemon thread, so this
    # POST never waits on Discord.
    try:
        settings = mc_db.get_settings(gid)
    except Exception:  # noqa: BLE001 - row stored, skip Discord leg
        settings = None
    if settings and settings.get("channel_id") \
            and settings.get("enabled", True):
        _fire_discord_relay_async(
            row["id"], gid, settings["channel_id"], author_name,
            text, event_id, tag="Server")
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "event_id": event_id, "queue_id": queue_id,
        "message": row,
    })


@minecraft_api.post("/minecraft/<int:gid>/settings")
@require_web_api_access("web:manage_logs")
def minecraft_settings(gid):
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    data = request.get_json(silent=True) or {}
    raw_channel = data.get("channel_id")
    channel_id = None
    if raw_channel is not None and str(raw_channel).strip() != "":
        raw = str(raw_channel).strip()
        if not raw.isdigit():
            return jsonify({
                "ok": False,
                "error": "Pick a channel for the relay.",
            }), 400
        channels = _channels(gid)
        if channels is not None:
            ids = {c["id"] for c in channels}
            if raw not in ids:
                return jsonify({
                    "ok": False,
                    "error": "That channel is not a text channel "
                             "in this server.",
                }), 400
        channel_id = int(raw)
    enabled = data.get("enabled")
    if enabled is not None:
        enabled = bool(enabled)
    try:
        saved = mc_db.upsert_settings(
            gid, channel_id=channel_id, enabled=enabled)
        settings = mc_db.get_settings(gid) or saved
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not save the relay settings: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True, "guild_id": str(gid), "settings": settings,
        "channels": _channels(gid) or [],
    })


@minecraft_api.post("/minecraft/<int:gid>/link-settings")
@require_web_api_access("web:manage_logs")
def minecraft_link_settings(gid):
    """Save the account-linking channels + roles. Only the
    fields present in the request are touched (absent fields keep
    their stored value); a blank value clears that field. The
    unlink-request role is a NEW setting (sections 3 + 6) -- it is
    never silently the report role; until Emily picks one, unlink
    requests DM Emily only. The done channel is where a done
    notice is posted when a report is marked done."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    data = request.get_json(silent=True) or {}
    channels = _channels(gid)
    roles = _roles(gid)
    kwargs = {}
    for key, field in (
            ("link_channel_id", "link_channel_id"),
            ("report_channel_id", "report_channel_id"),
            ("done_channel_id", "done_channel_id")):
        if key in data:
            value, error = _optional_channel_id(data.get(key), channels)
            if error:
                return jsonify({"ok": False, "error": error}), 400
            kwargs[field] = value
    for key in ("report_role_id", "unlink_request_role_id"):
        if key in data:
            value, error = _optional_role_id(data.get(key), roles)
            if error:
                return jsonify({"ok": False, "error": error}), 400
            kwargs[key] = value
    try:
        saved = mc_db.upsert_settings(gid, **kwargs)
        settings = mc_db.get_settings(gid) or saved
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not save the linking settings: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True, "guild_id": str(gid), "settings": settings,
        "channels": channels or [],
        "roles": roles or [],
    })


@minecraft_api.post("/minecraft/<int:gid>/link-post")
@require_web_api_access("web:manage_logs")
def minecraft_link_post(gid):
    """Ask the Helper to post the account-linking embed in the
    link channel. The Helper owns the embed (job mc_link_post);
    this side only calls it. 400 when no link channel is set,
    503 when the Helper does not know the job yet. The job also
    posts the staff panel (Link + Update + Lookup) into the
    report channel when one is set -- the response carries its
    message id, or staff_error saying why it was skipped."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    try:
        settings = mc_db.get_settings(gid)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not read the linking settings: %s"
                     % type(exc).__name__,
        }), 503
    link_channel = (settings or {}).get("link_channel_id")
    if not link_channel:
        return jsonify({
            "ok": False,
            "error": "Pick a linking channel first, then post the "
                     "embed.",
        }), 400
    result, error_payload, status = _run_bridge_job_or_503(
        "mc_link_post", {
            "guild_id": int(gid),
            "channel_id": int(link_channel),
        })
    if error_payload is not None:
        return jsonify(error_payload), status
    # The bridge wraps the job's return under "result"
    # (bridge_api._ok({"job": ..., "result": ...})).
    job_result = (result or {}).get("result") or {}
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "channel_id": str(link_channel),
        "message_id": job_result.get("message_id"),
        "staff_message_id": job_result.get("staff_message_id"),
        "staff_channel_id": job_result.get("staff_channel_id"),
        "staff_error": job_result.get("staff_error"),
    })


@minecraft_api.post("/minecraft/<int:gid>/status-settings")
@require_web_api_access("web:manage_logs")
def minecraft_status_settings(gid):
    """Save the status-board channel, refresh interval (1-60 min,
    default 5) and enabled flag. Clearing the channel also turns
    the board off. Only fields present in the request are touched."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    data = request.get_json(silent=True) or {}
    kwargs = {}
    if "status_channel_id" in data:
        value, error = _optional_channel_id(
            data.get("status_channel_id"), _channels(gid))
        if error:
            return jsonify({"ok": False, "error": error}), 400
        kwargs["status_channel_id"] = value
        if value is None:
            # Clearing the channel disables the board with it.
            kwargs["status_enabled"] = False
    if "status_interval_minutes" in data:
        raw = data.get("status_interval_minutes")
        try:
            interval = int(raw)
        except (TypeError, ValueError):
            return jsonify({
                "ok": False,
                "error": "The refresh interval must be a whole "
                         "number of minutes.",
            }), 400
        if isinstance(raw, bool) or interval < 1 or interval > 60:
            return jsonify({
                "ok": False,
                "error": "The refresh interval must be between 1 "
                         "and 60 minutes.",
            }), 400
        kwargs["status_interval_minutes"] = interval
    if "status_enabled" in data:
        kwargs["status_enabled"] = bool(data.get("status_enabled"))
    try:
        saved = mc_db.upsert_settings(gid, **kwargs)
        settings = mc_db.get_settings(gid) or saved
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not save the status settings: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True, "guild_id": str(gid), "settings": settings,
    })


@minecraft_api.post("/minecraft/<int:gid>/status-post")
@require_web_api_access("web:manage_logs")
def minecraft_status_post(gid):
    """Ask the Helper to post (or refresh) the server-status embed
    in the status channel right now. The Helper owns the embed
    (job mc_status_post); this side only calls it. 400 when no
    status channel is set, 503 when the Helper does not know the
    job yet."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    try:
        settings = mc_db.get_settings(gid)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not read the status settings: %s"
                     % type(exc).__name__,
        }), 503
    status_channel = (settings or {}).get("status_channel_id")
    if not status_channel:
        return jsonify({
            "ok": False,
            "error": "Pick a status channel first, then post the "
                     "embed.",
        }), 400
    interval = (settings or {}).get("status_interval_minutes") or 5
    _, error_payload, status = _run_bridge_job_or_503(
        "mc_status_post", {
            "guild_id": int(gid),
            "channel_id": int(status_channel),
            "interval_minutes": int(interval),
        })
    if error_payload is not None:
        return jsonify(error_payload), status
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "channel_id": str(status_channel),
        "interval_minutes": int(interval),
    })


@minecraft_api.get("/minecraft/<int:gid>/links")
@require_web_api_access("web:manage_logs")
def minecraft_links(gid):
    """Staff view of linked accounts + link reports (and the
    guild's roles, so the page can build the role pickers).
    Reports split in two (section 6): ``reports`` is the open
    list, ``done_reports`` is the done list. Limit 100 links."""
    try:
        links = mc_db.get_links(gid, limit=100)
        reports = mc_db.get_link_reports(gid, limit=20,
                                         status="open")
        done_reports = mc_db.get_link_reports(gid, limit=20,
                                              status="done")
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not read the linked accounts: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True,
        "guild_id": str(gid),
        "links": links,
        "reports": reports,
        "done_reports": done_reports,
        "roles": _roles(gid) or [],
    })


@minecraft_api.post("/minecraft/<int:gid>/links/<int:discord_id>/unlink")
@require_web_api_access("web:manage_logs")
def minecraft_unlink(gid, discord_id):
    """Staff unlink from the web UI (section 3): delete one
    user's link row. 404 when the user has no link."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    try:
        deleted = mc_db.delete_link(gid, discord_id)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not unlink that account: %s"
                     % type(exc).__name__,
        }), 503
    if deleted is None:
        return jsonify({
            "ok": False,
            "error": "That user has no linked Minecraft account.",
        }), 404
    return jsonify({
        "ok": True, "guild_id": str(gid), "unlinked": deleted,
    })


@minecraft_api.post("/minecraft/<int:gid>/reports/<int:report_id>/done")
@require_web_api_access("web:manage_logs")
def minecraft_report_done(gid, report_id):
    """Mark a link report done (section 6): the row moves to the
    done list (status column), and the Helper posts a done notice
    embed in the configured done channel. 404 when the report is
    gone, 409 when it was already done. The done-channel post is
    best-effort -- when the Helper cannot post it (or no done
    channel is set) the report is still marked done and the
    response says so (done_posted false + done_error)."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    user = session.get("user") or {}
    done_by = None
    if str(user.get("id") or "").isdigit():
        done_by = int(user.get("id"))
    done_by_name = (
        user.get("global_name") or user.get("username") or "staff")
    try:
        done = mc_db.mark_report_done(
            gid, report_id, done_by, done_by_name)
        if done is None:
            existing = mc_db.get_link_report(gid, report_id)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not mark that report done: %s"
                     % type(exc).__name__,
        }), 503
    if done is None:
        if existing is None:
            return jsonify({
                "ok": False,
                "error": "That report is gone.",
            }), 404
        return jsonify({
            "ok": False,
            "error": "That report was already marked done.",
        }), 409
    # Done-channel notice via the Helper (best-effort; skip the
    # call entirely when no done channel is set).
    done_posted = False
    done_message_id = None
    done_error = None
    done_channel_id = None
    try:
        settings = mc_db.get_settings(gid) or {}
        done_channel_id = settings.get("done_channel_id")
    except Exception:  # noqa: BLE001 - row is done regardless
        done_channel_id = None
    if done_channel_id:
        result, error_payload, _status = _run_bridge_job_or_503(
            "mc_report_done", {
                "guild_id": int(gid),
                "report_id": int(report_id),
                "done_by": done_by,
                "done_by_name": done_by_name,
            })
        if error_payload is not None:
            done_error = error_payload.get("error")
        else:
            job_result = (result or {}).get("result") or {}
            done_message_id = job_result.get("message_id")
            done_posted = bool(done_message_id)
            done_error = job_result.get("done_error")
    return jsonify({
        "ok": True, "guild_id": str(gid), "report": done,
        "done_channel_id": done_channel_id,
        "done_posted": done_posted,
        "done_message_id": done_message_id,
        "done_error": done_error,
    })


def _nexus_view(gid):
    """(region_managers, mc_permissions) for the Nexus card:
    who holds region.manage, and every MC-node grant, each
    with the linked Minecraft name when there is one."""
    try:
        links = mc_db.get_links(gid, limit=200)
    except Exception:  # noqa: BLE001 - names are a nicety
        links = []
    names = {str(link["discord_id"]): link["mc_name"]
             for link in links}
    managers = []
    grants = []
    for holder in mc_db.list_mc_permission_holders(gid):
        entry = {
            "discord_id": holder["discord_id"],
            "permission": holder["permission"],
            "allowed": holder["allowed"],
            "mc_name": names.get(holder["discord_id"]),
        }
        grants.append(entry)
        if (holder["permission"] == MC_REGION_MANAGE
                and holder["allowed"]):
            managers.append({
                "discord_id": holder["discord_id"],
                "mc_name": names.get(holder["discord_id"]),
                "is_seed": int(holder["discord_id"])
                           in SEED_MC_MANAGERS,
            })
    return managers, grants


@minecraft_api.get("/minecraft/<int:gid>/nexus")
@require_web_api_access("web:manage_logs")
def minecraft_nexus(gid):
    """Staff view for the Nexus card: region managers + every
    MC-node grant in this guild."""
    try:
        managers, grants = _nexus_view(gid)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not read the Nexus permissions: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "region_managers": managers,
        "mc_permissions": grants,
    })


@minecraft_api.post("/minecraft/<int:gid>/nexus/managers")
@require_web_api_access("web:manage_logs")
def minecraft_nexus_add_manager(gid):
    """Staff add: grant region.manage to a linked player. The
    target must have a link row in this guild (the pick list
    on the page only offers linked accounts)."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    discord_id = data.get("discord_id")
    if not (isinstance(discord_id, str) and discord_id.isdigit()
            or isinstance(discord_id, int)):
        return jsonify({
            "ok": False, "error": "discord_id is required.",
        }), 400
    user = session.get("user") or {}
    try:
        link = mc_db.get_link(int(discord_id), gid)
        if link is None:
            return jsonify({
                "ok": False,
                "error": "That user has no linked Minecraft"
                         " account in this server.",
            }), 404
        mc_db.grant_mc_permission(
            gid, int(discord_id), MC_REGION_MANAGE,
            created_by=str(user.get("id") or ""))
        managers, grants = _nexus_view(gid)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not add that region manager: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "region_managers": managers,
        "mc_permissions": grants,
    })


@minecraft_api.post(
    "/minecraft/<int:gid>/nexus/managers/<int:discord_id>/remove")
@require_web_api_access("web:manage_logs")
def minecraft_nexus_remove_manager(gid, discord_id):
    """Staff remove: revoke region.manage. Seed managers (Emily
    + the LH owner) are the permanent floor and cannot be
    removed here."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    if int(discord_id) in SEED_MC_MANAGERS:
        return jsonify({
            "ok": False,
            "error": "Seed region managers cannot be removed"
                     " here.",
        }), 403
    try:
        revoked = mc_db.revoke_mc_permission(
            gid, int(discord_id), MC_REGION_MANAGE)
        managers, grants = _nexus_view(gid)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not remove that region manager: %s"
                     % type(exc).__name__,
        }), 503
    if not revoked:
        return jsonify({
            "ok": False,
            "error": "That user is not a region manager.",
        }), 404
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "region_managers": managers,
        "mc_permissions": grants,
    })


@minecraft_api.post("/minecraft/<int:gid>/nexus/permissions/revoke")
@require_web_api_access("web:manage_logs")
def minecraft_nexus_revoke_permission(gid):
    """Staff remove: revoke one MC-node grant from one player.
    Same seed floor as the manager remove above."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    permission = data.get("permission")
    if permission not in MC_PERMISSION_NODES:
        return jsonify({
            "ok": False,
            "error": "permission must be one of: %s"
                     % ", ".join(MC_PERMISSION_NODES),
        }), 400
    discord_id = data.get("discord_id")
    if not (isinstance(discord_id, str) and discord_id.isdigit()
            or isinstance(discord_id, int)):
        return jsonify({
            "ok": False, "error": "discord_id is required.",
        }), 400
    if (permission == MC_REGION_MANAGE
            and int(discord_id) in SEED_MC_MANAGERS):
        return jsonify({
            "ok": False,
            "error": "Seed region managers cannot lose"
                     " region.manage here.",
        }), 403
    try:
        revoked = mc_db.revoke_mc_permission(
            gid, int(discord_id), permission)
        managers, grants = _nexus_view(gid)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not revoke that permission: %s"
                     % type(exc).__name__,
        }), 503
    if not revoked:
        return jsonify({
            "ok": False,
            "error": "That user does not hold %s."
                     % permission,
        }), 404
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "region_managers": managers,
        "mc_permissions": grants,
    })


# ============================================================
# Schematics -- browser routes. Same web:manage_logs gate as
# the rest of the page, plus havenly.mc.edit on the logged-in
# Discord account (resolved the same way the mod's nodes are:
# _mc_member_perms, so guild admins pass and role/user grants
# count). The linked Minecraft account, when there is one,
# supplies the MC name/UUID recorded as the uploader.
# ============================================================

def _schematic_public(schematic):
    """The schematic shape the page and the mod both see."""
    return {
        "name": schematic["name"],
        "size": schematic["size"],
        "uploaded_by": schematic["uploaded_by"],
        "uploaded_by_discord_id":
            schematic["uploaded_by_discord_id"],
        "source": schematic["source"],
        "created_at": schematic["created_at"],
        "created_at_ms": schematic["created_at_ms"],
        "updated_at_ms": schematic["updated_at_ms"],
    }


def _web_schematic_caller(gid):
    """(discord_id, link, perms) for the logged-in user, or
    (None, None, []) when the session has no usable user id.
    perms are the caller's MC nodes in this guild."""
    user = session.get("user") or {}
    if not str(user.get("id") or "").isdigit():
        return None, None, []
    discord_id = int(user["id"])
    perms = _mc_member_perms(gid, discord_id)
    try:
        link = mc_db.get_link(discord_id, gid)
    except Exception:  # noqa: BLE001 - name/UUID are a nicety
        link = None
    return discord_id, link, perms


def _schematic_edit_error(perms):
    """403 response tuple when perms lacks havenly.mc.edit,
    else None."""
    if MC_EDIT in perms:
        return None
    return jsonify({
        "ok": False,
        "error": "You need the havenly.mc.edit permission to"
                 " use schematics. Ask a region manager to"
                 " grant it in-game.",
    }), 403


@minecraft_api.get("/minecraft/<int:gid>/schematics")
@require_web_api_access("web:manage_logs")
def minecraft_schematics_list(gid):
    """Schematics card data. A caller without havenly.mc.edit
    gets can_edit false and no list, so the page can show a
    clear note instead of an error."""
    try:
        discord_id, _link, perms = _web_schematic_caller(gid)
        if discord_id is None or MC_EDIT not in perms:
            return jsonify({
                "ok": True, "guild_id": str(gid),
                "can_edit": False, "can_manage": False,
                "discord_id": (
                    str(discord_id)
                    if discord_id is not None else None),
                "schematics": [],
            })
        schematics = mc_db.list_schematics()
    except SchematicTableMissing as exc:
        return jsonify({
            "ok": False, "error": str(exc),
        }), 503
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not read the schematics: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "can_edit": True,
        "can_manage": MC_REGION_MANAGE in perms,
        "discord_id": str(discord_id),
        "schematics": [
            _schematic_public(s) for s in schematics],
    })


@minecraft_api.post("/minecraft/<int:gid>/schematics/upload")
@require_web_api_access("web:manage_logs")
def minecraft_schematics_upload(gid):
    """Upload one .schem file (multipart: file, optional
    name). The name defaults to the file name without its
    .schem extension. Overwriting your own schematic is
    allowed; someone else's name is refused."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    try:
        discord_id, link, perms = _web_schematic_caller(gid)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not check your permissions: %s"
                     % type(exc).__name__,
        }), 503
    edit_error = _schematic_edit_error(perms)
    if discord_id is None or edit_error is not None:
        return edit_error or (jsonify({
            "ok": False,
            "error": "Authentication required.",
        }), 401)
    upload = request.files.get("file")
    if upload is None or not (upload.filename or ""):
        return jsonify({
            "ok": False, "error": "Pick a .schem file first.",
        }), 400
    if not upload.filename.lower().endswith(".schem"):
        return jsonify({
            "ok": False,
            "error": "Only .schem files can be uploaded.",
        }), 400
    raw_name = request.form.get("name") or upload.filename
    name, name_error = sanitize_schematic_name(raw_name)
    if name_error:
        return jsonify({
            "ok": False, "error": name_error,
        }), 400
    data = upload.read(SCHEMATIC_MAX_BYTES + 1)
    if not data:
        return jsonify({
            "ok": False, "error": "That file is empty.",
        }), 400
    if len(data) > SCHEMATIC_MAX_BYTES:
        return jsonify({
            "ok": False,
            "error": "That schematic is too large: the limit"
                     " is 16 MB.",
        }), 413
    try:
        user = session.get("user") or {}
        uploaded_by = (
            (link or {}).get("mc_name")
            or user.get("global_name")
            or user.get("username")
            or "Web user")
        schematic = mc_db.save_schematic(
            name, data, discord_id,
            (link or {}).get("mc_uuid"), uploaded_by, "web")
    except SchematicOwnerConflict as exc:
        return jsonify({
            "ok": False, "error": str(exc),
        }), 409
    except SchematicTableMissing as exc:
        return jsonify({
            "ok": False, "error": str(exc),
        }), 503
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not save that schematic: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "schematic": _schematic_public(schematic),
    })


@minecraft_api.get(
    "/minecraft/<int:gid>/schematics/download/<name>")
@require_web_api_access("web:manage_logs")
def minecraft_schematics_download(gid, name):
    """Download one stored schematic as <name>.schem."""
    clean_name, name_error = sanitize_schematic_name(name)
    if name_error:
        return jsonify({
            "ok": False, "error": name_error,
        }), 400
    try:
        discord_id, _link, perms = _web_schematic_caller(gid)
        edit_error = _schematic_edit_error(perms)
        if discord_id is None or edit_error is not None:
            return edit_error or (jsonify({
                "ok": False,
                "error": "Authentication required.",
            }), 401)
        schematic = mc_db.get_schematic(clean_name)
    except SchematicTableMissing as exc:
        return jsonify({
            "ok": False, "error": str(exc),
        }), 503
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not read that schematic: %s"
                     % type(exc).__name__,
        }), 503
    if schematic is None:
        return jsonify({
            "ok": False,
            "error": "No schematic named %s." % clean_name,
        }), 404
    path = schematic_file_path(schematic["filename"])
    if path is None or not os.path.isfile(path):
        return jsonify({
            "ok": False,
            "error": "The file for %s is missing on disk."
                     % schematic["name"],
        }), 503
    return send_file(
        path, as_attachment=True,
        download_name=schematic["name"] + ".schem",
        mimetype="application/octet-stream")


@minecraft_api.post("/minecraft/<int:gid>/schematics/delete")
@require_web_api_access("web:manage_logs")
def minecraft_schematics_delete(gid):
    """Delete one schematic. Only its owner (same Discord id
    or linked MC UUID) or a region manager may delete it;
    havenly.mc.edit is required either way."""
    csrf_error = _check_csrf()
    if csrf_error:
        return jsonify({"ok": False, "error": csrf_error}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    name, name_error = sanitize_schematic_name(data.get("name"))
    if name_error:
        return jsonify({
            "ok": False, "error": name_error,
        }), 400
    try:
        discord_id, link, perms = _web_schematic_caller(gid)
        edit_error = _schematic_edit_error(perms)
        if discord_id is None or edit_error is not None:
            return edit_error or (jsonify({
                "ok": False,
                "error": "Authentication required.",
            }), 401)
        schematic = mc_db.get_schematic(name)
        if schematic is None:
            return jsonify({
                "ok": False,
                "error": "No schematic named %s." % name,
            }), 404
        is_owner = (
            schematic["uploaded_by_discord_id"] is not None
            and schematic["uploaded_by_discord_id"]
            == str(discord_id))
        if not is_owner and link is not None:
            is_owner = (
                schematic["uploaded_by_mc_uuid"] is not None
                and schematic["uploaded_by_mc_uuid"].lower()
                == str(link["mc_uuid"]).lower())
        if not is_owner and MC_REGION_MANAGE not in perms:
            return jsonify({
                "ok": False,
                "error": "Only the owner of %s (or a region"
                         " manager) can delete it."
                         % schematic["name"],
            }), 403
        deleted = mc_db.delete_schematic(schematic["name"])
    except SchematicTableMissing as exc:
        return jsonify({
            "ok": False, "error": str(exc),
        }), 503
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not delete that schematic: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True, "guild_id": str(gid),
        "deleted": deleted["name"] if deleted else name,
    })


# ============================================================
# Internal endpoints -- machine-to-machine only, secret headers.
# No session gate, no CSRF: the secret header IS the auth.
# ============================================================

@minecraft_api.post("/internal/minecraft/events")
def minecraft_events():
    """MC plugin -> webUI: one chat event. Stores the line, then
    fires the Discord leg asynchronously. Never queues the event
    back to MC. 409 when event_id was already seen."""
    err, status = _mc_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    event_id, error = _clean_event_id(data.get("event_id"))
    if error:
        return jsonify({"ok": False, "error": error}), 400
    if (data.get("type") or "chat") != "chat":
        return jsonify({
            "ok": False, "error": "Only type 'chat' is supported.",
        }), 400
    text, error = _clean_message(data.get("message"))
    if error:
        return jsonify({"ok": False, "error": error}), 400
    author_name = data.get("player_name") or ""
    if not isinstance(author_name, str) or not author_name.strip():
        return jsonify({
            "ok": False, "error": "player_name is required.",
        }), 400
    player_uuid = data.get("player_uuid") or None
    if player_uuid is not None and not isinstance(player_uuid, str):
        return jsonify({
            "ok": False, "error": "player_uuid must be text.",
        }), 400
    sent_at = _sent_at_ms(data.get("sent_at"))
    try:
        row = mc_db.insert_chat(
            event_id, "minecraft", author_name.strip(), None,
            player_uuid, text, sent_at, relayed_to_discord=False)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not store the chat event: %s"
                     % type(exc).__name__,
        }), 503
    if row is None:
        return jsonify({
            "ok": False, "error": "event_id already seen.",
            "event_id": event_id,
        }), 409
    # Discord leg: only when a channel is set and the relay is on.
    # The plugin's POST has already answered by the time this runs
    # (daemon thread); a bridge failure only leaves
    # relayed_to_discord=false on the stored row.
    try:
        settings = _relay_guild_settings()
    except Exception:  # noqa: BLE001 - row already stored, skip leg
        settings = None
    if settings and settings.get("channel_id") \
            and settings.get("enabled", True):
        _fire_discord_relay_async(
            row["id"], settings["guild_id"],
            settings["channel_id"], author_name.strip(), text,
            event_id)
    return jsonify({"ok": True, "event_id": event_id})


@minecraft_api.post("/internal/minecraft/poll")
def minecraft_poll():
    """MC plugin -> webUI: poll for Discord/web -> MC messages.
    Also the heartbeat: records last_poll_at + the online list.
    Returns rows with id > after and marks them delivered."""
    err, status = _mc_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    try:
        after = int(data.get("after") or 0)
    except (TypeError, ValueError):
        after = 0
    online = data.get("online") or []
    if not isinstance(online, list):
        online = []
    max_players = data.get("max_players")
    if max_players is not None:
        try:
            max_players = int(max_players)
        except (TypeError, ValueError):
            max_players = None
        if max_players is not None and max_players < 0:
            max_players = None
    cleaned_online = []
    for player in online:
        if not isinstance(player, dict):
            continue
        name = player.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        entry = {"name": name.strip()}
        if isinstance(player.get("uuid"), str):
            entry["uuid"] = player["uuid"]
        cleaned_online.append(entry)
    # Item 5 (2026-11-21): plugin v1.2.0+ also reports its
    # whitelisted + banned players so the /userinfo panel can show
    # true status. Same cleaning shape as the online list; a
    # missing key means an old plugin -- None leaves the stored
    # value alone, so NULL always means "never reported".
    whitelisted = None
    raw_wl = data.get("whitelisted")
    if isinstance(raw_wl, list):
        whitelisted = []
        for player in raw_wl:
            if not isinstance(player, dict):
                continue
            name = player.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            entry = {"name": name.strip()}
            if isinstance(player.get("uuid"), str):
                entry["uuid"] = player["uuid"]
            whitelisted.append(entry)
    banned = None
    raw_banned = data.get("banned")
    if isinstance(raw_banned, list):
        banned = []
        for player in raw_banned:
            if not isinstance(player, dict):
                continue
            name = player.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            banned.append({"name": name.strip()})
    # Section 7 (2026-11-21): merged plugin v1.2.0+ also reports
    # its own player count, the server version and the uptime, so
    # the status board can show them. Missing/invalid (v1.1.0
    # sends none of these) is None, which leaves the stored value
    # alone -- a v1.1.0 heartbeat never wipes a v1.2.0 value.
    player_count = data.get("player_count")
    if player_count is not None:
        try:
            player_count = int(player_count)
        except (TypeError, ValueError):
            player_count = None
        if player_count is not None and player_count < 0:
            player_count = None
    server_version = data.get("server_version")
    if isinstance(server_version, str) and server_version.strip():
        server_version = server_version.strip()[:128]
    else:
        server_version = None
    uptime_seconds = data.get("uptime_seconds")
    if uptime_seconds is not None:
        try:
            uptime_seconds = int(uptime_seconds)
        except (TypeError, ValueError):
            uptime_seconds = None
        if uptime_seconds is not None and uptime_seconds < 0:
            uptime_seconds = None
    try:
        messages = mc_db.poll_queue(after=after)
        settings = _relay_guild_settings()
        guild_id = (
            int(settings["guild_id"]) if settings
            else LH_GUILD_ID)
        mc_db.record_poll(guild_id, cleaned_online,
                          max_players=max_players,
                          whitelisted=whitelisted,
                          banned=banned,
                          player_count=player_count,
                          server_version=server_version,
                          uptime_seconds=uptime_seconds)
        # Nexus 1.3.0: regions + locks ride the same 2 s poll.
        # Always present, empty when none -- the mod caches them
        # and re-reads them every poll, so a web-side change
        # lands in-game within one poll.
        regions = mc_db.list_regions()
        locks = mc_db.list_locks()
        hoppers = mc_db.list_hopper_links()
        # Nexus 1.5.0: permission nodes ride the poll too, keyed
        # by MC UUID, so a grant lands in-game within one poll
        # instead of waiting for the player to rejoin. One
        # member lookup per online player (the bridge call inside
        # _mc_member_perms); unlinked players and lookup failures
        # are left out, and the mod keeps their last known nodes.
        permissions = {}
        for entry in cleaned_online:
            uuid = entry.get("uuid")
            if not isinstance(uuid, str):
                continue
            try:
                link = mc_db.get_link_by_uuid(uuid)
                if link is None:
                    continue
                permissions[uuid] = _mc_member_perms(
                    int(link["guild_id"]), int(link["discord_id"]))
            except Exception:  # noqa: BLE001 - one bad entry skips
                continue
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not poll the relay queue: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True,
        "messages": messages,
        "regions": regions,
        "locks": locks,
        "hoppers": hoppers,
        "permissions": permissions,
        "server_time": int(time.time() * 1000),
    })


@minecraft_api.post("/internal/minecraft/relay")
def minecraft_relay():
    """Discord cog -> webUI: queue one Discord message for MC.
    Inserts one chat-log row + one queue row. NEVER calls the
    bridge job for a Discord-originated event (loop guard)."""
    err, status = _bridge_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    event_id, error = _clean_event_id(data.get("event_id"))
    if error:
        return jsonify({"ok": False, "error": error}), 400
    if (data.get("source") or "discord") not in ("discord", "web"):
        return jsonify({
            "ok": False, "error": "source must be 'discord' or 'web'.",
        }), 400
    text, error = _clean_message(data.get("message"))
    if error:
        return jsonify({"ok": False, "error": error}), 400
    author_name = data.get("author_name") or ""
    if not isinstance(author_name, str) or not author_name.strip():
        return jsonify({
            "ok": False, "error": "author_name is required.",
        }), 400
    author_id = data.get("author_discord_id")
    if author_id is not None:
        try:
            author_id = int(author_id)
        except (TypeError, ValueError):
            return jsonify({
                "ok": False,
                "error": "author_discord_id must be a number.",
            }), 400
    sent_at = _sent_at_ms(data.get("sent_at"))
    try:
        if mc_db.event_seen(event_id) or mc_db.queue_seen(event_id):
            return jsonify({
                "ok": False, "error": "event_id already seen.",
                "event_id": event_id,
            }), 409
        row = mc_db.insert_chat(
            event_id, data.get("source") or "discord",
            author_name.strip(), author_id, None, text, sent_at,
            relayed_to_discord=False)
        queue_id = mc_db.insert_queue(
            event_id, data.get("source") or "discord",
            author_name.strip(), author_id, text, sent_at)
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not queue the message: %s"
                     % type(exc).__name__,
        }), 503
    if row is None or queue_id is None:
        return jsonify({
            "ok": False, "error": "event_id already seen.",
            "event_id": event_id,
        }), 409
    return jsonify({"ok": True, "queue_id": queue_id})


# ============================================================
# Havenly Nexus 1.3.0 -- internal endpoints (same secret auth).
# ============================================================

def _clean_player_uuid(raw):
    """A UUID from a body value, or None."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return uuid.UUID(raw.strip())
    except (ValueError, AttributeError, TypeError):
        return None


def _clean_block_int(raw):
    """An int from a body value, or None."""
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _clean_world(raw):
    """A world name from a body value, or None."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    return raw.strip()[:128]


def _clean_block_pos(data, prefix=""):
    """(world, x, y, z, error) -- world + int coords, with an
    optional prefix (hopper_world / hopper_x ...)."""
    world = _clean_world(data.get(prefix + "world"))
    if world is None:
        return None, None, None, None, (
            "%sworld is required." % prefix)
    x = _clean_block_int(data.get(prefix + "x"))
    y = _clean_block_int(data.get(prefix + "y"))
    z = _clean_block_int(data.get(prefix + "z"))
    if x is None or y is None or z is None:
        return None, None, None, None, (
            "Block coordinates must be numbers.")
    return world, x, y, z, None


def _mc_member_perms(guild_id, discord_id):
    """([MC nodes], ) for one Discord user: the member's roles +
    admin bit come from the bridge, and the rows from
    command_permissions. When the bridge is down the roles and
    the admin shortcut are unknown, so only user-level rows
    decide (fail closed on roles)."""
    role_ids = []
    is_admin = False
    try:
        from web.services import bridge
        member = bridge.get_member(int(guild_id),
                                   int(discord_id))
    except Exception:  # noqa: BLE001 - bridge down degrades
        member = None
    if member:
        for role in (member.get("roles") or []):
            if isinstance(role, dict) and role.get("id"):
                role_ids.append(str(role["id"]))
        try:
            perms = int(member.get("guild_permissions") or 0)
            is_admin = bool(perms & 0x8)
        except (TypeError, ValueError):
            is_admin = False
    return mc_db.get_mc_permissions_for_user(
        guild_id, discord_id, role_ids, is_admin)


def _mc_caller(data):
    """(link, perms, error) for an internal endpoint's calling
    player. player_uuid must belong to a live link row -- delete
    the link and the caller resolves to nothing, so unlinking
    removes the player's MC permissions until they re-link."""
    player_uuid = _clean_player_uuid(data.get("player_uuid"))
    if player_uuid is None:
        return None, [], (jsonify({
            "ok": False, "error": "player_uuid is required.",
        }), 400)
    link = mc_db.get_link_by_uuid(str(player_uuid))
    if link is None:
        return None, [], (jsonify({
            "ok": False,
            "error": "That Minecraft account is not linked"
                     " to Discord.",
        }), 403)
    perms = _mc_member_perms(int(link["guild_id"]),
                             int(link["discord_id"]))
    return link, perms, None


def _mc_target_uuid(data):
    """(uuid_str, error) -- the grant/lock target: target_uuid
    wins, else target_name resolved through the link/seen
    tables, else player_uuid (the contract shape, where the
    caller is the target)."""
    target = _clean_player_uuid(data.get("target_uuid"))
    if target is not None:
        return str(target), None
    name = data.get("target_name")
    if isinstance(name, str) and name.strip():
        resolved = mc_db.resolve_uuid_by_mc_name(name.strip())
        if resolved is None:
            return None, (
                "No player called %s is known to the server."
                % name.strip())
        return resolved, None
    player_uuid = _clean_player_uuid(data.get("player_uuid"))
    if player_uuid is None:
        return None, "player_uuid is required."
    return str(player_uuid), None


def _mc_can_touch_lock(lock, caller_link, perms):
    """True when the caller owns the lock or holds the bypass
    node."""
    if lock is None:
        return False
    if str(lock["owner_uuid"]) == str(caller_link["mc_uuid"]):
        return True
    return MC_LOCK_BYPASS in perms


@minecraft_api.post("/internal/minecraft/permissions/check")
def minecraft_permissions_check():
    """Mod -> webUI: which MC permission nodes does this player
    hold? Resolves the live link row by MC UUID, then evaluates
    the custom permission rows for that Discord account. No
    link row -> linked false, no permissions."""
    err, status = _mc_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    player_uuid = _clean_player_uuid(data.get("player_uuid"))
    if player_uuid is None:
        return jsonify({
            "ok": False, "error": "player_uuid is required.",
        }), 400
    try:
        link = mc_db.get_link_by_uuid(str(player_uuid))
        if link is None:
            return jsonify({
                "ok": True, "linked": False,
                "discord_id": None, "permissions": [],
            })
        perms = _mc_member_perms(int(link["guild_id"]),
                                 int(link["discord_id"]))
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not check permissions: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True, "linked": True,
        "discord_id": str(link["discord_id"]),
        "permissions": perms,
    })


@minecraft_api.post("/internal/minecraft/locks")
def minecraft_locks():
    """Mod -> webUI: lock/unlock a container, add/remove a
    member, or link a hopper to a locked container. Only the
    container owner (or a bypass holder) may change a lock;
    a hopper link needs the same owner/bypass on the container."""
    err, status = _mc_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    action = data.get("action")
    if action not in ("lock", "unlock", "add_member",
                      "remove_member", "link_hopper"):
        return jsonify({
            "ok": False,
            "error": "action must be lock, unlock, add_member,"
                     " remove_member, or link_hopper.",
        }), 400
    try:
        link, perms, error = _mc_caller(data)
        if error is not None:
            return error
        world, x, y, z, pos_error = _clean_block_pos(data)
        if pos_error:
            return jsonify({
                "ok": False, "error": pos_error,
            }), 400
        if action == "lock":
            existing = mc_db.get_lock(world, x, y, z)
            if (existing is not None
                    and not _mc_can_touch_lock(
                        existing, link, perms)):
                return jsonify({
                    "ok": False,
                    "error": "That container is already locked"
                             " by someone else.",
                }), 403
            lock = mc_db.lock_container(
                world, x, y, z, link["mc_uuid"],
                data.get("player_name") or link["mc_name"])
            return jsonify({"ok": True, "lock": lock})
        lock = mc_db.get_lock(world, x, y, z)
        if lock is None:
            return jsonify({
                "ok": False,
                "error": "That container is not locked.",
            }), 404
        if not _mc_can_touch_lock(lock, link, perms):
            return jsonify({
                "ok": False,
                "error": "Only the lock owner (or a bypass"
                         " holder) can do that.",
            }), 403
        if action == "unlock":
            deleted = mc_db.unlock_container(world, x, y, z)
            return jsonify({"ok": True, "lock": deleted})
        if action == "link_hopper":
            h_world, hx, hy, hz, h_error = _clean_block_pos(
                data, "hopper_")
            if h_error:
                return jsonify({
                    "ok": False, "error": h_error,
                }), 400
            hopper = mc_db.link_hopper(
                h_world, hx, hy, hz, world, x, y, z,
                link["mc_uuid"])
            return jsonify({"ok": True, "hopper": hopper})
        member_uuid, target_error = _mc_target_uuid(data)
        if target_error:
            return jsonify({
                "ok": False, "error": target_error,
            }), 400
        if action == "add_member":
            lock = mc_db.add_lock_member(
                world, x, y, z, member_uuid)
        else:
            lock = mc_db.remove_lock_member(
                world, x, y, z, member_uuid)
        return jsonify({"ok": True, "lock": lock})
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not update the lock: %s"
                     % type(exc).__name__,
        }), 503


@minecraft_api.post("/internal/minecraft/regions")
def minecraft_regions():
    """Mod -> webUI: create/delete a protected region, or
    replace its per-action toggles. Only a region manager
    (havenly.mc.region.manage) may call it. Create normalises
    min/max so a backwards corner pair still works; delete
    and update_toggles take id (preferred) or name."""
    err, status = _mc_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    action = data.get("action")
    if action not in ("create", "delete", "update_toggles"):
        return jsonify({
            "ok": False,
            "error": "action must be create, delete, or"
                     " update_toggles.",
        }), 400
    try:
        link, perms, error = _mc_caller(data)
        if error is not None:
            return error
        if MC_REGION_MANAGE not in perms:
            return jsonify({
                "ok": False,
                "error": "Only a region manager can do that.",
            }), 403
        if action == "create":
            name = data.get("name")
            if (not isinstance(name, str) or not name.strip()
                    or len(name.strip()) > 64):
                return jsonify({
                    "ok": False,
                    "error": "name is required (max 64 chars).",
                }), 400
            world = _clean_world(data.get("world"))
            if world is None:
                return jsonify({
                    "ok": False, "error": "world is required.",
                }), 400
            coords = [
                _clean_block_int(data.get(key))
                for key in ("min_x", "min_y", "min_z",
                            "max_x", "max_y", "max_z")]
            if any(c is None for c in coords):
                return jsonify({
                    "ok": False,
                    "error": "All six corner coordinates are"
                             " required.",
                }), 400
            min_x, min_y, min_z, max_x, max_y, max_z = coords
            region = mc_db.create_region(
                name.strip(), world,
                min(min_x, max_x), min(min_y, max_y),
                min(min_z, max_z), max(min_x, max_x),
                max(min_y, max_y), max(min_z, max_z),
                created_by_uuid=link["mc_uuid"],
                created_by_name=(
                    data.get("player_name") or link["mc_name"]),
                toggles=data.get("toggles"))
            if region is None:
                return jsonify({
                    "ok": False,
                    "error": "A region called %s already exists."
                             % name.strip(),
                }), 409
            return jsonify({"ok": True, "region": region})
        region_id = _clean_block_int(data.get("id"))
        name = data.get("name")
        region = mc_db.get_region(
            region_id=region_id,
            name=(name.strip() if isinstance(name, str)
                  and name.strip() else None))
        if region is None:
            return jsonify({
                "ok": False, "error": "No such region.",
            }), 404
        if action == "delete":
            deleted = mc_db.delete_region(region["id"])
            return jsonify({"ok": True, "region": deleted})
        region = mc_db.update_region_toggles(
            region["id"], data.get("toggles"))
        return jsonify({"ok": True, "region": region})
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not update regions: %s"
                     % type(exc).__name__,
        }), 503


@minecraft_api.post("/internal/minecraft/permissions/grant")
def minecraft_permissions_grant():
    """Mod -> webUI: grant/revoke one MC node for a Minecraft
    player (their linked Discord account). The caller is
    player_uuid unless caller_uuid is given, and the target is
    target_uuid / target_name unless neither is given, in which
    case the target is player_uuid too (the contract shape: a
    manager granting a node to themselves). Either way the
    caller must hold region.manage. Seed managers (Emily + the
    LH owner) can never lose region.manage here -- they are the
    permanent floor, same as the web bypass list."""
    err, status = _mc_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    action = data.get("action")
    if action not in ("grant", "revoke"):
        return jsonify({
            "ok": False,
            "error": "action must be grant or revoke.",
        }), 400
    permission = data.get("permission")
    if permission not in MC_PERMISSION_NODES:
        return jsonify({
            "ok": False,
            "error": "permission must be one of: %s"
                     % ", ".join(MC_PERMISSION_NODES),
        }), 400
    try:
        caller_uuid = _clean_player_uuid(
            data.get("caller_uuid"))
        caller_data = dict(data)
        if caller_uuid is not None:
            caller_data["player_uuid"] = str(caller_uuid)
            caller_data["player_name"] = (
                data.get("caller_name")
                or data.get("player_name"))
        link, perms, error = _mc_caller(caller_data)
        if error is not None:
            return error
        if MC_REGION_MANAGE not in perms:
            return jsonify({
                "ok": False,
                "error": "Only a region manager can do that.",
            }), 403
        target_uuid, target_error = _mc_target_uuid(data)
        if target_error:
            return jsonify({
                "ok": False, "error": target_error,
            }), 400
        target_link = mc_db.get_link_by_uuid(target_uuid)
        if target_link is None:
            return jsonify({
                "ok": False,
                "error": "That Minecraft account is not linked"
                         " to Discord.",
            }), 404
        target_discord = int(target_link["discord_id"])
        target_guild = int(target_link["guild_id"])
        if (action == "revoke"
                and permission == MC_REGION_MANAGE
                and target_discord in SEED_MC_MANAGERS):
            return jsonify({
                "ok": False,
                "error": "Seed region managers cannot lose"
                         " region.manage here.",
            }), 403
        if action == "grant":
            mc_db.grant_mc_permission(
                target_guild, target_discord, permission,
                created_by=str(link["discord_id"]))
            return jsonify({
                "ok": True, "granted": True,
                "discord_id": str(target_discord),
                "permission": permission,
            })
        revoked = mc_db.revoke_mc_permission(
            target_guild, target_discord, permission)
        return jsonify({
            "ok": True, "revoked": revoked,
            "discord_id": str(target_discord),
            "permission": permission,
        })
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not update permissions: %s"
                     % type(exc).__name__,
        }), 503


# ============================================================
# Schematics -- internal endpoints (same secret auth). The
# caller must be linked and hold havenly.mc.edit.
# ============================================================

def _mc_schematic_caller(data):
    """(link, perms, error) -- _mc_caller plus the edit-node
    check every schematic endpoint requires."""
    link, perms, error = _mc_caller(data)
    if error is not None:
        return None, [], error
    if MC_EDIT not in perms:
        return None, [], (jsonify({
            "ok": False,
            "error": "You need the havenly.mc.edit permission"
                     " to use schematics.",
        }), 403)
    return link, perms, None


@minecraft_api.post("/internal/minecraft/schematics/list")
def minecraft_schematics_internal_list():
    """Mod -> webUI: every stored schematic (name, size in
    bytes, uploaded_by, created_at)."""
    err, status = _mc_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    try:
        _link, _perms, error = _mc_schematic_caller(data)
        if error is not None:
            return error
        schematics = mc_db.list_schematics()
    except SchematicTableMissing as exc:
        return jsonify({
            "ok": False, "error": str(exc),
        }), 503
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not list schematics: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True,
        "schematics": [
            _schematic_public(s) for s in schematics],
    })


@minecraft_api.post("/internal/minecraft/schematics/fetch")
def minecraft_schematics_internal_fetch():
    """Mod -> webUI: one schematic's bytes, base64-encoded.
    The name may be sent with or without .schem and in any
    case; the stored name is returned."""
    err, status = _mc_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    name, name_error = sanitize_schematic_name(data.get("name"))
    if name_error:
        return jsonify({
            "ok": False, "error": name_error,
        }), 400
    try:
        _link, _perms, error = _mc_schematic_caller(data)
        if error is not None:
            return error
        schematic = mc_db.get_schematic(name)
        if schematic is None:
            return jsonify({
                "ok": False,
                "error": "No schematic named %s." % name,
            }), 404
        content = mc_db.read_schematic_bytes(schematic)
    except SchematicTableMissing as exc:
        return jsonify({
            "ok": False, "error": str(exc),
        }), 503
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not fetch that schematic: %s"
                     % type(exc).__name__,
        }), 503
    if content is None:
        return jsonify({
            "ok": False,
            "error": "The file for %s is missing on disk."
                     % schematic["name"],
        }), 503
    return jsonify({
        "ok": True,
        "name": schematic["name"],
        "size": schematic["size"],
        "uploaded_by": schematic["uploaded_by"],
        "content_base64": base64.b64encode(content).decode(
            "ascii"),
    })


@minecraft_api.post("/internal/minecraft/schematics/save")
def minecraft_schematics_internal_save():
    """Mod -> webUI: save the caller's clipboard as a named
    schematic (base64 .schem bytes, 16 MB cap). The same
    owner may overwrite their own schematic; a name owned by
    someone else is refused."""
    err, status = _mc_secret_check()
    if err is not None:
        return err, status
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False, "error": "Body must be JSON.",
        }), 400
    name, name_error = sanitize_schematic_name(data.get("name"))
    if name_error:
        return jsonify({
            "ok": False, "error": name_error,
        }), 400
    raw_content = data.get("content_base64")
    if not isinstance(raw_content, str) or not raw_content.strip():
        return jsonify({
            "ok": False, "error": "content_base64 is required.",
        }), 400
    cleaned = "".join(raw_content.split())
    if len(cleaned) > ((SCHEMATIC_MAX_BYTES + 2) // 3) * 4 + 4:
        return jsonify({
            "ok": False,
            "error": "That schematic is too large: the limit"
                     " is 16 MB.",
        }), 413
    try:
        content = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError):
        return jsonify({
            "ok": False,
            "error": "content_base64 is not valid base64.",
        }), 400
    if not content:
        return jsonify({
            "ok": False, "error": "That schematic is empty.",
        }), 400
    if len(content) > SCHEMATIC_MAX_BYTES:
        return jsonify({
            "ok": False,
            "error": "That schematic is too large: the limit"
                     " is 16 MB.",
        }), 413
    try:
        link, _perms, error = _mc_schematic_caller(data)
        if error is not None:
            return error
        player_name = data.get("player_name")
        uploaded_by = (
            player_name.strip()[:64]
            if isinstance(player_name, str)
            and player_name.strip()
            else link["mc_name"])
        schematic = mc_db.save_schematic(
            name, content, int(link["discord_id"]),
            link["mc_uuid"], uploaded_by, "mod")
    except SchematicOwnerConflict as exc:
        return jsonify({
            "ok": False, "error": str(exc),
        }), 409
    except SchematicTableMissing as exc:
        return jsonify({
            "ok": False, "error": str(exc),
        }), 503
    except Exception as exc:  # noqa: BLE001 - DB down degrades
        return jsonify({
            "ok": False,
            "error": "Could not save that schematic: %s"
                     % type(exc).__name__,
        }), 503
    return jsonify({
        "ok": True,
        "name": schematic["name"],
        "size": schematic["size"],
    })
