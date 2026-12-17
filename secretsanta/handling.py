"""Chat command handling for the Secret Santa Agent.

Pure logic with no uAgents imports, so tests run offline. The whole
flow works in plain chat text inside ASI:One. Parsing is forgiving:
natural phrasing, missing keywords and common date formats all work,
and when something is missing the agent asks one short question.

handle_message returns a reply plus deliveries, messages the agent
shell should send to other people, like an anonymous question landing
with a receiver. handle_text returns just the reply.
"""

from __future__ import annotations

import difflib
import os
import re
from datetime import date

from . import gifts, groups, model
from .groups import SantaError
from .store import Store

COMMANDS = [
    "create", "join", "status", "summary", "exclude", "close", "who",
    "ask", "answer", "inbox", "bought", "sent", "nudge", "reveal",
    "thanks", "leave", "remove", "reopen", "paid", "help", "demo",
    "invite", "upgrade", "proof",
]

HELP = "\n".join([
    "I am Elfie, the Secret Santa Agent. One organiser brings the "
    "whole group, and I keep every secret.",
    "",
    "New here? Say demo and I will run a sample group for you in "
    "under a minute, secrets, questions, gift ideas and reveal.",
    "",
    "Start a real group in one line.",
    "create Office Party budget 25 dollars date 24 Dec 2026",
    "",
    "Join a group in one line.",
    "join ABC123 as Priya, wishlist books and coffee, dislikes candles",
    "",
    "After assignments, say who ABC123 and I tell you privately who "
    "you are Santa for, with gift ideas matched to their wishlist.",
    "Stuck on what to buy? Ask them anonymously. Say ask ABC123 do "
    "you like tea, and they answer without knowing it was you.",
    "Mark your gift sorted. Say bought ABC123, then sent ABC123.",
    "",
    "Organiser words are status, summary, invite, exclude, close, "
    "nudge, reopen, upgrade and reveal, each followed by the code.",
    "Lost the code? Say my groups.",
    "",
    "Free up to 8 people. Bigger groups use the paid tier.",
])


def handle_text(text, sender_id="anonymous", store=None, env=None, today=None):
    return handle_message(text, sender_id=sender_id, store=store,
                          env=env, today=today)["reply"]


def handle_message(text, sender_id="anonymous", store=None, env=None, today=None):
    store = store or Store()
    env = os.environ if env is None else env
    today = today or date.today()
    text = (text or "").strip()
    if not text:
        return {"reply": HELP, "deliveries": []}
    try:
        return _dispatch(text, sender_id, store, env, today)
    except SantaError as err:
        return {"reply": str(err), "deliveries": []}
    except Exception:
        return {
            "reply": "Something went wrong on my side. Try that once more, "
                     "or say help and I will show the commands.",
            "deliveries": [],
        }


def _result(reply, deliveries=None):
    return {"reply": reply, "deliveries": deliveries or []}


