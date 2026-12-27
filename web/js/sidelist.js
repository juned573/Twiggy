// Genie's right side: the dish list with photos, and the thali with the bill.

import { $, $$, rupees, safe, state } from "./core.js";
import * as words from "./words.js";
import { U, dishName } from "./words.js";
import * as shop from "./shop.js";
import { bowl } from "./shop.js";
import { quantityButtons, vegMark } from "./home.js";
import { billRows, isLive } from "./orders.js";

let shown = { dishes: [], title: "", from: null }; // from: the restaurant, for a menu
let aboveBudget = false; // the user pressed "show dishes above my budget"
const opened = new Set(); // foods where the user pressed "more choices"

export function showDishes(dishes, title, from = null) {
  shown = { dishes, title, from };
  opened.clear();
  aboveBudget = false;
  drawList();
  $("#rows").scrollTop = 0;
}

export const showMenuOf = (place) =>
  showDishes(
    shop.safeMenu(place).sort(shop.byRating),
    U(`Menu of ${place.name}`, `${place.name} का मेन्यू`),
    place,
  );
export const showEverything = () =>
  showDishes(shop.dishes().filter(shop.canOrder).sort(shop.byRating), U("Everything that fits", "आपके लिए सब कुछ"));
export const showingMenuOf = (place) => shown.from === place;
export const shownDishes = () => shown.dishes;
export const nothingShown = () => !shown.dishes.length;

// The dishes were loaded again, so swap the old copies for the new ones
export function reloaded() {
  const dishes = shown.dishes.map((dish) => state.dishes.get(dish.id));
  shown.dishes = dishes.filter((dish) => dish && shop.canOrder(dish));
  shown.from = shown.from && state.restaurants.get(shown.from.id);
  drawList();
}

export function showMore(food) {
  opened.add(food);
  drawList();
}

export function showAboveBudget() {
  aboveBudget = true;
  drawList();
}

function row(dish) {
  const action = dish.friend
    ? `<b>${dish.quantity}</b>`
    : dish.quantity
    ? quantityButtons(dish)
    : `<button class="pick" data-q="${dish.id}" data-n="1"
        aria-label="Add ${dish.name} from ${dish.restaurant.name}">${U("Add", "जोड़ें")}</button>`;
  return `
    <li data-d="${dish.id}" class="${dish.quantity ? "in" : ""}">${vegMark(dish.veg_type)}
      <div><button class="nm" data-dish="${dish.id}">${dishName(dish.name)}</button>
        <small>${dish.friend ? `${safe(dish.friend)}, ` : ""}${dish.restaurant.name}, ${dish.eta_minutes} ${U("min", "मिनट")}</small></div>
      <span>${rupees(dish.price)}</span>${action}
    </li>`;
}

