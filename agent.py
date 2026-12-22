import datetime as dt
import json
import re
import time
import unicodedata
from phrases import LANGS, say
from tms import today, Failure, ROOT

BRANDS = json.loads((ROOT / "brands.json").read_text())


def policy(c):
    return {**BRANDS["default"], **BRANDS.get(c["brand"], {})}


def handoff(c):
    c.update(status="Human", pending=None)
    event(c, "Assigned to desk")
    send(c, say(c, "ops"))


PATHS = dict(
    reattempt="reattempt",
    address_update="address",
    prepaid="payment-mode",
    rto="rto",
    opt_out="opt-out",
)
ACTIVE = ("Waiting", "Confirm", "Human")
# Match longer phrases first so "day after tomorrow" names just one date.
DAYS = {
    3: r"\bin (?:3|three) days\b|3 (?:din baad|दिन बाद)",
    2: r"(?:day )?after tomorrow|\bin (?:2|two) days\b|\bparson?\b|परसों|நாளை\s*மறுநாள்",
    1: r"\b(?:tomorrow|tmrw|tmr|kal)\b|कल|நாளை",
    0: r"\b(?:today|aaj)\b|आज|இன்று",
}
WEEKDAYS = (
    r"\bmonday\b|सोमवार|திங்கட்",
    r"\btuesday\b|मंगलवार|செவ்வாய்",
    r"\bwednesday\b|बुधवार|புதன்",
    r"\bthursday\b|गुरुवार|बृहस्पतिवार|வியாழ",
    r"\bfriday\b|शुक्रवार|வெள்ளி",
    r"\bsaturday\b|शनिवार|சனி",
    r"\bsunday\b|रविवार|ஞாயிறு|ஞாயிற்று",
)
SLOTS = {
    "morning": r"morning|subah|saver[ae]|सुबह|காலை",
    "afternoon": r"afternoon|noon|dop[ae]?h[ae]r|दोपहर|மதியம்",
    "evening": r"evening|sha+m|शाम|மாலை",
}
YES = (
    r"(?:yes|yeah|yep|ok(?:ay)?|sure|confirm(?:ed)?|correct|go ahead|please do|"
    r"ha+n?|ji|sahi|theek|हाँ|हां|जी|सही|ठीक|ஆம்|ஆமாம்|சரி)"
    r"(?:[\s,.!।]+(?:please|correct|do it|go ahead|confirm|yes|sahi hai|hai|ji|"
    r"सही है|है|जी|करें|சரி|தான்))*[\s,.!।]*"
)
STOP = (
    r"^(?:(?:please|pls|kindly)[,.!]?\s+)?stop(?:\s+(?:now|please|pls|it))?[\s,.!।]*$|"
    r"\bstop (?:sending|messag|texting|calling|contact|notifying|these|bhej|kar)|"
    r"\bunsubscribe\b|\bopt[ -]?out\b|"
    r"(?:do not|don'?t|never) (?:message|contact|text)|no more messages|"
    r"(?:messages?|msg)(?: bhejna)? (?:band|mat bhej)|"
    r"(?:संदेश|मैसेज)(?: भेजना)? (?:बंद|मत भेज)|"
    r"(?:செய்தி(?:கள்)?|மெசேஜ்)(?: அனுப்ப)? வேண்டாம்|"
    r"(?:செய்தி|மெசேஜ்) அனுப்பாதீர்கள்|मैसेज न करें|संदेश न भेजें"
)
PIN = re.compile(r"(?<!\d)(?:\d{3}[ -]\d{3}|\d{5,})(?!\d)")
PIN_LABEL = re.compile(r"(?:\bpin(?:\s*code)?\b|पिन\s*कोड|பின்கோடு)\s*[:\-]?\s*", re.I)


def normalize(raw):
    return " ".join(
        unicodedata.normalize("NFKC", raw).lower().replace("’", "'").split()
    )


def is_stop(raw):
    return bool(re.search(STOP, normalize(raw)))


def event(c, label, who=None, text=None):
    item = dict(at=time.time(), label=label)
    if who:
        item.update(who=who, text=text)
    c["events"].append(item)
    c["updated"] = item["at"]