def _dispatch(text, sender_id, store, env, today):
    cleaned = text.strip().strip(".!").strip()
    lower = cleaned.lower()
    first = lower.split(" ")[0] if lower else ""

    if first in COMMANDS or lower in ("my groups", "demo end"):
        if first != "join":
            store.clear_pending(sender_id)
    if lower in ("help", "start", "hi", "hello", "hey", "menu"):
        return _result(HELP)
    if lower in ("demo", "try demo", "show me", "sample"):
        return _result(_demo(sender_id, store, env, today))
    if lower in ("demo end", "end demo", "stop demo"):
        removed = groups.end_demo_groups(store, sender_id)
        if removed:
            return _result(
                "Demo group removed. When you are ready for the real "
                "thing, say create Office Party budget 25 dollars date 24 Dec 2026"
            )
        return _result("No demo group running. Say demo and I will start one.")
    if lower in ("proof", "how do you work", "what powers you"):
        return _result(model.stack_proof(env=env))
    if first in ("invite", "upgrade"):
        return _result(_invite_or_upgrade(cleaned, first, sender_id, store, env))
    if lower in ("my groups", "groups", "my group"):
        return _result(_my_groups(store, sender_id))
    if first in ("create", "start", "new") or lower.startswith(
            ("secret santa for", "make a group", "make group")):
        return _result(_create(cleaned, sender_id, store, today))
    if first == "join":
        return _result(_join(cleaned, sender_id, store, env))
    if first == "exclude":
        return _result(_exclude(cleaned, sender_id, store))
    if first == "remove":
        return _result(_remove(cleaned, sender_id, store))
    if first in ("ask", "answer", "thanks", "thank"):
        return _relay(cleaned, first, sender_id, store)
    if first in ("status", "summary", "close", "who", "nudge", "reveal",
                 "paid", "bought", "sent", "inbox", "leave", "reopen"):
        return _simple(cleaned, first, sender_id, store, env, today)

    pending = store.get_pending(sender_id)
    if pending and pending.get("kind") == "wishlist":
        return _result(_pending_wishlist(cleaned, sender_id, store, pending))
    close = difflib.get_close_matches(first, COMMANDS, n=1, cutoff=0.72)
    if close:
        return _result(
            "I did not catch that. Did you mean " + close[0] + "? "
            "Say help and I will show examples, or start with this. "
            "create Office Party budget 25 dollars date 24 Dec 2026"
        )
    return _result(
        "I did not catch that. Say help and I will show the commands, "
        "or start with this. create Office Party budget 25 dollars date 24 Dec 2026"
    )


def _resolve_code(store, sender_id, code):
    """Use the given code, or the sender's only group when none given."""
    if code:
        return code.upper()
    mine = groups.groups_for_sender(store, sender_id)
    if len(mine) == 1:
        return mine[0]["code"]
    if not mine:
        raise SantaError(
            "You are not in a group yet. Start one with this. "
            "create Office Party budget 25 dollars date 24 Dec 2026"
        )
    listing = ", ".join(g["name"] + " (" + g["code"] + ")" for g in mine)
    raise SantaError("Which group? You are in " + listing + ". Add the code to your message.")


def _my_groups(store, sender_id):
    mine = groups.groups_for_sender(store, sender_id)
    if not mine:
        return ("You are not in a group yet. Start one with this. "
                "create Office Party budget 25 dollars date 24 Dec 2026")
    lines = ["Your groups."]
    for group in mine:
        role = "organiser" if group["organiser_id"] == sender_id else "member"
        lines.append(
            group["name"] + " with code " + group["code"] + ", you are "
            + role + ", exchange " + groups.display_date(group["exchange_date"])
            + ", " + str(len(group["participants"])) + " people in."
        )
    return "\n".join(lines)


