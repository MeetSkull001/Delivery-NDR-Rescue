import contextlib
import datetime as dt
import io
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import agent
import server
import tms
from evaluate import MONDAY, run

ROW = dict(
    awb="TEST-1",
    ndr_id="NDR-1",
    reason_code="CUSTOMER_NOT_REACHABLE",
    address={"city": "Delhi", "pincode": "110013"},
)


class Flow(unittest.TestCase):
    def setUp(self):
        self.c = agent.start(ROW)
        self.db = sqlite3.connect(":memory:")
        self.api = tms.Mock(self.db, {"110"})

    def tearDown(self):
        self.db.close()

    def turn(self, *texts):
        for text in texts:
            agent.receive(self.c, text, self.api, MONDAY)

    def writes(self):
        return self.db.execute("SELECT path,body FROM writes").fetchall()

    def test_correction_and_duplicate(self):
        self.turn("Tomorrow morning", "evening instead")
        self.assertFalse(self.writes())
        self.turn("Yes", "Yes")
        self.assertEqual(len(self.writes()), 1)
        self.assertEqual(json.loads(self.writes()[0][1])["slot"], "evening")

    def test_reject_sunday_outside_window_and_ambiguous(self):
        for text in (
            "Sunday morning",
            "2026-12-25 evening",
            "tomorrow morning or evening",
            "not tomorrow afternoon",
        ):
            self.turn(text, "yes")
            self.assertFalse(self.writes())
        agent.receive(self.c, "kal subah", self.api, dt.date(2026, 12, 26))
        self.assertIsNone(self.c["pending"])

    def test_invalid_pin_then_correct(self):
        self.turn("Flat 2, Rose Lane, near Library, 999999")
        self.assertEqual(self.c["events"][-2]["label"], "PIN rejected")
        self.turn("110016", "yes")
        self.assertEqual(
            json.loads(self.writes()[0][1]),
            dict(
                city="Delhi",
                line1="Flat 2, Rose Lane",
                landmark="Library",
                pincode="110016",
            ),
        )

    def test_stop_interrupts_and_silences(self):
        self.turn("kal shaam", "STOP", "yes", "STOP")
        n = len(self.c["events"])
        agent.tick(self.c, 0)
        self.assertEqual(n, len(self.c["events"]))
        self.assertEqual(self.writes(), [("opt-out", "{}")])

    def test_no_promise_no_return_on_abuse(self):
        self.turn("give refund", "please discount", "useless idiot", "yes")
        self.assertFalse(self.writes())
        self.assertEqual(self.c["status"], "Closed")
        self.assertIn("can’t offer", self.c["events"][3]["text"])

    def test_no_reply(self):
        for i in range(5):
            agent.tick(self.c, 1, self.c["updated"] + 2)
        self.assertEqual(self.c["status"], "Human")
        self.assertEqual(len(self.c["events"]), 4)

    def test_brand_and_scripts(self):
        self.c = agent.start(dict(ROW, brand="Sample Shop"))
        self.turn("Pay online", "yes")
        self.assertEqual(self.c["status"], "Human")
        self.assertFalse(self.writes())
        self.c = agent.start(ROW)
        self.turn("நாளை மாலை")
        self.assertIn("மாலை", self.c["events"][-1]["text"])
        self.turn("कल सुबह")
        self.assertIn("सुबह", self.c["events"][-1]["text"])

    def test_unconfirmed_failure_no_false_success(self):
        self.turn("Tomorrow morning")
        with patch.object(self.api, "write", side_effect=tms.Failure):
            self.turn("yes")
        self.assertEqual(self.c["status"], "Retry")
        self.assertIsNone(self.c["outcome"])
        agent.commit(self.c, self.api, MONDAY)
        self.assertEqual(self.c["status"], "Resolved")

    @unittest.skipUnless(
        (tms.ROOT / "data/pilot.zip").exists(), "pilot pack unavailable"
    )
    def test_full_replay(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run(), [])


