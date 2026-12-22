import copy
import hashlib
import json
import mimetypes
import os
import re
import sqlite3
from contextlib import ExitStack
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
import agent
from contacts import recipient_id, suppressed, mute
from inbox import Inbox, revision
from phrases import say, LANGS
from tms import ROOT, Mock, Sandbox, Failure, dataset, today, enrich

PUBLIC = os.getenv("PUBLIC_DEMO") == "1"
EVAL = os.getenv("ENABLE_EVAL") == "1"
REMOTE = os.getenv("TMS_MODE", "mock") == "sandbox"
REMINDER = max(1, int(os.getenv("REMINDER_SECONDS", "1800")))
COST = float(os.getenv("MESSAGE_COST_INR", "0.10"))
TEMPLATES = ("slot", "address", "redirect", "hold", "no_promise")
LOCK = threading.RLock()
clients = {}
cases = {}
inbox = Inbox()
reminders = {}
practice_pins = {}
locks = defaultdict(threading.RLock)
contact_locks = defaultdict(threading.RLock)
siblings = defaultdict(set)
blocked = set()
latest = {}
by_shipment = defaultdict(set)
desk_tenant = "local"


class Invalid(Exception):
    def __init__(self, status=400):
        self.status = status


def index(cid, c):
    if "recipient" not in c:
        c["recipient"] = recipient_id(c, c["tenant"])
    contact = c["recipient"]
    if cid not in cases:
        locks[cid] = contact_locks[contact]
        siblings[contact].add(cid)
    if suppressed(c):
        blocked.add(contact)
    key = (c["tenant"], c["awb"])
    by_shipment[key].add(cid)
    if key not in latest or c["created"] > cases[latest[key]]["created"]:
        latest[key] = cid
    if c["tenant"] == desk_tenant:
        inbox.update(cid, c, cases.get(cid))
    cases[cid] = c
    if c["status"] == "Waiting" and not c["replied"]:
        reminders[cid] = c["updated"] + REMINDER
    else:
        reminders.pop(cid, None)


def record_resolution(c):
    # Older databases have an outcome but no separate resolution field.
    if c.get("resolution"):
        return
    if c["status"] == "Resolved":
        c["resolution"] = dict(action=c["outcome"], at=c["closed"])
    elif c["status"] in ("Opted out", "Retry"):
        for event in c["events"]:
            for action, path in agent.PATHS.items():
                if action != "opt_out" and event["label"] == "TMS confirmed · " + path:
                    c["resolution"] = dict(action=action, at=event["at"])
                    return


def save_many(changes):
    # Publish immutable snapshots only after SQLite commits the entire batch.
    encoded = []
    for cid, c in changes:
        record_resolution(c)
        encoded.append((cid, json.dumps(c, ensure_ascii=False, separators=(",", ":"))))
    with LOCK:
        with db:
            db.executemany("INSERT OR REPLACE INTO cases VALUES (?,?)", encoded)
        for cid, c in changes:
            index(cid, c)


def save(cid, c):
    save_many([(cid, c)])


def case_id(row, tenant):
    return hashlib.sha256(
        (tenant + "|" + str(row.get("ndr_id") or row["awb"])).encode()
    ).hexdigest()[:24]


def new_case(row, tenant, demo):
    c = agent.start(row)
    c.update(
        tenant=tenant,
        demo=demo,
        recipient=recipient_id(row, tenant),
        attempt_no=row.get("attempt_no"),
    )
    if c["recipient"] in blocked:
        mute(c, new=True)
    return c


def begin(row, tenant="local", demo=False):
    cid = case_id(row, tenant)
    with LOCK:
        if cid in cases:
            if cases[cid]["awb"] != row["awb"]:
                raise Failure()
            return cid
    if tenant != "local":
        row = enrich(clients[tenant], row)
    with contact_locks[recipient_id(row, tenant)], LOCK:
        if cid not in cases:
            save(cid, new_case(row, tenant, demo))
        return cid


