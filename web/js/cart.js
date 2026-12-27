// The cart: adding, removing, the cart box, and ordering from it.

import { $, $$, announce, calm, clock, rupees, safe, state, toast } from "./core.js";
import { api } from "./api.js";
import * as words from "./words.js";
import { U, foodOf } from "./words.js";
import * as shop from "./shop.js";
import { bowl } from "./shop.js";
import { quantityButtons } from "./home.js";

let lastAdded = null; // the id of the newest dish

// The dish to offer when the cart is over budget
export const newestDish = () =>
  state.cart.has(lastAdded)
    ? state.dishes.get(lastAdded)
    : shop.cartLines().findLast((line) => !line.friend);

// Takes the cart that the server sent
export function setCart(cart) {
  const mine = cart.items.filter((item) => !item.added_by);
  const added = mine.find((item) => !state.cart.has(item.dish_id));
  if (added) lastAdded = added.dish_id;
  state.cart = new Map(mine.map((item) => [item.dish_id, item.quantity]));
  state.friendItems = cart.items.filter((item) => item.added_by);
  state.friends = cart.friends || [];
  state.sharing = cart.shared_code;
  announce("cart");
}

// After an order: the server has emptied it already
export function clearCart() {
  setCart({ items: [], shared_code: null });
}

export const loadCart = async () => setCart(await api("GET", "/cart"));

// ---- changing it

let saving = Promise.resolve(); // changes are sent one after another

function save(path, body, method = "PUT") {
  saving = saving
    .then(() => api(method, path, body))
    .catch(async (error) => {
      toast(safe(error.message));
      await loadCart(); // show what the server really has
    });
  return saving;
}

// Shows the change at once and saves it behind the scenes. Returns false if refused.
export function change(id, by, photo) {
  const dish = state.dishes.get(id);
  const from = shop.cartRestaurant();
  if (by > 0 && !shop.canOrder(dish)) {
    toast(words.problemWith(dish) || U("This restaurant is closed.", "यह रेस्टोरेंट अभी बंद है।"));
    return false;
  }
  if (by > 0 && from && from !== dish.restaurant) {
    announce("other-restaurant", { dish, from });
    return false;
  }
  if (by > 0 && photo) flyToCart(photo);
  const quantity = Math.min(50, Math.max(0, (state.cart.get(id) || 0) + by));
  if (by > 0) lastAdded = id;
  noticeClosedAt = ""; // the user saw the notice for another cart
  if (quantity) state.cart.set(id, quantity);
  else state.cart.delete(id);
  announce("cart");
  if (by > 0) announce("dish-added", { dish, quantity: by });
  else if (!shop.cartLines().length) announce("cart-emptied");
  else announce("dish-removed", { dish, left: quantity });
  save("/cart/items", { dish_id: id, quantity });
  return true;
}

export const remove = (id) => change(id, -state.cart.get(id));

export function empty({ quiet = false } = {}) {
  state.cart.clear();
  state.friendItems = [];
  announce("cart");
  if (!quiet) announce("cart-emptied");
  return save("/cart", undefined, "DELETE");
}

// Empties the cart, then starts a new one with this dish
export function swapTo(id) {
  empty({ quiet: true });
  $("#toast").hidden = true;
  change(id, 1);
}

export const whenSaved = () => saving;

function flyToCart(photo) {
  const target = [$("#bag"), $("#tabs [data-go=cart]")].find((button) => button.offsetWidth);
  if (!target || calm) return;
  const from = photo.getBoundingClientRect();
  const to = target.getBoundingClientRect();
  const copy = photo.cloneNode();
  copy.style.cssText = `position:fixed;z-index:70;left:${from.x}px;top:${from.y}px;width:${from.width}px;
    height:${from.height}px;border-radius:50%;margin:0;object-fit:cover`;
  document.body.append(copy);
  const x = to.x + to.width / 2 - from.x - from.width / 2;
  const y = to.y + to.height / 2 - from.y - from.height / 2;
  copy.animate([{}, { transform: `translate(${x}px, ${y}px) scale(.12) rotate(200deg)` }], {
    duration: 650,
    easing: "cubic-bezier(.5, -.2, .8, .6)",
  }).onfinish = () => {
    copy.remove();
    target.classList.remove("bump");
    target.offsetWidth; // restarts the animation
    target.classList.add("bump");
  };
}