class Transport(unittest.TestCase):
    def test_pagination(self):
        api = tms.Sandbox("")
        with patch.object(
            api,
            "request",
            side_effect=[
                dict(items=[ROW], next_page=2),
                dict(items=[ROW], next_page=None),
            ],
        ) as call:
            self.assertEqual(len(list(api.events())), 2)
            self.assertIn("page=2", call.call_args.args[0])

    def test_limit(self):
        clock = [0]

        def sleep(dt):
            clock[0] += dt

        limit = tms.Limit(lambda: clock[0], sleep)
        for i in range(30):
            limit.acquire()
        self.assertEqual(clock[0], 0)
        limit.acquire()
        self.assertGreaterEqual(clock[0], 60)

    def test_retry_lost_write_once(self):
        attempts = []
        waits = []
        api = tms.Sandbox("", waits.append)

        def transport(request, timeout):
            attempts.append(request.get_header("Idempotency-key"))
            if len(attempts) == 1:
                raise urllib.error.HTTPError(
                    "", 429, "busy", {"Retry-After": "4"}, None
                )
            if len(attempts) == 2:
                raise urllib.error.HTTPError("", 500, "lost", {}, None)
            if len(attempts) == 3:
                raise ConnectionResetError()
            return io.BytesIO(b"{}")

        api.open = transport
        c = agent.start(ROW)
        for text in ("tomorrow morning", "yes", "yes"):
            agent.receive(c, text, api, MONDAY)
        self.assertEqual(attempts, ["rescue-NDR-1-reattempt"] * 4)
        self.assertEqual(waits, [4, 0.7, 1.4])
        self.assertEqual(c["outcome"], "reattempt")


class Persistence(unittest.TestCase):
    def test_restart_and_real_reminder_worker(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            server, "SEED", [ROW]
        ), patch.object(server, "REMOTE", False), patch.dict(
            "os.environ", {"DEMO_ACTIVITY": "0"}
        ):
            path = folder + "/test.sqlite"
            server.initialize(path)
            cid = next(iter(server.cases))
            start = server.cases[cid]["updated"]

            def cycle(after):
                with patch.object(
                    server.time, "time", return_value=start + after
                ), patch.object(
                    server.time, "sleep", side_effect=[None, StopIteration]
                ), self.assertRaises(
                    StopIteration
                ):
                    server.background()

            interval = server.REMINDER
            cycle(interval - 0.1)
            self.assertFalse(server.cases[cid]["reminded"])
            cycle(interval)
            self.assertTrue(server.cases[cid]["reminded"])
            server.db.close()
            server.initialize(path)
            cycle(2 * interval)
            cycle(3 * interval)
            self.assertEqual(server.cases[cid]["status"], "Human")
            self.assertEqual(len(server.cases[cid]["events"]), 4)
            server.act(cid, "message", "STOP")
            server.db.close()
            server.initialize(path)
            self.assertEqual(server.act(cid, "message", "hello"), {"messages": []})
            self.assertEqual(
                server.db.execute("SELECT path FROM writes").fetchall(), [("opt-out",)]
            )
            server.db.close()

    def test_reopen_pending_and_commit_once(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            server, "SEED", [ROW]
        ), patch.object(server, "REMOTE", False), patch.dict(
            "os.environ", {"DEMO_ACTIVITY": "0"}
        ):
            path = folder + "/test.sqlite"
            server.initialize(path)
            cid = next(iter(server.cases))
            server.act(cid, "message", "pay online")
            server.db.close()
            for attempt in range(2):
                server.initialize(path)
                server.act(cid, "message", "yes")
                self.assertEqual(
                    server.db.execute("SELECT path FROM writes").fetchall(),
                    [("payment-mode",)],
                )
                server.db.close()


class HTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.REMOTE = False
        server.EVAL = True
        server.SEED = [ROW]
        server.initialize(":memory:")
        cls.http = server.Server(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        server.db.close()

    def request(self, path, body=None):
        req = urllib.request.Request(
            "http://127.0.0.1:" + str(self.http.server_port) + "/api/" + path,
            None if body is None else json.dumps(body).encode(),
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=4) as response:
            return None if response.status == 204 else json.load(response)

    def test_sandbox_contract_offline(self):
        api = tms.Sandbox("")
        calls = []

        def respond(request, timeout):
            calls.append(request)
            if "/ndr?" in request.full_url:
                data = dict(
                    items=[
                        dict(
                            ROW,
                            customer=dict(preferred_language="hi"),
                            reason_code="ADDRESS_ISSUE",
                        )
                    ],
                    next_page=None,
                )
            elif "/pincodes/" in request.full_url:
                data = dict(serviceable=True)
            else:
                data = dict(success=True)
            return io.BytesIO(json.dumps(data).encode())

        api.open = respond
        path = "eval/conversations"
        with patch.object(server, "REMOTE", True), patch.object(
            server, "Sandbox", return_value=api
        ):
            c = self.request(path, dict(awb=ROW["awb"], tms_api_key="mock"))
            self.assertIn("पता", c["messages"][0]["text"])
            for text in ["Flat 6, Rose Lane, near City Hall, 110016", "Yes"]:
                self.request(
                    path + "/" + c["conversation_id"] + "/messages", dict(text=text)
                )
        self.assertEqual(len(calls), 3)
        self.assertIn("awb=TEST-1", calls[0].full_url)
        self.assertTrue(calls[1].full_url.endswith("/pincodes/110016"))
        self.assertTrue(calls[2].full_url.endswith("/shipments/TEST-1/address"))
        self.assertEqual(json.loads(calls[2].data)["landmark"], "City Hall")

    def test_eval_write_response_lost_and_private_to_evaluator(self):
        # The fake TMS commits the booking before dropping the response.
        api = tms.Sandbox("", sleep=lambda _: None)
        downstream = {}
        attempts = []

        def transport(request, timeout):
            if "/ndr?" in request.full_url:
                event = dict(
                    ROW,
                    awb="LOST",
                    ndr_id="LOST-ID",
                    customer={"preferred_language": "en"},
                )
                return io.BytesIO(json.dumps(dict(items=[event])).encode())
            self.assertTrue(request.full_url.endswith("/shipments/LOST/reattempt"))
            op = request.get_header("Idempotency-key")
            self.assertTrue(op)
            attempts.append(op)
            if op not in downstream:
                downstream[op] = request.data
                raise ConnectionResetError()
            self.assertEqual(request.data, downstream[op])
            return io.BytesIO(b'{"success":true}')

        api.open = transport
        url = "eval/conversations"
        server.clients["isolated"] = api
        with patch.object(server, "REMOTE", True), patch.object(
            server, "attach", return_value="isolated"
        ), patch.object(agent, "today", return_value=MONDAY):
            start = self.request(url, dict(awb="LOST", tms_api_key=""))
            cid = start["conversation_id"]
            hook = url + "/" + cid + "/messages"
            self.request(hook, dict(text="tomorrow afternoon"))
            self.assertFalse(downstream)
            self.assertTrue(self.request(hook, dict(text="Yes"))["messages"])
            self.assertEqual(self.request(hook, dict(text="Yes"))["messages"], [])
            self.assertEqual(len(attempts), 2)
            self.assertEqual(len(downstream), 1)
            self.assertNotIn(cid, json.dumps(self.request("cases?focus=" + cid)))
            for path, body in (
                ("chat/" + cid, None),
                ("cases/" + cid, None),
                ("cases/" + cid + "/take", {}),
            ):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    self.request(path, body)
                self.assertEqual(error.exception.code, 404)

    def test_health(self):
        with urllib.request.urlopen(
            "http://127.0.0.1:" + str(self.http.server_port) + "/healthz", timeout=4
        ) as response:
            self.assertEqual(json.load(response), {"ok": True})

    def test_hooks_and_takeover(self):
        path = "eval/conversations"
        body = dict(awb=ROW["awb"], tms_api_key="")
        with patch.object(server, "EVAL", False), self.assertRaises(
            urllib.error.HTTPError
        ) as err:
            self.request(path, body)
        self.assertEqual(err.exception.code, 404)
        start = self.request(path, body)
        cid = start["conversation_id"]
        self.assertEqual(cid, self.request("cases")["rows"][0]["id"])
        self.assertEqual(len(start["messages"]), 1)
        hook = path + "/" + cid + "/messages"
        desk = "cases/" + cid + "/"
        snapshot = self.request("cases?focus=" + cid)
        self.assertEqual(snapshot["detail"]["id"], cid)
        self.assertIsNone(self.request("cases?since=" + snapshot["version"]))
        initial = self.request("chat/" + cid)
        self.assertIsNone(self.request("chat/" + cid + "?since=" + initial["revision"]))
        self.request(desk + "take", {})
        self.assertEqual(self.request(hook, dict(text="pay online")), dict(messages=[]))
        self.request(desk + "desk", dict(text="slot"))
        delta = self.request("chat/" + cid + "?after=" + str(initial["cursor"]))
        self.assertEqual([e["who"] for e in delta["events"]], ["Customer", "Desk"])
        self.assertEqual(self.request("chat/" + cid)["events"][-1]["who"], "Desk")
        self.request(desk + "resume", {})
        self.request(hook, dict(text="pay online"))
        with ThreadPoolExecutor(2) as pool:
            results = list(
                pool.map(lambda _: self.request(hook, dict(text="yes")), range(2))
            )
        self.assertEqual(sum(len(x["messages"]) for x in results), 1)
        self.assertEqual(self.request("cases")["rescued"], 1)
        self.assertEqual(
            server.db.execute("SELECT count(*) FROM writes").fetchone()[0], 1
        )
        self.request(hook, dict(text="STOP"))
        self.assertEqual(self.request(path, body)["messages"], [])
        self.assertEqual(self.request(hook, dict(text="STOP"))["messages"], [])
        self.assertNotIn("tenant", self.request("cases/" + cid))


if __name__ == "__main__":
    unittest.main()
