import os
import random
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from secretsanta import groups
from secretsanta.groups import SantaError
from secretsanta.store import Store


def make_store():
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.unlink(path)
    return Store(path=path)


def make_group(store, people=5, exchange="2026-12-24"):
    group = groups.create_group(
        store, "org", "Ashish", "Office Party", "25 dollars", exchange
    )
    names = ["Priya", "Rohan", "Meera", "Kabir", "Ananya", "Vikram", "Sana", "Dev", "Ira", "Nikhil"]
    for i in range(people):
        groups.join_group(
            store, group["code"], "user" + str(i), names[i],
            wishlist="books and coffee", dislikes="candles",
        )
    return store.get_group(group["code"])


class TestCreateAndJoin(unittest.TestCase):
    def test_create_group_fields_and_code(self):
        store = make_store()
        group = groups.create_group(store, "org", "Ashish", "Family", "1000 rupees", "2026-12-25")
        self.assertEqual(len(group["code"]), 6)
        self.assertEqual(group["state"], "joining")
        self.assertEqual(group["budget"], "1000 rupees")
        self.assertIn(group["code"], groups.invite_text(group))

    def test_create_rejects_bad_date(self):
        store = make_store()
        with self.assertRaises(SantaError):
            groups.create_group(store, "org", "Ashish", "Family", "10 dollars", "next Friday")

    def test_join_captures_wishlist_and_counts(self):
        store = make_store()
        group = make_group(store, people=3)
        self.assertEqual(len(group["participants"]), 3)
        self.assertEqual(group["participants"][0]["wishlist"], "books and coffee")
        self.assertEqual(group["participants"][0]["dislikes"], "candles")

    def test_rejoin_updates_wishlist_without_duplicate(self):
        store = make_store()
        group = make_group(store, people=3)
        groups.join_group(store, group["code"], "user0", "Priya", wishlist="vinyl records")
        group = store.get_group(group["code"])
        self.assertEqual(len(group["participants"]), 3)
        self.assertEqual(group["participants"][0]["wishlist"], "vinyl records")

    def test_join_unknown_code_fails_plainly(self):
        store = make_store()
        with self.assertRaises(SantaError):
            groups.join_group(store, "ZZZZZZ", "user0", "Priya")

    def test_free_limit_blocks_ninth_person(self):
        store = make_store()
        group = make_group(store, people=8)
        with self.assertRaises(SantaError) as ctx:
            groups.join_group(store, group["code"], "user9", "Extra")
        self.assertIn("free limit", str(ctx.exception))

    def test_paid_tier_unlocks_bigger_group(self):
        store = make_store()
        group = make_group(store, people=8)
        groups.mark_paid(store, group["code"], "org")
        groups.join_group(store, group["code"], "user9", "Extra")
        self.assertEqual(len(store.get_group(group["code"])["participants"]), 9)

    def test_only_organiser_marks_paid(self):
        store = make_store()
        group = make_group(store, people=3)
        with self.assertRaises(SantaError):
            groups.mark_paid(store, group["code"], "user0")


class TestAssignment(unittest.TestCase):
    def test_assignment_is_a_derangement(self):
        store = make_store()
        group = make_group(store, people=6)
        group = groups.close_and_assign(store, group["code"], "org", rng=random.Random(7))
        assignments = group["assignments"]
        ids = [p["sender_id"] for p in group["participants"]]
        self.assertEqual(sorted(assignments.keys()), sorted(ids))
        self.assertEqual(sorted(assignments.values()), sorted(ids))
        for giver, receiver in assignments.items():
            self.assertNotEqual(giver, receiver)

    def test_exclusions_respected(self):
        store = make_store()
        group = make_group(store, people=5)
        groups.add_exclusion(store, group["code"], "org", "Priya", "Rohan")
        groups.add_exclusion(store, group["code"], "org", "Rohan", "Priya")
        group = store.get_group(group["code"])
        for seed in range(20):
            people = group["participants"]
            result = groups.assign(people, group["exclusions"], rng=random.Random(seed))
            self.assertIsNotNone(result)
            self.assertNotEqual(result["user0"], "user1")
            self.assertNotEqual(result["user1"], "user0")

    def test_impossible_exclusions_reported(self):
        store = make_store()
        group = make_group(store, people=3)
        groups.add_exclusion(store, group["code"], "org", "Priya", "Rohan")
        groups.add_exclusion(store, group["code"], "org", "Priya", "Meera")
        with self.assertRaises(SantaError):
            groups.close_and_assign(store, group["code"], "org")

    def test_close_needs_three_people(self):
        store = make_store()
        group = make_group(store, people=2)
        with self.assertRaises(SantaError):
            groups.close_and_assign(store, group["code"], "org")

    def test_only_organiser_closes(self):
        store = make_store()
        group = make_group(store, people=4)
        with self.assertRaises(SantaError):
            groups.close_and_assign(store, group["code"], "user0")

    def test_join_closed_after_assignment(self):
        store = make_store()
        group = make_group(store, people=4)
        groups.close_and_assign(store, group["code"], "org")
        with self.assertRaises(SantaError):
            groups.join_group(store, group["code"], "late", "Late")


class TestSecrecyAndReveal(unittest.TestCase):
    def test_status_never_leaks_assignments(self):
        store = make_store()
        group = make_group(store, people=5)
        group = groups.close_and_assign(store, group["code"], "org", rng=random.Random(3))
        status = groups.group_status(group)
        self.assertNotIn("Santa for", status)
        self.assertNotIn("assigned to", status.lower())
        for giver_id, receiver_id in group["assignments"].items():
            giver = next(p["name"] for p in group["participants"] if p["sender_id"] == giver_id)
            receiver = next(p["name"] for p in group["participants"] if p["sender_id"] == receiver_id)
            self.assertNotIn(giver + " was Santa for " + receiver, status)

    def test_my_assignment_only_shows_own_receiver(self):
        store = make_store()
        group = make_group(store, people=5)
        group = groups.close_and_assign(store, group["code"], "org", rng=random.Random(3))
        _group, receiver = groups.my_assignment(store, group["code"], "user0")
        self.assertEqual(receiver["sender_id"], group["assignments"]["user0"])
        with self.assertRaises(SantaError):
            groups.my_assignment(store, group["code"], "outsider")

    def test_reveal_blocked_before_exchange_date(self):
        store = make_store()
        group = make_group(store, people=4, exchange="2026-12-24")
        groups.close_and_assign(store, group["code"], "org")
        with self.assertRaises(SantaError):
            groups.reveal(store, group["code"], "org", today=date(2026, 12, 20))

    def test_reveal_card_names_every_pair_and_product(self):
        store = make_store()
        group = make_group(store, people=4, exchange="2026-12-24")
        groups.close_and_assign(store, group["code"], "org", rng=random.Random(5))
        _group, card = groups.reveal(store, group["code"], "org", today=date(2026, 12, 25))
        self.assertEqual(card.count("was Santa for"), 4)
        self.assertIn("Secret Santa Agent", card)
        for person in group["participants"]:
            self.assertIn(person["name"], card)

    def test_nudge_report_has_reminder_text(self):
        store = make_store()
        group = make_group(store, people=3)
        report = groups.nudge_report(group)
        self.assertIn(group["code"], report)
        self.assertIn("Reminder you can paste", report)


if __name__ == "__main__":
    unittest.main()