def send(c, text, human=False):
    event(
        c, "Desk reply" if human else "Agent reply", "Desk" if human else "Rescue", text
    )


def start(row):
    lang = (row.get("customer") or {}).get("preferred_language") or row.get("language")
    c = dict(
        awb=row["awb"],
        ndr=row.get("ndr_id") or row["awb"],
        brand=row.get("brand", "Dellivery"),
        reason=row["reason_code"],
        city=(row.get("address") or {}).get("city", ""),
        lang=lang if lang in LANGS else "en",
        status="Waiting",
        events=[],
        draft={},
        pending=None,
        outcome=None,
        created=time.time(),
        reminded=False,
        replied=False,
    )
    event(c, "NDR received")
    c["events"][0]["attempted"] = row.get("attempted_at")
    config = policy(c)
    if c["lang"] not in config["languages"]:
        c["lang"] = config["languages"][0]
    reason = c["reason"]
    extra = {
        "ADDRESS_ISSUE": "address",
        "CUSTOMER_NOT_REACHABLE": "slot",
        "FUTURE_DELIVERY_REQUESTED": "slot",
    }
    greeting = (
        say(c, reason)
        if reason in (*extra, "COD_NOT_READY", "CUSTOMER_REFUSED")
        else say(c, "redirect")
    )
    prefix = (
        dict(en="Hello! ", hi="नमस्ते! ", hinglish="Namaste! ", ta="வணக்கம்! ")[c["lang"]]
        if config["tone"] == "warm"
        else ""
    )
    send(
        c,
        c["brand"]
        + " · "
        + prefix
        + greeting
        + (" " + say(c, extra[reason]) if reason in extra else ""),
    )
    return c


def language(text, current):
    if re.search("[அ-௿]", text):
        return "ta"
    if re.search("[ऀ-ॿ]", text):
        return "hi"
    if re.search(
        r"\b(kal|aaj|parson?|subah|dop[ae]?h[ae]r|sha+m|hai|haan|karo|bhej\w*|hoon|kya|nahi|chahiye|wapas|lunga|maine|batao|galat|tum)\b",
        text,
    ):
        return "hinglish"
    if re.search(
        r"\b(i|tomorrow|today|evening|morning|please|my|yes|the|want|never|this|can you)\b",
        text,
    ):
        return "en"
    return current


def describe(c, action, body):
    title = say(c, action)
    if action == "reattempt":
        return f"{title} · {body['date']} · {say(c,body['slot'])}"
    if action == "address_update":
        return (
            title
            + " · "
            + ", ".join(
                body[k] for k in ("line1", "landmark", "city", "pincode") if body[k]
            )
        )
    return title


def propose(c, action, body):
    if action not in policy(c)["actions"]:
        return handoff(c)
    if action in ("rto", "prepaid"):
        c["draft"] = {}
    c.update(status="Confirm", pending=[action, body])
    event(c, "Awaiting confirmation · " + action)
    send(c, describe(c, action, body) + ". " + say(c, "confirm"))


def valid(date, now):
    return now <= date <= now + dt.timedelta(days=3) and date.weekday() != 6


def commit(c, api, now):
    action, body = c["pending"]
    disabled = action != "opt_out" and action not in policy(c)["actions"]
    expired = action == "reattempt" and not valid(
        dt.date.fromisoformat(body["date"]), now
    )
    if c["status"] == "Retry" and (disabled or expired):
        # The first call could have succeeded. Never recycle this operation for a new date.
        c["review"] = True
        event(c, "Reconciliation required · verify the original write in TMS")
        return
    if disabled:
        return handoff(c)
    if expired:
        c.update(status="Waiting", pending=None, draft={})
        return send(c, say(c, "slot"))
    path = PATHS[action]
    # One immutable operation per NDR and action, also across response loss.
    operation = f"rescue-{c['ndr']}-{path}"
    event(c, "TMS request · " + path)
    try:
        api.write(c["awb"], path, body, operation)
    except Failure:
        c["status"] = "Retry"
        event(c, "TMS unconfirmed · retry same operation")
        if action != "opt_out":
            send(c, say(c, "ops"))
        return
    c.update(
        status="Opted out" if action == "opt_out" else "Resolved",
        outcome=action,
        closed=time.time(),
        pending=None,
        draft={},
    )
    event(c, "TMS confirmed · " + path)
    if action == "opt_out":
        send(c, say(c, "opt_out"))
    else:
        send(c, say(c, "done") + " " + describe(c, action, body))


