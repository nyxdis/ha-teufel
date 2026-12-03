"""Record a test fixture from a real StreamSDK device.

Usage: uv run python scripts/record_fixture.py <host> <fixture-name> [--name "Device name"]

Only reads from the device. Serial numbers, member ids, UUIDs, MAC and IP
addresses are replaced with fixed placeholders, and the device name with the
value of --name, so the fixture can be committed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import re
import sys
from typing import Any

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiostreamsdk import (  # noqa: E402
    StreamSDKApiError,
    StreamSDKClient,
)

from custom_components.teufel.const import (  # noqa: E402
    PATH_DEVICE_NAME,
    PATH_INPUTS,
    PATH_PLAY_TIME,
    PATH_PRESETS,
)
from custom_components.teufel.descriptions import (  # noqa: E402
    ACTION_PATHS,
    VALUE_PATHS,
)

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"

SCRUB = [
    (
        re.compile(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I
        ),
        "00000000-0000-4000-8000-000000000000",
    ),
    (re.compile(r"\b[0-9a-f]{2}(?::[0-9a-f]{2}){5}\b", re.I), "02:00:00:00:00:01"),
    (re.compile(r"\b[0-9a-f]{12}\b(?=\.local)", re.I), "020000000001"),
    (
        re.compile(r"\b(?:10|172\.(?:1[6-9]|2\d|3[01])|192\.168)(?:\.\d{1,3}){2,3}\b"),
        "192.0.2.10",
    ),
    (
        re.compile(r"\b(?:2[0-9a-f]{3}|fd[0-9a-f]{2}|fe80):[0-9a-f:]+\b", re.I),
        "2001:db8::1",
    ),
]


def scrub(text: str, device_name: str | None, replacement: str) -> str:
    """Replace identifying values in serialized JSON."""
    for pattern, value in SCRUB:
        text = pattern.sub(value, text)
    if device_name:
        text = text.replace(json.dumps(device_name)[1:-1], replacement)
    return text


async def record(host: str) -> dict[str, Any]:
    """Read every node the integration knows about."""
    async with aiohttp.ClientSession() as session:
        client = StreamSDKClient(host, session)
        get_data: dict[str, Any] = {}
        for path in sorted(VALUE_PATHS | ACTION_PATHS | {PATH_PLAY_TIME}):
            try:
                node = await client.get_node(path)
            except StreamSDKApiError:
                continue
            get_data[path] = {
                key: value
                for key, value in {
                    "path": node.path,
                    "type": node.type,
                    "title": node.title,
                    "value": node.value,
                    "modifiable": node.modifiable or None,
                    "edit": node.edit or None,
                    "valueUnit": node.unit,
                }.items()
                if value is not None
            }
        get_rows: dict[str, Any] = {
            path: await client.get_rows(path) for path in (PATH_INPUTS, PATH_PRESETS)
        }
        for node in get_data.values():
            enum_path = (node.get("edit") or {}).get("enumPath")
            if enum_path and enum_path not in get_rows:
                get_rows[enum_path] = await client.get_rows(enum_path)
        return {"getData": get_data, "getRows": get_rows}


def main() -> None:
    """Record and write the fixture."""
    parser = argparse.ArgumentParser()
    parser.add_argument("host")
    parser.add_argument("fixture")
    parser.add_argument("--name", default="Teufel", help="device name to use")
    args = parser.parse_args()

    data = asyncio.run(record(args.host))
    device_name = (data["getData"].get(PATH_DEVICE_NAME) or {}).get("value", {})
    real_name = device_name.get("string_") if isinstance(device_name, dict) else None
    text = scrub(json.dumps(data, indent=2, ensure_ascii=False), real_name, args.name)
    FIXTURES.mkdir(parents=True, exist_ok=True)
    target = FIXTURES / f"{args.fixture}.json"
    target.write_text(text + "\n", encoding="utf-8")
    print(f"Wrote {target} ({len(data['getData'])} nodes)")


if __name__ == "__main__":
    main()
