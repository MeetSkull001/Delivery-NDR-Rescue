"""Round 2 regression checks. Every transport is in memory or a local SQLite stub."""

import contextlib
import datetime as dt
import io
import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import agent
import evaluate
import server
import tms


def row(n=1, phone="0000000000"):
    return dict(
        awb=f"MOCK{n}",
        ndr_id=f"N{n}",
        brand="Demo Store",
        reason_code="ADDRESS_ISSUE",
        customer=dict(phone=phone, preferred_language="en"),
        address=dict(city="Delhi", pincode="110016"),
    )


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name + "/mock.sqlite"
        for obj in (
            patch.multiple(server, SEED=[row()], REMOTE=False, EVAL=False),
            patch.dict(os.environ, {"DEMO_ACTIVITY": "0"}),
        ):
            obj.start()
            self.addCleanup(obj.stop)
        server.initialize(self.path)
        self.addCleanup(lambda: server.db.close())
        self.cid = server.lookup("MOCK1", "local")

    def turn(self, *texts):
        for text in texts:
            server.act(self.cid, "message", text)

    def reopen(self):
        server.db.close()
        server.initialize(self.path)

    def ledger(self):
        return server.db.execute(
            "select operation,awb,path,body from writes"
        ).fetchall()

    def test_crash_after_acceptance_keeps_exact_booking(self):
        with patch.object(agent, "today", return_value=evaluate.MONDAY), patch.object(
            server, "today", return_value=evaluate.MONDAY
        ):
            self.turn("Tomorrow evening")
            write = server.clients["local"].write

            def crash(*args):
                write(*args)
                raise SystemExit()

            with patch.object(
                server.clients["local"], "write", side_effect=crash
            ), self.assertRaises(SystemExit):
                self.turn("yes")
            original = self.ledger()
            self.assertEqual(len(original), 1)
            self.reopen()
            self.assertEqual(server.cases[self.cid]["status"], "Retry")
            self.assertEqual(server.overview({})["resolved"], 0)
            self.turn("tomorrow morning", "yes")
            server.act(self.cid, "retry", "")
            self.assertEqual(self.ledger(), original)
            self.assertEqual(server.cases[self.cid]["status"], "Resolved")
            self.assertEqual(
                server.cases[self.cid]["business_write"]["body"]["slot"], "evening"
            )
            self.assertEqual(server.overview({})["resolved"], 1)

    def test_expired_uncertain_booking_stays_frozen(self):
        with patch.object(agent, "today", return_value=evaluate.MONDAY), patch.object(
            server.clients["local"], "write", side_effect=tms.Failure
        ):
            self.turn("tomorrow morning", "yes")
        with patch.object(
            server, "today", return_value=evaluate.MONDAY + dt.timedelta(days=2)
        ):
            server.act(self.cid, "retry", "")
        self.turn("tomorrow evening", "yes")
        case = server.cases[self.cid]
        self.assertTrue(case["review"])
        self.assertEqual(case["status"], "Retry")
        self.assertEqual(case["pending"][1]["date"], "2026-12-22")
        self.assertEqual(self.ledger(), [])

    def test_stop_silences_siblings_even_when_write_fails(self):
        other = server.begin(row(2, "+91 00000 00000"))
        server.act(other, "take", "")
        with patch.object(server.clients["local"], "write", side_effect=tms.Failure):
            self.turn("STOP")
        self.assertEqual(server.cases[other]["status"], "Opted out")
        with self.assertRaises(server.Invalid):
            server.act(other, "desk", "slot")
        self.reopen()
        later = server.begin(row(3))
        self.assertFalse(any(e.get("who") for e in server.cases[later]["events"]))
        self.assertNotIn(later, server.reminders)
        self.assertEqual(server.overview({})["contacted"], 2)
        self.assertEqual(server.overview({})["total"], 3)
        self.assertEqual(server.act(later, "message", "Hi"), dict(messages=[]))
        different = server.begin(row(4, "0000000001"))
        self.assertEqual(server.cases[different]["status"], "Waiting")
        server.act(self.cid, "retry", "")
        self.assertEqual([r[2] for r in self.ledger()], ["opt-out"])

    def test_unrelated_tenants_have_distinct_consent_and_hidden_inbox(self):
        self.turn("STOP")
        server.clients["alternate"] = Mock()
        other = server.begin(row(), "alternate")
        self.assertEqual(server.cases[other]["status"], "Waiting")
        data = server.overview({"focus": [other]})
        self.assertEqual(data["total"], 1)
        self.assertNotIn(other, json.dumps(data))
        self.assertNotIn("recipient", data["detail"])

    def test_enrich_partial_poll_and_skip_duplicates(self):
        api = Mock()
        api.request.return_value = {"data": {"shipment": row()}}
        server.clients["alternate"] = api
        event = dict(row(), customer={"name": "Mock"}, address={"city": None})
        cid = server.begin(event, "alternate")
        server.begin(event, "alternate")
        self.assertEqual(server.cases[cid]["city"], "Delhi")
        api.request.assert_called_once_with("shipments/MOCK1")
        with self.assertRaises(tms.Failure):
            server.begin(dict(event, awb="OTHER", ndr_id="OTHER"), "alternate")

    def test_null_preference_needs_no_second_call(self):
        api = Mock()
        event = dict(row(), customer={"preferred_language": None})
        self.assertEqual(tms.enrich(api, event), event)
        api.request.assert_not_called()

    def test_no_private_fields_in_application_logs(self):
        out = io.StringIO()
        with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
            self.turn("Flat 1, Test Street, near City Mall, 110016", "yes")
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("0000000000", json.dumps(server.cases[self.cid]))
        self.assertFalse(
            any("Test Street" in e["label"] for e in server.cases[self.cid]["events"])
        )

    def test_same_awb_history_and_missing_report_id(self):
        newer = server.begin(dict(row(), ndr_id=None))
        self.assertEqual(server.cases[newer]["ndr"], "MOCK1")
        self.assertEqual(
            server.detail(newer, server.cases[newer])["other_reports"][0]["ndr"], "N1"
        )
        with self.assertRaises(tms.Failure):
            server.begin(dict(row(2), ndr_id="N1"))

    def test_desk_proposal_needs_customer_consent(self):
        server.act(self.cid, "take", "")
        server.act(self.cid, "assist", "prepaid")
        self.assertEqual(server.cases[self.cid]["events"][-1]["who"], "Desk")
        self.assertEqual(self.ledger(), [])
        self.turn("yes", "yes")
        self.assertEqual([r[2] for r in self.ledger()], ["payment-mode"])

    def test_slot_collection_after_human_takeover(self):
        server.act(self.cid, "take", "")
        server.act(self.cid, "assist", "reattempt")
        self.assertEqual(server.cases[self.cid]["status"], "Waiting")
        with patch.object(agent, "today", return_value=evaluate.MONDAY):
            self.turn("tomorrow morning")
            self.assertFalse(self.ledger())
            self.turn("yes")
        self.assertEqual(self.ledger()[0][2], "reattempt")

    def test_contact_lag_and_replies(self):
        for i, delay in enumerate((60, 1800, 1900), start=10):
            with patch.object(server.time, "time", return_value=delay):
                server.begin(dict(row(i), attempted_at="1970-01-01T00:00:00Z"))
        self.turn("Hi", "Hi")
        data = server.overview({})
        self.assertEqual(
            (data["measured"], data["on_time"], data["responded"]), (3, 2, 1)
        )

    def test_fallback_has_all_actions_and_languages(self):
        for event in server.fallback():
            case = agent.start(event)
            self.assertEqual(set(agent.policy(case)["languages"]), set(agent.LANGS))
            self.assertEqual(
                set(agent.policy(case)["actions"]), set(agent.PATHS) - {"opt_out"}
            )


