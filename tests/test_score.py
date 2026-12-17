"""Score pass tests. Demo, proof, invites, upgrade, pending wishlist."""

import io
import json
import os
import re
import tempfile
import unittest

from secretsanta import groups, model
from secretsanta.handling import handle_message, handle_text
from secretsanta.store import Store


def make_store():
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".json")
    tmp.close()
    os.unlink(tmp.name)
    return Store(path=tmp.name)


class TestDemo(unittest.TestCase):
    def test_demo_runs_full_flow_and_ends(self):
        store = make_store()
        reply = handle_text("demo", sender_id="judge", store=store, env={})
        self.assertIn("Demo Office Party", reply)
        self.assertIn("You are Santa for", reply)
        self.assertIn("Gift ideas from my built in gift guide.", reply)
        code = next(iter(store.groups))
        ask = handle_text(
            "ask " + code + " do you already own one",
            sender_id="judge", store=store, env={},
        )
        self.assertIn("answers at once", ask)
        reveal = handle_text("reveal " + code, sender_id="judge",
                             store=store, env={})
        self.assertIn("The Secret Santa reveal", reveal)
        self.assertIn("Elfie kept every secret.", reveal)
        end = handle_text("demo end", sender_id="judge", store=store, env={})
        self.assertIn("Demo group removed.", end)
        self.assertEqual(len(store.groups), 0)

    def test_demo_replaces_previous_demo(self):
        store = make_store()
        handle_text("demo", sender_id="judge", store=store, env={})
        handle_text("demo", sender_id="judge", store=store, env={})
        demos = [g for g in store.all_groups() if g.get("demo")]
        self.assertEqual(len(demos), 1)

    def test_demo_people_never_leak_assignments_in_status(self):
        store = make_store()
        handle_text("demo", sender_id="judge", store=store, env={})
        code = next(iter(store.groups))
        status = handle_text("status " + code, sender_id="judge",
                             store=store, env={})
        self.assertNotIn("was Santa for", status)
        self.assertNotIn("You are Santa for", status)


class TestProofAndSource(unittest.TestCase):
    def test_proof_honest_without_key(self):
        reply = handle_text("proof", sender_id="u", store=make_store(), env={})
        self.assertIn("No model key is connected", reply)
        self.assertIn("Agent Chat Protocol", reply)

    def test_proof_names_nebius_when_configured(self):
        env = {"SANTA_PROVIDER": "nebius", "NEBIUS_API_KEY": "test-key"}
        reply = handle_text("proof", sender_id="u", store=make_store(), env=env)
        self.assertIn("Nebius Token Factory", reply)

    def test_source_line_only_when_model_answered(self):
        receiver = {"name": "Priya", "wishlist": "books", "dislikes": ""}
        payload = json.dumps({
            "choices": [{"message": {"content":
                "IDEA: A poetry collection. SEARCH: poetry book gift"}}]
        }).encode("utf-8")
        log = tempfile.NamedTemporaryFile(delete=False, suffix=".log")
        log.close()
        env = {"SANTA_PROVIDER": "nebius", "NEBIUS_API_KEY": "test-key",
               "SANTA_USAGE_LOG": log.name}
        ideas, source = model.suggest_gifts_with_source(
            receiver, "25 dollars", env=env,
            opener=lambda req: io.BytesIO(payload))
        self.assertIn("Nebius Token Factory", source)
        with open(log.name, encoding="utf-8") as fh:
            entry = json.loads(fh.readline())
        self.assertEqual(entry["provider"], "nebius")
        self.assertTrue(entry["answered"])
        self.assertNotIn("Priya", json.dumps(entry))

    def test_source_line_falls_back_honestly(self):
        receiver = {"name": "Priya", "wishlist": "books", "dislikes": ""}
        _ideas, source = model.suggest_gifts_with_source(
            receiver, "25 dollars", env={})
        self.assertIn("built in gift guide", source)