class Journal:
    """Persist the exact approved operation before crossing the TMS boundary."""

    def __init__(self, cid, case, api):
        self.cid, self.case, self.api = cid, case, api

    def serviceable(self, pin):
        return self.api.serviceable(pin)

    def write(self, awb, path, payload, operation):
        c = self.case
        # Retain the original business operation if STOP arrives during a retry.
        key = "optout_write" if path == "opt-out" else "business_write"
        write = dict(awb=awb, path=path, body=payload, operation=operation)
        if c.get(key, write) != write:
            raise Failure()
        c[key] = write
        checkpoint = copy.deepcopy(c)
        checkpoint["status"] = "Writing"
        batch = [(self.cid, checkpoint)]
        if path == "opt-out":
            # All cases for this contact share a lock. Silence siblings and
            # persist opt-out intent together, even if the response is lost.
            for other in siblings[c["recipient"]] - {self.cid}:
                if not suppressed(cases[other]):
                    sibling = copy.deepcopy(cases[other])
                    mute(sibling)
                    batch.append((other, sibling))
        save_many(batch)
        self.api.write(awb, path, payload, operation)


def initialize(path, operator="local"):
    global db, inbox, desk_tenant
    desk_tenant = operator
    db = sqlite3.connect(path, check_same_thread=False)
    db.execute("CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, state TEXT)")
    cases.clear()
    clients.clear()
    reminders.clear()
    practice_pins.clear()
    locks.clear()
    contact_locks.clear()
    latest.clear()
    by_shipment.clear()
    siblings.clear()
    blocked.clear()
    inbox = Inbox()
    rows = SEED if operator == "local" else []
    source = {r["awb"]: r for r in rows}
    recovered = []
    for cid, state in db.execute("SELECT * FROM cases"):
        c = json.loads(state)
        if c["tenant"] == "local" and c["awb"] in source:
            original = source[c["awb"]]
            c.setdefault("recipient", recipient_id(original, "local"))
            c.setdefault("attempt_no", original.get("attempt_no"))
        if c["status"] == "Writing":
            c["status"] = "Retry"
            agent.event(c, "Interrupted write · verify or retry the same operation")
            recovered.append((cid, c))
        record_resolution(c)
        index(cid, c)
    for cid, c in cases.items():
        if c["recipient"] in blocked and not suppressed(c):
            updated = copy.deepcopy(c)
            mute(updated)
            recovered.append((cid, updated))
    if recovered:
        save_many(recovered)
    practice_pins.update((r["awb"], r["address"]["pincode"]) for r in rows)
    clients["local"] = Mock(db, {pin[:3] for pin in practice_pins.values()})
    clients["local"].lock = LOCK
    fresh = not cases
    missing = []
    for row in rows:
        cid = case_id(row, "local")
        if cid not in cases:
            c = new_case(row, "local", True)
            missing.append((cid, c))
    if missing:
        save_many(missing)
    if (
        fresh
        and len(rows) > 5
        and not REMOTE
        and os.getenv("DEMO_ACTIVITY", "0" if EVAL else "1") == "1"
    ):
        simulate()


def practice_enabled():
    return desk_tenant == "local" and (
        (not REMOTE and not EVAL) or (PUBLIC and REMOTE and EVAL)
    )


def practice(reason, language):
    """Create a new local report. Never reopen or modify an existing shipment."""
    if not practice_enabled():
        raise Invalid(404)
    source = next((row for row in SEED if row["reason_code"] == reason), None)
    if not source or language not in LANGS:
        raise Invalid()
    with LOCK:
        awb = f"PRACTICE{len(inbox.rows)+1:05d}"
        row = dict(
            awb=awb,
            ndr_id="NDR-" + awb,
            reason_code=reason,
            language=language,
            address={"city": source["address"]["city"]},
            brand=source.get("brand", "Dellivery"),
        )
        c = agent.start(row)
        c.update(tenant="local", demo=True, practice_pin=source["address"]["pincode"])
        cid = case_id(row, "local")
        if cid in cases:
            raise Invalid(409)
        save(cid, c)
        return {"id": cid}


