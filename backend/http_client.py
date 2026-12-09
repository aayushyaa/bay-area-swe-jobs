"""Stdlib HTTP client with gzip, retries, and polite per-host rate limiting."""

from __future__ import annotations

import gzip
import json
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)

_CURL_BIN = shutil.which("curl")
_curl_preferred_hosts: set[str] = set()
_host_locks: Dict[str, threading.Lock] = {}
_host_last_call: Dict[str, float] = {}
_locks_guard = threading.Lock()


def _curl_request_json(
    url: str,
    *,
    method: str,
    payload: Optional[Dict[str, Any]],
    headers: Dict[str, str],
    timeout: float,
) -> Any:
    """Fallback HTTP/2 request via system curl when Cloudflare blocks Python urllib TLS."""
    if not _CURL_BIN:
        raise RuntimeError("curl not available")

    cmd: List[str] = [
        _CURL_BIN,
        "-sS",
        "--compressed",
        "--max-time",
        str(int(timeout)),
        "-X",
        method,
        "-w",
        "\n%{http_code}",
    ]
    for k, v in headers.items():
        if k.lower() in ("accept-encoding", "user-agent"):
            continue
        cmd.extend(["-H", f"{k}: {v}"])
    if payload is not None:
        cmd.extend(["--data-raw", json.dumps(payload)])
    cmd.append(url)

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 5)
    if proc.returncode != 0:
        raise RuntimeError(f"curl exited {proc.returncode}: {proc.stderr.strip()}")
    stdout = proc.stdout
    body, _, code_str = stdout.rpartition("\n")
    code = int(code_str.strip()) if code_str.strip().isdigit() else 0
    if code >= 400 or code == 0:
        raise urllib.error.HTTPError(url, code, f"HTTP Error {code}", hdrs=None, fp=None)  # type: ignore[arg-type]
    return json.loads(body)


def _throttle_host(host: str, min_interval: float) -> None:
    if min_interval <= 0:
        return
    with _locks_guard:
        lock = _host_locks.setdefault(host, threading.Lock())
    with lock:
        now = time.monotonic()
        last = _host_last_call.get(host, 0.0)
        wait = min_interval - (now - last)
        if wait > 0:
            time.sleep(wait)
        _host_last_call[host] = time.monotonic()


def request_json(
    url: str,
    *,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 20.0,
    retries: int = 3,
    min_host_interval: float = 0.0,
    throttle_key: Optional[str] = None,
) -> Any:
    """Perform an HTTP request returning parsed JSON with retry/backoff on 429 & 5xx."""
    req_headers: Dict[str, str] = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
    }
    if headers:
        req_headers.update(headers)

    data: Optional[bytes] = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    host_key = throttle_key or urlparse(url).netloc.lower()
    last_error: Optional[Exception] = None

    for attempt in range(retries + 1):
        _throttle_host(host_key, min_host_interval)
        if host_key in _curl_preferred_hosts and _CURL_BIN:
            try:
                return _curl_request_json(
                    url,
                    method=method,
                    payload=payload,
                    headers=req_headers,
                    timeout=timeout,
                )
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in (429, 500, 502, 503, 504) or attempt >= retries:
                    raise
                time.sleep(min(2.0 ** (attempt + 1), 16.0))
                continue
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt >= retries:
                    raise
                time.sleep(min(1.5 * (attempt + 1), 6.0))
                continue

        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in (403, 429) and _CURL_BIN:
                try:
                    res = _curl_request_json(
                        url,
                        method=method,
                        payload=payload,
                        headers=req_headers,
                        timeout=timeout,
                    )
                    _curl_preferred_hosts.add(host_key)
                    return res
                except Exception as curl_exc:  # noqa: BLE001
                    last_error = curl_exc
            retryable = exc.code in (429, 500, 502, 503, 504)
            if not retryable or attempt >= retries:
                raise last_error
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            if retry_after and retry_after.isdigit():
                delay = min(float(retry_after), 30.0)
            else:
                delay = min(2.0 ** (attempt + 1), 16.0)
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt >= retries:
                raise
            time.sleep(min(1.5 * (attempt + 1), 6.0))

    assert last_error is not None
    raise last_error