export function drawList() {
  const lines = shop.cartLines();
  const from = shop.cartRestaurant();
  const left = shop.budgetLeft();
  const all = shown.dishes.filter(
    (dish) => !state.cart.has(dish.id) && (!from || dish.restaurant === from),
  );
  // Only what still fits the budget, until the user asks for more
  const list = aboveBudget ? all : all.filter((dish) => dish.price <= left);
  const above = all.length - list.length;
  const groups = shop.groupByFood(list);
  $("#mt").textContent = shown.title;
  $("#ms").textContent = from
    ? U(
        `Add as many as you like. ${rupees(Math.abs(left))} ${left < 0 ? "over" : "left in"} your budget`,
        `जितनी चाहें उतनी डिश जोड़िए। बजट ${left < 0 ? `से ${rupees(-left)} ज़्यादा` : `में ${rupees(left)} बचे`}`,
      )
    : U(
        `${list.length} dish${list.length === 1 ? "" : "es"} of ${groups.size} kind${groups.size === 1 ? "" : "s"}`,
        `${groups.size} तरह की ${list.length} डिश`,
      );

  const oneRestaurant = from
    ? `<li class="note"><span class="soft">${U(
        "One order comes from one restaurant. After this order, you can order from any other.",
        "एक ऑर्डर एक ही रेस्टोरेंट से होता है। इसके बाद किसी और से मँगा सकते हैं।",
      )}</span><button class="rm" data-empty>${U("Empty cart", "कार्ट खाली करें")}</button></li>`
    : "";
  // Three sizes of each food at first, so that different foods stay visible
  const rows = [...groups].map(([food, sizes]) => {
    const visible = opened.has(food) || sizes.length < 5 ? sizes : sizes.slice(0, 3);
    const hidden = sizes.length - visible.length;
    const more = hidden
      ? `<li class="note"><button class="back" data-more="${food}">${U(
          `${hidden} more ${food} choices`,
          `${dishName(food)} के ${hidden} और विकल्प`,
        )}</button></li>`
      : "";
    return visible.map(row).join("") + more;
  });
  const showAbove = above
    ? `<li class="note"><button class="back" data-above>${U(
        `Show ${above} dish${above === 1 ? "" : "es"} above your budget`,
        `बजट से ऊपर की ${above} डिश दिखाएँ`,
      )}</button></li>`
    : "";
  const scroll = $("#rows").scrollTop;
  $("#rows").innerHTML = oneRestaurant + lines.map(row).join("") + rows.join("") + showAbove;
  $("#rows").scrollTop = scroll;

  drawMenuButton(from);
  drawThali(lines);
}

// The glowing menu button in the chat, once something is in the cart
function drawMenuButton(place) {
  const button = $("#gmenu");
  button.hidden = !place;
  $("#menuside").classList.toggle("glow", Boolean(place));
  $("#mini").hidden = !place;
  if (!place) return;
  button.dataset.card = place.id;
  button.innerHTML = `<b>${U(`Menu of ${place.name}`, `${place.name} का मेन्यू`)}</b>
    <span>${U(`See all ${place.dishes.length} dishes`, `सभी ${place.dishes.length} डिश देखें`)}</span>`;
  const left = shop.budgetLeft();
  $("#mini").innerHTML = `
    <div><b>${rupees(shop.cartTotal())}</b><br><span class="soft">${
      left >= 0 ? rupees(left) + U(" left", " बचे") : rupees(-left) + U(" over", " ज़्यादा")
    }</span></div>
    <button class="plain" data-share>${
      state.sharing ? U("Copy link", "लिंक कॉपी करें") : U("Share", "शेयर करें")
    }</button>
    <button class="cta" data-do="review">${U("Order", "ऑर्डर करें")}</button>`;
}

// ---- the thali: where 1 to 6 bowls stand, as [x, y, width] in % of the plate

const PLACES = [
  [[0, 0, 46]],
  [[-19, -9, 36], [19, 9, 36]],
  [[0, -21, 33], [-19, 13, 33], [19, 13, 33]],
  [[-17, -17, 31], [17, -17, 31], [-17, 17, 31], [17, 17, 31]],
  [[0, -26, 27], [25, -8, 27], [15, 21, 27], [-15, 21, 27], [-25, -8, 27]],
  [[0, 0, 26], [0, -29, 26], [27, -9, 26], [17, 23, 26], [-17, 23, 26], [-27, -9, 26]],
];

function drawThali(lines) {
  const visible = lines.slice(0, 6);
  $("#plate").innerHTML =
    '<img src="/static/img/brass.webp" alt="">' +
    visible
      .map((line, i) => {
        const [x, y, width] = PLACES[visible.length - 1][i];
        return `<img class="b" src="${bowl(line.name)}" alt="${line.name}"
          style="--x:${x}cqw;--y:${y}cqw;--w:${width}cqw">`;
      })
      .join("");
  $("#gbill").innerHTML = lines.length ? thaliBill(lines) : emptyThali();
}

const emptyThali = () => `
  <h3>${U("Your thali is empty", "आपकी थाली खाली है")}</h3>
  <p class="soft">${U("Add dishes from the list and they land here.", "लिस्ट से डिश जोड़िए, वे यहाँ आ जाएँगी।")}</p>
  <button class="plain" data-friends>${U("Order with friends", "दोस्तों के साथ मँगाएँ")}</button>
  ${
    isLive(state.orders[0])
      ? `<button class="cta" data-go="orders">${U("Track your last order", "पिछला ऑर्डर ट्रैक करें")}</button>`
      : ""
  }`;