// ---- the numbers in the header, and the over-budget notice

let noticeClosedAt = ""; // the total and budget when the user closed the notice
const nowAt = () => `${shop.cartTotal()} of ${state.user.budget}`;

export function drawBadges() {
  const count = shop.cartCount();
  const total = shop.cartTotal();
  const { budget, allergens } = state.user;
  const cart = U("Cart", "कार्ट");
  $("#bag").textContent = $("#gcart").textContent = cart + (count ? ` ${count}, ${rupees(total)}` : "");
  $("#tabs [data-go=cart]").textContent = cart + (count ? ` (${count})` : "");
  const names = allergens.map(words.allergenName).join(", ").toLowerCase();
  $("#mwho").textContent = $("#gwho").textContent =
    U("Budget", "बजट") + ` ${rupees(budget)}` + (names ? U(`, no ${names}`, `, बिना ${names}`) : "");

  const over = total - budget;
  if (over <= 0) noticeClosedAt = "";
  const newest = over > 0 && newestDish();
  for (const notice of $$(".over")) {
    notice.hidden = over <= 0 || noticeClosedAt === nowAt();
    notice.querySelector("span").textContent = U(
      `Your cart is ${rupees(over)} over your budget of ${rupees(budget)}.`,
      `आपका कार्ट ${rupees(budget)} के बजट से ${rupees(over)} ऊपर है।`,
    );
    const remove = notice.querySelector("[data-rm]");
    remove.hidden = !newest;
    if (!newest) continue;
    const food = words.dishName(foodOf(newest.name));
    remove.dataset.rm = newest.id;
    remove.textContent = U(`Remove ${food}`, `${food} हटाएँ`);
    notice.querySelector(".keep").textContent = U("Keep it", "रहने दें");
  }
}

export function closeNotice() {
  noticeClosedAt = nowAt();
  drawBadges();
}

// ---- the cart box. The server gives a confirmation id for exactly this cart.

let preview = null; // {id, expires} or null
let askAgain = false; // over budget or above Rs 2,000 the user confirms twice

async function getPreview() {
  preview = null;
  askAgain = false;
  if (!shop.cartLines().length || !state.user.address) return;
  await whenSaved();
  try {
    const result = await api("POST", "/orders/preview");
    preview = { id: result.confirmation_id, expires: Date.parse(result.expires_at) };
  } catch (error) {
    toast(safe(error.message));
  }
}

let refreshing;
export async function openCart() {
  drawCart();
  if (!$("#cart").open) $("#cart").showModal();
  await getPreview();
  drawCart();
}

// Called after every change while the box is open
export function refreshCart() {
  if (!$("#cart").open) return;
  preview = null;
  askAgain = false;
  drawCart();
  clearTimeout(refreshing);
  refreshing = setTimeout(() => $("#cart").open && openCart(), 500);
}

function drawCart() {
  const lines = shop.cartLines();
  const box = $("#cart");
  const scroll = box.scrollTop;
  box.innerHTML = `
    <div class="head"><h2>${U("Your cart", "आपका कार्ट")}</h2>
      <button class="plain" data-close>${U("Close", "बंद करें")}</button></div>
    ${lines.length ? fullCart(lines) : emptyCart()}`;
  box.scrollTop = scroll;
  tick();
}