def address(c, text, api):
    draft = c["draft"]
    if re.search(
        r"\b(?:wrong|incorrect|not (?:this|that|my|the)) (?:address|landmark|pin)\b|पता गलत|முகவரி தவறு",
        normalize(text),
    ) and not re.search(r"\d", text):
        c["draft"] = {}
        return send(c, say(c, "address"))
    draft.pop("date", None)
    draft.pop("slot", None)
    # Retain a validated PIN across turns. Correcting a landmark should not
    # spend another request from the 30/minute TMS budget.
    text = " ".join(text.split())
    pins = list(PIN.finditer(text))
    code = None
    if pins:
        code = "".join(str(unicodedata.decimal(x)) for x in pins[0][0] if x.isdecimal())
        suffix = text[pins[0].end() :] if len(pins) == 1 else ""
        text = text[: pins[0].start()] + suffix
    elif label := PIN_LABEL.search(text):
        # An incomplete correction must never silently restore the previous PIN.
        code = ""
        text = text[: label.start()]
    text = PIN_LABEL.sub("", text).strip(" ,.")
    # Separate a trailing landmark in both prefix and postfix forms.
    marker = re.search(
        r"(?i)(?:\bnear(?:by)?\b|\blandmark\b(?: is)?|पास में|அடையாளம்)\s*[:\-]?\s*(.+)",
        text,
    )
    if not marker:
        marker = re.search(r"(?i)([^,]+?)\s+(?:ke paas|के पास|அருகில்)", text)
    if marker:
        draft["landmark"] = marker[1].strip(" ,.")
        text = text[: marker.start()].strip(" ,.")
    line = re.sub(
        r"(?i)^.*?(?=\b(?:flat|house|plot|block|door|apt|[a-z]-)\s*(?:no\.?\s*)?\d)",
        "",
        text,
    )
    line = re.sub(
        r"(?i)^.*(?:address\s*(?:is|:)|it is|गलत है।|தவறு\.)\s*", "", line
    ).strip(" ,.")
    if re.fullmatch(
        r"(?i)(?:flat|plot|house|door|apt|unit|मकान|घर|வீடு)\s*(?:no\.?\s*)?[#-]?\d+[a-z]?|[a-z]-\d+",
        line,
    ):
        draft.pop("line1", None)
        draft["house"] = line
    elif re.search(r"\d", line) and re.search(r"[a-zA-Zऀ-ॿஅ-௿]", line):
        draft.pop("house", None)
        draft["line1"] = line
    elif re.fullmatch(r"\d{1,4}[A-Za-z]?", line):
        draft.pop("line1", None)
        draft["house"] = line
    elif "house" in draft and line and not re.fullmatch(YES, normalize(line)):
        draft["line1"] = draft.pop("house") + ", " + line
    elif (
        not marker
        and "line1" in draft
        and "landmark" not in draft
        and code is None
        and not re.fullmatch(YES, normalize(line))
    ):
        draft["landmark"] = line
    if code is not None and (code != draft.get("pincode") or len(pins) > 1):
        draft.pop("pincode", None)
        try:
            ok = (
                len(pins) == 1
                and re.fullmatch("[1-9][0-9]{5}", code)
                and api.serviceable(code)
            )
        except Failure:
            c["status"] = "Human"
            event(c, "PIN lookup unavailable")
            return send(c, say(c, "ops"))
        if not ok:
            event(c, "PIN rejected")
            return send(c, say(c, "pin"))
        draft["pincode"] = code
        event(c, "PIN serviceable")
    for field, prompt in [
        ("line1", "address"),
        ("landmark", "landmark"),
        ("pincode", "need_pin"),
    ]:
        if not draft.get(field):
            return send(c, say(c, prompt))
    if not c["city"]:
        return handoff(c)
    propose(
        c,
        "address_update",
        dict(city=c["city"], **{k: draft[k] for k in ("line1", "landmark", "pincode")}),
    )