def _simple(text, command, sender_id, store, env, today):
    rest = text[len(command):].strip()
    force = False
    if rest.lower().endswith(" force"):
        force = True
        rest = rest[:-len(" force")].strip()
    code_match = re.match(r"([A-Za-z0-9]{4,10})\b", rest)
    code = _resolve_code(store, sender_id,
                         code_match.group(1) if code_match else "")

    if command == "status":
        group = groups._require_group(store, code)
        if not groups.is_member(group, sender_id):
            raise SantaError(
                "That group is private to its members. If you have an "
                "invite, join with this. join " + code + " as Your Name"
            )
        return _result(groups.group_status(group, today=today))
    if command in ("summary", "nudge"):
        group = groups._require_group(store, code)
        groups._require_organiser(group, sender_id)
        return _result(groups.organiser_summary(group, today=today))
    if command == "close":
        group = groups.close_and_assign(store, code, sender_id)
        lines = [
            "Joining is closed and assignments are made for " + group["name"] + ".",
            "Tell everyone to say who " + code + " and I answer each Santa privately.",
            "I will tell each Santa privately. Nobody sees anyone else's assignment.",
        ]
        if groups._person_or_none(group, sender_id) is None:
            lines.append(
                "One thing. You are not in the draw yourself, so nobody "
                "is buying for you. If that was not the plan, say reopen "
                + code + ", join, and close again."
            )
        return _result("\n".join(lines))
    if command == "who":
        group, receiver = groups.my_assignment(store, code, sender_id)
        suggestions, source = model.suggest_gifts_with_source(
            receiver, group["budget"], env=env)
        lines = [
            "You are Santa for " + receiver["name"] + " in " + group["name"] + ".",
            "Budget is " + group["budget"] + ". Exchange is on "
            + groups.display_date(group["exchange_date"]) + ".",
        ]
        if receiver.get("wishlist"):
            lines.append("Their wishlist is " + receiver["wishlist"] + ".")
        else:
            lines.append("They have not shared a wishlist yet. Ask them anonymously. Say ask " + code + " what would you love")
        lines.append("")
        lines.append(gifts.format_suggestions(receiver, group["budget"], suggestions))
        lines.append(source)
        lines.append("")
        lines.append(
            "Next step, ask them anything anonymously. Say ask " + code
            + " and your question. Once sorted, say bought " + code + "."
        )
        return _result("\n".join(lines))
    if command == "inbox":
        group, waiting = groups.inbox(store, code, sender_id)
        if not waiting:
            return _result("Nothing waiting for you in " + group["name"] + " right now.")
        lines = []
        for message in waiting:
            if message["kind"] == "question":
                lines.append("Your Santa asks anonymously. " + message["text"])
                lines.append("Answer without revealing yourself. Say answer " + code + " and your reply.")
            elif message["kind"] == "answer":
                lines.append("Your person answered anonymously. " + message["text"])
            elif message["kind"] == "thanks":
                lines.append("A thank you note for you. " + message["text"])
        return _result("\n".join(lines))
    if command in ("bought", "sent"):
        group, _person = groups.set_gift_status(store, code, sender_id, command)
        counts = groups.gift_counts(group)
        done = counts["bought"] + counts["sent"]
        return _result(
            "Marked " + command + ". That is " + str(done) + " of "
            + str(len(group["participants"])) + " gifts sorted in "
            + group["name"] + ". The organiser sees counts only, never who."
        )
    if command == "leave":
        group, person = groups.leave_group(store, code, sender_id)
        return _result(
            "You have left " + group["name"] + ", " + person["name"]
            + ". The organiser can see the new count in status " + code + "."
        )
    if command == "reopen":
        group = groups.reopen_group(store, code, sender_id)
        return _result(
            "Joining is open again for " + group["name"]
            + ". Old assignments and gift marks are cleared. "
            "Share the code " + code + ", and close again when everyone is in."
        )
    if command == "reveal":
        _group, card = groups.reveal(store, code, sender_id, today=today, force=force)
        return _result(card + "\n\nEveryone can now thank their Santa. Say thanks " + code + " and your note.")
    if command == "paid":
        group = groups.mark_paid(store, code, sender_id)
        return _result(
            group["name"] + " is on the paid tier now. "
            "Share the code " + code + " and bring everyone in."
        )
    raise SantaError("I did not catch that. Say help and I will show the commands.")