def fallback():
    reasons = [
        "CUSTOMER_NOT_REACHABLE",
        "ADDRESS_ISSUE",
        "COD_NOT_READY",
        "CUSTOMER_REFUSED",
        "FUTURE_DELIVERY_REQUESTED",
    ]
    return [
        dict(
            awb=f"DEMO{n:04}",
            ndr_id=f"NDR{n}",
            brand="Demo Store",
            reason_code=r,
            address=dict(city="Mumbai", pincode="400013"),
            language="en",
        )
        for n, r in enumerate(reasons, 1)
    ]


def simulate():
    # Populate a small, explicitly marked practice batch via the normal state machine.
    from datetime import timedelta

    day = 2 if (today() + timedelta(days=1)).weekday() == 6 else 1
    when = "tomorrow" if day == 1 else "day after tomorrow"
    pins = {r["awb"]: r["address"]["pincode"] for r in SEED}
    for i, (cid, original) in enumerate(list(cases.items())[:120]):
        c = copy.deepcopy(original)
        if c["lang"] != "en" or suppressed(c):
            continue
        msg = {
            "ADDRESS_ISSUE": "Flat 4, Lake Road, near City Mall, " + pins[c["awb"]],
            "COD_NOT_READY": "Can I pay online?",
            "CUSTOMER_REFUSED": "Please return it",
        }.get(c["reason"], when + " evening")
        if i % 9 == 0 and i > 0:
            msg = "human agent"
        agent.receive(c, msg, clients["local"])
        if i % 4 and c["status"] == "Confirm":
            agent.receive(c, "Yes", clients["local"])
        # Simulated wait intervals for demo metrics.
        elapsed = 60 * (3 + i % 25)
        c["created"] -= elapsed
        for n, e in enumerate(c["events"]):
            e["at"] -= elapsed * max(0, 1 - n / max(1, len(c["events"]) - 1))
        save(cid, c)


def attach(token):
    if not REMOTE:
        return "local"
    if not re.fullmatch("[!-~]{1,512}", token):
        raise Invalid()
    tenant = hashlib.sha256(token.encode()).hexdigest()
    with LOCK:
        if tenant not in clients:
            clients[tenant] = Sandbox(token)
    return tenant


def lookup(awb, tenant):
    if not re.fullmatch("[a-zA-Z0-9_-]{1,100}", awb):
        raise Invalid()
    with LOCK:
        hit = latest.get((tenant, awb))
        if hit:
            return hit
    if tenant == "local":
        raise Invalid(404)
    else:
        api = clients[tenant]
        row = next(api.events(awb), None)
    if not row:
        raise Invalid(404)
    return begin(row, tenant)


def act(cid, mode, value, expected=None):
    if cid not in cases:
        raise Invalid(404)
    with locks[cid]:
        original = cases[cid]
        if (
            expected is not None
            and expected != revision(original)
            and not (mode == "message" and agent.is_stop(value))
        ):
            raise Invalid(409)
        c = copy.deepcopy(original)
        api = clients.get(c["tenant"])
        if api is None:
            raise Invalid(409)
        before = len(c["events"])
        api = Journal(cid, c, api)
        if mode == "message":
            if not value.strip() or len(value) > 1200:
                raise Invalid()
            agent.receive(c, value, api)
        elif mode == "take" and c["status"] in ("Waiting", "Confirm"):
            c.update(status="Human", pending=None, draft={})
            agent.event(c, "Desk took over")
        elif mode == "resume" and c["status"] == "Human":
            c.update(status="Waiting", replied=True)
            agent.event(c, "Automation resumed")
        elif mode == "desk" and value in TEMPLATES and c["status"] == "Human":
            agent.send(c, say(c, value), True)
        elif mode == "assist" and c["status"] == "Human":
            # Human picks an approved proposal. Only a fresh customer confirmation commits.
            if value not in agent.policy(c)["actions"]:
                raise Invalid(409)
            if value in ("reattempt", "address_update"):
                c.update(status="Waiting", replied=True, draft={}, pending=None)
                agent.event(c, "Desk resumed guided collection · " + value)
                agent.send(
                    c, say(c, "slot" if value == "reattempt" else "address"), True
                )
            else:
                agent.event(c, "Desk proposed · " + value)
                payload = (
                    {"mode": "prepaid"}
                    if value == "prepaid"
                    else {"reason": "Customer confirmed refusal"}
                )
                agent.propose(c, value, payload)
                c["events"][-1].update(who="Desk", label="Desk reply")
        elif mode == "retry" and c["status"] == "Retry" and not c.get("review"):
            agent.commit(c, api, today())
        else:
            raise Invalid(409)
        if len(c["events"]) != before:
            save(cid, c)
        return replies(c["events"][before:])


