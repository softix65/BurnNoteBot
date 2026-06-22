"""Background monitor: alert when a subnet's max incentive drops from 1.0."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field

from telegram.ext import Application

from app_paths import monitor_state_file
from tao_client import fetch_subnet_max_incentives, fetch_subnet_names

logger = logging.getLogger(__name__)


def monitor_enabled() -> bool:
    raw = os.getenv("INCENTIVE_MONITOR_ENABLED", "true").strip().lower()
    return raw in ("1", "true", "yes", "on")


def monitor_interval_sec() -> int:
    raw = os.getenv("INCENTIVE_MONITOR_INTERVAL_SEC", "120").strip()
    try:
        return max(30, int(raw))
    except ValueError:
        return 120


def full_incentive_threshold() -> float:
    raw = os.getenv("INCENTIVE_FULL_THRESHOLD", "0.99999").strip()
    try:
        return float(raw)
    except ValueError:
        return 0.99999


def notify_user_ids() -> list[int]:
    raw = os.getenv("TELEGRAM_ALLOWED_USER_IDS", "").strip()
    if not raw:
        return []
    return [int(part.strip()) for part in raw.split(",") if part.strip()]


@dataclass
class MonitorState:
    initialized: bool = False
    at_full: set[int] = field(default_factory=set)
    names: dict[int, str] = field(default_factory=dict)

    def save(self) -> None:
        payload = {
            "initialized": self.initialized,
            "at_full": sorted(self.at_full),
            "names": {str(k): v for k, v in self.names.items()},
        }
        monitor_state_file().write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(cls) -> MonitorState:
        state_path = monitor_state_file()
        if not state_path.exists():
            return cls()
        try:
            payload = json.loads(state_path.read_text(encoding="utf-8"))
            at_full = {int(x) for x in payload.get("at_full", [])}
            names = {int(k): str(v) for k, v in payload.get("names", {}).items()}
            return cls(
                initialized=bool(payload.get("initialized", False)),
                at_full=at_full,
                names=names,
            )
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            logger.warning("Could not load monitor state: %s", exc)
            return cls()

    def process(
        self,
        pairs: list[tuple[int, str]],
        incentives: dict[int, float],
        *,
        threshold: float,
    ) -> list[tuple[int, str, float]]:
        """Return alerts for subnets that dropped from full (1.0) to below threshold."""
        name_map = {netuid: name for netuid, name in pairs}
        self.names.update(name_map)

        new_full: set[int] = set()
        alerts: list[tuple[int, str, float]] = []

        for netuid, value in incentives.items():
            if value >= threshold:
                new_full.add(netuid)
            elif self.initialized and netuid in self.at_full:
                name = name_map.get(netuid, self.names.get(netuid, f"SN{netuid}"))
                alerts.append((netuid, name, value))

        # Keep tracking subnets we could not fetch this round (avoid false state loss).
        for netuid in self.at_full:
            if netuid not in incentives:
                new_full.add(netuid)

        self.at_full = new_full
        self.initialized = True
        self.save()
        return sorted(alerts, key=lambda x: x[0])


async def _send_alerts(
    application: Application,
    alerts: list[tuple[int, str, float]],
) -> None:
    user_ids = notify_user_ids()
    if not user_ids:
        logger.warning("INCENTIVE_MONITOR: no TELEGRAM_ALLOWED_USER_IDS — cannot notify")
        return

    for netuid, name, value in alerts:
        text = (
            "Max incentive dropped below 1.0\n\n"
            f"Subnet: SN{netuid} — {name}\n"
            f"Previous max incentive: 1.0\n"
            f"Current max incentive: {value:.6f}"
        )
        for chat_id in user_ids:
            try:
                await application.bot.send_message(chat_id=chat_id, text=text)
            except Exception:
                logger.exception("Failed to notify user %s for SN%s", chat_id, netuid)


async def incentive_monitor_loop(application: Application) -> None:
    """Poll max incentives; notify when a subnet leaves max incentive 1.0."""
    state = MonitorState.load()
    threshold = full_incentive_threshold()
    interval = monitor_interval_sec()

    logger.info(
        "Incentive monitor started (every %ss after each scan, threshold=%.5f)",
        interval,
        threshold,
    )

    user_ids = notify_user_ids()
    if user_ids:
        for chat_id in user_ids:
            try:
                await application.bot.send_message(
                    chat_id=chat_id,
                    text=(
                        "Incentive monitor is running.\n"
                        f"Checking all subnets every {interval // 60} min "
                        f"(after each full scan completes).\n\n"
                        "You will be notified when a subnet's max incentive "
                        "drops from 1.0 to below 1.0."
                    ),
                )
            except Exception:
                logger.exception("Failed to send monitor startup message to %s", chat_id)

    while True:
        try:
            pairs = await fetch_subnet_names()
            netuids = [netuid for netuid, _ in pairs]
            incentives = await fetch_subnet_max_incentives(netuids)
            alerts = state.process(pairs, incentives, threshold=threshold)

            if alerts:
                logger.info(
                    "Incentive drops detected: %s",
                    ", ".join(f"SN{n}" for n, _, _ in alerts),
                )
                await _send_alerts(application, alerts)
            else:
                full_count = sum(1 for v in incentives.values() if v >= threshold)
                logger.info(
                    "Incentive scan done — %s subnets at max (1.0), no new drops",
                    full_count,
                )

        except Exception:
            logger.exception("Incentive monitor scan failed")

        await asyncio.sleep(interval)


_monitor_task: asyncio.Task | None = None


def start_incentive_monitor(application: Application) -> None:
    global _monitor_task
    if not monitor_enabled():
        logger.info("Incentive monitor disabled (INCENTIVE_MONITOR_ENABLED=false)")
        return
    if not notify_user_ids():
        logger.warning(
            "Incentive monitor disabled — set TELEGRAM_ALLOWED_USER_IDS in .env"
        )
        return
    if _monitor_task is not None and not _monitor_task.done():
        return
    _monitor_task = asyncio.create_task(
        incentive_monitor_loop(application),
        name="incentive_monitor",
    )


def stop_incentive_monitor() -> None:
    global _monitor_task
    if _monitor_task is not None:
        _monitor_task.cancel()
        _monitor_task = None