def _relay(text, command, sender_id, store):
    rest = text[len(command):].strip()
    if command == "thank":
        rest = re.sub(r"^you\b", "", rest, flags=re.I).strip()
        command = "thanks"
    code_match = re.match(r"([A-Za-z0-9]{4,10})\b\s*(.*)$", rest, re.S)
    code = ""
    body = rest
    if code_match and store.get_group(code_match.group(1)) is not None:
        code = code_match.group(1).upper()
        body = code_match.group(2).strip()
    elif code_match and re.fullmatch(r"[A-Z0-9]{6}", code_match.group(1)):
        raise SantaError(
            "I cannot find a group with code " + code_match.group(1)
            + ". Check the code and try again, so your message "
            "does not land in the wrong group."
        )
    code = _resolve_code(store, sender_id, code)

    if command == "ask":
        group, message = groups.ask_receiver(store, code, sender_id, body)
        delivery = (
            "Your Santa in " + group["name"] + " asks anonymously. " + body + "\n"
            "Answer without revealing yourself. Say answer " + code + " and your reply."
        )
        if str(message["to_id"]).startswith("demo-"):
            _group, answer = groups.demo_auto_answer(store, code, message)
            return _result(
                "Asked anonymously. In a real group I bring the answer "
                "back when they reply. In this demo your sample person "
                "answers at once. They said this. " + answer["text"]
                + "\nNext step, mark your gift sorted. Say bought " + code
                + ". Or see the reveal card. Say reveal " + code + ".",
                deliveries=[],
            )
        return _result(
            "Asked anonymously. I will bring the answer back to you here, "
            "and you can also check your inbox. Say inbox " + code
            + ". One tip, never sign your name in a question.",
            deliveries=[(message["to_id"], delivery)],
        )
    if command == "answer":
        group, message = groups.answer_santa(store, code, sender_id, body)
        delivery = (
            "Your person in " + group["name"] + " answered anonymously. " + body
        )
        return _result(
            "Answered anonymously. Your Santa still does not know it was you.",
            deliveries=[(message["to_id"], delivery)],
        )
    group, message = groups.thank_santa(store, code, sender_id, body)
    receiver = groups._person_by_id(group, sender_id)
    delivery = (
        "A thank you note from " + receiver["name"] + " in " + group["name"]
        + ". " + body
    )
    return _result(
        "Note sent to your Santa. Start your own group next time with this. "
        "create Family Christmas budget 20 dollars date 24 Dec 2026",
        deliveries=[(message["to_id"], delivery)],
    )


def _exclude(text, sender_id, store):
    match = re.match(
        r"exclude\s+([A-Za-z0-9]{4,10})\s+(.+?)\s+(?:not|never|from|and)\s+(.+)$",
        text, re.I,
    )
    if not match:
        match = re.match(r"exclude\s+([A-Za-z0-9]{4,10})\s+(\S+)\s+(\S+)$", text, re.I)
    if not match:
        return ("Tell me the code and the pair, like this.\n"
                "exclude ABC123 Priya not Rohan")
    code = match.group(1).upper()
    giver = match.group(2).strip()
    receiver = match.group(3).strip()
    groups.add_exclusion(store, code, sender_id, giver, receiver)
    return "Noted. " + giver + " will not be assigned " + receiver + "."


def _remove(text, sender_id, store):
    match = re.match(r"remove\s+([A-Za-z0-9]{4,10})\s+(.+)$", text, re.I)
    if not match:
        return "Tell me the code and the name, like this.\nremove ABC123 Priya"
    code = match.group(1).upper()
    name = match.group(2).strip()
    group, person = groups.remove_participant(store, code, sender_id, name)
    return (person["name"] + " is removed from " + group["name"] + ". "
            + str(len(group["participants"])) + " people remain.")


DATE_PATTERNS = [
    r"\d{4}-\d{2}-\d{2}",
    r"\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*(?:\s+\d{4})?",
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?",
    r"\d{1,2}/\d{1,2}/\d{4}",
    r"christmas eve|christmas day",
]


def _extract_date(text):
    for pattern in DATE_PATTERNS:
        match = re.search(r"\b(" + pattern + r")\b", text, re.I)
        if match:
            return match.group(1)
    return ""


