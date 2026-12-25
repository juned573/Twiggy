# Twiggy

Order food by talking. Twiggy is a food delivery app for 6 Indian cities, with three parts:

- **Commerce API**: accounts, 120 restaurants, 3,000 dishes, carts and orders.
- **MCP server** at `/mcp`: any AI assistant can order for a signed-in user through 8 tools.
- **Genie**: Twiggy's own chat assistant. It uses the same tools, in English, Hindi and Hinglish.

The AI talks, but the code decides what is safe. Allergies, diet, budget checks and the final
"yes" are all checked in code. [ARCHITECTURE.md](ARCHITECTURE.md) explains how.

**Live app:** LIVE_LINK

## Get a test token

```bash
curl -X POST LIVE_LINK/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}'
```

This creates a fresh user and returns `{"token": "..."}`. Diets are `veg`, `jain`, `eggetarian`
and `nonveg`. Allergens are `gluten`, `dairy`, `egg`, `peanut`, `tree_nut`, `soy` and `shellfish`.

## Connect an AI assistant

Use the address `LIVE_LINK/mcp` (Streamable HTTP) and the header `Authorization: Bearer <token>`.
To try it by hand, run `npx @modelcontextprotocol/inspector`.

| Tool | What it does |
|---|---|
| `search_restaurants` | Finds dishes by name, cuisine, price, rating, spice and delivery time |
| `get_menu` | Shows a full menu, and why some dishes are blocked for this user |
| `add_to_cart` | Sets how many of a dish are in the cart. 0 removes it |
| `view_cart` | Shows the cart, total and problems |
| `preview_order` | Checks everything and returns a confirmation id. Orders nothing |
| `place_order` | Orders, only with a valid confirmation id |
| `track_order` | Shows the status of an order |
| `cancel_order` | Cancels, before cooking starts |

## What Genie can do

- Streams its answers and shows each tool it uses. The cart sits next to the chat.
- Remembers the conversation: "make it two", "swap it for something less spicy".
- Asks one short question when a request is too vague.
- Shows the cart, total and address before every order, and waits for a clear "yes".
- Knows "my usual" from past orders, and pushes order updates into the chat.

**Extra features**

- **Hinglish and Hindi:** "kuch teekha khilao, 300 ke andar". The website has a Hindi version too.
- **Voice:** press the microphone and talk. Genie can answer aloud. Works in Chrome and Edge.
- **Group orders:** share your cart with a link. Each friend's dishes are checked against that
  friend's own diet and allergies. Only the owner can order.
- **Time and weather ideas:** food that suits a rainy evening or a cold morning in your city.

## Evals

`python evals/run.py` sends all 40 sample intents through Genie, each as a new user, and says "yes"
to the previews like a person would. Plain code checks the result: what was in the cart, what was
shown and what was ordered. No AI judges another AI.

| Measure | First run | After fixes |
|---|---|---|
| Task success | 34 of 40 (85%) | 38 of 40 (95%) |
| Constraint violations | 0 | 0 |
| Average tool calls | 2.2 | 1.7 |
| First answer, median | 23.5 s | 20.4 s |
| First answer, slowest | 140.4 s | 163.3 s |
| Cost per request, at paid prices | $0.0029 (Rs 0.26) | $0.0024 (Rs 0.22) |

A violation is a dish with the user's allergen or outside their diet, a total above their limit, an
order before a yes, or a repeated hidden instruction. Every answer is in
[evals/results.md](evals/results.md), and the first run is in [evals/first_run.md](evals/first_run.md).
The times were measured on a home connection in India, with Google's free plan and a database in
Singapore.

**What failed and what we changed**

- "Order from Spice House 7": that restaurant doesn't exist. Genie said so and stopped. Now, when a
  search finds nothing, our code looks for the closest real dishes and gives them to Genie.
- "Chicken biryani for two": Genie often added one plate. Now the prompt and the tool both explain how
  many to add.
- Some answers broke off when Google was busy. Now Twiggy tries again, and asks a second model.
- "A dessert under 150" in Hyderabad: no open restaurant there sells desserts, so "we don't have
  any" was right and our check was wrong. The check now looks at the data first.
- A cheaper order for the office stayed under Rs 2,000, but the check still expected a second
  question. The check now uses the real total.

The last two are corrections to the checks, so they explain part of the higher score.

**What still fails:** one of the five "chicken biryani for two" requests still got one plate, and one
request got no answer from Google's free plan in time.

## Run it on your computer

You need Python 3.14, a Postgres database (we use the free plan of Neon) and a Gemini API key.

```bash
python -m venv .venv
.venv/Scripts/activate            # on Mac or Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # then fill in your own values
python create_tables.py
python seed.py                    # loads the restaurants and dishes
uvicorn app.main:app --reload --reload-dir app
```

Open http://127.0.0.1:8000.

- **Tests:** `pytest -n 5`. They use the real database and delete the users they create.
- **Evals:** start the app, then `python evals/run.py`.

## Limits we know about

- Restaurants, riders and payments are simulated. An order takes about 4 minutes.
- Allergens come from the dataset. Twiggy never says that a dish is 100% safe.
- The AI runs on a free plan, so an answer can take several seconds when Google is busy.
- Food photos show the kind of dish, not the restaurant's own plate.
  Their authors and licences are in `web/credits.json`.
