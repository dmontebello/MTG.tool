"""HTTP client with per-host rate limiting, retry/backoff and an on-disk cache (docs/01 §0)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from mtgtool.config import Sync

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
RETRY_AFTER_STATUSES = frozenset({429, 503})
MARKETPLACE_SUFFIX = ":marketplace"
CARDTRADER_HOST = "api.cardtrader.com"
CARDTRADER_MARKETPLACE_PATH = "/api/v2/marketplace"


class HttpError(Exception):
    """Raised when a request fails after all retries, or an offline cache miss occurs.

    ``status`` is the HTTP status code when the server answered with one.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class TokenBucket:
    """Token bucket: ``rate`` tokens per second, capacity ``max(1, rate)``."""

    def __init__(
        self,
        rate: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if rate <= 0:
            raise ValueError("rate must be positive")
        self.rate = rate
        self._capacity = max(1.0, rate)
        self._tokens = self._capacity
        self._clock = clock
        self._sleep = sleep
        self._last = clock()

    def acquire(self) -> None:
        now = self._clock()
        self._tokens = min(self._capacity, self._tokens + (now - self._last) * self.rate)
        self._last = now
        if self._tokens < 1.0:
            wait = (1.0 - self._tokens) / self.rate
            self._sleep(wait)
            self._last = self._clock()
            self._tokens = 1.0
        self._tokens -= 1.0


@dataclass(frozen=True, slots=True)
class CacheMeta:
    url: str
    fetched_at: str
    etag: str | None


def rate_key(url: str) -> str:
    """Rate-limit bucket name for a URL: the host, or ``host:marketplace`` for CardTrader."""
    parts = urlsplit(url)
    host = parts.netloc.lower()
    if host == CARDTRADER_HOST and parts.path.startswith(CARDTRADER_MARKETPLACE_PATH):
        return host + MARKETPLACE_SUFFIX
    return host


def cache_key(method: str, url: str, params: Mapping[str, Any] | None, body: Any) -> str:
    """Stable SHA-1 of request identity (method, url, sorted params, JSON body)."""
    ident = json.dumps(
        [method, url, sorted((params or {}).items()), body], sort_keys=True, default=str
    )
    return hashlib.sha1(ident.encode("utf-8")).hexdigest()


class HttpClient:
    """Rate-limited, retrying, caching JSON client. Used only by ``sync`` commands."""

    def __init__(
        self,
        settings: Sync,
        cache_dir: Path,
        *,
        client: httpx.Client | None = None,
        offline: bool = False,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._s = settings
        self._cache_dir = cache_dir
        self._offline = offline
        self._clock = clock
        self._sleep = sleep
        self._now = now
        self._buckets: dict[str, TokenBucket] = {}
        self._client = client or httpx.Client(
            timeout=settings.timeout_s,
            follow_redirects=True,
            http2=False,
            headers={"User-Agent": settings.user_agent, "Accept": settings.accept},
        )

    # ------------------------------------------------------------------ public
    def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        ttl_h: float,
        headers: Mapping[str, str] | None = None,
        timeout_s: float | None = None,
    ) -> Any:
        """GET ``url`` and return parsed JSON, using the cache while it is fresh.

        ``headers`` (e.g. ``Authorization``) are sent but never cached nor part of the cache key.
        """
        key = cache_key("GET", url, params, None)
        return self._json_request("GET", url, params, None, key, ttl_h, headers, timeout_s)

    def post_json(self, url: str, body: Any, *, ttl_h: float) -> Any:
        """POST a JSON body and return parsed JSON, using the cache while it is fresh."""
        key = cache_key("POST", url, None, body)
        return self._json_request("POST", url, None, body, key, ttl_h)

    def download(
        self,
        url: str,
        *,
        ttl_h: float,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> Path:
        """Stream ``url`` to the cache and return the file path (reused while fresh)."""
        key = cache_key("GET", url, None, None)
        path, meta_path = self._paths(url, key)
        meta = self._read_meta(meta_path)
        if path.exists() and meta is not None and (self._offline or self._fresh(meta, ttl_h)):
            return path
        if self._offline:
            raise HttpError(f"offline: no cached copy of {url}")
        tmp = path.with_suffix(path.suffix + ".part")
        path.parent.mkdir(parents=True, exist_ok=True)
        etag = self._stream_with_retry(url, tmp, on_progress)
        os.replace(tmp, path)
        self._write_meta(meta_path, CacheMeta(url, self._now().isoformat(), etag))
        return path

    def close(self) -> None:
        self._client.close()

    # ---------------------------------------------------------------- internals
    def _paths(self, url: str, key: str) -> tuple[Path, Path]:
        host = urlsplit(url).netloc.lower().replace(":", "_")
        folder = self._cache_dir / host
        return folder / f"{key}.json", folder / f"{key}.meta.json"

    def _fresh(self, meta: CacheMeta, ttl_h: float) -> bool:
        if ttl_h <= 0:
            return False
        fetched = datetime.fromisoformat(meta.fetched_at)
        return self._now() < fetched + timedelta(hours=ttl_h)

    @staticmethod
    def _read_meta(path: Path) -> CacheMeta | None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return CacheMeta(raw["url"], raw["fetched_at"], raw.get("etag"))
        except (FileNotFoundError, KeyError, ValueError):
            return None

    @staticmethod
    def _write_meta(path: Path, meta: CacheMeta) -> None:
        path.write_text(
            json.dumps({"url": meta.url, "fetched_at": meta.fetched_at, "etag": meta.etag}),
            encoding="utf-8",
        )

    def _bucket(self, url: str) -> TokenBucket:
        key = rate_key(url)
        bucket = self._buckets.get(key)
        if bucket is None:
            rate = self._s.rate_limit.get(key, self._s.rate_limit["default"])
            bucket = TokenBucket(rate, self._clock, self._sleep)
            self._buckets[key] = bucket
        return bucket

    def _json_request(
        self,
        method: str,
        url: str,
        params: Mapping[str, Any] | None,
        body: Any,
        key: str,
        ttl_h: float,
        extra_headers: Mapping[str, str] | None = None,
        timeout_s: float | None = None,
    ) -> Any:
        path, meta_path = self._paths(url, key)
        meta = self._read_meta(meta_path)
        have_cache = path.exists() and meta is not None
        if have_cache and meta is not None and (self._offline or self._fresh(meta, ttl_h)):
            return json.loads(path.read_text(encoding="utf-8"))
        if self._offline:
            raise HttpError(f"offline: no cached copy of {url}")
        headers: dict[str, str] = dict(extra_headers or {})
        if have_cache and meta is not None and meta.etag:
            headers["If-None-Match"] = meta.etag
        response = self._send_with_retry(method, url, params, body, headers, timeout_s)
        path.parent.mkdir(parents=True, exist_ok=True)
        if response.status_code == 304 and have_cache:
            self._write_meta(
                meta_path, CacheMeta(url, self._now().isoformat(), meta.etag if meta else None)
            )
            return json.loads(path.read_text(encoding="utf-8"))
        path.write_bytes(response.content)  # raw response first: parsing is re-runnable offline
        self._write_meta(
            meta_path, CacheMeta(url, self._now().isoformat(), response.headers.get("etag"))
        )
        return json.loads(response.content)

    def _backoff(self, attempt: int, response: httpx.Response | None) -> float:
        delay = self._s.backoff_base_s * (2**attempt)
        if response is not None and response.status_code in RETRY_AFTER_STATUSES:
            retry_after = response.headers.get("Retry-After")
            if retry_after:
                with contextlib.suppress(ValueError):
                    delay = max(delay, float(retry_after))
        return float(delay)

    def _send_with_retry(
        self,
        method: str,
        url: str,
        params: Mapping[str, Any] | None,
        body: Any,
        headers: Mapping[str, str],
        timeout_s: float | None = None,
    ) -> httpx.Response:
        last: str = "no attempt"
        for attempt in range(self._s.retries + 1):
            self._bucket(url).acquire()
            response: httpx.Response | None = None
            try:
                response = self._client.request(
                    method,
                    url,
                    params=dict(params) if params else None,
                    json=body,
                    headers=dict(headers),
                    timeout=timeout_s if timeout_s is not None else httpx.USE_CLIENT_DEFAULT,
                )
            except httpx.TransportError as exc:
                last = f"{type(exc).__name__}: {exc}"
            else:
                if response.status_code == 304 or response.is_success:
                    return response
                last = f"HTTP {response.status_code}"
                if response.status_code not in RETRY_STATUSES:
                    raise HttpError(f"{method} {url} failed: {last}", response.status_code)
            if attempt < self._s.retries:
                self._sleep(self._backoff(attempt, response))
        raise HttpError(f"{method} {url} failed after {self._s.retries + 1} attempts: {last}")

    def _stream_with_retry(
        self,
        url: str,
        dest: Path,
        on_progress: Callable[[int, int | None], None] | None,
    ) -> str | None:
        last = "no attempt"
        for attempt in range(self._s.retries + 1):
            self._bucket(url).acquire()
            response: httpx.Response | None = None
            try:
                with self._client.stream("GET", url) as response:
                    if response.is_success:
                        total = (
                            int(response.headers["content-length"])
                            if "content-length" in response.headers
                            else None
                        )
                        done = 0
                        with dest.open("wb") as fh:
                            for chunk in response.iter_bytes(self._s.download_chunk_bytes):
                                fh.write(chunk)
                                done += len(chunk)
                                if on_progress:
                                    on_progress(done, total)
                        etag = response.headers.get("etag")
                        return str(etag) if etag is not None else None
                    last = f"HTTP {response.status_code}"
                    if response.status_code not in RETRY_STATUSES:
                        raise HttpError(f"GET {url} failed: {last}")
            except httpx.TransportError as exc:
                last = f"{type(exc).__name__}: {exc}"
            if attempt < self._s.retries:
                self._sleep(self._backoff(attempt, response))
        raise HttpError(f"GET {url} failed after {self._s.retries + 1} attempts: {last}")
