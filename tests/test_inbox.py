"""Desk, practice flow and incremental sync checks with isolated local data."""

import os
import threading
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import server
from inbox import revision


def row(i):
    return dict(
        awb=f"DEMO{i:03}",
        ndr_id=f"NDR{i}",
        brand="Pilot",
        language="en",
        reason_code="ADDRESS_ISSUE",
        address={"city": "Delhi", "pincode": "110016"},
    )


class Desk(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name + "/desk.sqlite"
        for config in (
            patch.multiple(
                server, SEED=[row(i) for i in range(101)], REMOTE=False, EVAL=False
            ),
            patch.dict(os.environ, {"DEMO_ACTIVITY": "0"}),
        ):
            config.start()
            self.addCleanup(config.stop)
        server.initialize(self.path)
        self.addCleanup(lambda: server.db.close())
        self.cid = server.lookup("DEMO000", "local")

    def test_incremental_overview_and_selection(self):
        first = server.overview({"focus": ["first"]})
        self.assertEqual(first["rows"][0]["id"], first["detail"]["id"])
        self.assertEqual(len(first["rows"]), 50)
        self.assertNotIn("tenant", first["detail"])
        self.assertIsNone(server.overview({"since": [first["version"]]}))
        server.act(self.cid, "message", "pay online")
        update = server.overview(
            {
                "since": [first["version"]],
                "focus": [first["detail"]["id"]],
                "known": [first["detail"]["revision"]],
            }
        )
        self.assertNotIn("detail", update)
        self.assertEqual(update["rows"][0]["id"], self.cid)
        self.assertEqual(first["counts"], {"Waiting": 101})
        self.assertEqual(update["counts"], {"Waiting": 100, "Confirm": 1})
        self.assertEqual(server.overview({"q": ["DEMO000"]})["matched"], 1)
        self.assertEqual(
            server.overview({"offset": ["100"], "status": ["Waiting"]})["offset"], 50
        )

    def test_stale_confirmation_rejected_stop_always_accepted(self):
        server.act(self.cid, "message", "pay online")
        old = revision(server.cases[self.cid])
        server.act(self.cid, "message", "return it")
        with self.assertRaises(server.Invalid) as error:
            server.act(self.cid, "message", "yes", old)
        self.assertEqual(error.exception.status, 409)
        server.act(self.cid, "message", "STOP", old)
        self.assertEqual(
            server.db.execute("SELECT path FROM writes").fetchall(), [("opt-out",)]
        )
        version = server.inbox.version
        server.act(self.cid, "message", "yes")
        self.assertEqual(server.inbox.version, version)

    def test_business_outcome_survives_stop_and_restart(self):
        for text in ("pay online", "yes", "STOP"):
            server.act(self.cid, "message", text)
        first = server.overview({})
        self.assertEqual(first["resolved"], 1)
        self.assertEqual(first["rescued"], 1)
        self.assertEqual(first["counts"]["Opted out"], 1)
        self.assertEqual(first["cost"], round(104 * server.COST, 2))
        server.db.close()
        server.initialize(self.path)
        self.assertEqual(server.overview({})["rescued"], 1)
        self.assertEqual(server.overview({})["cost"], first["cost"])

    def test_practice_isolation_and_city_pin(self):
        id1 = server.practice("ADDRESS_ISSUE", "ta")["id"]
        id2 = server.practice("ADDRESS_ISSUE", "ta")["id"]
        self.assertNotEqual(id1, id2)
        self.assertEqual(server.cases[id1]["lang"], "ta")
        self.assertEqual(server.cases[id1]["practice_pin"], "110016")
        with patch.object(server, "REMOTE", True), self.assertRaises(server.Invalid):
            server.practice("ADDRESS_ISSUE", "en")
        with patch.object(server, "EVAL", True), self.assertRaises(server.Invalid):
            server.practice("ADDRESS_ISSUE", "en")
        self.assertEqual(server.overview({})["total"], 103)

    @patch.multiple(server, PUBLIC=True, REMOTE=True, EVAL=True)
    def test_public_practice_stays_local(self):
        with patch.dict(os.environ, {}, clear=True):
            server.check_public_config()
            self.assertTrue(server.overview({})["practice"])
            cid = server.practice("ADDRESS_ISSUE", "ta")["id"]
            self.assertEqual(server.cases[cid]["tenant"], "local")
            with patch.object(server, "desk_tenant", "other"):
                self.assertFalse(server.practice_enabled())
            for name in ("DB_PATH", "TMS_API_KEY"):
                with patch.dict(os.environ, {name: "invalid"}), self.assertRaises(SystemExit):
                    server.check_public_config()

    def test_public_post_budgets_are_separate(self):
        with patch.dict(server.post_times, {"desk": server.deque(), "eval": server.deque()}):
            with patch("server.time.monotonic", return_value=1):
                for _ in range(180):
                    server.limit_post("/api/practice")
                with self.assertRaises(server.Invalid) as error:
                    server.limit_post("/api/practice")
                self.assertEqual(error.exception.status, 429)
                server.limit_post("/api/eval/conversations")
            with patch("server.time.monotonic", return_value=61):
                server.limit_post("/api/practice")

    def test_batch_reminders_skip_busy_shipment(self):
        ready = threading.Event()
        release = threading.Event()

        def hold():
            with server.locks[self.cid]:
                ready.set()
                release.wait(3)

        commits = []
        server.db.set_trace_callback(
            lambda sql: commits.append(1) if sql == "COMMIT" else None
        )
        future = max(server.reminders.values()) + 1
        with ThreadPoolExecutor(1) as pool, patch.object(
            server.time, "time", return_value=future
        ):
            pool.submit(hold)
            self.assertTrue(ready.wait(1))
            try:
                server.remind_due()
                self.assertFalse(server.cases[self.cid]["reminded"])
                self.assertEqual(sum(c["reminded"] for c in server.cases.values()), 100)
                self.assertLessEqual(len(commits), 3)
            finally:
                release.set()
        with patch.object(server.time, "time", return_value=future + 1):
            server.remind_due()
        self.assertTrue(server.cases[self.cid]["reminded"])

    def test_newest_report_for_an_awb(self):
        new = server.begin(dict(row(0), ndr_id="SECOND"), demo=True)
        self.assertEqual(server.lookup("DEMO000", "local"), new)
        server.act(self.cid, "message", "yes")
        self.assertEqual(server.lookup("DEMO000", "local"), new)
