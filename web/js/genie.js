// The chat with Genie. The server sends events, this file turns them into messages.

import { $, clock, rupees, safe, state } from "./core.js";
import { events, signedIn } from "./api.js";
import * as words from "./words.js";
import { S, U, chatLanguage, dishName, foodOf, language, listOf } from "./words.js";
import * as shop from "./shop.js";
import * as cart from "./cart.js";
import * as orders from "./orders.js";
import { shareCart } from "./group.js";
import { openAddress, openChoices, refreshProfile, saveProfile } from "./account.js";
import { openMenu } from "./menu.js";
import { addListenButton, endAnswer, hush, speak, startVoice } from "./voice.js";
import * as list from "./sidelist.js";

let busy = false;
let waiting = null; // the preview that needs a yes: {expires}
let wish = null; // food to look for after the current order

const onScreen = () => !$("#genie").hidden;
const name = (dish) => dishName(dish.name, language.chat);
const foodName = (food) => dishName(food, language.chat);
const andList = (items) => listOf(items, S(" and ", " और ", " aur "));

// ---- messages and buttons

let pageSaid = "";

function say(text, kind = "") {
  const message = document.createElement("p");
  message.className = kind;
  message.textContent = text;
  $("#log").append(message);
  $("#log").scrollTop = $("#log").scrollHeight;
  if (!kind && text) finish(message);
  if (!kind && text) pageSaid = text; // Genie hears about it with the next message
  return message;
}

// The message is complete: read it aloud if the user spoke, and let them hear it again
function finish(message) {
  const text = message.textContent;
  speak(text);
  addListenButton(message, text);
}

function finishBubble() {
  if (bubble) finish(bubble);
  bubble = null;
  spoken = "";
}

function sayThinking() {
  const dots = say("", "dots");
  dots.innerHTML = "<i></i><i></i><i></i>";
  return dots;
}

// A button either does something in the page ("do") or sends its words to Genie
function offer(...buttons) {
  hideTip();
  $("#asks").innerHTML = buttons
    .filter(Boolean)
    .map(({ text, action }) =>
      action
        ? `<button class="chip" data-do="${safe(action)}">${safe(text)}</button>`
        : `<button class="chip" data-ask="${safe(text)}">${safe(text)}</button>`,
    )
    .join("");
  $("#log").scrollTop = $("#log").scrollHeight;
}

const B = {
  yes: () => ({ text: S("Yes", "हाँ", "Haan") }),
  over: () => ({ text: S("Yes, go over budget", "हाँ, बजट से ऊपर चलेगा", "Haan, budget se upar chalega") }),
  remove: (dish) => {
    const food = foodName(foodOf(dish.name));
    return { text: S(`Remove ${food}`, `${food} हटाएँ`, `${food} hatao`), action: `remove ${dish.id}` };
  },
  keep: () => ({ text: S("Keep everything", "सब रहने दें", "Sab rehne do"), action: "keep" }),
  raise: (amount) => ({
    text: S(`Raise my budget to ${rupees(amount)}`, `बजट ${rupees(amount)} करें`, `Budget ${rupees(amount)} karo`),
    action: `budget ${amount}`,
  }),
  stay: () => ({ text: S("No, stay in my budget", "नहीं, बजट में ही रखें", "Nahi, budget mein hi rakho") }),
  notNow: () => ({ text: S("Not now", "अभी नहीं", "Abhi nahi"), action: "not-now" }),
  order: () => ({ text: S("Order now", "ऑर्डर करें", "Order karo"), action: "review" }),
  address: () => ({ text: S("Change address", "पता बदलें", "Address badlo"), action: "address" }),
  where: () => ({ text: S("Where is my order?", "मेरा ऑर्डर कहाँ है?", "Mera order kahan hai?"), action: "where" }),
  cancel: () => ({ text: S("Cancel my order", "ऑर्डर कैंसल करें", "Order cancel karo"), action: "cancel" }),
  map: () => ({ text: S("Show me on the map", "मैप पर दिखाइए", "Map par dikhao"), action: "map" }),
  usual: ({ restaurant_name: place }) => ({
    text: S(`Order my usual from ${place}`, `${place} से मेरा रोज़ वाला ऑर्डर`, `${place} se mera usual order karo`),
  }),
  friends: () => ({ text: S("Order with friends", "दोस्तों के साथ मँगाएँ", "Doston ke saath mangao"), action: "friends" }),
  more: (text) => ({ text, action: "more" }),
  menu: (place) => ({
    text: S(`Menu of ${place.name}`, `${place.name} का मेन्यू`, `${place.name} ka menu`),
    action: `menu ${place.id}`,
  }),
  add: (dish) => {
    const food = foodName(foodOf(dish.name));
    return { text: S(`Add ${food}`, `${food} जोड़ें`, `${food} add karo`), action: `add ${dish.id}` };
  },
  find: (food) => ({ text: S(`Find ${food}`, `${food} ढूँढें`, `${food} dhundho`), action: `find ${food}` }),
};

let keptAt = ""; // the total and budget when the user said to keep everything, to ask only once
const nowAt = () => `${shop.cartTotal()} of ${state.user.budget}`;