class Conversation(unittest.TestCase):
    def setUp(self):
        self.c = agent.start(row())
        self.api = Mock()
        self.api.serviceable.return_value = True

    def turn(self, *texts):
        for text in texts:
            agent.receive(self.c, text, self.api, evaluate.MONDAY)

    def test_incomplete_house_number_requires_street(self):
        self.turn("Flat 42, near Metro, 110016", "yes")
        self.api.write.assert_not_called()
        self.turn("Lake Road", "yes")
        self.assertEqual(
            self.api.write.call_args.args[2]["line1"], "Flat 42, Lake Road"
        )

    def test_address_denial_invalidates_pending(self):
        self.turn("Flat 42, Pond Road, near Metro, 110016", "not this address", "yes")
        self.api.write.assert_not_called()

    def test_unsupported_day_cannot_reuse_stale_date(self):
        self.turn("tomorrow morning", "next week instead, evening", "yes")
        self.api.write.assert_not_called()

    def test_stop_delivery_is_not_stop_messages(self):
        self.turn("stop delivery, cancel")
        self.assertEqual(self.c["pending"][0], "rto")
        self.turn("please STOP!")
        self.assertEqual(self.api.write.call_args.args[1], "opt-out")

    def test_eval_catches_wrong_route_premature_write_and_silence(self):
        sample = dict(
            conversation_id="MOCK",
            language="en",
            city="Delhi",
            brand="Demo Store",
            reason_code="COD_NOT_READY",
            customer_turns=["Pay online", "Yes"],
            gold={"action": "prepaid"},
        )
        result = evaluate.replay(sample, {"110"})
        self.assertTrue(evaluate.outcome_matches(sample, result))
        result.writes[0] = ("MOCK", "address", {"mode": "prepaid"})
        self.assertFalse(evaluate.outcome_matches(sample, result))
        result.early_write = True
        result.turns[-1] = []
        issues = list(evaluate.dialogue_issues(sample, result))
        self.assertIn("premature write", issues)
        self.assertIn("done response", issues)