const emptyCart = () => `
  <img src="/static/img/genie.webp" alt="" width="200" style="margin:20px auto">
  <p style="margin-bottom:16px">${U(
    "Your cart is empty. Add a dish, or ask Genie to help.",
    "आपका कार्ट खाली है। कोई डिश जोड़िए या जिनी से पूछिए।",
  )}</p>
  <button class="cta" data-go="genie">${U("Ask Genie", "जिनी से पूछें")}</button>
  <button class="plain" data-go="home">${U("Explore the main page", "मुख्य पेज देखें")}</button>`;

function fullCart(lines) {
  const total = shop.cartTotal();
  const time = shop.timeFor(lines);
  const { budget, address } = state.user;
  const place = lines[0].restaurant;
  return `
    <h3>${place.name}</h3>
    <p class="soft" style="margin-bottom:10px">${U(
      `Arrives in about ${time.total} minutes: ${time.cook} to cook, ${time.travel} to deliver`,
      `करीब ${time.total} मिनट: बनने में ${time.cook}, पहुँचने में ${time.travel}`,
    )}</p>
    ${lines
      .map(
        (line) => `
        <div class="row" style="align-items:center">
          <span>${words.dishName(line.name)}<br><span class="soft">${rupees(line.price * line.quantity)}</span><br>
            ${
              line.friend
                ? `<b>${U("Added by", "जोड़ा:")} ${safe(line.friend)}</b></span><b>${line.quantity}</b>`
                : `<button class="rm" data-rm="${line.id}">${U("Remove", "हटाएँ")}</button></span>${quantityButtons(line)}`
            }
        </div>`,
      )
      .join("")}
    ${suggestions(lines)}
    <div class="row sum"><span>${U("To pay", "कुल देना है")}</span><b>${rupees(total)}</b></div>
    ${
      total > budget
        ? `<p class="no">${U(
            `This is ${rupees(total - budget)} over your budget.`,
            `यह बजट से ${rupees(total - budget)} ज़्यादा है।`,
          )}</p>`
        : ""
    }
    <div class="ad">
      <div><b>${U("Deliver to", "पता")}</b><br>${safe(address) || U("No address yet", "अभी पता नहीं है")}</div>
      <button class="plain" data-go="address">${address ? U("Change", "बदलें") : U("Add", "जोड़ें")}</button>
    </div>
    ${
      askAgain
        ? `<p class="no" role="alert" style="margin-bottom:10px">${
            total > budget
              ? U(
                  `Do you want to go ${rupees(total - budget)} over your budget?`,
                  `क्या आप बजट से ${rupees(total - budget)} ऊपर जाना चाहते हैं?`,
                )
              : U(
                  "This order is above ₹2,000. Please confirm once more.",
                  "यह ऑर्डर ₹2,000 से ऊपर है। एक बार और हाँ कहिए।",
                )
          }</p>`
        : ""
    }
    <button class="cta" id="pay" style="width:100%">${payLabel(total, address)}</button>
    ${askAgain && total > budget ? `<button class="plain wide" data-stay>${U("No, stay in my budget", "नहीं, बजट में ही रखें")}</button>` : ""}
    <p class="soft" style="margin-top:10px">${U(
      "After ordering, you have 90 seconds to cancel.",
      "ऑर्डर के बाद कैंसल करने के लिए 90 सेकंड मिलते हैं।",
    )} <span id="chold"></span></p>
    ${sharePart()}
    <button class="plain wide" data-r="${place.id}">${U(`Add more from ${place.name}`, `${place.name} से और जोड़ें`)}</button>
    <button class="plain wide" data-go="home">${U("Explore the main page", "मुख्य पेज देखें")}</button>
    <p class="soft small">${U(
      "One order comes from one restaurant. After this order, you can order from any other.",
      "एक ऑर्डर एक ही रेस्टोरेंट से होता है। इसके बाद आप किसी और रेस्टोरेंट से मँगा सकते हैं।",
    )}</p>
    <button class="rm" data-empty>${U("Empty cart", "कार्ट खाली करें")}</button>`;
}