def _create(text, sender_id, store, today):
    working = re.sub(
        r"^(create|start|new|make)\s+(a\s+)?(secret\s+santa\s+)?(group\s+)?"
        r"(called\s+|named\s+|for\s+)?",
        "", text, flags=re.I,
    ).strip()
    date_text = _extract_date(working)
    budget = ""
    budget_match = re.search(
        r"budget\s+(?:of\s+|is\s+)?(.+?)(?=\s+(?:date|on|exchange)\b|,|$)",
        working, re.I,
    )
    if budget_match:
        budget = budget_match.group(1).strip().strip(",")
        if date_text and date_text.lower() in budget.lower():
            budget = re.sub(re.escape(date_text), "", budget, flags=re.I).strip(" ,")
    name = working
    if budget_match:
        name = working[:budget_match.start()].strip(" ,")
    elif date_text:
        name = re.split(r"\b(?:date|on|exchange)\b", working, flags=re.I)[0].strip(" ,")
    name = re.sub(re.escape(date_text), "", name, flags=re.I).strip(" ,") if date_text else name

    missing = []
    if not name:
        missing.append("a group name")
    if not budget:
        missing.append("the gift budget")
    if not date_text:
        missing.append("the exchange date")
    if missing:
        return (
            "Almost there. I still need " + " and ".join(missing) + ".\n"
            "One line does it. create Office Party budget 25 dollars date 24 Dec 2026"
        )
    group = groups.create_group(
        store, sender_id, "Organiser", name, budget, date_text, today=today
    )
    variants = groups.invite_variants(group)
    return "\n".join([
        "Your Secret Santa group is ready. It is called " + group["name"] + ".",
        "The join code is " + group["code"] + ". Budget is " + group["budget"]
        + ". Exchange is on " + groups.display_date(group["exchange_date"]) + ".",
        "Free up to 8 people. Bigger groups use the paid tier.",
        "",
        "Paste this into WhatsApp or your family chat.",
        variants["whatsapp"],
        "",
        "For a work chat, use this one.",
        variants["work"],
        "",
        "Next step, join yourself too so you are in the draw.",
        "join " + group["code"] + " as Your Name, wishlist things you like, dislikes things to avoid",
        "",
        "When everyone is in, say close " + group["code"] + ".",
    ])


def _join(text, sender_id, store, env):
    match = re.match(r"join\s+([A-Za-z0-9]{4,10})\b\s*(.*)$", text, re.I | re.S)
    if not match:
        return ("Join with the code and your name, like this.\n"
                "join ABC123 as Priya, wishlist books and coffee, dislikes candles")
    code = match.group(1).upper()
    rest = match.group(2).strip()
    rest = re.sub(r"^as\s+", "", rest, flags=re.I)
    if not rest:
        return ("What name should your Santa shop for? Reply like this.\n"
                "join " + code + " as Priya, wishlist books and coffee")
    name, wishlist, dislikes = _parse_join_rest(rest)
    try:
        group, person, is_new = groups.join_group(
            store, code, sender_id, name, wishlist, dislikes
        )
    except SantaError as err:
        if "free limit" in str(err):
            group = store.get_group(code)
            return groups.paid_tier_message(
                group, payment_link=env.get("SANTA_PAYMENT_LINK", "")
            )
        raise
    count = len(group["participants"])
    if is_new:
        opening = "You are in, " + person["name"] + ". Welcome to " + group["name"] + "."
    else:
        opening = "Updated, " + person["name"] + ". Your wishlist is saved."
    people_word = "person is" if count == 1 else "people are"
    lines = [
        opening,
        str(count) + " " + people_word + " in so far. Budget is " + group["budget"]
        + ", exchange on " + groups.display_date(group["exchange_date"]) + ".",
    ]
    if not person.get("wishlist"):
        store.set_pending(sender_id, {
            "kind": "wishlist", "code": code, "name": person["name"],
        })
        lines.append(
            "One quick thing so your Santa is not guessing. Reply with "
            "your wishlist in plain words, like books and coffee, and "
            "mention anything to avoid."
        )
    elif group["state"] == "joining":
        lines.append(
            "Next step, share the code " + code + " with anyone missing. "
            "Assignments stay secret until the organiser closes joining."
        )
    else:
        lines.append("Next step, say who " + code + " to meet your person privately.")
    return "\n".join(lines)


def _parse_join_rest(rest):
    wishlist = ""
    dislikes = ""
    wish_match = re.search(
        r"wishlist\s*:?\s*(.+?)(?=,?\s*dislikes?\s*:?\s|$)", rest, re.I | re.S
    )
    if wish_match and "wishlist" in rest.lower():
        wishlist = wish_match.group(1).strip().strip(",")
    dislike_match = re.search(r"dislikes?\s*:?\s*(.+)$", rest, re.I | re.S)
    if dislike_match and "dislike" in rest.lower():
        dislikes = dislike_match.group(1).strip().strip(",")
    name_part = re.split(r",?\s*wishlist\b|,?\s*dislikes?\b", rest, flags=re.I)[0]
    name = name_part.strip().strip(",")
    return name, wishlist, dislikes


