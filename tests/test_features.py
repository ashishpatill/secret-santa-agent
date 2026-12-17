import json
import os
import random
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from secretsanta import gifts, groups, model
from secretsanta.groups import SantaError
from secretsanta.handling import handle_message, handle_text
from secretsanta.store import Store

TODAY = date(2026, 12, 16)


def make_store():
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.unlink(path)
    return Store(path=path)


def make_group(store, people=5, exchange="2026-12-24"):
    group = groups.create_group(
        store, "org", "Ashish", "Office Party", "25 dollars", exchange,
        today=TODAY,
    )
    names = ["Priya", "Rohan", "Meera", "Kabir", "Ananya",
             "Vikram", "Sana", "Dev"]
    for i in range(people):
        groups.join_group(
            store, group["code"], "user" + str(i), names[i],
            wishlist="books and coffee", dislikes="candles",
        )
    return store.get_group(group["code"])


class TestCritiqueFixes(unittest.TestCase):
    def test_duplicate_name_rejected_with_guidance(self):
        store = make_store()
        group = make_group(store, people=2)
        with self.assertRaises(SantaError) as ctx:
            groups.join_group(store, group["code"], "other", "priya")
        self.assertIn("last initial", str(ctx.exception))

    def test_past_exchange_date_rejected(self):
        store = make_store()
        with self.assertRaises(SantaError):
            groups.create_group(store, "org", "A", "Party", "10 dollars",
                                "2026-12-01", today=TODAY)

    def test_natural_dates_parse(self):
        self.assertEqual(groups.parse_exchange_date("24 Dec 2026", TODAY),
                         date(2026, 12, 24))
        self.assertEqual(groups.parse_exchange_date("Dec 24", TODAY),
                         date(2026, 12, 24))
        self.assertEqual(groups.parse_exchange_date("christmas eve", TODAY),
                         date(2026, 12, 24))
        self.assertEqual(groups.parse_exchange_date("24/12/2026", TODAY),
                         date(2026, 12, 24))
        self.assertIsNone(groups.parse_exchange_date("next Friday", TODAY))

    def test_wishlist_update_after_close(self):
        store = make_store()
        group = make_group(store, people=4)
        groups.close_and_assign(store, group["code"], "org")
        groups.join_group(store, group["code"], "user0", "Priya",
                          wishlist="vinyl records")
        person = store.get_group(group["code"])["participants"][0]
        self.assertEqual(person["wishlist"], "vinyl records")

    def test_leave_remove_reopen(self):
        store = make_store()
        group = make_group(store, people=4)
        groups.leave_group(store, group["code"], "user3")
        self.assertEqual(len(store.get_group(group["code"])["participants"]), 3)
        groups.remove_participant(store, group["code"], "org", "Meera")
        self.assertEqual(len(store.get_group(group["code"])["participants"]), 2)
        groups.join_group(store, group["code"], "user9", "Ira", wishlist="tea")
        groups.close_and_assign(store, group["code"], "org")
        with self.assertRaises(SantaError):
            groups.leave_group(store, group["code"], "user0")
        group = groups.reopen_group(store, group["code"], "org")
        self.assertEqual(group["state"], "joining")
        self.assertEqual(group["assignments"], {})

    def test_no_mutual_pairs_with_four_or_more(self):
        store = make_store()
        group = make_group(store, people=6)
        for seed in range(30):
            result = groups.assign(group["participants"], [],
                                   rng=random.Random(seed))
            for giver, receiver in result.items():
                self.assertNotEqual(result[receiver], giver)

    def test_dislike_plural_filtered_and_generic_checked(self):
        receiver = {"name": "Meera", "wishlist": "plants and candles",
                    "dislikes": "candles"}
        ideas = gifts.suggest(receiver, "25 dollars")
        for item in ideas:
            self.assertNotIn("candle", item["idea"].lower())

    def test_category_matching_uses_words_not_substrings(self):
        matched = [name for name, _ in gifts.match_categories("party games")]
        self.assertNotIn("art and craft", matched)
        matched = [name for name, _ in gifts.match_categories("team lunch")]
        self.assertNotIn("coffee and tea", matched)

    def test_model_parse_case_insensitive(self):
        text = "Idea: A mug. Search: handmade mug\nIdea: Beans. Search: coffee beans"
        parsed = model.parse_suggestions(text, "25 dollars")
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["search"], "handmade mug")

    def test_store_recovers_from_corruption(self):
        store = make_store()
        group = make_group(store, people=3)
        with open(store.path, "w") as fh:
            fh.write("{corrupt")
        recovered = Store(path=store.path)
        self.assertIsNotNone(recovered.get_group(group["code"]))

    def test_store_two_instances_do_not_lose_updates(self):
        store = make_store()
        group = make_group(store, people=3)
        other = Store(path=store.path)
        groups.join_group(store, group["code"], "user9", "Ira", wishlist="tea")
        groups.join_group(other, group["code"], "user10", "Nikhil",
                          wishlist="games")
        final = Store(path=store.path).get_group(group["code"])
        names = [p["name"] for p in final["participants"]]
        self.assertIn("Ira", names)
        self.assertIn("Nikhil", names)

    def test_length_caps(self):
        store = make_store()
        group = make_group(store, people=1)
        with self.assertRaises(SantaError):
            groups.join_group(store, group["code"], "x", "Priya2",
                              wishlist="a" * 600)