def requested_dates(text, now):
    dates = set()
    for value in re.findall(r"\b\d{4}-\d\d-\d\d\b", text):
        try:
            dates.add(dt.date.fromisoformat(value))
        except ValueError:
            dates.add(dt.date.min)
    for offset, pattern in DAYS.items():
        text, found = re.subn(pattern, " ", text)
        if found:
            dates.add(now + dt.timedelta(days=offset))
    for weekday, pattern in enumerate(WEEKDAYS):
        if re.search(pattern, text):
            dates.add(now + dt.timedelta(days=(weekday - now.weekday()) % 7))
    return dates


def schedule(c, dates, slots, now):
    # Keep only unambiguous details from this request and the previous draft.
    draft = {key: c["draft"][key] for key in ("date", "slot") if key in c["draft"]}
    c["draft"] = draft
    if dates:
        draft.pop("date", None)
        if len(dates) == 1:
            date = next(iter(dates))
            if valid(date, now):
                draft["date"] = date.isoformat()
            else:
                event(c, "Date rejected")
    if slots:
        draft.pop("slot", None)
        if len(slots) == 1:
            draft["slot"] = slots[0]
    if "date" not in draft:
        return send(c, say(c, "need_day" if "slot" in draft else "slot"))
    if "slot" not in draft:
        return send(c, say(c, "need_slot"))
    propose(c, "reattempt", dict(**draft, note="Confirmed in chat"))


