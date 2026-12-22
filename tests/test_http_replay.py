"""Run the pilot through the actual eval HTTP routes with a local SQLite TMS."""

import http.client
import json
import os
import threading
import unittest
from unittest.mock import patch

import agent
import evaluate
import server
import tms


@unittest.skipUnless((tms.ROOT / "data/pilot.zip").exists(), "pilot pack unavailable")
class HTTPReplay(unittest.TestCase):
    def test_every_pilot_via_http(self):
        samples = list(tms.dataset("sample_conversations"))
        self.assertEqual(len(samples), 300)
        # The corpus has no AWBs, so give it isolated ones. Use PIN zones from
        # shipment events, never from gold labels. No request leaves loopback.
        zones = sorted(
            {record["address"]["pincode"][:3] for record in tms.dataset("ndr_events")}
        )
        seed = [
            dict(
                awb=item["conversation_id"],
                ndr_id="TEST-" + item["conversation_id"],
                brand=item["brand"],
                reason_code=item["reason_code"],
                customer={"preferred_language": item["language"]},
                address={
                    "city": item["city"],
                    "pincode": zones[i % len(zones)] + "016",
                },
            )
            for i, item in enumerate(samples)
        ]
        with patch.multiple(server, SEED=seed, REMOTE=False, EVAL=True), patch.dict(
            os.environ, {"DEMO_ACTIVITY": "0"}
        ), patch.object(agent, "today", return_value=evaluate.MONDAY):
            server.initialize(":memory:")
            self.addCleanup(server.db.close)
            http = server.Server(("127.0.0.1", 0), server.Handler)
            self.addCleanup(http.server_close)
            threading.Thread(
                target=http.serve_forever, kwargs=dict(poll_interval=0.05), daemon=True
            ).start()
            self.addCleanup(http.shutdown)
            self.port = http.server_port
            self.assertEqual(server.overview({})["contacted"], len(samples))
            for sample in samples:
                with self.subTest(case=sample["conversation_id"]):
                    self.check_conversation(sample)
            self.assertEqual(server.overview({})["rescued"], 183)

    def post(self, suffix, payload):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(
                "POST",
                "/api/eval/conversations" + suffix,
                json.dumps(payload),
                {"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            data = json.loads(response.read())
            self.assertIsInstance(data["messages"], list)
            for msg in data["messages"]:
                self.assertEqual(set(msg), {"text"})
                self.assertTrue(msg["text"].strip())
            return data
        finally:
            conn.close()

    def check_conversation(self, sample):
        awb = sample["conversation_id"]
        start = self.post("", {"awb": awb, "tms_api_key": ""})
        self.assertEqual(len(start["messages"]), 1)
        cid = start["conversation_id"]
        path = "/" + cid + "/messages"
        for text in sample["customer_turns"]:
            self.assertFalse(self.writes(awb), "write occurred before final consent")
            result = self.post(path, {"text": text})
            self.assertTrue(result["messages"])
        if not sample["customer_turns"]:
            # Advance the timer only for this case. Other reports await their own first turn.
            with patch.object(server, "reminders", {cid: server.reminders[cid]}):
                for _ in range(2):
                    with patch.object(
                        server.time,
                        "time",
                        return_value=server.cases[cid]["updated"] + server.REMINDER + 1,
                    ):
                        server.remind_due()
            server.reminders.pop(cid, None)
            self.assertEqual(server.cases[cid]["status"], "Human")
            self.assertEqual(
                sum(e["label"] == "Reminder sent" for e in server.cases[cid]["events"]),
                1,
            )
        action = sample["gold"]["action"]
        writes = self.writes(awb)
        if action in evaluate.ROUTES:
            self.assertEqual(len(writes), 1)
            self.assertEqual(writes[0][0], evaluate.ROUTES[action])
            payload = json.loads(writes[0][1])
            for key, expected in evaluate.expected_fields(sample).items():
                self.assertEqual(payload[key], expected)
            self.assertEqual(self.post(path, {"text": "Yes"})["messages"], [])
            self.assertEqual(self.writes(awb), writes)
        else:
            self.assertEqual(writes, [])
        state = server.cases[cid]
        self.assertEqual(state["outcome"] or state.get("intent"), action)

    def writes(self, awb):
        return server.db.execute(
            "SELECT path,body FROM writes WHERE awb=?", (awb,)
        ).fetchall()
