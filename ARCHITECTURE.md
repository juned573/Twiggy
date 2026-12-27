# How Twiggy works

```
 Browser (web/)                    AI assistant (Claude, Inspector, ...)
   |  REST + event streams            |  MCP over HTTP, bearer token
   v                                  v
 +-------------------- FastAPI app (one process) --------------------+
 |  shop.py, auth.py, chat.py,        mcp_server.py                  |
 |  group.py, today.py                8 tools + 2                    |
 |        |        \                    |                            |
 |        |         genie.py -----------+   Gemini suggests tool     |
 |        |         (the chat)              calls, genie.py runs them|
 |        v                             v                            |
 |     catalogue.py   cart.py   orders.py   rules.py                 |
 |     every rule lives here, once                                   |
 +-------------------------------+-----------------------------------+
                                 v
                            Postgres (Neon)
```

The website, the MCP tools and Genie all call the same functions, so a rule can't be missing in one
of them.

## Data model

```
 users --< api_tokens                 login and MCP tokens, stored as hashes
   |  \--- chats                      one per user: history, and the preview waiting for a yes
   |--< cart_items >-- dishes >-- restaurants
   |--< confirmations                 user, cart fingerprint, expiry, used or not
   |--< orders --< order_items        one confirmation can create only one order
   |--< groups --< group_items        a shared cart, and what each friend added
   \--< oauth_requests >-- oauth_clients   an AI app asking for permission
```

- Every cart line, confirmation, order and token has a `user_id`. Each query asks for that user,
  so an order of someone else looks the same as an order that doesn't exist.
- `cart_items` uses user and dish together as its key, so a dish can't be in a cart twice.
- `orders.confirmation_id` is unique, so the database itself refuses a double order.
- `order_items` keeps the name and price from the moment of ordering. A later menu change
  doesn't rewrite old bills.
- Prices are whole rupees, so there are no rounding errors.

## Main decisions

### Safety rules are code, not prompt

A model can be tricked, and it can simply make mistakes. The prompt asks Genie to behave, but
nothing depends on it:

| Rule | Where | What happens |
|---|---|---|
| Allergens and diet | `rules.py`, `cart.py` | A blocked dish can't enter a cart, whoever asks |
| Allergy mentioned in the chat | `genie_tools.py` | It's saved in the profile, so it no longer depends on the model's memory. The chat can only add one |
| Profile changed later | `cart.py`, `orders.py` | The cart is checked again at preview and at order |
| No order without a yes | `orders.py` | `place_order` needs a confirmation id |
| Over budget, or above Rs 2,000 | `orders.py` | The first yes only returns a new id and a question, so it takes a second one |
| Dishes disappearing from the cart | `genie.py` | Gemini can remove a dish only if the user's own message asks for it |
| "Under 150" forgotten in a second search | `genie.py` | The limit stays for every search in the same answer |
| Budget lowered after "yes, go over" | `orders.py` | That second yes was for the old budget, so it stops working |
| Two dishes added at once | `cart.py` | Changes to one cart take turns, so it can never hold two restaurants |
| Hidden instructions | `catalogue.py` | The dataset's restaurant descriptions never reach the model |

### The confirmation id

"Always ask before ordering" in a prompt can be forgotten, or overridden by some text the model reads.
So `preview_order` creates a random id and stores it with the user, the exact cart and the address.
`place_order` only accepts that id if everything still matches, within 10 minutes, and once. Change a
dish, a quantity or the address and you need a new preview.

### Genie doesn't have `place_order`

Gemini gets the shared tools, but not `place_order`. While a preview is waiting, `genie.py` reads the user's message itself,
and only a clear yes ("yes", "haan", "हाँ") places the order. "Yes but make it two" doesn't count. It
goes to Gemini like any other message.

### Ask or act?

- "Something nice" gives nothing to search with, so Genie asks one short question.
- With a dish, taste, price or time, it searches straight away.
- With "order me ...", it adds the best match and shows the preview. Guessing is fine at that point,
  because a preview doesn't order anything.

### The budget is for the whole order

Each dish can fit the budget while the cart doesn't. So with something in the cart, Genie first
searches with the money that is left. If a dish the user named goes over it, Genie still adds it, says
by how much, and asks. Being over budget is the user's choice, so it's a question and not a refusal.

### One restaurant per order

An order has one kitchen and one rider. If someone wants two things from two places, Genie says so
and brings up the second one after the first order.