function thaliBill(lines) {
  const total = shop.cartTotal();
  const { budget } = state.user;
  const left = budget - total;
  return `
    <h3>${lines[0].restaurant.name}</h3>${billRows(lines)}
    <div class="money"><i style="width:${Math.min(100, (total / budget) * 100)}%"></i></div>
    <p class="soft">${
      left >= 0
        ? U(`${rupees(left)} left of your ${rupees(budget)}`, `${rupees(budget)} में से ${rupees(left)} बचे`)
        : U(`${rupees(-left)} over your ${rupees(budget)}`, `${rupees(budget)} से ${rupees(-left)} ज़्यादा`)
    }</p>
    <button class="cta" data-do="review">${U(`Order for ${rupees(total)}`, `${rupees(total)} का ऑर्डर करें`)}</button>
    <button class="plain" data-share>${
      state.sharing ? U("Copy friends' link", "दोस्तों का लिंक कॉपी करें") : U("Order with friends", "दोस्तों के साथ मँगाएँ")
    }</button>`;
}

// ---- the photo that follows the pointer

let peeked = "";

export function peek(row) {
  const id = row?.dataset.d || "";
  if (id === peeked) return;
  peeked = id;
  const box = $("#peek");
  for (const old of [...box.children]) {
    old.classList.remove("on");
    setTimeout(() => old.remove(), 300);
  }
  $$("#rows .at").forEach((other) => other.classList.remove("at"));
  if (!id) return;

  row.classList.add("at");
  const dish = state.dishes.get(id);
  const at = row.getBoundingClientRect();
  const side = $("#menuside").getBoundingClientRect();
  const x = side.left - box.offsetWidth - 14;
  const beside = x > 8; // on a phone there is no room, so it goes above the list
  const y = beside
    ? Math.min(innerHeight - box.offsetHeight - 12, Math.max(12, at.y + at.height / 2 - box.offsetHeight / 2))
    : Math.max(8, side.top - box.offsetHeight - 10);
  box.style.left = `${beside ? x : innerWidth / 2 - box.offsetWidth / 2}px`;
  box.style.top = `${y}px`;

  const card = document.createElement("div");
  card.className = "glass";
  const allergens = words.allergensIn(dish);
  card.innerHTML = `
    <img src="${bowl(dish.name)}" alt=""><h3>${dishName(dish.name)}</h3>
    <p class="soft">${words.spiceName(dish)}, ${dish.eta_minutes} ${U("min", "मिनट")}${
      allergens ? `<br>${U(`Contains ${allergens}`, `इसमें है: ${allergens}`)}` : ""
    }</p>`;
  box.append(card);
  card.offsetWidth; // lets the pop-in animation start
  card.classList.add("on");
}

let hinted = false;

export function showHint() {
  if (hinted) return;
  hinted = true;
  setTimeout(() => {
    const hint = document.createElement("p");
    hint.id = "hint";
    hint.textContent = matchMedia("(hover: none)").matches
      ? U("Tap a dish to see its photo and details", "फ़ोटो और जानकारी के लिए डिश पर टैप करें")
      : U("Hover over a dish to see its photo. Click it for details.", "फ़ोटो के लिए डिश पर माउस ले जाएँ। जानकारी के लिए क्लिक करें।");
    $("#menuside").append(hint);
    setTimeout(() => hint.remove(), 7000);
  }, 900);
}

export function startSideList() {
  const rows = $("#rows");
  rows.addEventListener("pointerover", (event) => {
    if (event.pointerType !== "touch") peek(event.target.closest("li"));
  });
  rows.addEventListener("scroll", () => peek());
  rows.addEventListener("focusin", (event) => peek(event.target.closest("li")));
  $("#menuside").addEventListener("pointerleave", () => peek());
}
