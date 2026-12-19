"""Pure helpers for keeping adaptive measurements scoped to one media transfer."""

from __future__ import annotations

import os
import re
from collections.abc import MutableMapping
from typing import Any


_DESTINATION_PATTERN = re.compile(r"\bDestination:\s*(.+)$", re.IGNORECASE)


def extract_transfer_identity(output_line: str) -> str:
    """Return a stable, non-sensitive identity for a yt-dlp destination line."""
    match = _DESTINATION_PATTERN.search(str(output_line or ""))
    if not match:
        return ""
    destination = match.group(1).strip().strip('"')
    return os.path.basename(destination).casefold()


def reset_probe_state_for_transfer(
    probe_state: MutableMapping[str, Any],
    transfer_identity: str,
) -> bool:
    """Reset learned samples when yt-dlp moves from one output track to another."""
    identity = str(transfer_identity or "").strip().casefold()
    if not identity:
        return False
    previous_identity = str(probe_state.get("transfer_identity") or "").strip().casefold()
    probe_state["transfer_identity"] = identity
    if not previous_identity or previous_identity == identity:
        return False

    probe_state.update(
        {
            "tuning_phase": "normal",
            "stable_rate_mib": 0,
            "stable_throughput_mib": 0.0,
            "stable_rate_variation_mib": 0.0,
            "candidate_rate_mib": 0,
            "failed_rates": set(),
            "probing_disabled": False,
            "probe_consumed": False,
            "candidate_proven": False,
            "stable_connections": 0,
            "stable_connection_throughput_mib": 0.0,
            "stable_connection_variation_mib": 0.0,
            "candidate_connections": 0,
            "failed_connections": set(),
            "rate_confirmation_pending": False,
            "connection_confirmation_pending": False,
            "rate_stability_confirmation_active": False,
            "connection_stability_confirmation_active": False,
            "stable_connection_history": (),
            "single_unlimited_probe_attempted": False,
            "adaptive_tuning_triggered_by_rate_limit": False,
            "total_rate_limit_mib": 0,
        }
    )
    return True


def lock_probe_state(
    probe_state: MutableMapping[str, Any],
    stable_connections: int,
    stable_total_rate_mib: int,
) -> None:
    """Lock one confirmed configuration and clear every pending candidate."""

    connections = max(1, int(stable_connections or 1))
    total_rate = max(0, int(stable_total_rate_mib or 0))
    probe_state.update(
        {
            "tuning_phase": "locked",
            "stable_connections": connections,
            "candidate_connections": 0,
            "candidate_rate_mib": 0,
            "candidate_proven": False,
            "probing_disabled": True,
            "probe_consumed": True,
            "rate_confirmation_pending": False,
            "connection_confirmation_pending": False,
            "rate_stability_confirmation_active": False,
            "connection_stability_confirmation_active": False,
            "total_rate_limit_mib": total_rate,
        }
    )
    if total_rate > 0:
        probe_state["stable_rate_mib"] = total_rate