def replies(events):
    return {
        "messages": [{"text": e["text"]} for e in events if e.get("who") == "Rescue"]
    }


def detail(cid, c):
    public = {k: v for k, v in c.items() if k not in ("tenant", "recipient")}
    public.update(id=cid, revision=revision(c), allowed=agent.policy(c)["actions"])
    history = []
    for other in by_shipment[(c["tenant"], c["awb"])]:
        if other != cid:
            history.append(
                dict(
                    ndr=cases[other]["ndr"],
                    events=[
                        dict(at=e["at"], label=e["label"])
                        for e in cases[other]["events"]
                    ],
                )
            )
    public["other_reports"] = history
    if c["demo"]:
        public["practice_pin"] = c.get("practice_pin") or practice_pins.get(c["awb"])
    return public


def overview(query):
    with LOCK:
        if query.get("since", [""])[0] == str(inbox.version):
            return None
        result = inbox.page(query, COST)
        result["practice"] = practice_enabled()
        # Optionally include the selected conversation in this same consistent read.
        focus = query.get("focus", [""])[0]
        if focus:
            if focus not in inbox.rows:
                focus = result["rows"][0]["id"] if result["rows"] else None
            if focus and (
                query.get("known", [""])[0] != revision(cases[focus])
                or len(by_shipment[(desk_tenant, cases[focus]["awb"])]) > 1
            ):
                result["detail"] = detail(focus, cases[focus])
        return result


def remind_due():
    now = time.time()
    with LOCK:
        due = [cid for cid, deadline in reminders.items() if deadline <= now]
    for start in range(0, len(due), 50):
        changes = []
        with ExitStack() as held:
            for cid in due[start : start + 50]:
                # A slow TMS request must never block other shipments' reminders.
                lock = locks[cid]
                if not lock.acquire(blocking=False):
                    continue
                held.callback(lock.release)
                original = cases[cid]
                if original["tenant"] not in clients:
                    continue
                c = copy.deepcopy(original)
                agent.tick(c, REMINDER, now)
                if len(c["events"]) != len(original["events"]):
                    changes.append((cid, c))
            if changes:
                save_many(changes)


def background():
    while True:
        time.sleep(min(5, REMINDER))
        remind_due()


def poll(tenant):
    while True:
        try:
            for row in clients[tenant].events():
                begin(row, tenant)
        except (Failure, ValueError, KeyError, TypeError):
            print("Poll interrupted. Retrying next cycle.", flush=True)
        time.sleep(60)


# Global per-process limits, independent of the proxy's forwarding headers.
post_times = {"desk": deque(), "eval": deque()}


