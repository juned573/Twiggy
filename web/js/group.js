// Group orders: the owner shares a link, friends add dishes to the same cart.

import { $, announce, rupees, safe, state, toast } from "./core.js";
import { api } from "./api.js";
import * as cart from "./cart.js";
import * as words from "./words.js";
import { U, dishName } from "./words.js";
import { vegMark } from "./home.js";

const LOOK_AGAIN = 5000; // milliseconds between checks for changes

// ---- the owner

export async function shareCart() {
  await cart.whenSaved();
  try {
    const { code } = await api("POST", "/group");
    state.sharing = code;
    announce("cart");
    const link = `${location.origin}/?group=${code}`;
    if (navigator.share && matchMedia("(hover: none)").matches) {
      await navigator.share({ title: "Twiggy", text: U("Add your food to our order", "हमारे ऑर्डर में अपना खाना जोड़ो"), url: link });
    } else {
      await navigator.clipboard.writeText(link);
      toast(U("Link copied. Send it to your friends!", "लिंक कॉपी हो गया। दोस्तों को भेजिए!"));
    }
  } catch (error) {
    // Copying can be blocked. The link is in the cart box too.
    if (error.status) toast(safe(error.message));
  }
}

export async function stopSharing() {
  cart.setCart(await api("DELETE", "/group"));
  state.sharing = null;
  announce("cart");
}

// Friends may add something at any moment
async function lookForFriends() {
  if (!state.sharing || document.hidden) return;
  const latest = await api("GET", "/cart").catch(() => null);
  if (!latest) return;
  const key = (items) => JSON.stringify(items.map((item) => [item.dish_id, item.quantity, item.added_by]));
  const friends = latest.items.filter((item) => item.added_by);
  if (key(friends) === key(state.friendItems)) return;
  const names = [...new Set(friends.map((item) => item.added_by))].join(", ");
  cart.setCart(latest);
  if (names) toast(U(`${safe(names)} changed the shared cart`, `${safe(names)} ने कार्ट में बदलाव किया`));
}

// ---- a friend

let code = sessionStorage.twiggyGroup || null;
let group = null;

// The link has ?group=... in it. Keep it until the friend has logged in.
export function rememberLink() {
  const found = new URLSearchParams(location.search).get("group");
  if (!found) return;
  code = sessionStorage.twiggyGroup = found;
  history.replaceState(null, "", "/");
}

export const isGuest = () => Boolean(code);

export async function openGroup() {
  if (!code) return;
  try {
    const latest = await api("GET", `/group/${encodeURIComponent(code)}`);
    if (!code) return; // closed while we were waiting for the answer
    group = latest;
  } catch (error) {
    leave();
    return toast(safe(error.message));
  }
  if (group.you_are_owner) {
    leave();
    return cart.openCart();
  }
  draw();
  if (!$("#group").open) $("#group").showModal();
}

function leave() {
  code = group = null;
  delete sessionStorage.twiggyGroup;
}

const myQuantity = (id) =>
  group.lines.find((line) => line.mine && line.dish_id === id)?.quantity || 0;

export async function changeGroup(id, by) {
  try {
    group = await api("PUT", `/group/${encodeURIComponent(code)}/items`, {
      dish_id: id,
      quantity: Math.max(0, myQuantity(id) + by),
    });
    draw();
  } catch (error) {
    toast(safe(error.message));
    openGroup();
  }
}

function menuRow(dish) {
  const problem = words.problemWith(dish);
  const quantity = myQuantity(dish.id);
  const buttons = quantity
    ? `<span class="qty"><button data-group-add="${dish.id}" data-n="-1" aria-label="One less">−</button>
        <span>${quantity}</span><button data-group-add="${dish.id}" data-n="1" aria-label="One more">+</button></span>`
    : `<button class="pick" data-group-add="${dish.id}" data-n="1" aria-label="Add ${dish.name}">${U("Add", "जोड़ें")}</button>`;
  return `
    <li class="${problem ? "off" : ""}">
      <div>${vegMark(dish.veg_type)}<b>${dishName(dish.name)}</b>
        <small>${problem ? `<span class="no">${problem}</span>` : `★ ${dish.rating}, ${words.spiceName(dish)}`}</small></div>
      <b>${rupees(dish.price)}</b>${problem ? "<i></i>" : buttons}
    </li>`;
}

const STATUS = {
  PLACED: ["The order is placed!", "ऑर्डर हो गया!"],
  ACCEPTED: ["The restaurant accepted the order.", "रेस्टोरेंट ने ऑर्डर ले लिया है।"],
  PREPARING: ["The food is being cooked.", "खाना बन रहा है।"],
  OUT_FOR_DELIVERY: ["Genie is on the way with the food!", "जिनी खाना लेकर आ रहा है!"],
  DELIVERED: ["Delivered. Enjoy your meal!", "खाना पहुँच गया। मज़े से खाइए!"],
  CANCELLED: ["This order was cancelled.", "यह ऑर्डर कैंसल हो गया।"],
};

function draw() {
  const owner = safe(group.owner);
  const place = group.restaurant;
  const box = $("#group");
  const scroll = box.scrollTop;
  const byDiet = (a, b) => Boolean(a.blocked_reason) - Boolean(b.blocked_reason) || b.rating - a.rating;
  const lines = group.lines
    .map(
      (line) => `<div class="row"><b>${line.quantity}</b>
        <span>${dishName(line.name)} <span class="soft">(${line.mine ? U("you", "आप") : safe(line.added_by)})</span></span>
        <b>${rupees(line.price * line.quantity)}</b></div>`,
    )
    .join("");
  box.innerHTML = `
    <div class="head"><h2>${U(`${owner}'s group order`, `${owner} का ग्रुप ऑर्डर`)}</h2>
      <button class="plain" data-leave-group>${U("Close", "बंद करें")}</button></div>
    ${
      group.open
        ? `<p style="margin:8px 0">${U(
            `Add what you want from ${place.name}. We check it against your own diet and allergies. ${owner} places the order.`,
            `${place.name} से जो चाहिए, जोड़िए। हम आपकी पसंद और एलर्जी का ध्यान रखते हैं। ऑर्डर ${owner} करेंगे।`,
          )}</p>
          ${lines}<div class="row sum"><span>${U("Total for everyone", "सबका कुल")}</span><b>${rupees(group.total)}</b></div>
          <div class="cgrid one"><ul>${[...place.dishes].sort(byDiet).map(menuRow).join("")}</ul></div>`
        : `<img src="/static/img/carpet.webp" alt="" width="260" style="margin:20px auto"><h3>${U(...STATUS[group.order_status])}</h3>`
    }`;
  box.scrollTop = scroll;
}

export function leaveGroup() {
  $("#group").close();
  leave();
}

export function startGroups() {
  setInterval(() => {
    lookForFriends();
    if (group && $("#group").open && !document.hidden) openGroup();
  }, LOOK_AGAIN);
}
