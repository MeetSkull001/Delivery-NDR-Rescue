"""Read model for the desk. Mutations and reads run under the server lock."""

from datetime import datetime
import statistics
import time
from collections import Counter

PAGE_SIZE = 50
FIELDS = ("awb", "brand", "city", "reason", "lang", "updated", "status", "demo")


def revision(case):
    # Every turn appends an event. The timestamp also distinguishes new practice DBs.
    return f"{case['updated']}:{len(case['events'])}"


class Inbox:
    def __init__(self):
        self.version = time.time_ns()
        self.contacted = 0
        self.responded = set()
        self.measured = 0
        self.on_time = 0
        self.outcomes = Counter()
        self.rows = {}
        self.order = None
        self.search = {}
        self.counts = Counter()
        self.outbound = 0
        self.rescued = 0
        self.durations = {}
        self.median = None

    def update(self, cid, c, old=None):
        """Replace a row only after its SQLite transaction has committed."""
        self.version += 1
        self.order = None
        if old:
            self.counts[old["status"]] -= 1
        self.counts[c["status"]] += 1
        if not old and any(event.get("who") == "Rescue" for event in c["events"]):
            self.contacted += 1
            attempted = c["events"][0].get("attempted")
            if isinstance(attempted, str):
                try:
                    timestamp = datetime.fromisoformat(attempted.replace("Z", "+00:00"))
                    first = next(
                        e["at"] for e in c["events"] if e.get("who") == "Rescue"
                    )
                    if timestamp.tzinfo and timestamp.timestamp() <= first:
                        self.measured += 1
                        self.on_time += int(first - timestamp.timestamp() <= 1800)
                except (ValueError, OverflowError, OSError):
                    pass

        self.rows[cid] = dict(id=cid, **{k: c[k] for k in FIELDS})
        self.search[cid] = " ".join((c["awb"], c["brand"], c["city"])).casefold()
        added = c["events"][len(old["events"]) :] if old else c["events"]
        if any(e.get("who") == "Customer" for e in added):
            self.responded.add(cid)
        self.outbound += sum(e.get("who") in ("Rescue", "Desk") for e in added)

        # A subsequent STOP must not erase a previously confirmed business outcome.
        if cid not in self.durations and c.get("resolution"):
            outcome = c["resolution"]
            self.durations[cid] = outcome["at"] - c["created"]
            self.median = None
            self.outcomes[outcome["action"]] += 1
            self.rescued += int(outcome["action"] != "rto")

    def page(self, query, unit_cost):
        if self.order is None:
            self.order = sorted(
                self.rows, key=lambda cid: self.rows[cid]["updated"], reverse=True
            )
        keys = self.order
        term = query.get("q", [""])[0].strip().casefold()
        if term:
            keys = [cid for cid in keys if term in self.search[cid]]
        for field in ("status", "reason", "lang"):
            value = query.get(field, [""])[0]
            if value:
                keys = [cid for cid in keys if self.rows[cid][field] == value]
        # Clamp a page when matches disappear during a shift.
        offset = max(0, int(query.get("offset", ["0"])[0]))
        if offset >= len(keys):
            offset = max(0, (len(keys) - 1) // PAGE_SIZE * PAGE_SIZE)
        if self.durations and self.median is None:
            self.median = round(statistics.median(self.durations.values()))
        return dict(
            version=str(self.version),
            offset=offset,
            total=len(self.rows),
            contacted=self.contacted,
            responded=len(self.responded),
            on_time=self.on_time,
            measured=self.measured,
            outcomes=dict(self.outcomes),
            outbound=self.outbound,
            unit_cost=unit_cost,
            matched=len(keys),
            rows=[self.rows[cid] for cid in keys[offset : offset + PAGE_SIZE]],
            counts={k: v for k, v in self.counts.items() if v},
            resolved=len(self.durations),
            rescued=self.rescued,
            median=self.median,
            cost=(
                round(unit_cost * self.outbound / self.rescued, 2)
                if self.rescued
                else None
            ),
        )
