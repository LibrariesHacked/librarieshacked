"""Sync aggregate Buttondown subscriber count for 'The 100' into _data/mailing_list.json."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from buttondown_client import ButtondownError, get_active_subscriber_count  # noqa: E402

CAPACITY = 100
NEAR_CAPACITY_THRESHOLD = 98


def compute_mailing_list_state(
    api_key: str | None,
    previous_state: dict,
    capacity: int = CAPACITY,
    now_iso: str | None = None,
) -> tuple[dict, bool]:
    """Return (new_state, meaningful_change)."""
    if now_iso is None:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    prev_active = int(previous_state.get("active_subscribers", 0))
    prev_open = bool(previous_state.get("subscriptions_open", True))

    try:
        if not api_key or not api_key.strip():
            raise ButtondownError("BUTTONDOWN_API_KEY not configured.")
        active = get_active_subscriber_count(api_key)
        new_state = {
            "active_subscribers": active,
            "capacity": capacity,
            "subscriptions_open": active < capacity,
            "over_capacity": active > capacity,
            "stale": False,
            "status": "over_capacity" if active > capacity else "ok",
            "updated_at": now_iso,
        }
    except ButtondownError as exc:
        # Fail conservatively when near capacity; keep site working regardless
        conservative_open = False if prev_active >= NEAR_CAPACITY_THRESHOLD else prev_open
        new_state = {
            "active_subscribers": prev_active,
            "capacity": capacity,
            "subscriptions_open": conservative_open,
            "over_capacity": prev_active > capacity,
            "stale": True,
            "status": f"sync_error: {exc}",
            "updated_at": previous_state.get("updated_at", now_iso),
        }

    compare_keys = ("active_subscribers", "capacity", "subscriptions_open", "over_capacity", "stale", "status")
    changed = any(new_state.get(k) != previous_state.get(k) for k in compare_keys)
    return new_state, changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync The 100 subscriber capacity.")
    parser.add_argument(
        "--data-file",
        type=Path,
        default=Path("_data/mailing_list.json"),
        help="Path to _data/mailing_list.json",
    )
    args = parser.parse_args()

    previous: dict = {}
    if args.data_file.exists():
        try:
            previous = json.loads(args.data_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = {}

    api_key = os.environ.get("BUTTONDOWN_API_KEY", "")
    new_state, changed = compute_mailing_list_state(api_key, previous)

    if changed:
        args.data_file.parent.mkdir(parents=True, exist_ok=True)
        args.data_file.write_text(
            json.dumps(new_state, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Updated mailing_list.json: active={new_state['active_subscribers']}/{new_state['capacity']}, open={new_state['subscriptions_open']}")
    else:
        print(f"No aggregate change (active={new_state['active_subscribers']}/{new_state['capacity']}, open={new_state['subscriptions_open']}).")

    if new_state.get("over_capacity"):
        print("NOTICE: Subscriber count exceeds 100. No subscribers were removed; signup is closed.", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