class TestInviteUpgradePending(unittest.TestCase):
    def _group(self, store):
        reply = handle_text(
            "create Office Party budget 25 dollars date 24 Dec 2026",
            sender_id="org", store=store, env={})
        code = next(iter(store.groups))
        return reply, code

    def test_create_reply_has_invite_variants(self):
        store = make_store()
        reply, _code = self._group(store)
        self.assertIn("Paste this into WhatsApp", reply)
        self.assertIn("For a work chat", reply)
        self.assertIn("under a minute", reply)

    def test_invite_command_member_only(self):
        store = make_store()
        _reply, code = self._group(store)
        mine = handle_text("invite " + code, sender_id="org",
                           store=store, env={})
        self.assertIn("ready to paste", mine)
        stranger = handle_text("invite " + code, sender_id="stranger",
                               store=store, env={})
        self.assertIn("private to its members", stranger)

    def test_upgrade_with_and_without_link(self):
        store = make_store()
        _reply, code = self._group(store)
        no_link = handle_text("upgrade " + code, sender_id="org",
                              store=store, env={})
        self.assertIn("Payment is not switched on", no_link)
        with_link = handle_text(
            "upgrade " + code, sender_id="org", store=store,
            env={"SANTA_PAYMENT_LINK": "https://pay.example.com/santa"})
        self.assertIn("https://pay.example.com/santa", with_link)
        self.assertIn("say paid " + code, with_link)

    def test_pending_wishlist_two_short_messages(self):
        store = make_store()
        _reply, code = self._group(store)
        first = handle_text("join " + code + " as Rohan", sender_id="rohan",
                            store=store, env={})
        self.assertIn("Reply with your wishlist", first)
        second = handle_text("books and coffee, dislikes candles",
                             sender_id="rohan", store=store, env={})
        self.assertIn("Wishlist saved, Rohan.", second)
        group = store.get_group(code)
        person = [p for p in group["participants"] if p["name"] == "Rohan"][0]
        self.assertEqual(person["wishlist"], "books and coffee")
        self.assertEqual(person["dislikes"], "candles")

    def test_reveal_card_has_stats(self):
        store = make_store()
        handle_text("demo", sender_id="judge", store=store, env={})
        code = next(iter(store.groups))
        handle_text("ask " + code + " any hints", sender_id="judge",
                    store=store, env={})
        handle_text("bought " + code, sender_id="judge", store=store, env={})
        card = handle_text("reveal " + code, sender_id="judge",
                           store=store, env={})
        self.assertIn("anonymous questions asked", card)
        self.assertIn("gifts marked sorted", card)


class TestRoundTwoFixes(unittest.TestCase):
    def test_demo_does_not_pollute_my_groups_or_code_free(self):
        store = make_store()
        handle_text("demo", sender_id="judge", store=store, env={})
        mine = handle_text("my groups", sender_id="judge", store=store, env={})
        self.assertIn("not in a group yet", mine)
        handle_text("create Real Party budget 10 dollars date 24 Dec 2026",
                    sender_id="judge", store=store, env={})
        status = handle_text("status", sender_id="judge", store=store, env={})
        self.assertIn("Real Party", status)
        self.assertNotIn("Which group", status)

    def test_demo_question_marked_answered_in_store(self):
        store = make_store()
        handle_text("demo", sender_id="judge", store=store, env={})
        code = next(iter(store.groups))
        handle_text("ask " + code + " any hints", sender_id="judge",
                    store=store, env={})
        group = store.get_group(code)
        questions = [m for m in group["messages"] if m["kind"] == "question"]
        self.assertTrue(questions and questions[0]["answered"])

    def test_command_cancels_pending_wishlist(self):
        store = make_store()
        handle_text("create Party budget 10 dollars date 24 Dec 2026",
                    sender_id="org", store=store, env={})
        code = next(iter(store.groups))
        handle_text("join " + code + " as Rohan", sender_id="rohan",
                    store=store, env={})
        handle_text("help", sender_id="rohan", store=store, env={})
        reply = handle_text("books and coffee", sender_id="rohan",
                            store=store, env={})
        self.assertNotIn("Wishlist saved", reply)


class TestCopyRulesReplies(unittest.TestCase):
    def test_scripted_flow_has_no_ai_formatting(self):
        store = make_store()
        replies = []
        replies.append(handle_text("help", sender_id="org", store=store, env={}))
        replies.append(handle_text("demo", sender_id="org", store=store, env={}))
        code = next(iter(store.groups))
        replies.append(handle_text("ask " + code + " any hints",
                                   sender_id="org", store=store, env={}))
        replies.append(handle_text("reveal " + code, sender_id="org",
                                   store=store, env={}))
        replies.append(handle_text(
            "create Office Party budget 25 dollars date 24 Dec 2026",
            sender_id="org2", store=store, env={}))
        code2 = [c for c in store.groups if c != code][0]
        replies.append(handle_text("join " + code2 + " as Priya",
                                   sender_id="priya", store=store, env={}))
        replies.append(handle_text("books and coffee", sender_id="priya",
                                   store=store, env={}))
        replies.append(handle_text("invite " + code2, sender_id="org2",
                                   store=store, env={}))
        replies.append(handle_text("proof", sender_id="org2",
                                   store=store, env={}))
        for reply in replies:
            cleaned = reply.replace("ASI:One", "ASI One")
            cleaned = re.sub(r"https?://\S+", "", cleaned)
            self.assertNotIn("—", cleaned)
            self.assertNotIn(";", cleaned)
            self.assertNotIn(":", cleaned, reply)


if __name__ == "__main__":
    unittest.main()
