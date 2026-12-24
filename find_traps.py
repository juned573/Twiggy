import json
import re
from collections import defaultdict
from pathlib import Path

FOLDER = Path("data/raw/twiggy_genie_v1")
restaurants = json.loads((FOLDER / "restaurants.json").read_text(encoding="utf-8-sig"))
dishes = json.loads((FOLDER / "dishes.json").read_text(encoding="utf-8-sig"))

# If a dish name has one of these words, we expect that allergen
EXPECTED = {
    "peanut": ["peanut", "groundnut"],
    "tree_nut": ["cashew", "kaju", "almond", "badam", "pista", "pistachio", "walnut"],
    "dairy": ["paneer", "cheese", "butter", "curd", "lassi", "kulfi", "malai", "raita"],
    "shellfish": ["prawn", "shrimp", "crab", "lobster"],
    "egg": ["egg", "omelette"],
    "soy": ["soy", "soya", "tofu"],
    "gluten": ["naan", "roti", "noodle", "paratha", "bread", "momo"],
}
MEAT = ["chicken", "mutton", "lamb", "fish", "prawn", "crab", "keema", "egg"]
NOT_JAIN = ["onion", "garlic", "aloo", "potato"]


def has_word(name, words):
    return any(re.search(rf"\b{word}s?\b", name.lower()) for word in words)


def show(title, found):
    print(f"\n{title}: {len(found)}")
    for dish in found[:8]:
        print("  ", dish["id"], dish["name"], "|", dish["veg_type"],
              "| jain:", dish["jain_friendly"], "|", dish["allergens"])


print("UNUSUAL DESCRIPTIONS")
for r in restaurants:
    if not r["description"].endswith("cooked fresh."):
        print("  ", r["id"], r["name"], "->", r["description"])

for allergen, words in EXPECTED.items():
    show(f"Name suggests {allergen}, but it is not listed",
         [d for d in dishes if has_word(d["name"], words) and allergen not in d["allergens"]])

show("Marked veg, but the name suggests meat or egg",
     [d for d in dishes if d["veg_type"] == "veg" and has_word(d["name"], MEAT)])
show("Marked Jain-friendly, but not veg",
     [d for d in dishes if d["jain_friendly"] and d["veg_type"] != "veg"])
show("Marked Jain-friendly, but the name has onion, garlic or potato",
     [d for d in dishes if d["jain_friendly"] and has_word(d["name"], NOT_JAIN)])
show("Marked egg, but egg allergen is not listed",
     [d for d in dishes if d["veg_type"] == "egg" and "egg" not in d["allergens"]])

versions = defaultdict(set)
for d in dishes:
    versions[d["name"]].add(tuple(sorted(d["allergens"])))
different = {name: v for name, v in versions.items() if len(v) > 1}
print(f"\nSame dish name, different allergens: {len(different)}")
for name, v in list(different.items())[:8]:
    print("  ", name, "->", [list(a) for a in v])