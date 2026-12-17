import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from secretsanta import gifts, model
from secretsanta.handling import handle_text
from secretsanta.store import Store

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def make_store():
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.unlink(path)
    return Store(path=path)


class TestGifts(unittest.TestCase):
    def test_suggestions_match_wishlist_category(self):
        receiver = {"name": "Priya", "wishlist": "books and coffee", "dislikes": "candles"}
        ideas = gifts.suggest(receiver, "25 dollars")
        self.assertEqual(len(ideas), 3)
        text = " ".join(i["idea"] + i["search"] for i in ideas).lower()
        self.assertTrue("book" in text or "coffee" in text or "mug" in text)
        for item in ideas:
            self.assertIn("under 25 dollars", item["search"])
            self.assertNotIn("http", item["idea"] + item["search"])

    def test_suggestions_fallback_for_empty_wishlist(self):
        receiver = {"name": "Sam", "wishlist": "", "dislikes": ""}
        ideas = gifts.suggest(receiver, "10 dollars")
        self.assertEqual(len(ideas), 3)

    def test_model_parse_rejects_links(self):
        text = "\n".join([
            "IDEA: A nice mug. SEARCH: handmade mug",
            "IDEA: Buy at https://example.com now. SEARCH: mug",
            "IDEA: Coffee beans. SEARCH: single origin beans",
        ])
        parsed = model.parse_suggestions(text, "25 dollars")
        self.assertEqual(len(parsed), 2)
        for item in parsed:
            self.assertNotIn("http", item["idea"] + item["search"])

    def test_model_fallback_without_key(self):
        receiver = {"name": "Priya", "wishlist": "vinyl music", "dislikes": ""}
        ideas = model.suggest_gifts(receiver, "25 dollars", env={})
        self.assertEqual(len(ideas), 3)

    def test_model_used_with_fake_transport(self):
        receiver = {"name": "Priya", "wishlist": "books", "dislikes": ""}
        payload = json.dumps({
            "choices": [{"message": {"content":
                "IDEA: A poetry collection. SEARCH: poetry book gift\n"
                "IDEA: A reading light. SEARCH: reading light\n"
                "IDEA: A bookshop card. SEARCH: bookshop gift card"}}]
        }).encode("utf-8")

        def opener(req):
            return io.BytesIO(payload)

        env = {"SANTA_PROVIDER": "nebius", "NEBIUS_API_KEY": "test-key"}
        ideas = model.suggest_gifts(receiver, "25 dollars", env=env, opener=opener)
        self.assertEqual(ideas[0]["idea"], "A poetry collection.")


class TestHandlingFlow(unittest.TestCase):
    def test_full_flow_create_join_close_who_reveal(self):
        store = make_store()
        env = {}
        reply = handle_text(
            "create Office Party budget 25 dollars date 2026-12-24",
            sender_id="org", store=store, env=env,
        )
        self.assertIn("The join code is", reply)
        code = next(iter(store.groups))
        people = [
            ("org", "Ashish", "tech and coffee"),
            ("u1", "Priya", "books"),
            ("u2", "Rohan", "music and vinyl"),
            ("u3", "Meera", "plants and candles"),
        ]
        for sender, name, wish in people:
            reply = handle_text(
                "join " + code + " as " + name + ", wishlist: " + wish + ", dislikes: socks",
                sender_id=sender, store=store, env=env,
            )
            self.assertTrue("people are in" in reply or "person is in" in reply)
        reply = handle_text("status " + code, sender_id="u1", store=store, env=env)
        self.assertIn("4 people", reply.replace("4 people in", "4 people"))
        self.assertNotIn("Santa for", reply)
        reply = handle_text("close " + code, sender_id="org", store=store, env=env)
        self.assertIn("assignments are made", reply)
        reply = handle_text("who " + code, sender_id="u1", store=store, env=env)
        self.assertIn("You are Santa for", reply)
        self.assertIn("Gift ideas for", reply)
        self.assertIn("Search for", reply)
        reply = handle_text(
            "reveal " + code, sender_id="org", store=store, env=env,
            today=date(2026, 12, 20),
        )
        self.assertIn("Reveal opens after", reply)
        reply = handle_text(
            "reveal " + code, sender_id="org", store=store, env=env,
            today=date(2026, 12, 25),
        )
        self.assertIn("was Santa for", reply)
        self.assertIn("Secret Santa Agent", reply)

    def test_help_and_unknown_command(self):
        store = make_store()
        self.assertIn("create Office Party", handle_text("help", store=store, env={}))
        self.assertIn("did not catch", handle_text("banana", store=store, env={}))
        self.assertTrue(handle_text("", store=store, env={}))

    def test_paid_tier_message_with_payment_link(self):
        store = make_store()
        env = {"SANTA_PAYMENT_LINK": "https://pay.example.com/santa"}
        handle_text(
            "create Big Party budget 20 dollars date 2026-12-24",
            sender_id="org", store=store, env=env,
        )
        code = next(iter(store.groups))
        for i in range(8):
            handle_text(
                "join " + code + " as Person" + str(i) + ", wishlist: books",
                sender_id="u" + str(i), store=store, env=env,
            )
        reply = handle_text(
            "join " + code + " as Ninth, wishlist: books",
            sender_id="u9", store=store, env=env,
        )
        self.assertIn("free limit", reply)
        self.assertIn("https://pay.example.com/santa", reply)


class TestCopyRules(unittest.TestCase):
    def test_no_em_dashes_or_semicolons_in_user_facing_text(self):
        checked = []
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".venv", "__pycache__", "tests")]
            if "__pycache__" in base or os.sep + "tests" in base:
                continue
            for name in files:
                if name.endswith((".py", ".html", ".md")):
                    path = os.path.join(base, name)
                    with open(path, encoding="utf-8") as fh:
                        content = fh.read()
                    checked.append(path)
                    self.assertNotIn("—", content, path)
                    if name.endswith(".html"):
                        body = content.split("</style>", 1)[-1]
                        self.assertNotIn(";", body, path)
        self.assertGreaterEqual(len(checked), 6)


if __name__ == "__main__":
    unittest.main()
