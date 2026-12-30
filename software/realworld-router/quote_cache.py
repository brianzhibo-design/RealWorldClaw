#!/usr/bin/env python3
"""Persistent SQLite WAL quote cache with TTL, SWR & per-provider rate-limit backoff (RWRP v1).

Design invariants:
  - Pure Python stdlib (`sqlite3` in WAL mode, default `~/.rwc-router-cache.db`, override via `RWC_ROUTER_CACHE_DB`).
  - Strict `0600` file permissions on creation and symlink refusal.
  - Deterministic canonical SHA-256 cache keys (`provider_id + process + normalized_spec_json`).
  - Per-domain default TTLs (`parts_bom`: 900s, `pcb_pcba`: 3600s, `mech_3dp_cnc`: 3600s, `logistics_human`: 1800s)
    plus stale-while-revalidate (SWR) window and per-provider rate-limit backoff tracking.
  - Strict quote-source honesty: preserves original `quote_source` (`local_edge` | `live_api` |
    `formula_estimate_pre_api`) and attaches explicit `cache` provenance metadata.
  - Zero secret storage: strips any credential-like fields before hashing or persistence.
"""
from __future__ import annotations

import contextlib
import copy
import datetime
import hashlib
import json
import math
import os
import pathlib
import sqlite3
import time
import urllib.error
from typing import Any, Callable

CACHE_SCHEMA_VERSION = "rwrp.quote_cache.v1"

VALID_QUOTE_SOURCES: frozenset[str] = frozenset(
    {
        "local_edge",
        "live_api",
        "formula_estimate_pre_api",
    }
)

DEFAULT_DOMAIN_TTLS: dict[str, int] = {
    "parts_bom": 900,
    "pcb_pcba": 3600,
    "mech_3dp_cnc": 3600,
    "logistics_human": 1800,
}

DEFAULT_DOMAIN_SWR: dict[str, int] = {
    "parts_bom": 900,
    "pcb_pcba": 3600,
    "mech_3dp_cnc": 3600,
    "logistics_human": 1800,
}

DEFAULT_FALLBACK_TTL_S = 1800
DEFAULT_FALLBACK_SWR_S = 1800

# Transient routing/control keys excluded from per-provider quote cache keys
_TRANSIENT_SPEC_KEYS: frozenset[str] = frozenset(
    {
        "strategy",
        "allow_providers",
        "exclude_providers",
        "use_cache",
        "bypass_cache",
        "cache_ttl_s",
        "cache_swr_s",
        "offline",
    }
)

# Case-insensitive key fragments that must never be hashed into or stored in the cache DB
_SECRET_KEY_FRAGMENTS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "token",
    "authorization",
    "auth_header",
    "credential",
    "private_key",
    "bearer",
    "cookie",
)


