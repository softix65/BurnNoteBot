"""Fetch Bittensor subnet data from tao.app or Taostats APIs."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

TAO_APP_API_BASE = os.getenv("TAO_APP_API_BASE", "https://api.tao.app").rstrip("/")
TAOSTATS_API_BASE = os.getenv("TAOSTATS_API_BASE", "https://api.taostats.io").rstrip("/")

TAO_APP_ENDPOINTS = (
    "/api/beta/subnet_screener",
    "/api/beta/analytics/subnets/info",
    "/api/beta/subnets/about/summaries",
)


def _tao_app_api_key() -> str:
    return os.getenv("TAO_APP_API_KEY", "").strip()


def _taostats_api_key() -> str:
    return os.getenv("TAOSTATS_API_KEY", "").strip()


def _name_from_item(item: dict[str, Any]) -> str | None:
    for key in ("name", "subnet_name", "display_name", "title", "subnet"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _netuid_from_item(item: dict[str, Any]) -> int | None:
    for key in ("netuid", "subnet_id", "sn", "id"):
        value = item.get(key)
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    return None


def _normalize_payload(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]

    if not isinstance(data, dict):
        return []

    for key in ("data", "items", "subnets", "results"):
        nested = data.get(key)
        if isinstance(nested, list):
            return [x for x in nested if isinstance(x, dict)]

    return [data]


def _pairs_from_items(items: list[dict[str, Any]], *, min_netuid: int = 1) -> list[tuple[int, str]]:
    seen: dict[int, str] = {}
    for item in items:
        netuid = _netuid_from_item(item)
        name = _name_from_item(item)
        if netuid is None or netuid < min_netuid or not name:
            continue
        seen.setdefault(netuid, name)
    return sorted(seen.items())


def _tao_headers() -> dict[str, str]:
    headers = {"Accept": "application/json"}
    api_key = _tao_app_api_key()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _taostats_headers() -> dict[str, str]:
    api_key = _taostats_api_key()
    if not api_key:
        return {}
    return {
        "Accept": "application/json",
        "Authorization": api_key,
    }


def _metagraph_concurrency() -> int:
    raw = os.getenv("TAOSTATS_METAGRAPH_CONCURRENCY", "1").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 1


def _metagraph_delay_sec() -> float:
    raw = os.getenv("TAOSTATS_METAGRAPH_DELAY_SEC", "0.85").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.85


def _metagraph_max_retries() -> int:
    raw = os.getenv("TAOSTATS_METAGRAPH_MAX_RETRIES", "8").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 8


class _RequestPacer:
    """Ensure a minimum interval between Taostats API calls."""

    def __init__(self, min_interval: float) -> None:
        self._min_interval = min_interval
        self._lock = asyncio.Lock()
        self._last_at = 0.0

    async def wait(self) -> None:
        if self._min_interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            sleep_for = self._min_interval - (now - self._last_at)
            if sleep_for > 0:
                await asyncio.sleep(sleep_for)
            self._last_at = time.monotonic()


async def _taostats_get(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, Any],
    pacer: _RequestPacer,
) -> httpx.Response:
    max_retries = _metagraph_max_retries()
    last_response: httpx.Response | None = None

    for attempt in range(max_retries):
        await pacer.wait()
        response = await client.get(url, headers=_taostats_headers(), params=params)
        last_response = response

        if response.status_code == 401:
            raise PermissionError(
                "Taostats rejected the API key (401). Check TAOSTATS_API_KEY in .env."
            )

        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "").strip()
            if retry_after.isdigit():
                wait = float(retry_after)
            else:
                wait = min(60.0, 2.0 * (2**attempt))
            logger.warning(
                "Taostats rate limit (429), retry %s/%s in %.1fs",
                attempt + 1,
                max_retries,
                wait,
            )
            await asyncio.sleep(wait)
            continue

        response.raise_for_status()
        return response

    if last_response is not None:
        last_response.raise_for_status()
    raise RuntimeError("Taostats request failed.")


async def _fetch_tao_app(client: httpx.AsyncClient) -> list[tuple[int, str]]:
    last_status: int | None = None
    for path in TAO_APP_ENDPOINTS:
        url = f"{TAO_APP_API_BASE}{path}"
        response = await client.get(url, headers=_tao_headers())
        last_status = response.status_code
        if response.status_code == 401:
            continue
        response.raise_for_status()
        pairs = _pairs_from_items(_normalize_payload(response.json()))
        if pairs:
            return pairs
    if last_status == 401:
        raise PermissionError("tao.app API requires TAO_APP_API_KEY (401 Unauthorized).")
    raise RuntimeError("tao.app returned no subnet data.")


async def _fetch_taostats(client: httpx.AsyncClient) -> list[tuple[int, str]]:
    api_key = _taostats_api_key()
    if not api_key:
        raise PermissionError("Taostats API requires TAOSTATS_API_KEY.")

    url = f"{TAOSTATS_API_BASE}/api/subnet/identity/v1"
    seen: dict[int, str] = {}
    page = 1

    while True:
        response = await client.get(
            url,
            headers=_taostats_headers(),
            params={"page": page, "limit": 200},
        )
        if response.status_code == 401:
            raise PermissionError(
                "Taostats rejected the API key (401). Check TAOSTATS_API_KEY in .env."
            )
        response.raise_for_status()

        payload = response.json()
        for item in payload.get("data", []):
            if not isinstance(item, dict):
                continue
            netuid = _netuid_from_item(item)
            name = _name_from_item(item)
            if netuid is None or netuid < 1 or not name:
                continue
            seen.setdefault(netuid, name)

        pagination = payload.get("pagination") or {}
        next_page = pagination.get("next_page")
        if not next_page:
            break
        page = int(next_page)

    if not seen:
        raise RuntimeError("Taostats returned no subnet data.")
    return sorted(seen.items())


def _format_fetch_error(errors: list[str]) -> str:
    lines = [
        "Could not load subnet names.",
        "",
        "tao.app now requires an API key (401). Use ONE of these:",
        "",
        "Option A — Taostats (free, ~2 minutes):",
        "  1. Open https://taostats.io/pro/",
        "  2. Sign in → Create API key",
        "  3. In .env add: TAOSTATS_API_KEY=your_key_here",
        "  4. Restart: python bot.py",
        "",
        "Option B — tao.app API key:",
        "  In .env add: TAO_APP_API_KEY=your_key",
        "  See https://api.tao.app/docs",
        "",
    ]
    if errors:
        lines.append("Details:")
        lines.extend(f"  • {err}" for err in errors)
    return "\n".join(lines)


async def fetch_subnet_names() -> list[tuple[int, str]]:
    """Return sorted (netuid, name) pairs from tao.app or Taostats."""
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=30.0) as client:
        if _tao_app_api_key():
            try:
                return await _fetch_tao_app(client)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"tao.app: {exc}")
        else:
            errors.append("tao.app: skipped (set TAO_APP_API_KEY to use tao.app)")

        if _taostats_api_key():
            try:
                return await _fetch_taostats(client)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Taostats: {exc}")
        else:
            errors.append("Taostats: skipped (set TAOSTATS_API_KEY)")

        # Last attempt without tao key (in case policy changes)
        if not _tao_app_api_key():
            try:
                return await _fetch_tao_app(client)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"tao.app (no key): {exc}")

    raise RuntimeError(_format_fetch_error(errors))


def format_subnet_list(pairs: list[tuple[int, str]]) -> str:
    lines = [f"SN{netuid:3d} — {name}" for netuid, name in pairs]
    header = f"Bittensor subnets ({len(pairs)} total)\n\n"
    return header + "\n".join(lines)


def _float_field(item: dict[str, Any], key: str) -> float | None:
    value = item.get(key)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _max_incentive_from_metagraph(items: list[dict[str, Any]]) -> float | None:
    values: list[float] = []
    for item in items:
        incentive = _float_field(item, "incentive")
        if incentive is not None:
            values.append(incentive)
    if not values:
        return None
    return max(values)


async def _fetch_max_incentive_for_subnet(
    client: httpx.AsyncClient,
    netuid: int,
    pacer: _RequestPacer,
) -> float | None:
    url = f"{TAOSTATS_API_BASE}/api/metagraph/latest/v1"
    response = await _taostats_get(
        client,
        url,
        {"netuid": netuid, "limit": 256},
        pacer,
    )

    payload = response.json()
    items = payload.get("data", [])
    if not isinstance(items, list):
        return None

    max_incentive = _max_incentive_from_metagraph(
        [item for item in items if isinstance(item, dict)]
    )

    pagination = payload.get("pagination") or {}
    next_page = pagination.get("next_page")
    if not next_page:
        return max_incentive

    # Rare: more than one page of neurons — scan remaining pages for the true max.
    page = int(next_page)
    while page:
        response = await _taostats_get(
            client,
            url,
            {"netuid": netuid, "limit": 256, "page": page},
            pacer,
        )
        payload = response.json()
        items = payload.get("data", [])
        if isinstance(items, list):
            page_max = _max_incentive_from_metagraph(
                [item for item in items if isinstance(item, dict)]
            )
            if page_max is not None:
                max_incentive = (
                    page_max if max_incentive is None else max(max_incentive, page_max)
                )
        pagination = payload.get("pagination") or {}
        next_page = pagination.get("next_page")
        page = int(next_page) if next_page else 0

    return max_incentive


async def fetch_subnet_max_incentives(
    netuids: list[int] | None = None,
    *,
    concurrency: int | None = None,
) -> dict[int, float]:
    """Return max incentive (0–1) per subnet from Taostats metagraph snapshots."""
    if not _taostats_api_key():
        raise PermissionError(
            "Max incentive requires TAOSTATS_API_KEY in .env "
            "(https://taostats.io/pro/)."
        )

    if netuids is None:
        netuids = [netuid for netuid, _ in await fetch_subnet_names()]

    workers = concurrency if concurrency is not None else _metagraph_concurrency()
    pacer = _RequestPacer(_metagraph_delay_sec())
    semaphore = asyncio.Semaphore(workers)
    results: dict[int, float] = {}
    failures: list[int] = []

    async with httpx.AsyncClient(timeout=90.0) as client:

        async def load_one(netuid: int) -> None:
            async with semaphore:
                try:
                    value = await _fetch_max_incentive_for_subnet(
                        client, netuid, pacer
                    )
                    if value is not None:
                        results[netuid] = value
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code == 429:
                        logger.warning("Giving up on SN%s after rate limits", netuid)
                        failures.append(netuid)
                    else:
                        raise

        await asyncio.gather(*(load_one(netuid) for netuid in netuids))

    if failures and not results:
        raise RuntimeError(
            "Taostats rate limit (429) on all subnets. "
            "Wait a few minutes and try again, or increase "
            "TAOSTATS_METAGRAPH_DELAY_SEC in .env (e.g. 1.5)."
        )

    return results


def format_subnet_incentive_list(
    pairs: list[tuple[int, str]],
    incentives: dict[int, float],
) -> str:
    lines: list[str] = []
    for netuid, name in pairs:
        value = incentives.get(netuid)
        if value is None:
            incentive_text = "N/A"
        else:
            incentive_text = f"{value:.6f}"
        lines.append(f"SN{netuid:3d} — {name} — max incentive {incentive_text}")

    header = (
        f"Max incentive per subnet ({len(pairs)} subnets)\n"
        "(highest neuron incentive on each subnet, from Taostats metagraph)\n\n"
    )
    return header + "\n".join(lines)
