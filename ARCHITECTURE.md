# How Twiggy works

```
 Browser (web/)                    AI assistant (Claude, Inspector, ...)
   |  REST + event streams            |  MCP over HTTP, bearer token
   v                                  v
 +-------------------- FastAPI app (one process) --------------------+
 |  shop.py, auth.py, chat.py,        mcp_server.py                  |
 |  group.py, today.py                8 tools                        |
 |        |        \                    |                            |
 |        |         genie.py -----------+   Gemini suggests tool     |
 |        |         (the chat)              calls, our code runs them|
 |        v                             v                            |
 |     catalogue.py   cart.py   orders.py   rules.py                 |
 |     every rule lives here, once                                   |
 +-------------------------------+-----------------------------------+
                                 v
                            Postgres (Neon)
```

The website, the MCP tools and Genie all call the same functions. So a rule can't be strict in
one place and missing in another.

## Data model

```
 users --< api_tokens                 login and MCP tokens, stored as hashes
   |  \--- chats                      one per user: history, and the preview waiting for a yes
   |--< cart_items >-- dishes >-- restaurants
   |--< confirmations                 user, cart fingerprint, expiry, used or not
   |--< orders --< order_items        one confirmation can create only one order
   \--< groups --< group_items        a shared cart, and what each friend added
```

- Every cart line, confirmation, order and token has a `user_id`. Each query asks for that user,
  so an order of someone else looks the same as an order that doesn't exist.
- `cart_items` uses user and dish together as its key, so a dish can't be in a cart twice.
- `orders.confirmation_id` is unique, so the database itself refuses a double order.
- `order_items` keeps the name and price from the moment of ordering. A later menu change
  doesn't rewrite old bills.
- Prices are whole rupees, so there are no rounding errors.

## Main decisions

### The AI suggests, the code decides

An AI can be tricked or make mistakes. So nothing important depends on its good behaviour:

| Rule | Where | What happens |
|---|---|---|
| Allergens and diet | `rules.py`, `cart.py` | A blocked dish can't enter a cart, whoever asks |
| Profile changed later | `cart.py`, `orders.py` | The cart is checked again at preview and at order |
| No order without a yes | `orders.py` | `place_order` needs a confirmation id |
| Above Rs 2,000 | `orders.py` | The first yes returns a new id, so a second yes is needed |
| Hidden instructions | `catalogue.py` | Restaurant descriptions never reach the AI. We write our own |

### Why the confirmation id lives in code

"Always ask before ordering" in a prompt is a request. An AI can forget it, or a hidden text can
talk it out of it. The id makes it a rule. `preview_order` creates a random id and stores it with
the user, the exact cart, the address and a time limit of 10 minutes. `place_order` works only if
all of these still match, and only once. If a dish, a quantity or the address changes, the old id
is worthless.

### Genie never gets `place_order`

Gemini sees 7 of the 8 tools. When a preview is waiting, `genie.py` reads the user's own message.
Only a clear yes ("yes", "haan", "हाँ") places the order. "Yes but make it two" is not a clear yes,
so it goes to Gemini as a normal message.

### When Genie asks and when it acts

- Nothing to search with ("something nice"): it asks one short question.
- A dish, taste, price or time: it searches straight away.
- "Order me ...": it adds the best match and shows a preview. That is safe, because a preview
  orders nothing.

### One restaurant per order

Each order has one kitchen and one rider. If someone wants two things from two places, Genie says
so and remembers the second one for after the first order.

### Chat memory is ours

The history is in our database, not at Google (`store=False`). Old tool results are dropped,
because they are long. This also made each answer about 2 seconds faster.

### A second model for slow moments

The free plan sometimes keeps a request waiting for 15 seconds. If Gemini 3.5 Flash-Lite hasn't
started after 1.5 seconds, we also ask 3.1 Flash-Lite and use whichever starts first. Each model has
its own daily limit. When one reaches it, `gemini.py` leaves it out until Google allows it again.

We first used Google's Python library. It waits and retries silently after "too many requests", so
users waited with it. `gemini.py` calls the same API over plain HTTP and switches models at once.

### Few trips to the database

Each trip to a database in another city takes time, so we made fewer of them:

- Menus change only when we load new data. Each city's menu stays in memory, so a search or a
  "can this user have this dish?" check needs no trip.
- The database driver waited three times per query. `db.py` sends the three parts together.
  Loading what Genie needs for one message went from 25 trips to 11.

The price: after `seed.py` runs, the app must restart. And we replaced a function inside the driver,
so its version is fixed. A driver like `psycopg` doesn't need this, but Windows security blocked it
on our development computer.

### Order status is calculated, not stored by a background job

A free host can sleep, and then a background job would stop. So the status comes from the time
since the order was placed. It is always right, even after a restart. The browser gets every change
through one open connection (server-sent events).

### Group orders

A link holds a random code. Friends log in, so we know their diet and allergies. Their dishes
become part of the owner's cart. That means a friend's change also makes the owner's old
confirmation id worthless. While the owner is ordering, a database lock keeps friends from adding.

## Security

- Passwords are hashed with scrypt and a random salt. Tokens are stored only as SHA-256 hashes.
- Keys are in environment variables, never in the repository.
- Text from users and friends is escaped before the page shows it.

## Known limits

- An outside AI app calls `place_order` itself. We make it show a preview first, but we can't see
  whether its user really said yes. Genie doesn't have this gap.
- Travel time uses straight-line distance at 30 km/h.
- The page's voice features depend on the browser. Chrome sends the audio to Google to turn it
  into text.

## Files

| Path | What is in it |
|---|---|
| `app/rules.py`, `cart.py`, `orders.py`, `catalogue.py` | The rules and the shop |
| `app/mcp_server.py` | The MCP server |
| `app/genie.py`, `genie_tools.py`, `chat.py` | The chat assistant |
| `app/gemini.py` | Talks to Google's Gemini API |
| `app/auth.py`, `security.py` | Accounts, profiles and tokens |
| `app/group.py`, `today.py` | Group orders, time and weather ideas |
| `web/` | The website: plain HTML, CSS and JavaScript, no build step |
| `evals/run.py` | Runs the sample requests and scores them |
| `tests/` | Safety and feature tests |