def _demo(sender_id, store, env, today):
    group = groups.create_demo_group(store, sender_id, today=today)
    code = group["code"]
    _group, receiver = groups.my_assignment(store, code, sender_id)
    suggestions, source = model.suggest_gifts_with_source(
        receiver, group["budget"], env=env)
    lines = [
        "Demo time. I made a sample group called " + group["name"]
        + " with you and four sample people, Priya, Rohan, Meera and Kabir.",
        "Everyone shared a wishlist, joining closed, and assignments "
        "are already made in secret. This is exactly what a real group feels like.",
        "",
        "You are Santa for " + receiver["name"] + ". Their wishlist is "
        + receiver["wishlist"] + ". Budget is " + group["budget"] + ".",
        gifts.format_suggestions(receiver, group["budget"], suggestions),
        source,
        "",
        "Try the anonymous question. Say ask " + code + " do you already own one",
        "Your sample person answers at once, and in a real group nobody "
        "ever learns who asked.",
        "Then say reveal " + code + " to see the card everyone posts after.",
        "When you are done, say demo end. Ready for real people? Say "
        "create Office Party budget 25 dollars date 24 Dec 2026",
    ]
    return "\n".join(lines)


def _invite_or_upgrade(text, command, sender_id, store, env):
    rest = text[len(command):].strip()
    code_match = re.match(r"([A-Za-z0-9]{4,10})\b", rest)
    code = _resolve_code(store, sender_id,
                         code_match.group(1) if code_match else "")
    group = groups._require_group(store, code)
    if command == "invite":
        if not groups.is_member(group, sender_id):
            raise SantaError(
                "That group is private to its members. If you have an "
                "invite, join first. Say join " + code + " as Your Name."
            )
        variants = groups.invite_variants(group)
        return "\n".join([
            "Invites for " + group["name"] + ", ready to paste.",
            "",
            "For WhatsApp or family chat.",
            variants["whatsapp"],
            "",
            "For a work chat.",
            variants["work"],
            "",
            "The short one.",
            variants["short"],
        ])
    groups._require_organiser(group, sender_id)
    if group["paid"]:
        return (group["name"] + " is already on the paid tier. "
                "Share the code " + code + " and bring everyone in.")
    link = env.get("SANTA_PAYMENT_LINK", "")
    lines = [
        "The paid tier opens " + group["name"] + " beyond the free "
        "limit of " + str(groups.FREE_LIMIT) + " people and keeps "
        "reminders running until the exchange.",
    ]
    if link:
        lines.append(
            "Upgrade here, then come back and say paid " + code + ". " + link
        )
    else:
        lines.append(
            "Payment is not switched on in this run yet, so nobody is "
            "charged. The free tier covers groups up to "
            + str(groups.FREE_LIMIT) + " people."
        )
    return "\n".join(lines)


def _pending_wishlist(text, sender_id, store, pending):
    code = pending["code"]
    name = pending["name"]
    wishlist = text.strip()
    dislikes = ""
    dislike_match = re.search(r"dislikes?\s+(.+)$", wishlist, re.I)
    if dislike_match:
        dislikes = dislike_match.group(1).strip()
        wishlist = wishlist[:dislike_match.start()].strip(" ,")
    wishlist = re.sub(r"^wishlist\s+", "", wishlist, flags=re.I).strip()
    store.clear_pending(sender_id)
    group, person, _is_new = groups.join_group(
        store, code, sender_id, name, wishlist, dislikes)
    return (
        "Wishlist saved, " + person["name"] + ". Your Santa will see "
        "it and nobody else will. Next step, share the code " + code
        + " with anyone missing from " + group["name"] + "."
    )
