"""Two adapters with identical semantics. Request bodies and credentials never go to logs."""

import collections
import datetime as dt
import email.utils
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
BASE = "https://d2fx6o52qv8n2b.cloudfront.net"


def today():
    return dt.datetime.now(IST).date()


def dataset(name):
    with zipfile.ZipFile(ROOT / "data/pilot.zip") as archive:
        with archive.open(name + ".jsonl") as stream:
            yield from map(json.loads, stream)


class Failure(Exception):
    pass


def retry_after(value):
    """Retry-After is either a delta in seconds or an HTTP timestamp."""
    value = value.strip()
    if re.fullmatch(r"[0-9]+", value):
        if len(value) > 9:
            raise Failure()
        return int(value)
    try:
        deadline = email.utils.parsedate_to_datetime(value)
        return max(0, deadline.timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        return 0


class Limit:
    def __init__(self, clock=time.monotonic, sleep=time.sleep):
        self.times = collections.deque()
        self.lock = threading.Lock()
        self.clock, self.sleep = clock, sleep
        self.resume = 0

    def defer(self, seconds, wait=True):
        # A 429 affects all callers using this tenant, including the poller.
        with self.lock:
            deadline = self.clock() + seconds
            self.resume = max(self.resume, deadline)
        if wait:
            self.sleep(seconds)
            with self.lock:
                if self.resume == deadline:
                    self.resume = 0

    def acquire(self):
        waited_until = 0
        while True:
            with self.lock:
                now = max(self.clock(), waited_until)
                while self.times and self.times[0] + 60.01 <= now:
                    self.times.popleft()
                ready = self.resume
                if len(self.times) >= 30:
                    ready = max(ready, self.times[0] + 60.01)
                if ready <= now:
                    self.times.append(now)
                    return
            # Do not block a concurrent request from extending the cooldown.
            self.sleep(ready - now)
            waited_until = ready


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def check_result(result):
    """A 2xx transport result can still carry an application error."""
    if not isinstance(result, dict):
        raise Failure()
    if (
        result.get("error")
        or result.get("errors")
        or result.get("success", True) is not True
        or result.get("ok", True) is not True
        or str(result.get("status", "")).lower()
        in ("error", "failed", "failure", "rejected")
    ):
        raise Failure()
    return result


class Sandbox:
    def __init__(self, token, sleep=time.sleep):
        self.token = token
        self.limit = Limit(sleep=sleep)
        self.sleep = sleep
        self.open = urllib.request.build_opener(NoRedirect()).open

    def request(self, path, body=None, operation=None):
        headers = {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/json",
        }
        data = None
        if body is not None:
            if not operation:
                raise Failure()
            headers.update(
                {"Content-Type": "application/json", "Idempotency-Key": operation}
            )
            data = json.dumps(body, sort_keys=True).encode()
        req = urllib.request.Request(BASE + "/v1/" + path, data, headers)
        for attempt in range(5):
            delay = 0.35 * 2**attempt
            try:
                self.limit.acquire()
                with self.open(req, timeout=8) as response:
                    status = getattr(response, "status", 200)
                    if status == 204 and body is not None:
                        return {}
                    if status not in (200, 201):
                        # 202 is only an acknowledgement of receipt.
                        raise Failure()
                    raw = response.read()
                    result = json.loads(raw)
                    if isinstance(result, list) and path.startswith("ndr?"):
                        return result
                    return check_result(result)
            except urllib.error.HTTPError as exc:
                if exc.fp is not None:
                    exc.close()
                if exc.code not in (408, 429) and exc.code < 500:
                    raise Failure() from None
                delay = max(
                    delay, retry_after((exc.headers or {}).get("Retry-After", ""))
                )
                if exc.code == 429:
                    self.limit.defer(delay, wait=attempt < 4)
                    continue
            except (OSError, http.client.HTTPException, ValueError):
                pass
            if attempt < 4:
                self.sleep(delay)
        raise Failure()

    def events(self, awb=None):
        if awb is not None and not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", awb):
            raise Failure()
        page = 1
        while page:
            query = "ndr?status=open&per_page=50&page=" + str(page)
            if awb:
                query += "&awb=" + awb
            result = self.request(query)
            rows, nxt = result, None
            if isinstance(result, dict):
                nxt = result.get("next_page")
                if isinstance(result.get("data"), dict):
                    result = check_result(result["data"])
                    nxt = result.get("next_page", nxt)
                # On a single shipment, "items" means parcel contents.
                if "awb" in result and "reason_code" in result:
                    rows = [result]
                else:
                    rows = next(
                        (
                            result[k]
                            for k in ("items", "events", "data", "results", "ndrs")
                            if k in result
                        ),
                        None,
                    )
            if not isinstance(rows, list):
                raise Failure()
            if nxt is not None:
                if not re.fullmatch(r"[1-9][0-9]{0,8}", str(nxt)) or int(nxt) <= page:
                    raise Failure()
                nxt = int(nxt)
            for row in rows:
                if (
                    not isinstance(row, dict)
                    or not isinstance(row.get("awb"), str)
                    or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", row["awb"])
                    or not isinstance(row.get("reason_code"), str)
                    or not row["reason_code"]
                ):
                    raise Failure()
                for field in ("customer", "address"):
                    if field in row and row[field] is None:
                        del row[field]
                    elif field in row and not isinstance(row[field], dict):
                        raise Failure()
                if not awb or row.get("awb") == awb:
                    yield row
                    if awb:
                        return
            page = nxt

    def serviceable(self, pin):
        if not re.fullmatch(r"[1-9][0-9]{5}", pin):
            return False
        data = self.request("pincodes/" + pin)
        if isinstance(data.get("data"), dict):
            data = check_result(data["data"])
        served = data.get("serviceable", data.get("is_serviceable"))
        if not isinstance(served, bool) or str(data.get("pincode", pin)) != pin:
            raise Failure()
        return served

    def write(self, awb, path, payload, operation):
        result = self.request("shipments/" + awb + "/" + path, payload, operation)
        for item in (result, result.get("data"), result.get("shipment")):
            if isinstance(item, dict):
                check_result(item)
                if item.get("awb", awb) != awb or str(
                    item.get("status", "")
                ).lower() in ("pending", "queued", "processing"):
                    raise Failure()


class Mock:
    def __init__(self, db, pins):
        self.db, self.pins = db, pins
        self.lock = threading.Lock()
        db.execute(
            "CREATE TABLE IF NOT EXISTS writes (operation TEXT PRIMARY KEY, awb TEXT, path TEXT, body TEXT)"
        )

    def serviceable(self, pin):
        return (
            bool(re.fullmatch(r"[1-9][0-9]{5}", pin))
            and pin[:3] in self.pins
            and 10 <= int(pin[3:]) <= 98
        )

    def write(self, awb, path, payload, operation):
        if not operation:
            raise Failure()
        body = json.dumps(payload, sort_keys=True)
        with self.lock, self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO writes VALUES(?,?,?,?)",
                (operation, awb, path, body),
            )
            if self.db.execute(
                "SELECT awb, path, body FROM writes WHERE operation=?", (operation,)
            ).fetchone() != (awb, path, body):
                raise Failure()


def enrich(api, event):
    """Use one consistent NDR shape for both poll and eval. Null language is valid."""
    awb = event["awb"]
    customer = event.get("customer") or {}
    address = event.get("address") or {}
    if not address.get("city") or (
        "preferred_language" not in customer and not event.get("language")
    ):
        extra = check_result(api.request("shipments/" + awb))
        for key in ("data", "shipment"):
            if key in extra:
                extra = check_result(extra[key])
        if extra.get("awb", awb) != awb:
            raise Failure()
        event = {**extra, **event}
        for field, partial in (("customer", customer), ("address", address)):
            full = extra.get(field) or {}
            if not isinstance(full, dict):
                raise Failure()
            event[field] = {
                **full,
                **{k: v for k, v in partial.items() if v not in (None, "")},
            }
    if not isinstance(event.get("brand", "Dellivery"), str) or not isinstance(
        (event.get("address") or {}).get("city", ""), str
    ):
        raise Failure()
    return event