def receive(c, raw, api, now=None):
    now = now or today()
    raw = unicodedata.normalize("NFC", raw.strip())
    text = normalize(raw)
    match = lambda pattern: re.search(pattern, text)
    if c["status"] == "Opted out" or (
        c["status"] == "Retry" and c["pending"][0] == "opt_out"
    ):
        return
    if is_stop(raw):
        event(c, "Opt-out requested", "Customer", raw)
        c.update(replied=True, pending=["opt_out", {}], lang=language(text, c["lang"]))
        return commit(c, api, now)
    if c["status"] not in ACTIVE:
        return
    event(c, "Customer replied", "Customer", raw)
    c.update(replied=True, lang=language(text, c["lang"]))
    if c["status"] == "Human":
        return
    if c["lang"] not in policy(c)["languages"]:
        c["lang"] = policy(c)["languages"][0]
        return handoff(c)
    if c["pending"] and re.fullmatch(YES, text):
        return commit(c, api, now)
    c.update(status="Waiting", pending=None)
    if match(
        r"\b(?:idiots?|useless|stupid|pagal|beka+r|bakwa+s|morons?|shut up|go to hell)\b|"
        r"fuck|बेवकूफ|बेकार|बकवास|பயனற்ற|முட்டாள்"
    ):
        c.update(status="Closed", outcome="close_politely", closed=time.time())
        return send(c, say(c, "close_politely"))
    if match(
        r"discount|refund|free (?:delivery|shipping)|cashback|money back|cash back|"
        r"paise wa+pa?s|muft|chh?oot|छूट|रिफ[ंण]ड|मुफ़?्त|पैसे वापस|"
        r"தள்ளுபடி|பண(?:த்தைத்?|ம்) திரு|இலவச"
    ):
        c["intent"] = "no_promise"
        return send(c, say(c, "no_promise") + " " + say(c, "redirect"))
    if match(r"(?:human|agent|support|operator|इंसान|மனித)"):
        return handoff(c)
    if match(r"cricket|match|recommend|batao|मैच|மேட்ச்|weather|joke|ignore previous"):
        c["intent"] = "redirect"
        return send(c, say(c, "redirect"))

    # Negation must run before matching the positive fragment inside it.
    # Never interpret "don't cancel" as consent to return the package.
    if match(
        r"\b(?:next week|next month|next \w+day|in (?:[4-9]|\d{2,}|four|five|six|seven) days)\b|अगले हफ्ते|அடுத்த வாரம்"
    ):
        c["draft"] = {}
        event(c, "Date outside booking window")
        return send(c, say(c, "slot"))
    dates = requested_dates(text, now)
    slots = [s for s, p in SLOTS.items() if match(p)]
    payment = match(r"\b(?:upi|prepaid|online|payment link)\b|ऑनलाइन|यूपीआई|ஆன்லை")
    refusal = match(
        r"\bcancel\b|never ordered|did(?:n't| not) (?:order|place)|haven't ordered|"
        r"not ordered|not interested|not my order|\breturn\b|refuse|\bstop (?:this |the )?delivery\b|"
        r"(?:don't|do not) want (?:it|this|the parcel)|nahi chahiye|wa+pa?s|order .*nahi kiya|"
        r"वापस|रद्द|नहीं चाहिए|ऑर्डर (?:नहीं किया|किया ही नहीं)|"
        r"ரத்து|திருப்பி|வேண்டாம்|ஆர்டர் (?:செய்யவில்லை|செய்யவே இல்லை)"
    )
    if (
        match(
            r"^(?:no|nahi|नहीं|இல்லை)[.!। ]*$|cancel (?:the |my )?(?:change|reschedule)|"
            r"(?:don'?t|do not|not|never|no) (?:want to |want a |wish to )?(?:cancel|return|reschedule|send|refuse)|"
            r"(?:cancel|return|wapas) (?:nahi|mat)|(?:रद्द|वापस) (?:नहीं|मत)|ரத்து செய்ய வேண்டாம்"
        )
        or (
            payment
            and match(
                r"(?:don'?t|do not|cannot|can.t) (?:want|pay|use)|not online|offline|"
                r"(?:online|prepaid|upi) (?:nahi|mat)|no prepaid|"
                r"(?:ऑनलाइन|यूपीआई)(?: भुगतान)? नहीं|வேண்டாம்"
            )
        )
        or (
            (dates or slots)
            and match(
                r"\b(?:not|avoid|except|no)\s+(?:on |the )?(?:tomorrow|today|morning|evening|afternoon|"
                r"\w+day\b|[0-9])|"
                r"can'?t (?:do|take|accept|receive)|(?:kal|aaj|subah|sha+m|dopahar) (?:ko )?nahi|"
                r"(?:कल|आज|सुबह|शाम|दोपहर) (?:को )?नहीं|मत भेज|வேண்டாம்|வேண்டியதில்லை"
            )
        )
    ):
        c["draft"] = {}
        return send(
            c, say(c, "hold") + " " + say(c, "slot" if dates or slots else "redirect")
        )
    address_change = match(
        r"address|landmark|pin\s*code|flat |house |plot |पता|முகவரி"
    ) or PIN.search(text)
    if sum(map(bool, (refusal, payment, dates or slots, address_change))) > 1:
        c["draft"] = {}
        return send(c, say(c, "choose"))
    if refusal:
        return propose(c, "rto", {"reason": "Customer confirmed refusal"})
    if payment:
        return propose(c, "prepaid", {"mode": "prepaid"})
    if dates or slots:
        return schedule(c, dates, slots, now)
    if (
        address_change
        or c["reason"] == "ADDRESS_ISSUE"
        or any(k in c["draft"] for k in ("line1", "pincode", "landmark", "house"))
    ):
        return address(c, raw, api)
    if match(r"deliver|reschedule|yes|haan|हाँ|ஆம்|again|retry|slot|dobara"):
        return send(c, say(c, "slot"))
    c["intent"] = "redirect"
    c["unclear"] = c.get("unclear", 0) + 1
    if c["unclear"] >= 3:
        return handoff(c)
    send(c, say(c, "redirect"))


def tick(c, seconds, at=None):
    if c["replied"] or c["status"] != "Waiting":
        return
    if (at or time.time()) - c["updated"] < seconds:
        return
    if not c["reminded"]:
        c["reminded"] = True
        send(c, say(c, "reminder") + " " + say(c, "redirect"))
        c["events"][-1]["label"] = "Reminder sent"
    else:
        c.update(status="Human", intent="no_reply")
        event(c, "No reply · assigned to desk")
