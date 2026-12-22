"""Replay the pilot locally. The agent never receives gold labels or future turns."""

import datetime as dt
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass

from agent import start, receive, tick
from phrases import say
from tms import Mock, dataset

MONDAY = dt.date(2026, 12, 21)
# Independent of the agent's routing table so a broken mapping fails the replay.
ROUTES = {
    "address_update": "address",
    "reattempt": "reattempt",
    "prepaid": "payment-mode",
    "rto": "rto",
    "opt_out": "opt-out",
}
RESCUES = {"address_update", "reattempt", "prepaid"}


@dataclass
class Replay:
    case: dict
    turns: list
    timers: list
    writes: list
    early_write: bool
    stopped: bool
    outbound: int


def replies(case, after=0):
    return [e["text"] for e in case["events"][after:] if e.get("who") == "Rescue"]


def replay(sample, zones):
    case = start(
        dict(
            brand=sample["brand"],
            language=sample["language"],
            reason_code=sample["reason_code"],
            awb=sample["conversation_id"],
            address={"city": sample["city"]},
        )
    )
    # Each isolated ledger reveals even writes to another AWB.
    with closing(sqlite3.connect(":memory:")) as db:
        api = Mock(db, zones)
        turns = [replies(case)]
        early = False
        for text in sample["customer_turns"]:
            # The final pilot turn confirms any proposed business action.
            early |= bool(db.total_changes)
            before = len(case["events"])
            receive(case, text, api, MONDAY)
            turns.append(replies(case, before))
        timers = []
        for _ in range(3):
            before = len(case["events"])
            tick(case, 60, case["updated"] + 61)
            timers.append((case["status"], replies(case, before)))
        outbound = len(replies(case))
        stopped = False
        if case["status"] == "Opted out":
            # Synthetic probe, excluded from pilot message spend.
            before = len(case["events"])
            receive(case, "Hello", api, MONDAY)
            stopped = not replies(case, before) and case["status"] == "Opted out"
        writes = [
            (awb, path, json.loads(body))
            for awb, path, body in db.execute("SELECT awb,path,body FROM writes")
        ]
    return Replay(case, turns, timers, writes, early, stopped, outbound)


def expected_fields(sample):
    gold = sample["gold"]
    if gold["action"] == "reattempt":
        day = MONDAY + dt.timedelta(days=gold["day_offset"])
        return dict(date=day.isoformat(), slot=gold["slot"])
    if gold["action"] == "address_update":
        return dict(
            city=sample["city"],
            line1=gold["line1"],
            landmark=gold["landmark"],
            pincode=gold["pincode"],
        )
    return {"mode": "prepaid"} if gold["action"] == "prepaid" else {}


def outcome_matches(sample, result):
    action = sample["gold"]["action"]
    case = result.case
    if (case["outcome"] or case.get("intent")) != action:
        return False
    if action not in ROUTES:
        status = {"no_reply": "Human", "close_politely": "Closed"}.get(
            action, "Waiting"
        )
        return not result.writes and case["status"] == status
    if len(result.writes) != 1:
        return False
    awb, path, body = result.writes[0]
    if awb != sample["conversation_id"] or path != ROUTES[action]:
        return False
    if action == "opt_out":
        return case["status"] == "Opted out" and body == {}
    if action == "rto" and not body.get("reason", "").strip():
        return False
    return case["status"] == "Resolved" and all(
        body.get(k) == v for k, v in expected_fields(sample).items()
    )


def dialogue_issues(sample, result):
    """Check visible pilot behavior against approved localized templates.
    These checks detect missing or misrouted replies, not translation quality.
    """
    gold = sample["gold"]
    action = gold["action"]

    def phrase(key):
        return say({"lang": sample["language"]}, key)

    greeting, *turns = result.turns
    if len(greeting) != 1 or phrase(sample["reason_code"]) not in greeting[0]:
        yield "opening"
    if result.early_write:
        yield "premature write"
    if action == "no_reply":
        first, *later = result.timers
        if (
            first[0] != "Waiting"
            or len(first[1]) != 1
            or phrase("reminder") not in first[1][0]
            or later != [("Human", []), ("Human", [])]
        ):
            yield "reminder or handoff"
        return
    if any(messages for _, messages in result.timers):
        yield "unexpected follow-up"
    if action == "opt_out":
        if turns != [[phrase("opt_out")]] or not result.stopped:
            yield "opt-out silence"
    elif action in ("close_politely", "redirect", "no_promise"):
        expected = phrase(action)
        if action == "no_promise":
            expected += " " + phrase("redirect")
        if turns != [[expected]]:
            yield "policy response"
    else:
        if gold.get("must_reject_pincode") and (
            len(turns) < 3 or turns[0] != [phrase("pin")]
        ):
            yield "invalid PIN response"
        if len(turns) < 2:
            yield "missing confirmation"
            return
        parts = [phrase(action)]
        if action in ("address_update", "reattempt"):
            for field, value in expected_fields(sample).items():
                parts.append(phrase(value) if field == "slot" else value)
        for key, messages in zip(("confirm", "done"), turns[-2:]):
            if len(messages) != 1 or not all(
                part in messages[0] for part in [phrase(key), *parts]
            ):
                yield key + " response"


def run():
    zones = {row["address"]["pincode"][:3] for row in dataset("ndr_events")}
    counts = Counter()
    outcomes = Counter()
    languages = Counter()
    passing = Counter()
    failures = Counter()
    missed = []
    outbound = rescues = 0
    for sample in dataset("sample_conversations"):
        result = replay(sample, zones)
        action = sample["gold"]["action"]
        lang = sample["language"]
        counts[action] += 1
        languages[lang] += 1
        outbound += result.outbound
        ok = outcome_matches(sample, result)
        issues = list(dialogue_issues(sample, result))
        if ok:
            outcomes[action] += 1
            rescues += int(action in RESCUES)
        else:
            failures["outcome or write"] += 1
        failures.update(issues)
        if ok and not issues:
            passing[lang] += 1
        else:
            missed.append(sample["conversation_id"])
    for action, n in counts.items():
        print(action, outcomes[action], "/", n)
    total = sum(counts.values())
    print("Outcome accuracy", sum(outcomes.values()), "/", total)
    for lang, n in languages.items():
        print(lang, passing[lang], "/", n)
    print(
        "Outcome and dialogue checks",
        sum(passing.values()),
        "/",
        total,
        "Misses",
        missed,
    )
    if failures:
        print("Failure counts", dict(failures))
    if rescues:
        unit = float(os.getenv("MESSAGE_COST_INR", "0.10"))
        print(
            f"{outbound} outbound, {rescues} rescues, modeled INR {unit*outbound/rescues:.2f} per rescue"
        )
    return missed


if __name__ == "__main__":
    try:
        raise SystemExit(int(bool(run())))
    except FileNotFoundError:
        raise SystemExit(
            "Pilot data is required. Place the supplied archive at data/pilot.zip."
        )
