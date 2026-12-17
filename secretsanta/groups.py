"""Core Secret Santa group logic.

Pure functions over plain dictionaries, so tests need no network and no
agent shell. Secrecy rule: group views list names and counts only.
Assignments are visible to exactly one giver through my_assignment,
and to everyone only after reveal. Anonymous relay messages never
carry names. Wishlist links are shown only to the giver.
"""

from __future__ import annotations

import random
import re
import secrets
from datetime import date

FREE_LIMIT = 8
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6
MAX_NAME = 60
MAX_BUDGET = 40
MAX_WISHLIST = 500
MAX_DISLIKES = 200
MAX_MESSAGE = 500
MAX_QUESTIONS = 5

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3,
    "march": 3, "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9,
    "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11,
    "november": 11, "dec": 12, "december": 12,
}


class SantaError(Exception):
    """A plain message the agent can say out loud."""


def new_code(existing):
    for _ in range(200):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if code not in existing:
            return code
    raise SantaError("I could not make a fresh join code. Please try again.")


def _cap(text, limit, label):
    text = (text or "").strip()
    if len(text) > limit:
        raise SantaError(
            "That " + label + " is very long. Keep it under "
            + str(limit) + " characters so your Santa can read it."
        )
    return text


def parse_exchange_date(value, today=None):
    """Accept ISO, 24 Dec 2026, Dec 24, 24/12/2026 and christmas eve.

    Dates without a year mean the next time that day comes round.
    Returns a date, or None when the text is not a date we know.
    """
    today = today or date.today()
    if isinstance(value, date):
        return value
    text = (value or "").strip().lower().strip(".,")
    if not text:
        return None
    if text in ("christmas eve", "xmas eve"):
        return _next_yearly(12, 24, today)
    if text in ("christmas", "christmas day", "xmas", "xmas day"):
        return _next_yearly(12, 25, today)
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    match = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", text)
    if match:
        day, month, year = (int(match.group(i)) for i in (1, 2, 3))
        return _safe_date(year, month, day)
    match = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s+(\d{4}))?", text)
    if match and match.group(2) in MONTHS:
        day = int(match.group(1))
        month = MONTHS[match.group(2)]
        if match.group(3):
            return _safe_date(int(match.group(3)), month, day)
        return _next_yearly(month, day, today)
    match = re.fullmatch(r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", text)
    if match and match.group(1) in MONTHS:
        month = MONTHS[match.group(1)]
        day = int(match.group(2))
        if match.group(3):
            return _safe_date(int(match.group(3)), month, day)
        return _next_yearly(month, day, today)
    return None


def _safe_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _next_yearly(month, day, today):
    candidate = _safe_date(today.year, month, day)
    if candidate is None:
        return None
    if candidate < today:
        candidate = _safe_date(today.year + 1, month, day)
    return candidate


def create_group(store, organiser_id, organiser_name, name, budget,
                 exchange_date, today=None):
    name = _cap(name, MAX_NAME, "group name")
    if not name:
        raise SantaError("Give the group a name, like Office Party or Family Christmas.")
    budget = _cap(budget, MAX_BUDGET, "budget")
    if not budget:
        raise SantaError("Tell me the gift budget, like 25 dollars or 1000 rupees.")
    today = today or date.today()
    parsed = parse_exchange_date(exchange_date, today=today)
    if parsed is None:
        raise SantaError(
            "I could not read that exchange date. Try 2026-12-24 or 24 Dec 2026."
        )
    if parsed < today:
        raise SantaError(
            "That exchange date is in the past. Pick a day still to come, "
            "like 24 Dec."
        )
    existing = {g["code"] for g in store.all_groups()}
    code = new_code(existing)
    group = {
        "code": code,
        "name": name,
        "budget": budget,
        "exchange_date": parsed.isoformat(),
        "organiser_id": organiser_id,
        "organiser_name": (organiser_name or "Organiser").strip(),
        "state": "joining",
        "paid": False,
        "participants": [],
        "exclusions": [],
        "assignments": {},
        "messages": [],
        "revealed": False,
    }
    store.put_group(group)
    return group


def extract_links(text):
    links = re.findall(r"https?://[^\s,)]+", text or "")
    cleaned = []
    for link in links:
        link = link.rstrip(".")
        if link not in cleaned:
            cleaned.append(link)
    return cleaned[:5]


def join_group(store, code, sender_id, name, wishlist="", dislikes=""):
    group = _require_group(store, code)
    name = _cap(name, MAX_NAME, "name")
    wishlist = _cap(wishlist, MAX_WISHLIST, "wishlist")
    dislikes = _cap(dislikes, MAX_DISLIKES, "dislikes list")
    if not name:
        raise SantaError("Tell me your name so your Santa knows who they are shopping for.")
    for person in group["participants"]:
        if person["sender_id"] == sender_id:
            _check_name_free(group, name, sender_id)
            person["name"] = name
            if wishlist:
                person["wishlist"] = wishlist
                person["links"] = extract_links(wishlist + " " + dislikes)
            if dislikes:
                person["dislikes"] = dislikes
            person["confirmed"] = True
            store.put_group(group)
            return group, person, False
    if group["state"] != "joining":
        raise SantaError(
            "Joining is closed for " + group["name"]
            + ". Ask the organiser to reopen it. They say reopen " + group["code"]
        )
    _check_name_free(group, name, sender_id)
    if len(group["participants"]) >= FREE_LIMIT and not group["paid"]:
        raise SantaError(paid_tier_message(group))
    person = {
        "sender_id": sender_id,
        "name": name,
        "wishlist": wishlist,
        "dislikes": dislikes,
        "links": extract_links(wishlist + " " + dislikes),
        "gift_status": "",
        "confirmed": True,
    }
    group["participants"].append(person)
    store.put_group(group)
    return group, person, True


def _check_name_free(group, name, sender_id):
    for person in group["participants"]:
        if person["sender_id"] != sender_id and person["name"].lower() == name.lower():
            raise SantaError(
                "There is already a " + person["name"] + " in " + group["name"]
                + ". Add a last initial so your Santa can tell you apart, "
                "like " + name + " S."
            )


def leave_group(store, code, sender_id):
    group = _require_group(store, code)
    person = _person_or_none(group, sender_id)
    if person is None:
        raise SantaError("You are not in " + group["name"] + ", so there is nothing to leave.")
    if group["state"] != "joining":
        raise SantaError(
            "Assignments are already made for " + group["name"]
            + ". Ask the organiser to reopen joining before anyone leaves, "
            "so nobody is left without a Santa."
        )
    group["participants"] = [
        p for p in group["participants"] if p["sender_id"] != sender_id
    ]
    group["exclusions"] = [
        pair for pair in group["exclusions"] if sender_id not in pair
    ]
    store.put_group(group)
    return group, person


def remove_participant(store, code, sender_id, name):
    group = _require_group(store, code)
    _require_organiser(group, sender_id)
    if group["state"] != "joining":
        raise SantaError(
            "Assignments are already made. Reopen joining first. Say reopen "
            + group["code"] + ", then remove, then close again."
        )
    person = _find_person(group, name)
    group["participants"] = [
        p for p in group["participants"] if p["sender_id"] != person["sender_id"]
    ]
    group["exclusions"] = [
        pair for pair in group["exclusions"] if person["sender_id"] not in pair
    ]
    store.put_group(group)
    return group, person


def reopen_group(store, code, sender_id):
    group = _require_group(store, code)
    _require_organiser(group, sender_id)
    if group["state"] == "joining":
        raise SantaError("Joining is already open for " + group["name"] + ".")
    if group["revealed"]:
        raise SantaError("This group is already revealed. Start a fresh group for the next round.")
    group["state"] = "joining"
    group["assignments"] = {}
    group["messages"] = []
    for person in group["participants"]:
        person["gift_status"] = ""
    store.put_group(group)
    return group


def paid_tier_message(group, payment_link=""):
    lines = [
        group["name"] + " already has " + str(FREE_LIMIT) + " people, which is the free limit.",
        "The paid tier opens the group to everyone and keeps reminders running until the exchange.",
    ]
    if payment_link:
        lines.append("Organiser, upgrade here, then tell me the group is paid. " + payment_link)
    else:
        lines.append("Organiser, ask me about the paid tier to unlock bigger groups.")
    return "\n".join(lines)


def mark_paid(store, code, sender_id):
    group = _require_group(store, code)
    _require_organiser(group, sender_id)
    group["paid"] = True
    store.put_group(group)
    return group


def add_exclusion(store, code, sender_id, giver_name, receiver_name):
    group = _require_group(store, code)
    _require_organiser(group, sender_id)
    if group["state"] != "joining":
        raise SantaError("Assignments are already made, so exclusions are locked.")
    giver = _find_person(group, giver_name)
    receiver = _find_person(group, receiver_name)
    if giver["sender_id"] == receiver["sender_id"]:
        raise SantaError("Nobody can draw themselves anyway, so that exclusion is already covered.")
    pair = [giver["sender_id"], receiver["sender_id"]]
    if pair not in group["exclusions"]:
        group["exclusions"].append(pair)
    store.put_group(group)
    return group


def close_and_assign(store, code, sender_id, rng=None):
    group = _require_group(store, code)
    _require_organiser(group, sender_id)
    if group["state"] != "joining":
        raise SantaError("Joining is already closed for " + group["name"] + ".")
    people = group["participants"]
    if len(people) < 3:
        raise SantaError(
            "Secret Santa needs at least 3 people. Right now there are "
            + str(len(people)) + ". Share the join code and try again."
        )
    assignments = assign(people, group["exclusions"], rng=rng)
    if assignments is None:
        raise SantaError(
            "I could not find a fair assignment with those exclusions. "
            "Remove an exclusion or add more people, then close again."
        )
    group["assignments"] = assignments
    group["state"] = "assigned"
    store.put_group(group)
    return group


def assign(people, exclusions, rng=None):
    """Return giver sender_id to receiver sender_id, or None.

    Everyone gives once, everyone receives once, nobody gets
    themselves, and no excluded pair is used. With four or more
    people it first tries to avoid mutual pairs, where two people
    draw each other, and falls back if that is impossible.
    """
    rng = rng or random.Random()
    ids = [p["sender_id"] for p in people]
    banned = {tuple(pair) for pair in exclusions}
    if len(ids) >= 4:
        result = _assign_search(ids, banned, rng, avoid_mutual=True)
        if result is not None:
            return result
    return _assign_search(ids, banned, rng, avoid_mutual=False)


def _assign_search(ids, banned, rng, avoid_mutual):
    allowed = {
        giver: [r for r in ids if r != giver and (giver, r) not in banned]
        for giver in ids
    }
    if any(not options for options in allowed.values()):
        return None
    order = sorted(ids, key=lambda g: len(allowed[g]))
    result = {}
    used = set()

    def place(index):
        if index == len(order):
            return True
        giver = order[index]
        options = [r for r in allowed[giver] if r not in used]
        if avoid_mutual:
            options = [r for r in options if result.get(r) != giver]
        rng.shuffle(options)
        for receiver in options:
            result[giver] = receiver
            used.add(receiver)
            if place(index + 1):
                return True
            del result[giver]
            used.discard(receiver)
        return False

    return dict(result) if place(0) else None


def my_assignment(store, code, sender_id):
    group = _require_group(store, code)
    if group["state"] == "joining":
        raise SantaError(
            "Assignments are not made yet. The organiser closes joining first, "
            "then I tell each Santa privately."
        )
    receiver_id = group["assignments"].get(sender_id)
    if receiver_id is None:
        raise SantaError("You are not in " + group["name"] + ", so I have no assignment for you.")
    receiver = _person_by_id(group, receiver_id)
    return group, receiver


def ask_receiver(store, code, sender_id, question):
    """Anonymous relay from a giver to their receiver."""
    group = _require_group(store, code)
    question = _cap(question, MAX_MESSAGE, "question")
    if not question:
        raise SantaError("Ask your question in the same message, like this. ask " + group["code"] + " do you like tea or coffee?")
    if group["state"] == "joining":
        raise SantaError("Assignments are not made yet, so there is nobody to ask. Wait for the organiser to close joining.")
    if group["revealed"]:
        raise SantaError("This group is revealed, so you can ask them directly now.")
    receiver_id = group["assignments"].get(sender_id)
    if receiver_id is None:
        raise SantaError("You are not a Santa in " + group["name"] + ", so I cannot relay that.")
    sent = [m for m in group["messages"]
            if m["kind"] == "question" and m["from_id"] == sender_id]
    if len(sent) >= MAX_QUESTIONS:
        raise SantaError("You have asked " + str(MAX_QUESTIONS) + " questions already. Give your person time to answer.")
    message = _add_message(group, "question", sender_id, receiver_id, question)
    store.put_group(group)
    return group, message


def answer_santa(store, code, sender_id, answer):
    """Anonymous relay from a receiver back to their Santa."""
    group = _require_group(store, code)
    answer = _cap(answer, MAX_MESSAGE, "answer")
    if not answer:
        raise SantaError("Put your answer in the same message, like this. answer " + group["code"] + " tea please.")
    giver_id = None
    for giver, receiver in group["assignments"].items():
        if receiver == sender_id:
            giver_id = giver
    if giver_id is None:
        raise SantaError("I cannot relay that. Either assignments are not made yet, or you are not in " + group["name"] + ".")
    pending = [m for m in group["messages"]
               if m["kind"] == "question" and m["to_id"] == sender_id
               and not m.get("answered")]
    if not pending:
        raise SantaError("Your Santa has not asked you anything yet. When they do, I will bring the question to you.")
    for message in pending:
        message["answered"] = True
    reply = _add_message(group, "answer", sender_id, giver_id, answer)
    store.put_group(group)
    return group, reply


def inbox(store, code, sender_id):
    group = _require_group(store, code)
    if _person_or_none(group, sender_id) is None and group["organiser_id"] != sender_id:
        raise SantaError("You are not in " + group["name"] + ", so your inbox here is empty.")
    waiting = [m for m in group["messages"]
               if m["to_id"] == sender_id and not m.get("seen")]
    for message in waiting:
        message["seen"] = True
    if waiting:
        store.put_group(group)
    return group, waiting


def thank_santa(store, code, sender_id, note):
    group = _require_group(store, code)
    note = _cap(note, MAX_MESSAGE, "thank you note")
    if not note:
        raise SantaError("Write the note in the same message, like this. thanks " + group["code"] + " I loved it.")
    if not group["revealed"]:
        raise SantaError("Thank you notes open after the reveal, so the secret stays safe until then.")
    giver_id = None
    for giver, receiver in group["assignments"].items():
        if receiver == sender_id:
            giver_id = giver
    if giver_id is None:
        raise SantaError("You are not in " + group["name"] + ", so I have no Santa to thank for you.")
    sent = [m for m in group["messages"]
            if m["kind"] == "thanks" and m["from_id"] == sender_id]
    if len(sent) >= 3:
        raise SantaError("You have sent three thank you notes already. Your Santa knows.")
    message = _add_message(group, "thanks", sender_id, giver_id, note)
    store.put_group(group)
    return group, message


def _add_message(group, kind, from_id, to_id, text):
    message = {
        "id": len(group["messages"]) + 1,
        "kind": kind,
        "from_id": from_id,
        "to_id": to_id,
        "text": text,
        "seen": False,
        "answered": False,
    }
    group["messages"].append(message)
    return message


def set_gift_status(store, code, sender_id, status):
    group = _require_group(store, code)
    if status not in ("bought", "sent"):
        raise SantaError("Tell me bought or sent, like this. bought " + group["code"])
    if group["state"] == "joining":
        raise SantaError("Assignments are not made yet, so there is no gift to mark. Wait for the organiser to close joining.")
    person = _person_or_none(group, sender_id)
    if person is None or sender_id not in group["assignments"]:
        raise SantaError("You are not a Santa in " + group["name"] + ", so I cannot mark that.")
    person["gift_status"] = status
    store.put_group(group)
    return group, person


def gift_counts(group):
    counts = {"bought": 0, "sent": 0, "outstanding": 0}
    for person in group["participants"]:
        status = person.get("gift_status", "")
        if status in counts:
            counts[status] += 1
        else:
            counts["outstanding"] += 1
    return counts


def is_member(group, sender_id):
    return (group["organiser_id"] == sender_id
            or _person_or_none(group, sender_id) is not None)


def groups_for_sender(store, sender_id):
    mine = []
    for group in store.all_groups():
        if group.get("demo"):
            continue
        if is_member(group, sender_id):
            mine.append(group)
    return sorted(mine, key=lambda g: g["exchange_date"])


MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def display_date(iso):
    try:
        parsed = date.fromisoformat(iso)
    except (TypeError, ValueError):
        return iso or ""
    return str(parsed.day) + " " + MONTH_NAMES[parsed.month - 1] + " " + str(parsed.year)


def days_left(group, today=None):
    today = today or date.today()
    return (date.fromisoformat(group["exchange_date"]) - today).days


def group_status(group, today=None):
    """Public view. Names and counts only, never assignments."""
    names = [p["name"] for p in group["participants"]]
    left = days_left(group, today=today)
    if left > 1:
        when = str(left) + " days to the exchange."
    elif left == 1:
        when = "Exchange is tomorrow."
    elif left == 0:
        when = "Exchange is today."
    else:
        when = "Exchange date has passed."
    lines = [
        group["name"] + " (" + group["code"] + ")",
        "Budget is " + group["budget"] + ". Exchange is on " + display_date(group["exchange_date"]) + ". " + when,
        str(len(names)) + " people in" + (", " + ", ".join(names) + "." if names else "."),
    ]
    if group["state"] == "joining":
        waiting = [p["name"] for p in group["participants"] if not p["wishlist"]]
        if waiting:
            lines.append("Still no wishlist from " + ", ".join(waiting) + ".")
        lines.append("Joining is open. Share the code " + group["code"] + " to bring people in.")
    elif group["revealed"]:
        lines.append("Revealed. Everyone can see who had who.")
    else:
        counts = gift_counts(group)
        lines.append(
            "Assignments are made and secret. Gifts sorted so far, "
            + str(counts["bought"] + counts["sent"]) + " of "
            + str(len(names)) + "."
        )
    return "\n".join(lines)


def organiser_summary(group, today=None):
    left = days_left(group, today=today)
    lines = [group_status(group, today=today), ""]
    if group["state"] == "joining":
        if _person_or_none(group, group["organiser_id"]) is None:
            lines.append("You are not in the draw yet. Join with your own code if you want a gift too.")
        if len(group["participants"]) < 3:
            lines.append("You need at least 3 people before you can close joining.")
        lines.append("Reminder you can paste into your group chat.")
        lines.append(
            "Secret Santa time. Join " + group["name"] + " with code " + group["code"]
            + " and tell the agent your wishlist. Budget is " + group["budget"]
            + ", exchange on " + display_date(group["exchange_date"]) + "."
        )
        if len(group["participants"]) >= FREE_LIMIT - 2 and not group["paid"]:
            lines.append(
                "You are close to the free limit of " + str(FREE_LIMIT)
                + " people. Bigger groups use the paid tier, and the agent "
                "explains it in chat before anyone is blocked."
            )
    elif not group["revealed"]:
        if left < 0:
            lines.append("The exchange date has passed. Reveal everyone. Say reveal " + group["code"])
        counts = gift_counts(group)
        lines.append(
            "Gift progress, counts only so secrets stay safe. "
            + str(counts["bought"]) + " bought, " + str(counts["sent"])
            + " sent, " + str(counts["outstanding"]) + " still outstanding."
        )
        if left <= 3 and counts["outstanding"]:
            lines.append("The exchange is close. This reminder is worth sending today.")
        else:
            lines.append("Reminder you can paste into your group chat.")
        lines.append(
            "Secret Santa check in for " + group["name"] + ". Exchange is on "
            + display_date(group["exchange_date"]) + ", budget " + group["budget"]
            + ". Ask the agent who you have if you forgot, and mark bought "
            + group["code"] + " once your gift is sorted."
        )
    else:
        lines.append("This group is revealed. Start a fresh group for the next round and bring everyone again.")
    return "\n".join(lines)


def nudge_report(group, today=None):
    """Who still needs a push, plus reminder text the organiser can send."""
    return organiser_summary(group, today=today)


def reveal(store, code, sender_id, today=None, force=False):
    group = _require_group(store, code)
    _require_organiser(group, sender_id)
    if group["state"] == "joining":
        raise SantaError("Nothing to reveal yet. Close joining and make assignments first.")
    today = today or date.today()
    exchange = date.fromisoformat(group["exchange_date"])
    if today < exchange and not force and not group.get("demo"):
        raise SantaError(
            "The exchange is on " + group["exchange_date"]
            + ". Reveal opens after that day begins, so nobody spoils the surprise early."
        )
    group["revealed"] = True
    store.put_group(group)
    return group, reveal_card(group)


def reveal_card(group):
    people = len(group["participants"])
    questions = len([m for m in group["messages"] if m["kind"] == "question"])
    thanks = len([m for m in group["messages"] if m["kind"] == "thanks"])
    counts = gift_counts(group)
    sorted_gifts = counts["bought"] + counts["sent"]
    lines = [
        "The Secret Santa reveal for " + group["name"] + ".",
        str(people) + " people, one budget of " + group["budget"]
        + ", and every secret kept until " + display_date(group["exchange_date"]) + ".",
        "",
    ]
    for giver_id, receiver_id in sorted(
        group["assignments"].items(),
        key=lambda pair: _person_by_id(group, pair[0])["name"].lower(),
    ):
        giver = _person_by_id(group, giver_id)["name"]
        receiver = _person_by_id(group, receiver_id)["name"]
        lines.append(giver + " was Santa for " + receiver + ".")
    lines.append("")
    story = []
    if questions:
        story.append(str(questions) + " anonymous questions asked along the way")
    if sorted_gifts:
        story.append(str(sorted_gifts) + " gifts marked sorted before the day")
    if thanks:
        story.append(str(thanks) + " thank you notes sent after")
    if story:
        lines.append("The story in numbers. " + ", ".join(story) + ".")
    lines.append(
        "Elfie kept every secret. Run your own group with the Secret "
        "Santa Agent in ASI:One. One organiser brings the whole group."
    )
    return "\n".join(lines)


def invite_text(group):
    return (
        "You are invited to Secret Santa with " + group["name"] + ". "
        "Budget " + group["budget"] + ", exchange on " + display_date(group["exchange_date"]) + ". "
        "Open the Secret Santa Agent in ASI:One and say join " + group["code"]
        + " as your name, then tell the agent your wishlist and anything to avoid."
    )


def invite_variants(group):
    """Ready to paste invites for the places groups actually live."""
    when = display_date(group["exchange_date"])
    return {
        "whatsapp": (
            "Secret Santa time. Our group is " + group["name"]
            + ", budget " + group["budget"] + ", exchange on " + when
            + ". Open the Secret Santa Agent in ASI:One and say join "
            + group["code"] + " as your name. It takes under a minute "
            "and nobody sees who has who."
        ),
        "work": (
            "We are running Secret Santa for " + group["name"]
            + " with an agent this year, so nobody has to chase wishlists. "
            "Budget " + group["budget"] + ", exchange on " + when
            + ". Join in ASI:One by saying join " + group["code"]
            + " as your name, then share a wishlist. Assignments stay "
            "secret, even from the organiser."
        ),
        "short": (
            "Join our Secret Santa. Say join " + group["code"]
            + " as your name to the Secret Santa Agent in ASI:One."
        ),
    }


DEMO_PEOPLE = [
    ("Priya", "books and coffee", "candles"),
    ("Rohan", "board games and vinyl music", "socks"),
    ("Meera", "plants and baking", "perfume"),
    ("Kabir", "running and travel", "mugs"),
]

DEMO_ANSWERS = {
    "Priya": "Coffee please, and a book I can finish in a weekend would make my month.",
    "Rohan": "Board games win every time. Two player ones are perfect for us.",
    "Meera": "Anything for the kitchen garden. Herbs are my weakness.",
    "Kabir": "Running gear I will actually use, or anything for the next trip.",
}


def create_demo_group(store, sender_id, today=None):
    """A sample group so anyone feels the full flow in a minute.

    The organiser joins as You, four sample people join with
    wishlists, and assignments are made at once. Demo groups are
    marked, reveal any time, and can be removed with demo end.
    Sample people are fictional and never count as real users.
    """
    today = today or date.today()
    for group in store.all_groups():
        if group.get("demo") and group["organiser_id"] == sender_id:
            store.delete_group(group["code"])
    group = create_group(
        store, sender_id, "Guest", "Demo Office Party", "25 dollars",
        "christmas eve", today=today,
    )
    group["demo"] = True
    store.put_group(group)
    join_group(store, group["code"], sender_id, "Guest",
               "chocolate and a good notebook", "scented candles")
    for name, wishlist, dislikes in DEMO_PEOPLE:
        join_group(store, group["code"], "demo-" + name.lower(),
                   name, wishlist, dislikes)
    group = close_and_assign(store, group["code"], sender_id)
    group["demo"] = True
    store.put_group(group)
    return group


def end_demo_groups(store, sender_id):
    removed = 0
    for group in store.all_groups():
        if group.get("demo") and group["organiser_id"] == sender_id:
            store.delete_group(group["code"])
            removed += 1
    return removed


def demo_answer_for(receiver):
    return DEMO_ANSWERS.get(
        receiver.get("name", ""),
        "Surprise me. Your gift ideas already sound close.",
    )


def _require_group(store, code):
    group = store.get_group(code)
    if group is None:
        raise SantaError("I cannot find a group with code " + (code or "").strip().upper() + ". Check the code and try again.")
    return group


def _require_organiser(group, sender_id):
    if group["organiser_id"] != sender_id:
        raise SantaError("Only the organiser of " + group["name"] + " can do that.")


def _find_person(group, name):
    wanted = (name or "").strip().lower()
    for person in group["participants"]:
        if person["name"].lower() == wanted:
            return person
    first = [p for p in group["participants"]
             if p["name"].lower().split(" ")[0] == wanted]
    if len(first) == 1:
        return first[0]
    raise SantaError("I cannot find " + (name or "").strip() + " in " + group["name"] + " yet.")


def _person_or_none(group, sender_id):
    for person in group["participants"]:
        if person["sender_id"] == sender_id:
            return person
    return None


def _person_by_id(group, sender_id):
    person = _person_or_none(group, sender_id)
    if person is not None:
        return person
    return {"sender_id": sender_id, "name": "Someone", "wishlist": "",
            "dislikes": "", "links": [], "gift_status": ""}


def demo_auto_answer(store, code, question_message):
    """Sample people answer at once, so the demo never stalls."""
    group = _require_group(store, code)
    receiver = _person_by_id(group, question_message["to_id"])
    for message in group["messages"]:
        if message["id"] == question_message["id"]:
            message["answered"] = True
    answer = _add_message(
        group, "answer", question_message["to_id"],
        question_message["from_id"], demo_answer_for(receiver),
    )
    store.put_group(group)
    return group, answer
