"""No network calls. Each test replaces urllib's opener or the request method."""

import io
import json
import sqlite3
import unittest
import urllib.error
from unittest.mock import Mock, patch

import tms


def reply(data, status=200):
    response = io.BytesIO(json.dumps(data).encode())
    response.status = status
    return response


class TransportEdgeTests(unittest.TestCase):
    def setUp(self):
        self.sleeps = []
        self.api = tms.Sandbox("", self.sleeps.append)
        self.api.open = Mock()

    def test_empty_and_truncated_writes_replay_the_same_operation(self):
        self.api.open.side_effect = [
            io.BytesIO(b""),
            io.BytesIO(b'{"success":tr'),
            reply({"success": True}),
        ]
        self.api.write("AWB1", "address", {"city": "Patna"}, "op")
        requests = [call.args[0] for call in self.api.open.call_args_list]
        self.assertEqual(
            [req.get_header("Idempotency-key") for req in requests], ["op"] * 3
        )
        self.assertEqual([req.data for req in requests], [b'{"city": "Patna"}'] * 3)
        self.assertEqual(self.sleeps, [0.35, 0.7])

    def test_pending_error_and_mismatched_responses_cannot_confirm(self):
        for data, status in (
            ({"success": True}, 202),
            ({"ok": False}, 200),
            ({"data": {"success": False}}, 200),
            ({"status": "queued"}, 200),
            ({"shipment": {"awb": "AWB2"}}, 200),
            (None, 200),
            ([], 200),
        ):
            with self.subTest(data=data, status=status):
                self.api.open.return_value = reply(data, status)
                with self.assertRaises(tms.Failure):
                    self.api.write("AWB1", "opt-out", {}, "op")
        self.assertFalse(self.sleeps)
        self.api.open.return_value = reply(None, 204)
        self.api.write("AWB1", "opt-out", {}, "op")

    def test_non_retryable_errors_and_invalid_operation(self):
        with self.assertRaises(tms.Failure):
            self.api.write("AWB1", "opt-out", {}, "")
        self.api.open.assert_not_called()
        stream = io.BytesIO(b"")
        self.api.open.side_effect = urllib.error.HTTPError(
            "", 403, "denied", {}, stream
        )
        with self.assertRaises(tms.Failure):
            self.api.write("AWB1", "opt-out", {}, "op")
        self.assertTrue(stream.closed)
        self.assertEqual(self.api.open.call_count, 1)
        self.assertFalse(self.sleeps)

    def test_retry_after_http_date_and_exhaustion(self):
        self.api.open.side_effect = [
            urllib.error.HTTPError(
                "", 429, "busy", {"Retry-After": "Thu, 01 Jan 1970 00:00:10 GMT"}, None
            )
            for _ in range(5)
        ]
        with patch("tms.time.time", return_value=4):
            with self.assertRaises(tms.Failure):
                self.api.request("ndr?status=open")
        self.assertEqual(self.sleeps, [6] * 4)
        self.assertEqual(self.api.open.call_count, 5)

    def test_shared_cooldown_uses_maximum_and_obeys_rolling_budget(self):
        now = [0]

        def advance(delay):
            now[0] += delay

        limit = tms.Limit(lambda: now[0], advance)
        for _ in range(30):
            limit.acquire()
        limit.defer(65, wait=False)
        limit.defer(10, wait=False)
        limit.acquire()
        self.assertEqual(now[0], 65)
        self.assertEqual(len(limit.times), 1)

    def test_nested_pages_stop_on_first_matching_awb(self):
        self.api.open.side_effect = [
            reply({"data": {"items": [], "next_page": "2"}}),
            reply(
                {
                    "data": {
                        "items": [{"awb": "AWB1", "reason_code": "ADDRESS_ISSUE"}],
                        "next_page": 3,
                    }
                }
            ),
        ]
        self.assertEqual([row["awb"] for row in self.api.events("AWB1")], ["AWB1"])
        self.assertEqual(self.api.open.call_count, 2)
        self.api.open.side_effect = None
        self.api.open.return_value = reply(
            {
                "awb": "AWB1",
                "reason_code": "ADDRESS_ISSUE",
                "items": [{"qty": 1}],
                "customer": None,
            }
        )
        row = next(self.api.events("AWB1"))
        self.assertEqual(row["items"], [{"qty": 1}])
        self.assertNotIn("customer", row)

    def test_bad_pages_fail_cleanly(self):
        for result in (
            {"items": [], "next_page": 1},
            {"items": [], "next_page": "later"},
            {"items": [], "next_page": True},
            {"items": [None]},
            {"items": [{"awb": "bad"}]},
            {"items": {}},
            {},
        ):
            self.api.open.return_value = reply(result)
            with self.subTest(result=result), self.assertRaises(tms.Failure):
                list(self.api.events())

    def test_serviceability_unknown_is_distinct_from_out_of_zone(self):
        self.assertFalse(self.api.serviceable("123"))
        self.api.open.assert_not_called()
        self.api.open.side_effect = [
            reply({"serviceable": False}),
            reply({"data": {"is_serviceable": True}}),
            reply({"serviceable": True, "pincode": "110015"}),
            reply({}),
        ]
        self.assertFalse(self.api.serviceable("110016"))
        self.assertTrue(self.api.serviceable("110016"))
        for _ in range(2):
            with self.assertRaises(tms.Failure):
                self.api.serviceable("110016")

    def test_mock_rejects_operation_reused_for_another_target(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        mock = tms.Mock(db, {"110"})
        mock.write("AWB1", "opt-out", {}, "op")
        mock.write("AWB1", "opt-out", {}, "op")
        for awb, path in (("AWB2", "opt-out"), ("AWB1", "rto")):
            with self.assertRaises(tms.Failure):
                mock.write(awb, path, {}, "op")
        self.assertEqual(db.execute("SELECT count(*) FROM writes").fetchone()[0], 1)
