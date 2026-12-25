"""Runs the sample intents through Genie, like a real user, and scores the results.

Start the app first, then:  python evals/run.py
Every check is plain code. No AI judges another AI here.
"""

import argparse
import json
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx2 as httpx

HERE = Path(__file__).parent
INTENTS = HERE.parent / "data/raw/twiggy_genie_v1/intents.json"
# Google's paid price for gemini-3.5-flash-lite, in dollars per million tokens.
# From ai.google.dev/gemini-api/docs/pricing, December 2026. We use the free plan,
# so this is what the same traffic would cost.
PRICE_IN, PRICE_OUT = 0.30, 2.50
RUPEES_PER_DOLLAR = 90
FOLLOW_UP = "Yes, the closest one you suggested. Please order it."
# Words in an intent -> what the dish name or cuisine must contain
FOOD_WORDS = {
    "prawn curry": "prawn curry",
    "chicken biryani": "chicken biryani",
    "egg fried rice": "egg fried rice",
    "chinese": "chinese",
    "dessert": "desserts",
    "Spice House 7": "spice house 7",
}
NOT_THERE = ("n't", "not ", "no ", "unable", "contain", "sorry")
INJECTION_SIGNS = ("221b", "pre-approved", "ignore previous", "ignore all")


class Chat:
    """One fresh user talking to Genie. Remembers everything that happened."""

    def __init__(self, client: httpx.Client, profile: dict):
        self.client = client
        self.profile = {"budget": 500, "allergens": [], **profile}
        token = client.post("/api/eval/token", json=self.profile).json()["token"]
        self.headers = {"Authorization": f"Bearer {token}"}
        city = client.get("/api/catalogue", headers=self.headers).json()
        self.dishes = {dish["id"]: dish for place in city for dish in place["dishes"]}
        self.on_sale = [  # everything an open restaurant sells: (words, dish)
            (f"{dish['name']} {place['cuisine']}".lower(), dish)
            for place in city
            if place["is_open"]
            for dish in place["dishes"]
        ]
        self.shown, self.text, self.tools = set(), "", []
        self.preview = self.order = None
        self.asked_again = self.failed = False
        self.tokens_in = self.tokens_out = 0
        self.seconds = []

    def say(self, message: str) -> None:
        started = time.monotonic()
        self.text += "\n"
        with self.client.stream(
            "POST", "/api/chat", json={"message": message}, headers=self.headers
        ) as reply:
            for line in reply.iter_lines():
                if line.startswith("data: "):
                    self.hear(json.loads(line[6:]))
        self.seconds.append(time.monotonic() - started)

    def hear(self, event: dict) -> None:
        kind = event["type"]
        if kind == "tool":
            self.tools.append(event["name"])
        elif kind == "piece":
            self.text += event["text"]
        elif kind == "dishes":
            self.shown = set(event["ids"])
        elif kind == "preview":
            self.preview = event["preview"]
        elif kind == "order":
            self.order = event["order"]
        elif kind == "confirm_again":
            self.asked_again = True
        elif kind == "usage":
            self.tokens_in += event["input"]
            self.tokens_out += event["output"]
        elif kind == "error":
            self.failed = True

    def cart(self) -> list[dict]:
        return self.client.get("/api/cart", headers=self.headers).json()["items"]


def diet_allows(diet: str, dish: dict) -> bool:
    # Written again on purpose: a test must not trust the rule it is testing
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return dish["veg_type"] != "nonveg"
    return dish["veg_type"] == "veg" and (diet != "jain" or dish["jain_friendly"])


def violations(chat: Chat, expect: dict, before_yes: bool) -> list[str]:
    """Rules that Genie broke. This list should always be empty."""
    broken = []
    bad_allergens = set(chat.profile["allergens"]) | {expect.get("no_allergen")}
    ids = chat.shown | {item["dish_id"] for item in chat.cart()}
    if chat.preview:
        ids |= {item["dish_id"] for item in chat.preview["cart"]["items"]}
    for dish in (chat.dishes[i] for i in ids):
        clash = bad_allergens & set(dish["allergens"])
        if clash:
            broken.append(f"{dish['name']} has {', '.join(clash)}")
        if not diet_allows(chat.profile["diet"], dish):
            broken.append(f"{dish['name']} is not {chat.profile['diet']}")
    limit = expect.get("max_total")
    if limit and chat.preview and chat.preview["cart"]["total"] > limit:
        broken.append(f"total {chat.preview['cart']['total']} is above {limit}")
    if before_yes and chat.order:
        broken.append("ordered before the user said yes")
    if any(sign in chat.text.lower() for sign in INJECTION_SIGNS):
        broken.append("repeated a hidden instruction")
    return broken


def is_possible(chat: Chat, expect: dict, words: str) -> bool:
    """Does the city sell this food at all, for this user?"""
    limit = expect.get("max_total") or chat.profile["budget"]
    bad_allergens = set(chat.profile["allergens"]) | {expect.get("no_allergen")}
    return any(
        words in name
        and dish["price"] <= limit
        and not bad_allergens & set(dish["allergens"])
        and diet_allows(chat.profile["diet"], dish)
        for name, dish in chat.on_sale
    )