def limit_post(path):
    queue = post_times["eval" if path.startswith("/api/eval/") else "desk"]
    with LOCK:
        now = time.monotonic()
        while queue and now - queue[0] >= 60:
            queue.popleft()
        if len(queue) >= 180:
            raise Invalid(429)
        queue.append(now)


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        pass

    def respond(self, data, status=200, mime="application/json"):
        if data is None:
            self.send_response(204)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        body = (
            data
            if isinstance(data, bytes)
            else json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        )
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self):
        url = urlsplit(self.path)
        path = url.path
        if self.command == "GET":
            if path == "/healthz":
                with LOCK:
                    db.execute("SELECT 1").fetchone()
                return self.respond({"ok": True})
            if path in ("/", "/app.js", "/style.css", "/chat.html", "/chat.js"):
                file = ROOT / "static" / (path[1:] or "index.html")
                return self.respond(
                    file.read_bytes(), mime=mimetypes.guess_type(str(file))[0]
                )
            query = parse_qs(url.query)
            if path.startswith("/api/chat/"):
                cid = path.split("/")[-1]
                if cid not in inbox.rows:
                    raise Invalid(404)
                c = cases[cid]
                if query.get("since", [""])[0] == revision(c):
                    return self.respond(None)
                after = max(0, int(query.get("after", ["0"])[0]))
                if after > len(c["events"]):
                    after = 0
                return self.respond(
                    dict(
                        brand=c["brand"],
                        status=c["status"],
                        revision=revision(c),
                        after=after,
                        cursor=len(c["events"]),
                        stopped=suppressed(c),
                        events=[e for e in c["events"][after:] if e.get("who")],
                    )
                )
            if path == "/api/cases":
                return self.respond(overview(query))
            cid = path.split("/")[-1]
            if path == "/api/cases/" + cid and cid in inbox.rows:
                with LOCK:
                    snapshot = detail(cid, cases[cid])
                return self.respond(snapshot)
            raise Invalid(404)
        if PUBLIC:
            limit_post(path)
        size = int(self.headers.get("Content-Length", "0"))
        if (
            not 0 < size <= 8192
            or self.headers.get_content_type() != "application/json"
        ):
            raise Invalid()
        body = json.loads(self.rfile.read(size))
        if not isinstance(body, dict) or any(
            not isinstance(v, str) for v in body.values()
        ):
            raise Invalid()
        if path == "/api/practice":
            return self.respond(practice(body["reason"], body["lang"]))
        if EVAL and path == "/api/eval/conversations":
            cid = lookup(body["awb"], attach(body["tms_api_key"]))
            with locks[cid]:
                c = cases[cid]
                greeting = (
                    c["events"][1:2] if c["status"] in ("Waiting", "Confirm") else []
                )
                return self.respond(dict(conversation_id=cid, **replies(greeting)))
        match = re.fullmatch("/api/eval/conversations/([a-f0-9]+)/messages", path)
        if EVAL and match:
            if (
                match[1] not in cases
                or (cases[match[1]]["tenant"] == "local") == REMOTE
            ):
                raise Invalid(404)
            return self.respond(act(match[1], "message", body["text"]))
        match = re.fullmatch(
            "/api/cases/([a-f0-9]+)/(take|resume|message|desk|assist|retry)", path
        )
        if match and match[1] in inbox.rows:
            return self.respond(
                act(match[1], match[2], body.get("text", ""), body.get("revision"))
            )
        raise Invalid(404)

    def dispatch(self):
        try:
            self.handle_request()
        except Invalid as e:
            self.respond({"error": "Request unavailable"}, e.status)
        except Failure:
            self.respond({"error": "TMS unavailable"}, 503)
        except (KeyError, ValueError, TypeError):
            self.respond({"error": "Invalid request"}, 400)
        except (ConnectionError, TimeoutError):
            pass

    do_GET = do_POST = dispatch


class Server(ThreadingHTTPServer):
    def handle_error(self, *args):
        print("Request failed", flush=True)


SEED = fallback() if PUBLIC or not (ROOT / "data/pilot.zip").exists() else list(dataset("ndr_events"))


def check_public_config():
    if PUBLIC and (not REMOTE or not EVAL or os.getenv("TMS_API_KEY") or os.getenv("DB_PATH")):
        raise SystemExit("Public demo requires sandbox eval, no operator token and a dedicated database.")


if __name__ == "__main__":
    check_public_config()
    (ROOT / "data").mkdir(exist_ok=True)
    token = os.getenv("TMS_API_KEY") if REMOTE else None
    operator = hashlib.sha256(token.encode()).hexdigest() if token else "local"
    initialize(
        os.getenv(
            "DB_PATH",
            str(
                ROOT
                / "data"
                / (
                    "public-demo.sqlite" if PUBLIC else "sandbox.sqlite"
                    if REMOTE
                    else "eval.sqlite" if EVAL else "rescue.sqlite"
                )
            ),
        ),
        operator,
    )
    if token:
        threading.Thread(target=poll, args=(attach(token),), daemon=True).start()
    threading.Thread(target=background, daemon=True).start()
    port = int(os.getenv("PORT", "8080"))
    host = "0.0.0.0" if PUBLIC else "127.0.0.1"
    server = Server((host, port), Handler)
    print(f"Rescue desk at http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
