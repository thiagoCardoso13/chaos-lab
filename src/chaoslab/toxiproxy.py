"""Minimal client for the Toxiproxy HTTP API."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

API = "http://127.0.0.1:8474"


def _call(method: str, path: str, body: dict | None = None) -> dict | list | None:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        API + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Toxiproxy {method} {path}: {error.code} {error.read().decode()}") from error
    return json.loads(raw) if raw else None


def proxies() -> dict:
    return _call("GET", "/proxies") or {}


def set_enabled(proxy: str, enabled: bool) -> None:
    _call("POST", f"/proxies/{proxy}", {"enabled": enabled})


def add_toxic(proxy: str, kind: str, stream: str = "downstream", **attributes) -> None:
    _call(
        "POST",
        f"/proxies/{proxy}/toxics",
        {
            "name": f"{kind}_{stream}",
            "type": kind,
            "stream": stream,
            "toxicity": 1.0,
            "attributes": attributes,
        },
    )


def clear_toxics(proxy: str) -> None:
    for toxic in _call("GET", f"/proxies/{proxy}/toxics") or []:
        _call("DELETE", f"/proxies/{proxy}/toxics/{toxic['name']}")


def heal_all() -> None:
    """Enable every proxy and remove every toxic."""
    for name in proxies():
        set_enabled(name, True)
        clear_toxics(name)