function offerIdeas() {
  const [latest] = state.orders;
  if (shop.cartCount()) {
    const total = shop.cartTotal();
    if (total > state.user.budget && keptAt !== nowAt()) {
      const newest = cart.newestDish();
      return offer(newest && B.remove(newest), B.keep(), total <= 20000 && B.raise(total));
    }
    const place = shop.cartRestaurant();
    const [match] = shop.matches(shop.cartLines().at(-1), { fill: true });
    return offer(B.order(), B.friends(), match && B.add(match), B.menu(place));
  }
  if (orders.isLive(latest)) {
    return offer(
      B.where(),
      B.more(S("Order something more", "कुछ और मँगाएँ", "Kuch aur order karo")),
      orders.secondsToCancel(latest) && B.cancel(),
    );
  }
  offer(
    state.usual && B.usual(state.usual),
    B.friends(),
    state.user.diet === "nonveg" && { text: S("Show me non-veg dishes", "नॉन-वेज डिश दिखाओ", "Non-veg dishes dikhao") },
    { text: S("Something spicy", "कुछ तीखा", "Kuch teekha") },
    { text: S("Something sweet", "कुछ मीठा", "Kuch meetha") },
    { text: S("Something light", "कुछ हल्का", "Kuch halka") },
  );
}

const howToConfirm = () =>
  S(
    "To order, type yes or tap the Yes button below.",
    'ऑर्डर करने के लिए "हाँ" लिखिए या नीचे "हाँ" बटन दबाइए।',
    'Order karne ke liye "haan" likhiye ya neeche Haan button dabaiye.',
  );

// ---- the readable trace of what Genie is doing

function describeStep({ name: tool, arguments: args }) {
  if (tool === "search_restaurants") {
    const details = [
      args.text,
      args.cuisine,
      args.veg_only && "veg",
      args.min_spice && `spice ${args.min_spice}+`,
      args.max_spice && `spice up to ${args.max_spice}`,
      args.max_price && `under ₹${args.max_price}`,
      args.max_eta && `within ${args.max_eta} min`,
      args.min_rating && `rated ${args.min_rating}+`,
      args.avoid_allergens?.length && `no ${args.avoid_allergens.join(", ")}`,
    ].filter(Boolean);
    return `Searching menus${details.length ? `: ${details.join(", ")}` : ""}`;
  }
  const dish = state.dishes.get(args.dish_id);
  const steps = {
    find_both: `Looking for a restaurant with both ${args.first} and ${args.second}`,
    food_for_now: "Checking the weather and the time",
    get_menu: "Reading the menu",
    add_to_cart: args.quantity === 0 ? `Removing ${dish?.name}` : `Adding ${args.quantity || 1} ${dish?.name}`,
    view_cart: "Checking your cart",
    empty_cart: "Emptying your cart",
    preview_order: "Checking allergies, diet, address and total",
    place_order: "Placing your order",
    track_order: "Checking your order",
    cancel_order: "Cancelling your order",
    my_usual: "Looking at your past orders",
    change_budget: `Setting your budget to ₹${args.rupees}`,
    add_allergies: `Saving your allergy: ${args.allergens?.join(", ").replace("_", " ")}`,
    open_form: "Opening the form",
  };
  return steps[tool] || tool;
}

// ---- what to do with each event from the server

let bubble = null; // the message that Genie is writing right now
let spoken = ""; // the text in that bubble, as Gemini wrote it

