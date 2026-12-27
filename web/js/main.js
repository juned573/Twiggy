// Starts the website, moves between pages, and passes clicks to the right file.

import { $, $$, on, state, toast, wait } from "./core.js";
import * as account from "./account.js";
import * as cart from "./cart.js";
import * as connect from "./connect.js";
import * as genie from "./genie.js";
import * as group from "./group.js";
import * as home from "./home.js";
import * as menu from "./menu.js";
import * as orders from "./orders.js";
import { openPassword, showCode } from "./password.js";
import * as shop from "./shop.js";
import * as list from "./sidelist.js";
import { drawToday, loadToday } from "./today.js";
import { drawVoiceButtons } from "./voice.js";
import * as words from "./words.js";
import { U, language } from "./words.js";
import { setToken, signedIn } from "./api.js";

// ---- pages

const PAGES = { home: home.drawHome, rest: home.drawRestaurant, orders: orders.drawOrders };

function closeAll() {
  $("#menu").hidden = true;
  $("#who").setAttribute("aria-expanded", "false");
  list.peek();
}

function go(place) {
  closeAll();
  // A friend in a group order sees the shared cart, until they start one of their own
  if (place === "cart" && group.isGuest() && !shop.cartCount()) return group.openGroup();
  if (place === "cart") return cart.openCart();
  if (place === "prefs") return account.openChoices();
  if (place === "address") return account.openAddress();
  if (place === "profile") return account.showProfile();
  if (place === "password") return openPassword();
  if (place === "credits") return menu.showCredits();
  if (place === "connect") return connect.openConnect();
  if (place === "out") return account.logOut();

  $$("dialog[open]").forEach((box) => box.close());
  const inChat = place === "genie";
  $("#genie").hidden = !inChat;
  $("#shop").hidden = inChat;
  if (inChat) {
    scrollTo(0, 0);
    return genie.openChat();
  }
  state.page = place;
  if (place !== "home") $("#hi").classList.add("small");
  for (const page of Object.keys(PAGES)) $(`#page-${page}`).hidden = page !== place;
  for (const tab of $$("#tabs button")) {
    if (tab.dataset.go === place) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  PAGES[place]();
  scrollTo({ top: 0, behavior: "instant" });
}

// Draws everything that is visible again
function refresh() {
  cart.drawBadges();
  if ($("#genie").hidden) PAGES[state.page]();
  else list.drawList();
  if ($("#dish").open) menu.drawDish();
  if ($("#card").open) menu.drawMenu();
}

// ---- language and dark mode

function setLanguage(code) {
  language.page = language.chat = code;
  document.documentElement.lang = code;
  localStorage.twiggyLanguage = code;
  for (const button of $$("[data-ui]")) {
    button.setAttribute("aria-pressed", button.dataset.ui === code);
  }
  words.paintPage();
  account.paintTagline();
  drawVoiceButtons();
  for (const option of $$("#city option, #acity option")) {
    option.textContent = words.cityName(option.value);
  }
  if ($("#prefs").open) account.drawChoices();
  if (!$("#dmini").hidden) menu.drawMinimized();
  if (!state.user) return;
  refresh();
  if (!$("#genie").hidden) list.showEverything();
  genie.languageChanged();
}

function setMode(mode) {
  document.documentElement.dataset.mode = mode;
  localStorage.twiggyMode = mode;
  for (const button of $$("[data-mode-btn]")) {
    const dark = mode === "dark";
    button.textContent = dark ? "☀" : "☾";
    button.ariaLabel = button.title = dark ? "Switch to light mode" : "Switch to dark mode";
  }
}

const otherMode = () => (document.documentElement.dataset.mode === "dark" ? "light" : "dark");

// ---- clicks. Buttons say what they do with data attributes.

const buttons = {
  go: (place) => {
    if (place === "home" && state.page === "home") home.clearFilters();
    go(place);
  },
  ui: setLanguage,
  modeBtn: () => setMode(otherMode()),
  close: (_, button) => button.closest("dialog").close(),
  rail: (id, button) => $(`#${id}`).scrollBy({ left: button.dataset.by * 520, behavior: "smooth" }),

  // the main page
  food: home.toggleFood,
  f: home.toggleChip,
  word: (word) => {
    $("#find").value = word;
    home.setFilter({ text: word.toLowerCase() });
  },
  r: (id) => {
    home.showRestaurant(id);
    go("rest");
  },

  // dishes and menus
  dish: menu.openDish,
  min: menu.minimizeDish,
  minx: () => ($("#dmini").hidden = true),
  card: menu.openMenu,

  // the cart
  q: (id, button) => {
    const photo = button.closest(".ph, .side")?.querySelector("img");
    cart.change(id, Number(button.dataset.n), photo);
  },
  rm: cart.remove,
  empty: () => cart.empty(),
  swap: cart.swapTo,
  ok: genie.keepEverything,
  stay: cart.stayInBudget,
  above: list.showAboveBudget,

  // group orders
  share: group.shareCart,
  friends: orderWithFriends,
  unshare: group.stopSharing,
  groupAdd: (id, button) => group.changeGroup(id, Number(button.dataset.n)),
  leaveGroup: group.leaveGroup,
  imDone: group.imDone,

  // Claude and other AI apps
  copy: connect.copy,
  newToken: connect.newToken,
  disconnect: connect.disconnect,
  answer: connect.answer,

  // Genie
  prompt: (text) => {
    go("genie");
    genie.ask(text);
  },
  ask: genie.ask,
  do: (command, button) => genie.act(command, button.classList.contains("chip") && button.textContent),
  more: list.showMore,
  moreFood: () => {
    go("genie");
    genie.act("more");
  },
};

async function orderWithFriends() {
  if (group.isGuest()) return group.openGroup();
  if (!$("#genie").hidden) return genie.act("friends", U("Order with friends", "दोस्तों के साथ मँगाएँ"));
  if (!shop.cartCount()) {
    toast(U("Add a dish first. Then you get a link for your friends.", "पहले एक डिश जोड़िए। फिर दोस्तों के लिए लिंक मिलेगा।"));
    return;
  }
  await group.shareCart();
  go("cart"); // the link is shown there
}

const buttonsById = {
  pay: cart.pay,
  stop: () => orders.cancelOrder(state.orders[0]),
  print: () => print(),
  shut: () => $("#hi").classList.add("small"),
  who: () => {
    $("#menu").hidden = !$("#menu").hidden;
    $("#who").setAttribute("aria-expanded", String(!$("#menu").hidden));
  },
};

document.addEventListener("click", (event) => {
  if (!event.target.closest("#menu, #who")) $("#menu").hidden = true;
  const seeMenu = event.target.closest(".mc"); // inside the restaurant card's button
  if (seeMenu) return menu.openMenu(seeMenu.dataset.id);

  const button = event.target.closest("button");
  if (!button) {
    const dish = event.target.closest("[data-d]");
    return dish ? menu.openDish(dish.dataset.d) : list.peek();
  }
  buttonsById[button.id]?.();
  for (const [name, value] of Object.entries(button.dataset)) {
    if (Object.hasOwn(buttons, name)) buttons[name](value, button);
  }
});

// ---- when something changes

on("go", go);
on("cart", () => {
  refresh();
  cart.refreshCart();
  genie.cartChanged();
});
on("dish-added", genie.dishAdded);
on("dish-removed", genie.dishRemoved);
on("friends-ready", genie.friendsReady);
on("budget-changed", genie.budgetChanged);
on("cart-emptied", genie.cartEmptied);
on("order-moved", genie.orderMoved);
on("other-restaurant", ({ dish, from }) => {
  if (!$("#genie").hidden && !$("dialog[open]")) return genie.otherRestaurant({ dish, from });
  toast(
    U(`Your cart has food from ${from.name}.`, `आपके कार्ट में ${from.name} का खाना है।`) +
      `<button data-swap="${dish.id}">${U("Start a new cart", "नया कार्ट शुरू करें")}</button>`,
  );
});
on("ordered", ({ order, wish, inChat }) => {
  orders.keepOrder(order);
  orders.loadUsual();
  genie.ordered({ order, wish });
  if (!inChat) go("orders");
  orders.watch();
});
on("address-needed", () =>
  account.openAddress({
    then: cart.openCart,
    cancelText: U("Cancel and add more dishes", "रद्द करें और डिश जोड़ें"),
  }),
);
on("address-saved", () => $("#cart").open && cart.openCart());
on("address-cancelled", genie.addressCancelled);
account.whenProfileChanges(async () => {
  showToday(); // the weather can come a little later
  await shop.loadCity(); // the server marks dishes that no longer fit
  $("#city").value = state.user.city;
  // After a city change, the server has emptied the cart. Checking can wait a moment.
  if ([...state.cart.keys()].some((id) => !state.dishes.has(id))) cart.clearCart();
  // A dish added a moment ago may still be on its way to the server
  cart.whenSaved().then(cart.loadCart).then(refresh);
  orders.loadUsual(); // a new allergy or city can rule it out
  refresh();
  if (!$("#genie").hidden) list.showEverything();
});

async function changeCity(event) {
  const hadFood = shop.cartCount() > 0;
  const city = event.target.value;
  go("home");
  $("#sub").textContent = U(`Opening the kitchens of ${city}...`, `${words.cityName(city)} के रेस्टोरेंट ला रहे हैं...`);
  $("#city").disabled = true;
  $("#page-home").classList.add("loading");
  try {
    await account.saveProfile({ city });
  } catch {
    $("#city").value = state.user.city;
    refresh();
    toast(U("The city could not be changed. Please try again.", "शहर नहीं बदल सका। फिर से कोशिश कीजिए।"));
    return;
  } finally {
    $("#city").disabled = false;
    $("#page-home").classList.remove("loading");
  }
  if (hadFood) {
    toast(U("Your cart was emptied, because it was from another city.", "आपका कार्ट खाली कर दिया, क्योंकि वह दूसरे शहर का था।"));
  }
}

// ---- starting

function showToday() {
  loadToday().then(() => state.page === "home" && shop.dishes().length && drawToday());
}

// AI apps share this link after an order. The user may have to log in first.
if (new URLSearchParams(location.search).has("track")) {
  sessionStorage.twiggyTrack = "yes";
  history.replaceState(null, "", "/");
}

async function enter() {
  state.user = await account.loadProfile();
  showToday();
  await Promise.all([shop.loadCity(), orders.loadOrders()]);
  await cart.loadCart();
  $("#mname").textContent = state.user.name;
  $("#who").textContent = state.user.name[0].toUpperCase();
  $("#city").value = state.user.city;
  $("#shop").hidden = false;
  words.paintPage();
  cart.drawBadges();
  go(sessionStorage.twiggyTrack ? "orders" : "home");
  delete sessionStorage.twiggyTrack;
  const wave = () => {
    if (connect.hasRequest()) return connect.openRequest(); // sent here by an AI app
    if (group.isGuest()) return group.openGroup(); // came through a friend's link
    setTimeout(() => ($("#hi").hidden = false), 900);
  };
  const start = () => (state.user.choices_made ? wave() : account.openChoices(wave));
  const code = account.takeNewCode();
  if (code) showCode(code, start);
  else start();
}

on("signed-in", async (ready) => {
  await enter();
  ready();
});

for (const select of [$("#city"), $("#acity")]) {
  select.innerHTML = words.CITY_NAMES.map((city) => `<option value="${city}">${city}</option>`).join("");
  select.value = "Pune";
}
$("#city").onchange = changeCity;
account.startAccount();
home.startHome();
menu.startMenus();
genie.startGenie();
connect.startConnect();
connect.rememberRequest();
group.startGroups();
group.rememberLink();
account.showAuthForm(false);
setMode(localStorage.twiggyMode || "light");
setLanguage(localStorage.twiggyLanguage || "en");
setInterval(() => {
  if (!state.user) return;
  cart.tick();
  genie.tick();
  if (state.page === "orders") orders.drawProgress();
}, 500);
new IntersectionObserver(
  ([band]) => band.isIntersecting && $("#hi").classList.add("small"),
  { threshold: 0.25 },
).observe($("#gband"));

if (signedIn()) {
  $("#front").hidden = true;
  try {
    await enter();
  } catch (error) {
    if (error.status === 401) setToken(null); // the token is old
    else {
      await wait(300);
      toast(U("Twiggy can't be reached. Please reload the page.", "Twiggy से संपर्क नहीं हो पाया। पेज फिर से खोलिए।"));
      throw error;
    }
    account.showFrontPage();
  }
} else {
  account.showFrontPage();
}