const friendList = () =>
  state.friends
    .map(
      ({ name, done }) => `<div class="friend">${done ? "✓" : "…"} <b>${safe(name)}</b>
        ${done ? U("is done", "ने चुन लिया") : U("is still choosing", "अभी चुन रहे हैं")}</div>`,
    )
    .join("");

function sharePart() {
  if (!state.sharing) {
    return `<button class="plain wide" data-share>${U("Order with friends: share this cart", "दोस्तों के साथ: यह कार्ट शेयर करें")}</button>`;
  }
  const link = `${location.origin}/?group=${state.sharing}`;
  return `
    <div class="ad share"><div><b>${U("Shared with friends", "दोस्तों के साथ शेयर")}</b><br>
      <span class="soft">${link}</span>${friendList()}</div>
      <button class="plain" data-share>${U("Copy link", "लिंक कॉपी करें")}</button>
      <button class="rm" data-unshare>${U("Stop sharing", "शेयर बंद करें")}</button></div>`;
}

function payLabel(total, address) {
  if (!address) return U("Add address", "पता जोड़ें");
  if (askAgain && total > state.user.budget) {
    return U(`Yes, go over budget: ${rupees(total)}`, `हाँ, बजट से ऊपर चलेगा: ${rupees(total)}`);
  }
  return askAgain
    ? U(`Yes, confirm again for ${rupees(total)}`, `हाँ, पक्का ऑर्डर करें, ${rupees(total)}`)
    : U(`Yes, order for ${rupees(total)}`, `हाँ, ऑर्डर करें, ${rupees(total)}`);
}

function suggestions(lines) {
  const ideas = shop.matches(lines.at(-1), { fill: true }).slice(0, 5);
  if (!ideas.length) return "";
  return `
    <h3 style="margin:16px 0 8px">${U("What else would you like?", "और क्या लेना चाहेंगे?")}</h3>
    <div class="rail mates">
      ${ideas
        .map(
          (dish) => `<button data-q="${dish.id}" data-n="1" aria-label="Add ${dish.name}">
            <img src="${bowl(dish.name)}" alt="">${words.dishName(foodOf(dish.name))}<br>
            <span class="soft">+ ${rupees(dish.price)}</span></button>`,
        )
        .join("")}
    </div>`;
}

// The countdown under the button
export function tick() {
  const note = $("#chold");
  if (!note || !$("#cart").open || !preview) return;
  const left = preview.expires - Date.now();
  note.textContent =
    left > 0
      ? U(`This preview is valid for ${clock(left)}.`, `यह ${clock(left)} तक मान्य है।`)
      : U(
          "This preview expired after 10 minutes. Press the button to refresh it.",
          "10 मिनट पूरे हो गए। ताज़ा करने के लिए बटन दबाइए।",
        );
}

// Nothing was ordered yet, so the user only has to make the cart smaller
export function stayInBudget() {
  openCart();
  const over = rupees(shop.cartTotal() - state.user.budget);
  toast(
    U(
      `Nothing is ordered. Remove a dish or two to save ${over}.`,
      `कुछ ऑर्डर नहीं हुआ। ${over} कम करने के लिए कोई डिश हटाइए।`,
    ),
  );
}

let paying = false;

export async function pay() {
  if (!state.user.address) return announce("address-needed");
  if (paying) return;
  if (!preview || preview.expires < Date.now()) return openCart();
  paying = true;
  $("#pay").disabled = true;
  try {
    const result = await api("POST", "/orders", { confirmation_id: preview.id });
    if (result.placed) {
      clearCart();
      announce("ordered", { order: result.order });
      $("#cart").close();
    } else {
      askAgain = true;
      preview.id = result.confirmation_id;
      drawCart();
    }
  } catch (error) {
    toast(safe(error.message));
    await loadCart();
    await openCart();
  } finally {
    paying = false;
    if ($("#pay")) $("#pay").disabled = false;
  }
}