const handlers = {
  tool(event) {
    finishBubble();
    say(describeStep(event), "step");
  },

  piece({ text }) {
    bubble ||= say("");
    spoken = (spoken + text).trimStart();
    bubble.textContent = words.withHindiNames(spoken);
    $("#log").scrollTop = $("#log").scrollHeight;
  },

  dishes({ ids, search }) {
    const dishes = [...new Set(ids)].map((id) => state.dishes.get(id)).filter(Boolean);
    dishes.sort(shop.byRating);
    list.showDishes(dishes, U("What Genie found", "जिनी ने यह ढूँढा"));
    // The user asked for these, so don't hide them
    const left = shop.budgetLeft();
    const allAbove = dishes.every((dish) => dish.price > left);
    if (search?.max_price > left || (search?.text && allAbove)) list.showAboveBudget();
  },

  menu: ({ restaurant_id: id }) => list.showMenuOf(state.restaurants.get(id)),
  cart: (event) => cart.setCart(event.cart),
  status: ({ order }) => orders.keepOrder(order),
  cancelled: ({ order }) => orders.keepOrder(order),

  budget({ budget }) {
    state.user.budget = budget;
    cart.drawBadges();
    list.drawList();
  },

  allergens() {}, // send() loads the dishes again afterwards

  form({ form, then }) {
    if (form === "food_choices") return openChoices();
    if (then !== "preview") return openAddress({ then: addressChanged });
    say(
      S(
        "Where should I bring it? Fill in your address and we carry on right here.",
        "खाना कहाँ लाऊँ? अपना पता भर दीजिए, फिर हम यहीं से आगे बढ़ेंगे।",
        "Khana kahan laun? Address bhar dijiye, phir yahin se aage badhenge.",
      ),
    );
    askAddress();
  },

  preview({ preview }) {
    cart.setCart(preview.cart);
    waiting = { expires: Date.parse(preview.expires_at) };
    say(`${previewText(preview)}\n\n${howToConfirm()}`);
  },

  confirm_again({ over_budget_by: over }) {
    waiting = { expires: Date.now() + 10 * 60 * 1000, over };
    const total = rupees(shop.cartTotal());
    if (over) {
      const more = rupees(over);
      const budget = rupees(state.user.budget);
      return say(
        S(
          `Nothing is ordered yet. The total is ${total}, which is ${more} over your budget of ${budget}. Do you want to go over budget?`,
          `अभी कुछ ऑर्डर नहीं हुआ है। कुल ${total} है, यानी आपके ${budget} के बजट से ${more} ज़्यादा। क्या बजट से ऊपर चलेगा?`,
          `Abhi kuch order nahi hua hai. Total ${total} hai, yaani aapke ${budget} ke budget se ${more} zyada. Kya budget se upar chalega?`,
        ),
      );
    }
    say(
      S(
        `This order is ${total}, which is above ₹2,000. Please type yes or tap Yes once more, so I know you're sure.`,
        `यह ऑर्डर ${total} का है, यानी ₹2,000 से ज़्यादा। पक्का करने के लिए एक बार और "हाँ" लिखिए या "हाँ" बटन दबाइए।`,
        `Yeh order ${total} ka hai, yaani ₹2,000 se zyada. Pakka karne ke liye ek baar aur "haan" likhiye ya Haan button dabaiye.`,
      ),
    );
  },

  say_yes() {
    waiting = waitingBefore;
    say(S("Almost there! ", "बस एक कदम और! ", "Bas ek step aur! ") + howToConfirm());
  },

  order({ order, wish: next }) {
    cart.clearCart();
    document.dispatchEvent(new CustomEvent("ordered", { detail: { order, wish: next, inChat: true } }));
  },

  problem: ({ text }) => say(text),

  error({ busy: tooMany }) {
    say(
      tooMany
        ? S(
            "Many people are talking to me right now. Please try again in a minute. You can still order from the menus.",
            "अभी बहुत लोग मुझसे बात कर रहे हैं। एक मिनट बाद फिर कोशिश कीजिए। आप मेन्यू से भी ऑर्डर कर सकते हैं।",
            "Abhi bahut log mujhse baat kar rahe hain. Ek minute baad try kijiye. Aap menu se bhi order kar sakte hain.",
          )
        : S(
            "Something went wrong on my side. Please say that again.",
            "मेरी तरफ़ से कुछ गड़बड़ हो गई। कृपया फिर से कहिए।",
            "Meri taraf se kuch gadbad ho gayi. Please phir se boliye.",
          ),
    );
  },

  usage() {}, // only the evals need it
};

function previewText({ cart: basket, address }) {
  const items = basket.items
    .map((item) => `${item.quantity} ${dishName(item.name, language.chat)}`)
    .join(", ");
  const total = rupees(basket.total);
  const over = basket.total - basket.budget;
  const time = shop.timeFor(shop.cartLines());
  const place = basket.restaurant_name;
  const same = state.orders.length
    ? S(" Same address as before?", " क्या पता वही रखें?", " Wahi address rakhein?")
    : "";
  return S(
    `${items} from ${place}. Total ${total}${over > 0 ? `, which is ${rupees(over)} over your budget` : ""}.\nReaches you in about ${time.total} minutes: ${time.cook} to cook, ${time.travel} to deliver.\nDelivering to ${address}.${same}`,
    `${place} से ${items}। कुल ${total}${over > 0 ? `, यानी बजट से ${rupees(over)} ज़्यादा` : ""}।\nकरीब ${time.total} मिनट में पहुँचेगा: बनने में ${time.cook}, पहुँचने में ${time.travel}।\nपता: ${address}।${same}`,
    `${place} se ${items}. Total ${total}${over > 0 ? `, yaani budget se ${rupees(over)} zyada` : ""}.\nKareeb ${time.total} minute mein pahunchega: banne mein ${time.cook}, delivery mein ${time.travel}.\nAddress: ${address}.${same}`,
  );
}

// ---- talking to the server

let waitingBefore = null;

async function send(message, action) {
  busy = true;
  hush(); // a new message, so stop reading the last answer
  waitingBefore = waiting;
  waiting = null; // only the very next message can be the yes
  offer();
  const seen = new Set();
  let dots = sayThinking();
  try {
    await cart.whenSaved();
    const body = { message, action, language: chatLanguage(), page_said: pageSaid.slice(0, 600) };
    pageSaid = "";
    for await (const event of events("POST", "/chat", body)) {
      seen.add(event.type);
      dots.remove();
      handlers[event.type]?.(event);
      if (event.type === "tool" || event.type === "dishes") dots = sayThinking();
    }
  } catch (error) {
    console.error(error);
    handlers.error({});
  }
  dots.remove();
  finishBubble();
  endAnswer();
  if (seen.has("allergens")) {
    await refreshProfile().catch(console.error);
    cart.drawBadges();
    list.reloaded();
  }
  busy = false;
  toldAt = nowAt();
  showButtonsAfter(seen);
}

