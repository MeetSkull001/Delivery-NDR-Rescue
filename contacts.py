"""Tenant-scoped suppression for mock recipients. No raw numbers in the case record."""

import hashlib
import re

import agent


def recipient_id(row, tenant):
    number = re.sub(r"[^0-9]", "", str((row.get("customer") or {}).get("phone") or ""))
    if len(number) == 12 and number.startswith("91"):
        number = number[2:]
    if len(number) == 11 and number.startswith("0"):
        number = number[1:]
    identity = "phone:" + number if len(number) == 10 else "awb:" + row["awb"]
    return hashlib.sha256((tenant + "|" + identity).encode()).hexdigest()


def suppressed(case):
    return case["status"] == "Opted out" or (
        case["status"] in ("Writing", "Retry") and case["pending"][0] == "opt_out"
    )


def mute(case, new=False):
    if new:
        # The greeting was constructed locally but must never enter the channel.
        case["events"] = case["events"][:1]
    if case["status"] == "Retry":
        case["review"] = True
    case.update(status="Opted out", outcome="opt_out", pending=None, draft={})
    agent.event(case, "Contact already opted out · messages suppressed")
