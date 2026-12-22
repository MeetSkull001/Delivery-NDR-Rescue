"""Conversation regressions beyond the pilot templates, with no network calls."""

import datetime as dt
import unittest
from unittest.mock import Mock

import agent

MONDAY = dt.date(2026, 12, 21)


class Language(unittest.TestCase):
    def setUp(self):
        self.new_case()

    def new_case(self, reason="CUSTOMER_NOT_REACHABLE"):
        self.api = Mock()
        self.api.serviceable.side_effect = lambda pin: pin in {"110016", "110017"}
        self.case = agent.start(
            dict(awb="LOCAL", address={"city": "Delhi"}, reason_code=reason)
        )

    def turn(self, *texts):
        for text in texts:
            agent.receive(self.case, text, self.api, MONDAY)

    def test_multilingual_stop_overrides_pending_or_human(self):
        for text, lang in (
            ("Don't text me again", "en"),
            ("Message bhejna band karo", "hinglish"),
            ("मुझे मैसेज मत भेजो", "hi"),
            ("இனி செய்தி அனுப்ப வேண்டாம்", "ta"),
            ("STOP!", "en"),
        ):
            with self.subTest(text=text):
                self.new_case()
                self.turn("tomorrow morning", "human agent", text)
                self.assertEqual(self.case["lang"], lang)
                self.assertEqual(self.case["status"], "Opted out")
                n = len(self.case["events"])
                self.turn("yes", "STOP")
                self.assertEqual(n, len(self.case["events"]))
                self.assertEqual(self.api.write.call_args.args[1], "opt-out")
                self.api.write.assert_called_once()

    def test_ambiguous_and_negated_turns_cannot_trigger_an_action(self):
        for text in (
            "I don't want to cancel",
            "Please don't send a payment link",
            "रद्द नहीं करना है",
            "पार्सल वापस मत भेजो",
            "cancel mat karna",
            "ஆன்லைன் வேண்டாம்",
            "I can't do tomorrow evening",
            "कल शाम नहीं",
            "kal subah nahi",
            "நாளை காலை வேண்டாம்",
            "Tomorrow or Wednesday morning",
            "Today or tomorrow evening",
            "Can you cancel or reschedule tomorrow morning?",
            "Either UPI or return it",
        ):
            with self.subTest(text=text):
                self.new_case()
                self.turn("tomorrow afternoon", text)
                self.assertIsNone(self.case["pending"])
                self.turn("yes")
                self.api.write.assert_not_called()

    def test_day_and_slot_clarified_independently(self):
        self.turn("Tomorrow morning or evening")
        self.assertIsNone(self.case["pending"])
        self.turn("evening")
        self.assertEqual(self.case["pending"][1]["date"], "2026-12-22")
        self.turn("Wednesday instead", "yes")
        self.api.write.assert_called_once()
        self.assertEqual(self.api.write.call_args.args[2]["date"], "2026-12-23")
        self.assertEqual(self.api.write.call_args.args[2]["slot"], "evening")

    def test_local_weekdays_and_confirmations(self):
        for request, confirmation, day, slot in (
            ("बुधवार को शाम में", "ठीक है", "2026-12-23", "evening"),
            ("செவ்வாய்க்கிழமை காலை", "ஆம்", "2026-12-22", "morning"),
            ("parson dopahar", "haan ji", "2026-12-23", "afternoon"),
            ("in 3 days in the morning", "yes please", "2026-12-24", "morning"),
        ):
            with self.subTest(request=request):
                self.new_case()
                self.turn(request, confirmation)
                self.api.write.assert_called_once()
                body = self.api.write.call_args.args[2]
                self.assertEqual((body["date"], body["slot"]), (day, slot))

    def test_pin_checked_once_per_distinct_correction(self):
        self.new_case("ADDRESS_ISSUE")
        self.turn("PIN 110 016", "Flat 4, Palm Road", "landmark: School")
        self.api.serviceable.assert_called_once_with("110016")
        self.turn("landmark is Green School", "PIN ११००१७", "हाँ")
        self.assertEqual(self.api.serviceable.call_count, 2)
        self.api.write.assert_called_once()
        self.assertEqual(
            self.api.write.call_args.args[2],
            dict(
                line1="Flat 4, Palm Road",
                landmark="Green School",
                city="Delhi",
                pincode="110017",
            ),
        )

    def test_ambiguous_pin_and_number_only_replies(self):
        self.new_case("ADDRESS_ISSUE")
        self.turn("Flat 4, Park Road, near Library, PIN 110016 or 110017", "yes")
        self.api.serviceable.assert_not_called()
        self.api.write.assert_not_called()
        self.turn("110016", "yes")
        self.api.write.assert_called_once()
        self.assertEqual(self.api.write.call_args.args[2]["landmark"], "Library")
        self.new_case("ADDRESS_ISSUE")
        self.turn("42", "Pine Street", "near Library", "110016", "Yes")
        self.api.write.assert_called_once()
        self.assertEqual(self.api.write.call_args.args[2]["line1"], "42, Pine Street")

    def test_switching_intent_cannot_reuse_stale_slot(self):
        self.turn("tomorrow morning", "send me a UPI link", "evening", "yes")
        self.api.write.assert_not_called()

    def test_correction_cannot_confirm_previous_action(self):
        self.turn("Cancel my order", "Yes, but deliver tomorrow evening instead")
        self.api.write.assert_not_called()
        self.assertEqual(self.case["pending"][0], "reattempt")
        self.turn("yes")
        self.assertEqual(self.api.write.call_args.args[1], "reattempt")