function showButtonsAfter(seen) {
  if (waiting?.over) return offer(B.over(), B.stay());
  if (waiting) return offer(B.yes(), B.address(), B.notNow());
  if (seen.has("order")) return; // it already offered the next step
  if (seen.has("dishes") && !shop.cartCount()) {
    const foods = shop.groupByFood(currentFinds());
    const best = [...foods.values()].slice(0, 3).map(([dish]) => B.add(dish));
    return offer(...best);
  }
  offerIdeas();
}

const currentFinds = () => list.shownDishes().filter(shop.canOrder);

let offeredRemoval = null; // the page asked "Should I remove ...?" about this dish
let offeredUsual = false; // the greeting asked "Your usual from ...?"
const SIMPLE_YES = /^(yes|yeah|yep|sure|ok|okay|haa?n?|ji|हाँ|हां|जी)( (please|ji|जी))?\s*[!.।]*$/i;
const WHERE = /^(where('?s| is) my (order|food)|track my order|(mera|meraa) (order|khana) kaha+n? (hai|h)|मेरा (ऑर्डर|खाना) कहाँ है)\s*[?!.।]*$/i;

// "I want to order more", without naming any food
const MORE = /^((yes|ok|okay|haan)[, ]+)?((i|i'd|i would|can i|let me|we) *(want|like|wanna|need)?( to)? *)?((order|get|have|add|want) )?(something |some |anything )?(more|else)( (food|dishes|things|items|please))*\s*[?!.]*$|^((mujhe|main|aur|kuch) )+(order|mangana|chahiye|mangwana)( (karna|hai|h|karo|chahta|hoon))*\s*[!.]*$|^((मुझे|और|कुछ) )+(चाहिए|मँगाना|मंगाना|ऑर्डर)( (करना|है))*\s*[!.।]*$/i;

// "Share my cart", "order with friends", "doston ke saath order karna hai"
const FRIENDS =
  /\bgroup order\b|\border with (my |some )?friends\b|\bshare\b.*\b(cart|link|order|friends?)\b|\bdost\w* ke sa+th\b.*\b(order|share|link)|ग्रुप ऑर्डर|दोस्तों के साथ.*(ऑर्डर|शेयर)/i;

// Returns false if Genie is still answering, so the text stays in the box
export function ask(message) {
  message = message.trim();
  if (busy || !message) return false;
  words.hear(message);
  if (offeredUsual && SIMPLE_YES.test(message)) {
    // Genie's greeting comes from the page, so the server doesn't know what the yes is for
    message = B.usual(state.usual).text;
  }
  offeredUsual = false;
  if (message === B.stay().text) keptAt = ""; // so the remove button comes back
  const removal = offeredRemoval;
  offeredRemoval = null;
  if (state.cart.has(removal) && SIMPLE_YES.test(message)) {
    act(`remove ${removal}`, message);
    return true;
  }
  if (state.orders.length && WHERE.test(message)) {
    act("where", message); // the page knows this already, so there is no need to wait
    return true;
  }
  if (!waiting && FRIENDS.test(message)) {
    act("friends", message);
    return true;
  }
  if (!waiting && MORE.test(message)) {
    act("more", message);
    return true;
  }
  say(message, "me");
  send(message);
  return true;
}

const review = () => send("Order now", "preview");

// ---- the address form

function askAddress() {
  openAddress({
    then: review,
    cancelText: U("Cancel and add more dishes", "रद्द करें और डिश जोड़ें"),
  });
}

function addressChanged() {
  if (shop.cartCount()) return review();
  const { address } = state.user;
  say(S(`Saved. I'll deliver to ${address}.`, `पता सेव हो गया: ${address}।`, `Address save ho gaya: ${address}.`));
}

export function addressCancelled() {
  if (onScreen() && shop.cartCount()) {
    askWhatElse(S("No problem, nothing is ordered.", "कोई बात नहीं, अभी कुछ ऑर्डर नहीं हुआ है।", "Koi baat nahi, abhi kuch order nahi hua hai."));
  }
}

// ---- messages the page writes itself, because they need no AI

export function askWhatElse(first) {
  const place = shop.cartRestaurant();
  say(
    `${first} ` +
      S(`What else would you like from ${place.name}?`, `${place.name} से और क्या लेना चाहेंगे?`, `${place.name} se aur kya lena chahenge?`),
  );
  offerIdeas();
}

// The user added a dish with a button: say what goes well with it
let lastAdded = null;

export function dishAdded({ dish, quantity }) {
  waiting = null;
  keptAt = "";
  if (!onScreen() || busy) return;
  if (!list.showingMenuOf(dish.restaurant)) list.showMenuOf(dish.restaurant);
  const [match] = shop.matches(dish);
  const [other] = shop.matches(dish, { fill: true });
  const total = rupees(shop.cartTotal());
  const place = dish.restaurant.name;
  let question = overBudget(dish);
  if (!question && other) {
    question = S(
      `What more would you like from ${place}, or shall I order?`,
      `${place} से और क्या चाहिए, या ऑर्डर कर दूँ?`,
      `${place} se aur kya chahiye, ya order kar doon?`,
    );
    if (match && shop.cartCount() < 3) {
      const price = rupees(match.price);
      question += S(
        ` ${name(match)} goes well with it, for ${price}.`,
        ` इसके साथ ${name(match)} अच्छा लगेगा, ${price} में।`,
        ` Iske saath ${name(match)} accha lagega, ${price} mein.`,
      );
    }
  }
  question ||= S("Shall I order it?", "क्या ऑर्डर कर दूँ?", "Order kar doon?");
  // Adding several dishes in a row replaces the last note instead of filling the chat
  if (lastAdded && lastAdded === $("#log").lastChild) lastAdded.remove();
  lastAdded = note(
    S(
      `Added ${quantity} ${name(dish)}. Your total is ${total}. ${question}`,
      `${quantity} ${name(dish)} जोड़ दिया। कुल ${total} हुआ। ${question}`,
      `${quantity} ${name(dish)} add kar diya. Total ${total} hua. ${question}`,
    ),
  );
}

export function otherRestaurant({ dish, from }) {
  say(
    S(
      `${name(dish)} is from ${dish.restaurant.name}, but your order is from ${from.name}. One order comes from one restaurant. Add more from ${from.name}, or start a new order with ${name(dish)}?`,
      `${name(dish)} ${dish.restaurant.name} से है, पर आपका ऑर्डर ${from.name} से है। एक ऑर्डर एक ही रेस्टोरेंट से होता है। ${from.name} से और जोड़ें, या ${name(dish)} से नया ऑर्डर शुरू करें?`,
      `${name(dish)} ${dish.restaurant.name} se hai, par aapka order ${from.name} se hai. Ek order ek hi restaurant se hota hai. ${from.name} se aur add karein, ya ${name(dish)} se naya order shuru karein?`,
    ),
  );
  offer(B.menu(from), {
    text: S("Start a new order", "नया ऑर्डर शुरू करें", "Naya order shuru karo"),
    action: `swap ${dish.id}`,
  });
}

export function cartChanged() {
  waiting = null; // the server refuses the old preview too
  if (!onScreen()) return;
  list.drawList();
  if (!busy && $("#log").children.length) offerIdeas();
}

// ---- the user changed something outside the chat, so the chat says it too

const chatStarted = () => $("#log").children.length > 0;
let toldAt = ""; // the total and budget that the chat last talked about

const overBudget = (dish) => {
  const over = shop.cartTotal() - state.user.budget;
  offeredRemoval = over > 0 && dish ? dish.id : null;
  if (over <= 0 || !dish) return "";
  return S(
    `That's ${rupees(over)} over your budget of ${rupees(state.user.budget)}. Should I remove ${name(dish)}, or keep everything?`,
    `यह ${rupees(state.user.budget)} के बजट से ${rupees(over)} ज़्यादा है। ${name(dish)} हटा दूँ, या सब रहने दूँ?`,
    `Yeh ${rupees(state.user.budget)} ke budget se ${rupees(over)} zyada hai. ${name(dish)} hata doon, ya sab rehne doon?`,
  );
};

function note(text) {
  toldAt = nowAt();
  const message = say(text.trim());
  offerIdeas();
  return message;
}

export function friendsReady(text) {
  if (!busy && !waiting && chatStarted() && onScreen()) note(text);
}

export function dishRemoved({ dish, left }) {
  keptAt = "";
  if (busy || !chatStarted()) return;
  const food = name(dish);
  const total = rupees(shop.cartTotal());
  const more = overBudget(cart.newestDish());
  note(
    left
      ? S(`${left} ${food} now. Your total is ${total}. ${more}`, `अब ${left} ${food}। कुल ${total} है। ${more}`, `Ab ${left} ${food}. Total ${total} hai. ${more}`)
      : S(
          `I removed ${food}. Your total is ${total} now. ${more}`,
          `${food} हटा दिया। अब कुल ${total} है। ${more}`,
          `${food} hata diya. Ab total ${total} hai. ${more}`,
        ),
  );
}

export function keepEverything() {
  keptAt = nowAt();
  offeredRemoval = null;
  cart.closeNotice();
  if (busy || !chatStarted()) return;
  note(
    S(
      "Okay, everything stays in your cart, even over budget. I'll ask once more before you order.",
      "ठीक है, बजट से ऊपर होने पर भी सब कार्ट में रहेगा। ऑर्डर से पहले एक बार और पूछूँगा।",
      "Theek hai, budget se upar hone par bhi sab cart mein rahega. Order se pehle ek baar aur poochhunga.",
    ),
  );
}

export function budgetChanged() {
  if (busy || !chatStarted()) return;
  const budget = rupees(state.user.budget);
  const total = rupees(shop.cartTotal());
  const cartNote = shop.cartCount()
    ? S(` Your cart is unchanged, at ${total}. `, ` कार्ट वैसा ही है, कुल ${total}। `, ` Cart waisa hi hai, total ${total}. `) +
      overBudget(cart.newestDish())
    : "";
  note(S(`Your budget is ${budget} now.`, `आपका बजट अब ${budget} है।`, `Aapka budget ab ${budget} hai.`) + cartNote);
}

export function cartEmptied() {
  if (busy || (!onScreen() && !$("#log").children.length)) return;
  list.showEverything();
  say(
    S(
      "Your cart is empty now. What else do you have in mind to eat?",
      "आपका कार्ट अब खाली है। और क्या खाने का मन है?",
      "Aapka cart ab khali hai. Aur kya khane ka mood hai?",
    ),
  );
  offerIdeas();
}

export function ordered({ order, wish: next }) {
  wish = next || null;
  if (!$("#log").children.length) return;
  const place = order.restaurant_name;
  say(
    S(
      `Order placed with ${place}!\nYou have 90 seconds to cancel. After that the kitchen starts cooking and it's final.\nYou can now order from any other restaurant too.`,
      `${place} में आपका ऑर्डर हो गया!\nकैंसल करने के लिए 90 सेकंड हैं। उसके बाद खाना बनने लगेगा और ऑर्डर पक्का हो जाएगा।\nअब आप किसी और रेस्टोरेंट से भी मँगा सकते हैं।`,
      `${place} mein aapka order ho gaya!\nCancel karne ke liye 90 seconds hain. Uske baad khana banne lagega aur order final ho jayega.\nAb aap kisi aur restaurant se bhi order kar sakte hain.`,
    ),
  );
  list.showDishes(shop.nextIdeas(order).dishes, U("Order something more", "कुछ और मँगाएँ"));
  if (wish) {
    say(
      S(
        `You also asked for ${wish}. Shall I look for that now?`,
        `आपको ${wish} भी चाहिए था। क्या अभी ढूँढ दूँ?`,
        `Aapko ${wish} bhi chahiye tha. Abhi dhundh doon?`,
      ),
    );
  }
  offer(wish && B.find(wish), B.where(), B.cancel());
}

// The server pushed a new stage of an order into the chat
export function orderMoved(order) {
  if (!$("#log").children.length) return;
  if (order.status === "CANCELLED") {
    if (busy) return; // Genie is already telling the user
    say(
      S(
        "Your order is cancelled and there is nothing to pay. What else do you have in mind to eat?",
        "आपका ऑर्डर कैंसल हो गया, कुछ नहीं देना है। और क्या खाने का मन है?",
        "Aapka order cancel ho gaya, kuch pay nahi karna. Aur kya khane ka mood hai?",
      ),
    );
    return offerIdeas();
  }
  const stage = orders.stageOf(order);
  say(orders.stageLine(stage));
  const free = !busy && !waiting && !shop.cartCount();
  if (stage === 3 && free) offerMore(order);
  else if (free) offerIdeas();
}

// "Dahi Puri and Lassi would go well with your Pav Bhaji"
function whatGoesWith(order, { dishes, goodMatch }) {
  const foods = andList(shop.foodsIn(dishes).slice(0, 2).map(foodName));
  const had = foodName(foodOf(order.items[0].name));
  return goodMatch
    ? S(`${foods} would go well with your ${had}`, `${had} के साथ ${foods} अच्छे लगते हैं`, `${had} ke saath ${foods} acche lagte hain`)
    : S(`${foods} are rated very highly here`, `${foods} की रेटिंग बहुत अच्छी है`, `${foods} ki rating bahut acchi hai`);
}

function offerMore(order) {
  const ideas = shop.nextIdeas(order);
  const { dishes } = ideas;
  if (!dishes.length) return offerIdeas();
  const reason = whatGoesWith(order, ideas);
  list.showDishes(dishes, U("Order something more", "कुछ और मँगाएँ"));
  say(
    S(
      `What else can I do for you? Would you like to order something more? ${reason}. Take a look at the dishes.`,
      `मैं आपके लिए और क्या करूँ? क्या कुछ और मँगाना चाहेंगे? ${reason}। डिश देख लीजिए।`,
      `Aapke liye aur kya karoon? Kya kuch aur order karna chahenge? ${reason}. Dishes dekh lijiye.`,
    ),
  );
  offer(
    wish && B.find(wish),
    B.more(S("Yes, I will order", "हाँ, और मँगाऊँगा", "Haan, aur order karunga")),
    { text: S("No, thank you", "नहीं, धन्यवाद", "Nahi, thank you"), action: "no-more" },
    B.map(),
  );
}

function showMoreFood() {
  const place = shop.cartRestaurant();
  if (place) {
    list.showMenuOf(place);
    const newest = cart.newestDish();
    const [match] = newest ? shop.matches(newest) : [];
    say(
      S(
        `Sure! What more would you like from ${place.name}?`,
        `ज़रूर! ${place.name} से और क्या चाहिए?`,
        `Zaroor! ${place.name} se aur kya chahiye?`,
      ) +
        (match
          ? S(
              ` ${name(match)} goes well with your ${name(newest)}.`,
              ` ${name(newest)} के साथ ${name(match)} अच्छा लगेगा।`,
              ` ${name(newest)} ke saath ${name(match)} accha lagega.`,
            )
          : "") +
        S(
          " For food from another restaurant, order this first and then tell me.",
          " किसी और रेस्टोरेंट से चाहिए, तो पहले यह ऑर्डर कर लें, फिर मुझे बताइए।",
          " Kisi aur restaurant se chahiye, to pehle yeh order kar lein, phir mujhe bataiye.",
        ),
    );
    return offerIdeas();
  }
  const [order] = state.orders;
  const ideas = order && shop.nextIdeas(order);
  if (!ideas?.dishes.length) {
    list.showEverything();
    say(S("Sure! What would you like to order?", "ज़रूर! क्या मँगाना चाहेंगे?", "Zaroor! Kya order karna chahenge?"));
    return offerIdeas();
  }
  list.showDishes(ideas.dishes, U("Order something more", "कुछ और मँगाएँ"));
  say(
    S(
      `Sure! What more would you like to order? It can be from any restaurant, so just tell me the dish. If you want an idea, ${whatGoesWith(order, ideas)}.`,
      `ज़रूर! और क्या मँगाना चाहेंगे? किसी भी रेस्टोरेंट से हो सकता है, बस डिश का नाम बताइए। वैसे ${whatGoesWith(order, ideas)}।`,
      `Zaroor! Aur kya order karna chahenge? Kisi bhi restaurant se ho sakta hai, bas dish ka naam bataiye. Waise ${whatGoesWith(order, ideas)}.`,
    ),
  );
  const best = [...shop.groupByFood(ideas.dishes).values()].slice(0, 3).map(([dish]) => dish);
  offer(...best.map(B.add));
}

// ---- buttons that need no AI

const actions = {
  review,
  address: askAddress,
  more: showMoreFood,
  friends: shareWithFriends,
  add: (id) => cart.change(id, 1),
  swap: (id) => cart.swapTo(id),
  remove: (id) => cart.remove(id),
  keep: () => keepEverything(),
  async budget(amount) {
    try {
      await saveProfile({ budget: Number(amount) });
    } catch {
      handlers.error({});
    }
  },
  menu: (id) => openMenu(id),
  map: () => document.dispatchEvent(new CustomEvent("go", { detail: "orders" })),
  find(food) {
    wish = null;
    ask(S(`Find ${food}`, `${food} ढूँढो`, `${food} dhundho`));
  },
  where() {
    const [order] = state.orders;
    const minutes = orders.minutesLeft(order);
    const eta = orders.isLive(order)
      ? S(`It reaches you in about ${minutes} minutes.`, `करीब ${minutes} मिनट में पहुँचेगा।`, `Kareeb ${minutes} minute mein pahunchega.`)
      : "";
    say(`${orders.stageLine(orders.stageOf(order))} ${eta}`);
    offer(B.map(), orders.secondsToCancel(order) && B.cancel());
  },
  cancel: () => orders.cancelOrder(state.orders[0]),
  "not-now"() {
    waiting = null;
    send(S("Not now", "अभी नहीं", "Abhi nahi"));
  },
  "no-more"() {
    say(
      S(
        "Alright. I'm here whenever you need me. Enjoy your meal!",
        "ठीक है। जब भी ज़रूरत हो, मैं यहीं हूँ। मज़े से खाइए!",
        "Theek hai. Jab bhi zaroorat ho, main yahin hoon. Enjoy kijiye!",
      ),
    );
    offerIdeas();
  },
};

async function shareWithFriends() {
  if (!shop.cartCount()) {
    say(
      S(
        "Add one dish first. Then I'll give you a link, and your friends can add their own food to the same order.",
        "पहले एक डिश जोड़िए। फिर मैं एक लिंक दूँगा, जिससे आपके दोस्त इसी ऑर्डर में अपना खाना जोड़ सकेंगे।",
        "Pehle ek dish add karo. Phir main ek link dunga, jisse aapke dost isi order mein apna khana add kar sakte hain.",
      ),
    );
    return;
  }
  await shareCart();
  if (!state.sharing) return; // the reason is already on the screen
  const link = `${location.origin}/?group=${state.sharing}`;
  say(
    S(
      `Send this link to your friends:\n${link}\n\nThey can add food from the same restaurant. Only you can place the order.`,
      `यह लिंक दोस्तों को भेजिए:\n${link}\n\nवे इसी रेस्टोरेंट से खाना जोड़ सकते हैं। ऑर्डर सिर्फ़ आप करेंगे।`,
      `Yeh link doston ko bhejo:\n${link}\n\nWoh isi restaurant se khana add kar sakte hain. Order sirf aap karoge.`,
    ),
  );
}

export function act(command, label) {
  if (busy) return;
  const [action, ...rest] = command.split(" ");
  offeredRemoval = null;
  if (action !== "find" && label) say(label, "me");
  actions[action](rest.join(" "));
}

// ---- a page refresh: the messages come back, because Genie remembers them too

const SAVED = "twiggyChat"; // in sessionStorage, so it's gone when the tab closes

function remember() {
  // Nothing stays for the next person after logging out
  if (!signedIn() || !state.user) return sessionStorage.removeItem(SAVED);
  if (!chatStarted()) return;
  const messages = [...$("#log").children]
    .filter((message) => message.className !== "dots" && message.textContent)
    .slice(-60)
    .map((message) => [message.className, message.textContent]);
  const chat = { who: state.user.email, messages, waiting, wish, pageSaid, keptAt };
  sessionStorage.setItem(SAVED, JSON.stringify(chat));
}

function restore() {
  const chat = JSON.parse(sessionStorage.getItem(SAVED) || "null");
  if (!chat || chat.who !== state.user.email || chat.messages.length < 2) return false;
  for (const [kind, text] of chat.messages) {
    const message = document.createElement("p");
    message.className = kind;
    message.textContent = text;
    $("#log").append(message);
    if (!kind) addListenButton(message, text);
  }
  ({ waiting, wish, pageSaid, keptAt } = chat);
  toldAt = nowAt();
  showButtonsAfter(new Set());
  $("#log").scrollTop = $("#log").scrollHeight;
  return true;
}

// ---- opening the chat

export function openChat() {
  if (!$("#log").children.length && !restore()) greet();
  const place = shop.cartRestaurant();
  if (place && !list.showingMenuOf(place)) list.showMenuOf(place);
  else if (list.nothingShown()) list.showEverything();
  else list.drawList();
  // The cart may have gone over budget on another page
  const newest = cart.newestDish();
  if (!busy && newest && ![toldAt, keptAt].includes(nowAt()) && shop.budgetLeft() < 0) {
    const total = rupees(shop.cartTotal());
    note(S(`Your cart is ${total} now. `, `आपका कार्ट अब ${total} का है। `, `Aapka cart ab ${total} ka hai. `) + overBudget(newest));
  }
  if (!$("#asks").children.length && !busy) offerIdeas();
  list.showHint();
}

function greet() {
  const meal = state.usual;
  offeredUsual = Boolean(meal) && !shop.cartCount() && !orders.isLive(state.orders[0]);
  if (offeredUsual) {
    const items = andList(meal.items.map((item) => `${item.quantity} ${name(item)}`));
    const place = meal.restaurant_name;
    return say(
      S(
        `Hello! I'm Genie. Your usual from ${place}?\nThat's ${items}. Or tell me what else you feel like.`,
        `हैलो! मैं जिनी हूँ। ${place} से वही रोज़ वाला ऑर्डर?\nयानी ${items}। या बताइए, और क्या खाने का मन है।`,
        `Hello! Main Genie hoon. ${place} se wahi usual order?\nYaani ${items}. Ya bataiye, aur kya khane ka mood hai.`,
      ),
    );
  }
  say(
    language.page === "hi"
      ? "हैलो! मैं जिनी हूँ। आज आप क्या खाना चाहेंगे?\nहिंदी, English या Hinglish, जैसे चाहें बात कीजिए।"
      : "Hello! I'm Genie. What would you like to eat today?\nहैलो! आज आप क्या खाना चाहेंगे?\n\nWrite in English, हिंदी or Hinglish. I'll answer in the same language.",
  );
}

// The page language changed: greet again if the chat has not started yet
export function languageChanged() {
  if ($("#log").children.length === 1) {
    $("#log").innerHTML = "";
    greet();
  }
  if ($("#log").children.length && !waiting && !busy) offerIdeas();
}

// Shows how long the preview still waits. The server refuses it after 10 minutes.
export function tick() {
  const note = $("#hold");
  note.hidden = !waiting;
  if (!waiting) return;
  const left = waiting.expires - Date.now();
  if (left > 0) {
    note.textContent = S(
      `Waiting for your yes: ${clock(left)} left`,
      `आपके "हाँ" का इंतज़ार: ${clock(left)} बाकी`,
      `Aapke haan ka intezaar: ${clock(left)} baaki`,
    );
    return;
  }
  waiting = null;
  note.hidden = true;
  say(
    S(
      "10 minutes passed without a yes, so I cancelled this order preview. Nothing was ordered, and your dishes are still in the cart. What would you like to do?",
      '10 मिनट तक "हाँ" नहीं मिला, इसलिए यह ऑर्डर अपने आप रद्द हो गया। कुछ ऑर्डर नहीं हुआ और आपकी डिश कार्ट में हैं। अब क्या करें?',
      "10 minute tak haan nahi mila, isliye yeh order apne aap cancel ho gaya. Kuch order nahi hua aur dishes cart mein hain. Ab kya karein?",
    ),
  );
  offerIdeas();
}

// ---- the share button, and a short reminder about group orders

const TIP_EVERY = 20000;
const TIP_STAYS = 6000;
let tipClosed = false; // the user pressed ×

function showTip() {
  const share = $("#share");
  share.ariaLabel = share.title = U("Order with friends", "दोस्तों के साथ मँगाएँ");
  const inTheWay = busy || waiting || $("#type input").value || !$("#heard").hidden || $("dialog[open]");
  if (tipClosed || state.sharing || inTheWay || !onScreen() || document.hidden) return;
  $("#tip [data-friends]").textContent = U(
    "You can share this order with your friends too",
    "यह ऑर्डर दोस्तों के साथ भी शेयर कर सकते हैं",
  );
  $("#tipoff").ariaLabel = U("Don't show again", "दोबारा न दिखाएँ");
  $("#tip").hidden = false;
  setTimeout(hideTip, TIP_STAYS);
}

const hideTip = () => ($("#tip").hidden = true);

function startTip() {
  showTip();
  setInterval(showTip, TIP_EVERY);
  $("#type input").addEventListener("input", hideTip);
  $("#tip").addEventListener("click", hideTip);
  $("#tipoff").onclick = () => (tipClosed = true);
}

export function startGenie() {
  startTip();
  addEventListener("pagehide", remember);
  startVoice();
  list.startSideList();
  $("#type").onsubmit = (event) => {
    event.preventDefault();
    const input = $("#type input");
    if (busy) return;
    ask(input.value);
    input.value = "";
  };
}
