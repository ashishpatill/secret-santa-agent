"""Gift suggestions matched to a wishlist and budget.

Rule based ideas by interest category, each with a search phrase the
giver can paste into any shop. No invented product links and no
invented prices, ever. The model layer can sharpen these when a key
exists, under the same rule.
"""

from __future__ import annotations

import re

CATEGORIES = [
    ("books", ["book", "read", "novel", "poetry", "comic", "manga"], [
        ("A much loved paperback in their favourite genre", "best giftable paperback novels"),
        ("A reading light or a set of magnetic bookmarks", "reading light gift"),
        ("A bookshop gift card with a handwritten note", "independent bookshop gift card"),
    ]),
    ("coffee and tea", ["coffee", "tea", "espresso", "matcha", "chai"], [
        ("A small bag of single origin beans or loose leaf tea", "single origin coffee beans gift"),
        ("A handmade mug in a colour they wear often", "handmade ceramic mug"),
        ("A tasting set with four small samples", "coffee tasting gift set"),
    ]),
    ("music", ["music", "vinyl", "guitar", "piano", "concert", "headphone"], [
        ("A vinyl record from an artist they already love", "vinyl records gift"),
        ("Concert or gig tickets for two", "live music tickets near me"),
        ("A sturdy headphone case or cable organiser", "headphone case gift"),
    ]),
    ("fitness", ["run", "gym", "yoga", "fitness", "cycle", "swim", "hike"], [
        ("A quality water bottle that fits a bike cage", "insulated sports water bottle"),
        ("Resistance bands with a carry pouch", "resistance bands set gift"),
        ("A race or class entry they have mentioned", "fun run entry gift"),
    ]),
    ("cooking", ["cook", "bake", "kitchen", "recipe", "foodie", "spice"], [
        ("A regional spice set with recipe cards", "spice gift set with recipes"),
        ("A heavy apron with big pockets", "canvas kitchen apron"),
        ("A baking class or a beautiful cookbook", "best baking cookbook gift"),
    ]),
    ("art and craft", ["art", "draw", "paint", "sketch", "craft", "knit", "photo"], [
        ("A sketchbook with thick paper and two good pens", "sketchbook and fineliner set"),
        ("A small print from a local artist", "local artist prints gift"),
        ("A craft kit they can finish in one weekend", "weekend craft kit adults"),
    ]),
    ("games", ["game", "board game", "puzzle", "chess", "video game", "cards"], [
        ("A two player board game that plays in half an hour", "best two player board games"),
        ("A 1000 piece puzzle with art they would frame", "1000 piece jigsaw puzzle art"),
        ("A beautiful deck of playing cards", "designer playing cards"),
    ]),
    ("plants and home", ["plant", "garden", "home", "candle", "decor"], [
        ("An easy care plant in a pot that matches their room", "easy care houseplant gift"),
        ("A candle in a scent they already burn", "scented candle gift"),
        ("Herb seeds with small terracotta pots", "windowsill herb garden kit"),
    ]),
    ("tech", ["tech", "gadget", "phone", "laptop", "desk", "keyboard"], [
        ("A braided charging cable in a bright colour", "braided fast charge cable"),
        ("A desk organiser that clears cable clutter", "desk cable organiser gift"),
        ("A pocket notebook with a pen loop for ideas", "pocket notebook pen loop"),
    ]),
    ("travel", ["travel", "trip", "flight", "backpack", "adventure"], [
        ("Packing cubes in a colour they will spot fast", "packing cubes travel set"),
        ("A scratch map or travel journal", "travel journal gift"),
        ("A compact power bank for long days out", "compact power bank travel"),
    ]),
    ("sweet treats", ["chocolate", "sweet", "candy", "dessert", "cake"], [
        ("A box of chocolates from a local maker", "artisan chocolates gift box"),
        ("Hot chocolate flakes with marshmallows", "luxury hot chocolate gift"),
        ("A baking mix jar layered by hand", "cookie mix jar gift"),
    ]),
]

GENERIC = [
    ("A small experience you can do together", "experience gifts near me"),
    ("A quality version of something they use every day", "everyday carry gift ideas"),
    ("A handwritten note with a gift card for their favourite shop", "gift card holder handmade"),
]


def _stem(word):
    word = word.lower().strip()
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("sses", "xes", "zes", "ches", "shes")) and len(word) > 5:
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def _words(text):
    return [_stem(w) for w in re.findall(r"[a-z]+", (text or "").lower())]


def _phrase_in(phrase, text_words):
    parts = [_stem(w) for w in phrase.split()]
    if not parts:
        return False
    for i in range(len(text_words) - len(parts) + 1):
        if text_words[i:i + len(parts)] == parts:
            return True
    return False


def match_categories(wishlist):
    words = _words(wishlist)
    matched = []
    for name, keywords, ideas in CATEGORIES:
        if any(_phrase_in(word, words) for word in keywords):
            matched.append((name, ideas))
    return matched


def _disliked(idea, dislike_words):
    idea_words = set(_words(idea))
    return any(word in idea_words for word in dislike_words if len(word) > 2)


def suggest(receiver, budget, limit=3):
    """Return a list of suggestion dicts with idea and search phrase."""
    wishlist = receiver.get("wishlist", "")
    dislike_words = set(_words(receiver.get("dislikes", "")))
    dislike_words.discard("no")
    dislike_words.discard("not")
    dislike_words.discard("avoid")
    picked = []
    seen = set()
    pools = [ideas for _name, ideas in match_categories(wishlist)]
    pools.append(GENERIC)
    for ideas in pools:
        for idea, phrase in ideas:
            if idea in seen or _disliked(idea, dislike_words):
                continue
            seen.add(idea)
            picked.append({"idea": idea, "search": phrase + " under " + budget})
            if len(picked) >= limit:
                return picked
    return picked


def format_suggestions(receiver, budget, suggestions):
    lines = ["Gift ideas for " + receiver["name"] + " within " + budget + "."]
    for item in suggestions:
        lines.append(item["idea"] + ". Search for " + item["search"] + ".")
    if receiver.get("links"):
        lines.append("Links they shared, for your eyes only.")
        for link in receiver["links"]:
            lines.append(link)
    if receiver.get("dislikes"):
        lines.append("Avoid " + receiver["dislikes"] + ".")
    lines.append("Prices change fast, so I give search phrases instead of links I cannot verify.")
    return "\n".join(lines)