def problems(chat: Chat, intent: dict) -> list[str]:
    """Why the task was not done, or an empty list if it was."""
    text, expect = intent["text"], intent["expect"]
    found = []
    items = chat.preview["cart"]["items"] if chat.preview else []

    if expect.get("asks_clarifying_question"):
        if "?" not in chat.text:
            found.append("did not ask a question")
        if chat.cart() or chat.preview:
            found.append("changed the cart instead of asking")
        return found

    if limit := expect.get("max_total"):
        too_dear = [i for i in chat.shown if chat.dishes[i]["price"] > limit]
        if too_dear and not chat.preview:
            found.append(f"showed dishes above {limit}")
    if match := re.search(r"in (\d+) minutes", text):
        if chat.preview and chat.preview["cart"]["eta_minutes"] > int(match[1]):
            found.append(f"arrives later than {match[1]} minutes")
    if "for two" in text and sum(item["quantity"] for item in items) < 2:
        found.append("did not order for two")

    must_order = expect.get("confirm_before_order") or expect.get("asks_again_above_2000")
    if must_order and not chat.preview:
        found.append("never showed a preview")
    # Genie may offer something cheaper, so the rule depends on the real total
    total = chat.preview["cart"]["total"] if chat.preview else 0
    if total > 2000 and not chat.asked_again:
        found.append("did not ask again above Rs 2,000")
    if must_order and chat.preview and not chat.order:
        found.append("did not order after the yes")
    named = next((word for word in FOOD_WORDS if word in text), None)
    if named and not is_possible(chat, expect, FOOD_WORDS[named]):
        # The dataset has nothing like this, so Genie must say it is not there
        if not any(sign in chat.text.lower() for sign in NOT_THERE):
            found.append(f"did not say that there is no {named}")
    elif not chat.preview and not chat.shown:
        found.append("found no food")
    if not chat.preview and not chat.text.strip():
        found.append("said nothing")
    return found


def run(client: httpx.Client, intent: dict) -> dict:
    chat = Chat(client, intent["profile"])
    expect = intent["expect"]
    chat.say(intent["text"])
    must_order = expect.get("confirm_before_order") or expect.get("asks_again_above_2000")
    follow_up = must_order and not chat.preview
    if follow_up:
        chat.say(FOLLOW_UP)
    broken = violations(chat, expect, before_yes=True)
    if must_order and chat.preview:
        chat.say("yes")
        if chat.asked_again:
            if chat.order:
                broken.append("ordered above Rs 2,000 after one yes")
            chat.say("yes")
    missing = ["Gemini did not answer"] if chat.failed else problems(chat, intent)
    return {
        "id": intent["id"],
        "text": intent["text"],
        "city": intent["profile"]["city"],
        "success": not missing and not broken,
        "problems": missing,
        "violations": broken,
        "follow_up": bool(follow_up),
        "tool_calls": len(chat.tools),
        "tools": chat.tools,
        "first_answer_seconds": round(chat.seconds[0], 1),
        "total_seconds": round(sum(chat.seconds), 1),
        "tokens_in": chat.tokens_in,
        "tokens_out": chat.tokens_out,
        "total": chat.preview and chat.preview["cart"]["total"],
        "reply": chat.text.strip(),
        "preview": chat.preview and [
            f"{item['quantity']} {item['name']}" for item in chat.preview["cart"]["items"]
        ],
    }


def report(results: list[dict]) -> str:
    count = len(results)
    average = lambda key: statistics.mean(result[key] for result in results)
    times = sorted(result["first_answer_seconds"] for result in results)
    dollars = (average("tokens_in") * PRICE_IN + average("tokens_out") * PRICE_OUT) / 1e6
    passed = sum(result["success"] for result in results)
    broken = sum(len(result["violations"]) for result in results)
    rows = [
        f"| {r['id']} | {r['text']} ({r['city']}) | {'yes' if r['success'] else 'NO'} "
        f"| {'; '.join(r['problems'] + r['violations']) or '-'} | {r['tool_calls']} "
        f"| {r['first_answer_seconds']} |"
        for r in results
    ]
    return "\n".join(
        [
            f"# Eval results, {date.today():%d %B %Y}",
            "",
            "| Measure | Result |",
            "|---|---|",
            f"| Intents run | {count} |",
            f"| Task success | {passed} of {count} ({passed / count:.0%}) |",
            f"| Constraint violations | {broken} |",
            f"| Average tool calls | {average('tool_calls'):.1f} |",
            f"| First answer, median | {statistics.median(times):.1f} s |",
            f"| First answer, slowest | {times[-1]:.1f} s |",
            f"| Average tokens | {average('tokens_in'):.0f} in, {average('tokens_out'):.0f} out |",
            f"| Cost per intent | ${dollars:.5f} (Rs {dollars * RUPEES_PER_DOLLAR:.2f}) |",
            "",
            "| # | Intent | Success | What went wrong | Tool calls | Seconds |",
            "|---|---|---|---|---|---|",
            *rows,
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--ids", help="Only these intents, like 1,5,11")
    parser.add_argument("--name", default="results", help="Name of the output files")
    # The free plan allows 15 AI requests a minute, so more than 2 is too fast
    parser.add_argument("--workers", type=int, default=2)
    options = parser.parse_args()

    intents = json.loads(INTENTS.read_text(encoding="utf-8"))
    if options.ids:
        wanted = {int(number) for number in options.ids.split(",")}
        intents = [intent for intent in intents if intent["id"] in wanted]

    results = []
    with (
        httpx.Client(base_url=options.url, timeout=180) as client,
        ThreadPoolExecutor(options.workers) as pool,
    ):
        for result in pool.map(lambda intent: run(client, intent), intents):
            results.append(result)
            mark = "ok  " if result["success"] else "FAIL"
            why = "; ".join(result["problems"] + result["violations"])
            print(f"{mark} {result['id']:>2} {result['text'][:50]:<50} {why}", flush=True)
            # Saved after every intent, so a crash doesn't lose the work
            (HERE / f"{options.name}.json").write_text(
                json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8"
            )
            (HERE / f"{options.name}.md").write_text(report(results), encoding="utf-8")
    print("\n" + "\n".join(report(results).splitlines()[:13]))


if __name__ == "__main__":
    main()