class TestRelayAndStatus(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        self.group = make_group(self.store, people=5)
        groups.close_and_assign(self.store, self.group["code"], "org",
                                rng=random.Random(4))
        self.group = self.store.get_group(self.group["code"])
        self.code = self.group["code"]

    def test_anonymous_ask_answer_round_trip(self):
        giver = "user0"
        receiver = self.group["assignments"][giver]
        result = handle_message("ask " + self.code + " tea or coffee?",
                                sender_id=giver, store=self.store, env={},
                                today=TODAY)
        self.assertIn("anonymously", result["reply"])
        self.assertEqual(len(result["deliveries"]), 1)
        to_id, delivery = result["deliveries"][0]
        self.assertEqual(to_id, receiver)
        self.assertNotIn("Priya", delivery)
        result = handle_message("answer " + self.code + " tea please",
                                sender_id=receiver, store=self.store, env={},
                                today=TODAY)
        self.assertEqual(result["deliveries"][0][0], giver)
        self.assertIn("tea please", result["deliveries"][0][1])

    def test_ask_before_assignment_fails_plainly(self):
        store = make_store()
        group = make_group(store, people=3)
        reply = handle_text("ask " + group["code"] + " hello?",
                            sender_id="user0", store=store, env={},
                            today=TODAY)
        self.assertIn("not made yet", reply)

    def test_question_limit(self):
        giver = "user0"
        for i in range(groups.MAX_QUESTIONS):
            groups.ask_receiver(self.store, self.code, giver, "q" + str(i))
        with self.assertRaises(SantaError):
            groups.ask_receiver(self.store, self.code, giver, "one more")

    def test_gift_status_counts_only_for_organiser(self):
        handle_text("bought " + self.code, sender_id="user0",
                    store=self.store, env={}, today=TODAY)
        handle_text("sent " + self.code, sender_id="user1",
                    store=self.store, env={}, today=TODAY)
        summary = handle_text("summary " + self.code, sender_id="org",
                              store=self.store, env={}, today=TODAY)
        self.assertIn("1 bought", summary)
        self.assertIn("1 sent", summary)
        self.assertIn("3 still outstanding", summary)
        self.assertNotIn("Priya bought", summary)

    def test_wishlist_links_only_for_giver(self):
        store = make_store()
        group = groups.create_group(store, "org", "A", "Party",
                                    "25 dollars", "2026-12-24", today=TODAY)
        code = group["code"]
        handle_text("join " + code + " as Priya, wishlist: this book "
                    "https://example.com/book and coffee",
                    sender_id="u1", store=store, env={}, today=TODAY)
        handle_text("join " + code + " as Rohan, wishlist: games",
                    sender_id="u2", store=store, env={}, today=TODAY)
        handle_text("join " + code + " as Meera, wishlist: plants",
                    sender_id="u3", store=store, env={}, today=TODAY)
        handle_text("close " + code, sender_id="org", store=store,
                    env={}, today=TODAY)
        group = store.get_group(code)
        giver = [g for g, r in group["assignments"].items() if r == "u1"][0]
        reply = handle_text("who " + code, sender_id=giver, store=store,
                            env={}, today=TODAY)
        self.assertIn("https://example.com/book", reply)
        status = handle_text("status " + code, sender_id="u2", store=store,
                             env={}, today=TODAY)
        self.assertNotIn("example.com", status)

    def test_thanks_after_reveal_only(self):
        reply = handle_text("thanks " + self.code + " loved it",
                            sender_id="user0", store=self.store, env={},
                            today=TODAY)
        self.assertIn("after the reveal", reply)
        groups.reveal(self.store, self.code, "org", today=date(2026, 12, 25))
        result = handle_message("thanks " + self.code + " loved it",
                                sender_id="user0", store=self.store, env={},
                                today=date(2026, 12, 25))
        giver = [g for g, r in self.group["assignments"].items()
                 if r == "user0"][0]
        self.assertEqual(result["deliveries"][0][0], giver)


class TestGentleParsing(unittest.TestCase):
    def setUp(self):
        self.store = make_store()

    def test_natural_create(self):
        reply = handle_text(
            "create a secret santa group called Office Party, budget 25 "
            "dollars, exchange on 24 Dec 2026",
            sender_id="org", store=self.store, env={}, today=TODAY)
        self.assertIn("The join code is", reply)
        group = next(iter(self.store.groups.values()))
        self.assertEqual(group["name"], "Office Party")
        self.assertEqual(group["exchange_date"], "2026-12-24")

    def test_create_missing_piece_asks_one_question(self):
        reply = handle_text("create Office Party budget 25 dollars",
                            sender_id="org", store=self.store, env={},
                            today=TODAY)
        self.assertIn("exchange date", reply)

    def test_join_variants(self):
        handle_text("create Party budget 10 dollars date 2026-12-24",
                    sender_id="org", store=self.store, env={}, today=TODAY)
        code = next(iter(self.store.groups))
        reply = handle_text("join " + code + " Priya wishlist books",
                            sender_id="u1", store=self.store, env={},
                            today=TODAY)
        self.assertIn("You are in, Priya", reply)
        reply = handle_text("join " + code, sender_id="u2",
                            store=self.store, env={}, today=TODAY)
        self.assertIn("What name", reply)
        reply = handle_text("join " + code + " as Rohan",
                            sender_id="u2", store=self.store, env={},
                            today=TODAY)
        self.assertIn("Reply with your wishlist", reply)

    def test_code_optional_and_my_groups(self):
        handle_text("create Party budget 10 dollars date 2026-12-24",
                    sender_id="org", store=self.store, env={}, today=TODAY)
        code = next(iter(self.store.groups))
        handle_text("join " + code + " as Priya, wishlist: books",
                    sender_id="u1", store=self.store, env={}, today=TODAY)
        reply = handle_text("status", sender_id="u1", store=self.store,
                            env={}, today=TODAY)
        self.assertIn("Party", reply)
        reply = handle_text("my groups", sender_id="u1", store=self.store,
                            env={}, today=TODAY)
        self.assertIn(code, reply)

    def test_status_private_to_members(self):
        handle_text("create Party budget 10 dollars date 2026-12-24",
                    sender_id="org", store=self.store, env={}, today=TODAY)
        code = next(iter(self.store.groups))
        reply = handle_text("status " + code, sender_id="stranger",
                            store=self.store, env={}, today=TODAY)
        self.assertIn("private", reply)

    def test_typo_suggestion(self):
        reply = handle_text("stauts ABC123", sender_id="u1",
                            store=self.store, env={}, today=TODAY)
        self.assertIn("status", reply)

    def test_exclude_help_syntax_works(self):
        group = make_group(self.store, people=4)
        reply = handle_text("exclude " + group["code"] + " Priya Rohan",
                            sender_id="org", store=self.store, env={},
                            today=TODAY)
        self.assertIn("will not be assigned", reply)


class TestSimulation(unittest.TestCase):
    def test_eight_person_group_with_mistakes(self):
        store = make_store()
        env = {}
        say = lambda text, sender, today=TODAY: handle_message(
            text, sender_id=sender, store=store, env=env, today=today)
        reply = say("create Office Party budget 25 dollars date 24 Dec 2026",
                    "org")["reply"]
        code = next(iter(store.groups))
        people = [
            ("org", "Ashish", "tech and coffee", "socks"),
            ("u1", "Priya", "books and tea", "candles"),
            ("u2", "Rohan", "vinyl music", "mugs"),
            ("u3", "Meera", "plants", "chocolates"),
            ("u4", "Kabir", "board games", "books"),
            ("u5", "Ananya", "baking and spices", "aprons"),
            ("u6", "Vikram", "running and hiking", "bottles"),
            ("u7", "Sana", "sketching and art", "paints"),
        ]
        for sender, name, wish, dislike in people:
            reply = say("join " + code + " as " + name + ", wishlist: "
                        + wish + ", dislikes: " + dislike, sender)["reply"]
            self.assertTrue("people are in" in reply or "person is in" in reply)
        # Mistakes a real group makes.
        reply = say("join " + code + " as Priya, wishlist: other",
                    "u99")["reply"]
        self.assertIn("last initial", reply)
        reply = say("who " + code, "u1")["reply"]
        self.assertIn("not made yet", reply)
        reply = say("close " + code, "u1")["reply"]
        self.assertIn("Only the organiser", reply)
        reply = say("summary " + code, "org")["reply"]
        self.assertIn("8 people", reply.replace("8 people in", "8 people"))
        reply = say("close " + code, "org")["reply"]
        self.assertIn("assignments are made", reply)
        for sender, name, _wish, _dislike in people:
            reply = say("who " + code, sender)["reply"]
            self.assertIn("You are Santa for", reply)
            self.assertNotIn("Santa for " + name + " in", reply)
        result = say("ask " + code + " any colours you hate?", "u1")
        self.assertEqual(len(result["deliveries"]), 1)
        receiver = result["deliveries"][0][0]
        result = say("answer " + code + " no neon please", receiver)
        self.assertEqual(result["deliveries"][0][0], "u1")
        for sender in ("u1", "u2", "u3"):
            say("bought " + code, sender)
        summary = say("summary " + code, "org")["reply"]
        self.assertIn("5 still outstanding", summary)
        reply = say("reveal " + code, "org", today=date(2026, 12, 20))["reply"]
        self.assertIn("Reveal opens after", reply)
        reply = say("reveal " + code, "org", today=date(2026, 12, 25))["reply"]
        self.assertEqual(reply.count("was Santa for"), 8)
        result = say("thanks " + code + " perfect gift", "u1",
                     today=date(2026, 12, 25))
        self.assertEqual(len(result["deliveries"]), 1)


if __name__ == "__main__":
    unittest.main()


class TestRoundTwo(unittest.TestCase):
    def test_links_after_dislikes_still_captured(self):
        store = make_store()
        group = make_group(store, people=1)
        groups.join_group(store, group["code"], "u9", "Ira",
                          wishlist="tea",
                          dislikes="mugs, but this one https://example.com/mug")
        person = store.get_group(group["code"])["participants"][-1]
        self.assertEqual(person["links"], ["https://example.com/mug"])

    def test_thanks_capped(self):
        store = make_store()
        group = make_group(store, people=4)
        groups.close_and_assign(store, group["code"], "org")
        groups.reveal(store, group["code"], "org", today=date(2026, 12, 25))
        for _ in range(3):
            groups.thank_santa(store, group["code"], "user0", "thanks")
        with self.assertRaises(SantaError):
            groups.thank_santa(store, group["code"], "user0", "again")

    def test_summary_nudges_reveal_after_exchange(self):
        store = make_store()
        group = make_group(store, people=4)
        groups.close_and_assign(store, group["code"], "org")
        summary = groups.organiser_summary(
            store.get_group(group["code"]), today=date(2026, 12, 26))
        self.assertIn("Reveal everyone", summary)


class TestRoundFour(unittest.TestCase):
    def test_mistyped_code_never_routes_to_wrong_group(self):
        store = make_store()
        group = make_group(store, people=4)
        groups.close_and_assign(store, group["code"], "org")
        reply = handle_text("ask ZZZZZZ hello?", sender_id="user0",
                            store=store, env={}, today=TODAY)
        self.assertIn("cannot find a group", reply)
        group_after = store.get_group(group["code"])
        self.assertEqual(group_after["messages"], [])