### Chat history stays in Postgres

Google can store the conversation, but turning that off (`store=False`) made each answer about
2 seconds faster. Old tool results are dropped from the history because they are long.

### Two models

On the free plan a request sometimes hangs for 15 seconds. If Gemini 3.5 Flash-Lite hasn't started
after 1.5 seconds, 3.1 Flash-Lite gets the same request, and whichever starts first is used. The two
have separate limits, so when one runs out `gemini.py` skips it until Google allows it again. If both
hit the limit per minute, Genie waits up to 25 seconds. Beyond that it tells the user it's busy.

The first version used Google's Python library. It turned out that the library retries quietly after a
"too many requests" error, and users sat waiting for it. That's why `gemini.py` uses plain HTTP.

### Fewer trips to the database

Each query to Singapore takes 100 ms or more from my laptop, and there were a lot of them. Collecting
what Genie needs for one message took 25 trips. Now it takes 11:

- Menus are kept in memory, one city at a time. They only change when `seed.py` runs, and then the app
  needs a restart.
- `pg8000` waits three times per query. `db.py` replaces one function in the driver so it waits once.
  That ties the project to one version of `pg8000`. `psycopg` wouldn't need this, but Windows blocks
  its DLL on my laptop.

### Order status comes from the clock

On a free host the app can go to sleep, and a background job would stop with it. So the status is
worked out from the time since the order was placed. The browser hears about each change through
server-sent events.

### Group orders

The link holds a random code. Friends have to log in, so their own diet and allergies are checked.
Their dishes go into the owner's cart, which also cancels any preview the owner had open. A database
lock stops friends from adding while the owner is ordering. "I'm done" is only a message to the owner,
never a yes to the order. The bill for each person is worked out from the dishes the friends added.
What no friend added belongs to the owner.

### Two ways to connect an AI app

Claude and Cursor accept a pasted bearer token, which the user makes on the website. ChatGPT doesn't, so
Twiggy also supports OAuth:

1. The app registers itself and sends the user to Twiggy with a PKCE challenge.
2. The user logs in, sees the app's name and address, and clicks "Allow".
3. The app gets a code that works once, for 2 minutes, and swaps it for a token.

The MCP library checks the protocol, and `oauth.py` stores the data. Both ways end with the same kind of
token, so every rule after that is the same. The app's name is its own claim, so the page also shows
which address the user goes back to.

## Trade-offs

| Choice | Instead of | Good | Bad |
|---|---|---|---|
| One app for the website, MCP and Genie | Three services | Each rule exists once, one thing to host | The parts can't scale separately |
| Genie calls the MCP tools inside the app | Going through `/mcp` | Faster | The chat doesn't test the network part, so the tests do |
| Plain HTML, CSS and JavaScript | React or Next.js | No build step | Updating the page by hand |
| Small, fast models | Bigger ones | Quick, and free | More mistakes for the code to catch |
| Menus in memory | A query each time | Instant search | Restart after new data |
| Status from the clock | A background job | Survives a sleeping host | Every order takes the same 4 minutes |
| OAuth tokens for 30 days, no refresh tokens | Short tokens that renew themselves | Less to store and to get wrong | Signing in again every month |
| New confirmation after any change | Updating the old one | The user approves the exact order | One more "yes" |

## Security

- Passwords are hashed with scrypt and a random salt. Tokens are stored only as SHA-256 hashes.
- A token made with "Connect to Claude" opens only `/mcp`. If it leaks, nobody can use it to open the
  website or change the address, and the user can remove it.
- A forgotten password is reset with a recovery code: 16 random characters, stored as a hash, and it
  works once. A new password logs out every browser and AI app. The shared demo accounts can't
  change theirs, or one visitor could lock out everyone else.
- Keys are in environment variables, never in the repository.
- Text from users and friends is escaped before the page shows it.

## Known limits

- An outside AI app calls `place_order` itself. It has to show a preview first, but Twiggy can't
  tell whether the user really said yes. Genie doesn't have this gap.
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
| `app/connect.py`, `oauth.py` | Connecting Claude, ChatGPT and other AI apps |
| `app/group.py`, `today.py` | Group orders, time and weather ideas |
| `web/` | The website: plain HTML, CSS and JavaScript, no build step |
| `evals/run.py` | Runs the sample requests and scores them |
| `tests/` | Safety and feature tests |