def _utc_iso(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _is_secret_key(key: str) -> bool:
    low = key.strip().lower()
    return any(frag in low for frag in _SECRET_KEY_FRAGMENTS)


def sanitize_no_secrets(value: Any) -> Any:
    """Recursively remove credential/token/secret fields so secrets are never persisted."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            ks = str(k)
            if _is_secret_key(ks):
                continue
            cleaned[ks] = sanitize_no_secrets(v)
        return cleaned
    if isinstance(value, list):
        return [sanitize_no_secrets(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_no_secrets(item) for item in value]
    return value


def _canonicalize_value(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"Non-finite float not allowed in cache key: {value!r}")
        if value.is_integer():
            return int(value)
        return round(value, 6)
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        return [_canonicalize_value(item) for item in value]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k in sorted(value.keys(), key=lambda x: str(x)):
            ks = str(k).strip()
            if _is_secret_key(ks):
                continue
            v = value[k]
            if v is None:
                continue
            out[ks] = _canonicalize_value(v)
        return out
    return str(value)


def normalize_spec_for_cache(spec: dict[str, Any]) -> dict[str, Any]:
    """Produce a deterministic, secret-free canonical spec dict for quote cache keying."""
    if not isinstance(spec, dict):
        raise ValueError("Quote spec must be a JSON object")
    filtered: dict[str, Any] = {}
    for k, v in spec.items():
        ks = str(k).strip()
        if ks in _TRANSIENT_SPEC_KEYS or _is_secret_key(ks) or v is None:
            continue
        filtered[ks] = v
    normalized = _canonicalize_value(filtered)
    dest = str(normalized.get("destination_country") or "US").strip().upper()
    normalized["destination_country"] = dest
    if "process" in normalized and isinstance(normalized["process"], str):
        normalized["process"] = normalized["process"].strip().lower()
    if "material" in normalized and isinstance(normalized["material"], str):
        normalized["material"] = normalized["material"].strip().upper()
    return normalized


def compute_cache_key(provider_id: str, process: str, spec: dict[str, Any]) -> str:
    """Compute deterministic canonical SHA-256 cache key for `(provider_id, process, spec)`."""
    pid = str(provider_id or "").strip().lower()
    proc = str(process or "").strip().lower()
    if not pid:
        raise ValueError("provider_id must be non-empty")
    if not proc:
        raise ValueError("process must be non-empty")
    normalized = normalize_spec_for_cache(spec)
    normalized["process"] = proc
    normalized_spec_json = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    material = f"{pid}|{proc}|{normalized_spec_json}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def resolve_cache_db_path(override: pathlib.Path | str | None = None) -> pathlib.Path:
    """Resolve persistent cache SQLite DB path (arg > `RWC_ROUTER_CACHE_DB` > `~/.rwc-router-cache.db`)."""
    if override is not None and str(override).strip():
        return pathlib.Path(override).expanduser()
    env_override = os.environ.get("RWC_ROUTER_CACHE_DB", "").strip()
    if env_override:
        return pathlib.Path(env_override).expanduser()
    return pathlib.Path.home() / ".rwc-router-cache.db"


def default_ttl_for_domain(domain: str) -> int:
    return DEFAULT_DOMAIN_TTLS.get(str(domain or "").strip().lower(), DEFAULT_FALLBACK_TTL_S)


def default_swr_for_domain(domain: str) -> int:
    return DEFAULT_DOMAIN_SWR.get(str(domain or "").strip().lower(), DEFAULT_FALLBACK_SWR_S)


def extract_retry_after_seconds(exc: BaseException) -> float | None:
    """Extract Retry-After backoff seconds from an HTTP 429 or rate-limit exception."""
    explicit = getattr(exc, "retry_after_s", None)
    if explicit is not None:
        try:
            val = float(explicit)
            if math.isfinite(val) and val > 0:
                return min(val, 86400.0)
        except (TypeError, ValueError):
            pass

    code = getattr(exc, "code", None)
    status = getattr(exc, "status", None)
    if code == 429 or status == 429:
        hdrs = getattr(exc, "headers", None)
        if hdrs is not None:
            raw = hdrs.get("Retry-After") or hdrs.get("retry-after")
            if raw is not None:
                try:
                    val = float(str(raw).strip())
                    if math.isfinite(val) and val > 0:
                        return min(val, 86400.0)
                except ValueError:
                    pass
        return 60.0

    if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
        return 60.0
    return None


def _ensure_secure_sqlite_file(db_path: pathlib.Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists() and db_path.is_symlink():
        raise ValueError(f"Refusing to open quote cache database through a symlink: {db_path}")
    if not db_path.exists():
        fd = os.open(str(db_path), os.O_RDWR | os.O_CREAT, 0o600)
        os.close(fd)
    os.chmod(db_path, 0o600)


def _harden_wal_sidecars(db_path: pathlib.Path) -> None:
    for suffix in ("-wal", "-shm"):
        sidecar = pathlib.Path(f"{db_path}{suffix}")
        try:
            if sidecar.exists() and not sidecar.is_symlink():
                os.chmod(sidecar, 0o600)
        except OSError:
            pass


class QuoteCache:
    """Persistent SQLite WAL quote cache with domain TTLs, SWR window & rate-limit tracker."""

    def __init__(
        self,
        db_path: pathlib.Path | str | None = None,
        *,
        domain_ttls: dict[str, int] | None = None,
        domain_swr: dict[str, int] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.db_path = resolve_cache_db_path(db_path)
        self.domain_ttls = dict(DEFAULT_DOMAIN_TTLS)
        if domain_ttls:
            for k, v in domain_ttls.items():
                self.domain_ttls[str(k).strip().lower()] = max(1, int(v))
        self.domain_swr = dict(DEFAULT_DOMAIN_SWR)
        if domain_swr:
            for k, v in domain_swr.items():
                self.domain_swr[str(k).strip().lower()] = max(0, int(v))
        self._clock = clock or time.time
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        _ensure_secure_sqlite_file(self.db_path)
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        _harden_wal_sidecars(self.db_path)
        return conn

    def _init_db(self) -> None:
        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS quote_cache (
                        cache_key TEXT PRIMARY KEY,
                        provider_id TEXT NOT NULL,
                        domain TEXT NOT NULL,
                        process TEXT NOT NULL,
                        quote_source TEXT NOT NULL,
                        quote_json TEXT NOT NULL,
                        cached_at REAL NOT NULL,
                        cached_at_iso TEXT NOT NULL,
                        ttl_s INTEGER NOT NULL,
                        swr_s INTEGER NOT NULL,
                        hit_count INTEGER NOT NULL DEFAULT 0,
                        last_hit_at REAL
                    );
                    CREATE INDEX IF NOT EXISTS idx_quote_cache_provider ON quote_cache(provider_id);
                    CREATE INDEX IF NOT EXISTS idx_quote_cache_domain ON quote_cache(domain);
                    CREATE INDEX IF NOT EXISTS idx_quote_cache_cached_at ON quote_cache(cached_at);

                    CREATE TABLE IF NOT EXISTS rate_limits (
                        provider_id TEXT PRIMARY KEY,
                        blocked_until REAL NOT NULL,
                        blocked_until_iso TEXT NOT NULL,
                        retry_after_s REAL NOT NULL,
                        reason TEXT NOT NULL DEFAULT 'rate_limited',
                        hit_count INTEGER NOT NULL DEFAULT 1,
                        updated_at REAL NOT NULL,
                        updated_at_iso TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS cache_metrics (
                        key TEXT PRIMARY KEY,
                        value INTEGER NOT NULL DEFAULT 0
                    );
                    """
                )
        os.chmod(self.db_path, 0o600)
        _harden_wal_sidecars(self.db_path)

    def _inc_metric(self, conn: sqlite3.Connection, key: str, delta: int = 1) -> None:
        conn.execute(
            """
            INSERT INTO cache_metrics(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = value + excluded.value
            """,
            (key, int(delta)),
        )

    def ttl_for_domain(self, domain: str) -> int:
        return self.domain_ttls.get(str(domain or "").strip().lower(), DEFAULT_FALLBACK_TTL_S)

    def swr_for_domain(self, domain: str) -> int:
        return self.domain_swr.get(str(domain or "").strip().lower(), DEFAULT_FALLBACK_SWR_S)

    def put(
        self,
        provider_id: str,
        process: str,
        spec: dict[str, Any],
        quote: dict[str, Any],
        *,
        domain: str | None = None,
        ttl_s: int | None = None,
        swr_s: int | None = None,
    ) -> dict[str, Any]:
        """Persist a quote with strict quote_source validation and zero secret storage."""
        if not isinstance(quote, dict):
            raise ValueError("quote must be a JSON object")
        quote_source = str(quote.get("quote_source") or "").strip()
        if quote_source not in VALID_QUOTE_SOURCES:
            raise ValueError(f"Unsupported quote_source {quote_source!r}; expected one of {sorted(VALID_QUOTE_SOURCES)}")

        pid = str(provider_id or quote.get("provider_id") or "").strip().lower()
        proc = str(process or "").strip().lower()
        dom = str(domain or quote.get("domain") or "mech_3dp_cnc").strip().lower()
        effective_ttl = max(1, int(ttl_s)) if ttl_s is not None else self.ttl_for_domain(dom)
        effective_swr = max(0, int(swr_s)) if swr_s is not None else self.swr_for_domain(dom)

        cache_key = compute_cache_key(pid, proc, spec)
        stored_quote = sanitize_no_secrets(copy.deepcopy(quote))
        stored_quote.pop("cache", None)
        stored_quote["quote_source"] = quote_source
        quote_json = json.dumps(stored_quote, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

        now = float(self._clock())
        now_iso = _utc_iso(now)
        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO quote_cache (
                        cache_key, provider_id, domain, process, quote_source,
                        quote_json, cached_at, cached_at_iso, ttl_s, swr_s, hit_count, last_hit_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        provider_id = excluded.provider_id,
                        domain = excluded.domain,
                        process = excluded.process,
                        quote_source = excluded.quote_source,
                        quote_json = excluded.quote_json,
                        cached_at = excluded.cached_at,
                        cached_at_iso = excluded.cached_at_iso,
                        ttl_s = excluded.ttl_s,
                        swr_s = excluded.swr_s,
                        hit_count = 0,
                        last_hit_at = NULL
                    """,
                    (cache_key, pid, dom, proc, quote_source, quote_json, now, now_iso, effective_ttl, effective_swr),
                )
                self._inc_metric(conn, "writes", 1)

        return {
            "cache_key": cache_key,
            "provider_id": pid,
            "domain": dom,
            "process": proc,
            "quote_source": quote_source,
            "cached_at": now_iso,
            "ttl_s": effective_ttl,
            "swr_s": effective_swr,
        }

    def get(
        self,
        provider_id: str,
        process: str,
        spec: dict[str, Any],
        *,
        allow_stale: bool = True,
        record_metric: bool = True,
    ) -> dict[str, Any] | None:
        """Retrieve a cached quote preserving original `quote_source` and appending `cache` metadata."""
        cache_key = compute_cache_key(provider_id, process, spec)
        now = float(self._clock())
        with contextlib.closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT cache_key, provider_id, domain, process, quote_source,
                       quote_json, cached_at, cached_at_iso, ttl_s, swr_s
                FROM quote_cache
                WHERE cache_key = ?
                """,
                (cache_key,),
            ).fetchone()
            if row is None:
                if record_metric:
                    with conn:
                        self._inc_metric(conn, "misses", 1)
                return None

            cached_at = float(row["cached_at"])
            ttl_s = int(row["ttl_s"])
            swr_s = int(row["swr_s"])
            age_s = max(0.0, now - cached_at)
            is_fresh = age_s <= float(ttl_s)
            is_stale = (not is_fresh) and (age_s <= float(ttl_s + swr_s))

            if not is_fresh and not (allow_stale and is_stale):
                if record_metric:
                    with conn:
                        self._inc_metric(conn, "misses", 1)
                return None

            quote = json.loads(row["quote_json"])
            # Strict quote-source honesty: preserve original source verbatim, never promote to live_api
            original_source = str(row["quote_source"])
            if original_source not in VALID_QUOTE_SOURCES:
                return None
            quote["quote_source"] = original_source
            quote["cache"] = {
                "hit": True,
                "stale": bool(is_stale),
                "cached_at": str(row["cached_at_iso"]),
                "age_s": round(age_s, 3),
                "ttl_s": ttl_s,
                "swr_s": swr_s,
                "cache_key": cache_key,
            }
            if record_metric:
                with conn:
                    conn.execute(
                        "UPDATE quote_cache SET hit_count = hit_count + 1, last_hit_at = ? WHERE cache_key = ?",
                        (now, cache_key),
                    )
                    self._inc_metric(conn, "stale_hits" if is_stale else "hits", 1)
            return quote

    def record_rate_limit(
        self,
        provider_id: str,
        retry_after_s: float,
        *,
        reason: str = "http_429_rate_limit",
    ) -> dict[str, Any]:
        """Record a provider rate-limit backoff window (`retry_after_s` seconds from now)."""
        pid = str(provider_id or "").strip().lower()
        if not pid:
            raise ValueError("provider_id must be non-empty")
        delay = float(retry_after_s)
        if not math.isfinite(delay) or delay <= 0:
            raise ValueError("retry_after_s must be a positive finite number")
        delay = min(delay, 86400.0)
        now = float(self._clock())
        blocked_until = now + delay
        now_iso = _utc_iso(now)
        until_iso = _utc_iso(blocked_until)
        clean_reason = str(reason or "rate_limited").strip()[:160]

        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO rate_limits (
                        provider_id, blocked_until, blocked_until_iso, retry_after_s,
                        reason, hit_count, updated_at, updated_at_iso
                    ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                    ON CONFLICT(provider_id) DO UPDATE SET
                        blocked_until = MAX(rate_limits.blocked_until, excluded.blocked_until),
                        blocked_until_iso = CASE
                            WHEN excluded.blocked_until >= rate_limits.blocked_until
                            THEN excluded.blocked_until_iso
                            ELSE rate_limits.blocked_until_iso
                        END,
                        retry_after_s = excluded.retry_after_s,
                        reason = excluded.reason,
                        hit_count = rate_limits.hit_count + 1,
                        updated_at = excluded.updated_at,
                        updated_at_iso = excluded.updated_at_iso
                    """,
                    (pid, blocked_until, until_iso, delay, clean_reason, now, now_iso),
                )
                self._inc_metric(conn, "rate_limits_recorded", 1)
                row = conn.execute(
                    "SELECT * FROM rate_limits WHERE provider_id = ?",
                    (pid,),
                ).fetchone()

        return {
            "ok": True,
            "provider_id": pid,
            "retry_after_s": round(delay, 3),
            "blocked_until": str(row["blocked_until_iso"]),
            "remaining_s": round(max(0.0, float(row["blocked_until"]) - now), 3),
            "reason": str(row["reason"]),
            "hit_count": int(row["hit_count"]),
        }

    def get_rate_limit(self, provider_id: str) -> dict[str, Any] | None:
        pid = str(provider_id or "").strip().lower()
        if not pid:
            return None
        now = float(self._clock())
        with contextlib.closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM rate_limits WHERE provider_id = ?",
                (pid,),
            ).fetchone()
            if row is None:
                return None
            remaining = float(row["blocked_until"]) - now
            if remaining <= 0:
                return None
            return {
                "provider_id": pid,
                "blocked_until": str(row["blocked_until_iso"]),
                "remaining_s": round(remaining, 3),
                "retry_after_s": float(row["retry_after_s"]),
                "reason": str(row["reason"]),
                "hit_count": int(row["hit_count"]),
                "updated_at": str(row["updated_at_iso"]),
            }

    def is_rate_limited(self, provider_id: str) -> bool:
        return self.get_rate_limit(provider_id) is not None

    def clear_rate_limit(self, provider_id: str) -> bool:
        pid = str(provider_id or "").strip().lower()
        with contextlib.closing(self._connect()) as conn:
            with conn:
                cur = conn.execute("DELETE FROM rate_limits WHERE provider_id = ?", (pid,))
                return cur.rowcount > 0

    def invalidate(self, *, provider_id: str | None = None, cache_key: str | None = None) -> int:
        with contextlib.closing(self._connect()) as conn:
            with conn:
                if cache_key:
                    cur = conn.execute("DELETE FROM quote_cache WHERE cache_key = ?", (str(cache_key).strip(),))
                elif provider_id:
                    cur = conn.execute(
                        "DELETE FROM quote_cache WHERE provider_id = ?",
                        (str(provider_id).strip().lower(),),
                    )
                else:
                    cur = conn.execute("DELETE FROM quote_cache")
                return int(cur.rowcount)

    def prune_expired(self) -> int:
        now = float(self._clock())
        with contextlib.closing(self._connect()) as conn:
            with conn:
                cur_q = conn.execute(
                    "DELETE FROM quote_cache WHERE (? - cached_at) > (ttl_s + swr_s)",
                    (now,),
                )
                conn.execute("DELETE FROM rate_limits WHERE blocked_until <= ?", (now,))
                pruned = int(cur_q.rowcount)
                if pruned:
                    self._inc_metric(conn, "evictions", pruned)
                return pruned

    def clear(self) -> int:
        with contextlib.closing(self._connect()) as conn:
            with conn:
                cur = conn.execute("DELETE FROM quote_cache")
                conn.execute("DELETE FROM rate_limits")
                conn.execute("DELETE FROM cache_metrics")
                return int(cur.rowcount)

    def stats(self, *, prune: bool = False) -> dict[str, Any]:
        """Return persistent cache inventory, hit/miss ratios, domain breakdown & active rate limits."""
        pruned_count = self.prune_expired() if prune else 0
        now = float(self._clock())
        with contextlib.closing(self._connect()) as conn:
            journal_mode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
            rows = conn.execute(
                "SELECT provider_id, domain, quote_source, cached_at, ttl_s, swr_s, hit_count FROM quote_cache"
            ).fetchall()
            rl_rows = conn.execute(
                "SELECT * FROM rate_limits WHERE blocked_until > ? ORDER BY blocked_until ASC",
                (now,),
            ).fetchall()
            metric_rows = conn.execute("SELECT key, value FROM cache_metrics").fetchall()

        fresh_count = 0
        stale_count = 0
        expired_count = 0
        by_domain: dict[str, int] = {}
        by_source: dict[str, int] = {"local_edge": 0, "live_api": 0, "formula_estimate_pre_api": 0}
        by_provider: dict[str, int] = {}

        for r in rows:
            age_s = max(0.0, now - float(r["cached_at"]))
            ttl_s = int(r["ttl_s"])
            swr_s = int(r["swr_s"])
            if age_s <= ttl_s:
                fresh_count += 1
            elif age_s <= ttl_s + swr_s:
                stale_count += 1
            else:
                expired_count += 1
            dom = str(r["domain"])
            by_domain[dom] = by_domain.get(dom, 0) + 1
            qs = str(r["quote_source"])
            by_source[qs] = by_source.get(qs, 0) + 1
            pid = str(r["provider_id"])
            by_provider[pid] = by_provider.get(pid, 0) + 1

        metrics_map = {str(r["key"]): int(r["value"]) for r in metric_rows}
        hits = metrics_map.get("hits", 0)
        stale_hits = metrics_map.get("stale_hits", 0)
        misses = metrics_map.get("misses", 0)
        writes = metrics_map.get("writes", 0)
        total_lookups = hits + stale_hits + misses
        hit_rate = round((hits + stale_hits) / total_lookups, 4) if total_lookups > 0 else 0.0

        active_rate_limits = [
            {
                "provider_id": str(r["provider_id"]),
                "blocked_until": str(r["blocked_until_iso"]),
                "remaining_s": round(max(0.0, float(r["blocked_until"]) - now), 3),
                "retry_after_s": float(r["retry_after_s"]),
                "reason": str(r["reason"]),
                "hit_count": int(r["hit_count"]),
            }
            for r in rl_rows
        ]

        mode_oct = oct(os.stat(self.db_path).st_mode & 0o777) if self.db_path.exists() else None
        return {
            "ok": True,
            "schema": CACHE_SCHEMA_VERSION,
            "db_path": str(self.db_path),
            "journal_mode": journal_mode,
            "file_mode": mode_oct,
            "total_entries": len(rows),
            "fresh_entries": fresh_count,
            "stale_entries": stale_count,
            "expired_entries": expired_count,
            "pruned_entries": pruned_count,
            "entries_by_domain": by_domain,
            "entries_by_quote_source": by_source,
            "entries_by_provider": by_provider,
            "active_rate_limits": active_rate_limits,
            "metrics": {
                "hits": hits,
                "stale_hits": stale_hits,
                "misses": misses,
                "writes": writes,
                "rate_limits_recorded": metrics_map.get("rate_limits_recorded", 0),
                "evictions": metrics_map.get("evictions", 0),
                "hit_rate": hit_rate,
            },
            "default_ttls_s": dict(self.domain_ttls),
            "default_swr_s": dict(self.domain_swr),
        }

    def close(self) -> None:
        """No-op hook (connections are opened and closed cleanly per transaction)."""

    def __enter__(self) -> QuoteCache:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()
