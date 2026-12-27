// Group orders: the owner shares a link, friends add dishes to the same cart.

import { $, announce, rupees, safe, state, toast } from "./core.js";
import { api } from "./api.js";
import * as cart from "./cart.js";
import * as words from "./words.js";
import { U, dishName } from "./words.js";
import { vegMark } from "./home.js";
import { peopleRows } from "./orders.js";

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
  const isDone = (list) => list.filter((friend) => friend.done).length;
  if (isDone(latest.friends) > isDone(state.friends)) return tellOwner(latest);
  if (key(friends) === key(state.friendItems) && isDone(latest.friends) === isDone(state.friends)) return;
  const names = [...new Set(friends.map((item) => item.added_by))].join(", ");
  cart.setCart(latest);
  if (names) toast(U(`${safe(names)} changed the shared cart`, `${safe(names)} ने कार्ट में बदलाव किया`));
}

// "Asha is done", with her name, and who is still choosing
function tellOwner(latest) {
  cart.setCart(latest);
  const names = (done) =>
    words.listOf(latest.friends.filter((friend) => friend.done === done).map((friend) => friend.name), U(" and ", " और "));
  const [ready, choosing] = [names(true), names(false)];
  const text = choosing
    ? U(`Done choosing: ${ready}. Still choosing: ${choosing}.`, `चुन लिया: ${ready}। अभी चुन रहे हैं: ${choosing}।`)
    : U(`Done choosing: ${ready}. You can place the order now.`, `चुन लिया: ${ready}। अब आप ऑर्डर कर सकते हैं।`);
  toast(safe(text));
  announce("friends-ready", text);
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

// Gets the newest state. Returns false if there is nothing to show
async function load() {
  if (!code) return false;
  try {
    const latest = await api("GET", `/group/${encodeURIComponent(code)}`);
    if (!code) return false; // closed while we were waiting for the answer
    group = latest;
    return true;
  } catch (error) {
    if (!error.status) return false; // no internet for a moment, so try again later
    $("#group").close();
    leave();
    toast(safe(error.message));
    return false;
  }
}

// Also while the box is closed, so a friend hears when the order is placed
async function lookForOrder() {
  if (!group || document.hidden || !state.user) return;
  const wasOpen = group.open;
  if (!(await load())) return;
  if (wasOpen && !group.open) {
    toast(U(`${safe(group.owner)} placed the group order!`, `${safe(group.owner)} ने ग्रुप ऑर्डर कर दिया!`));
    return openGroup();
  }
  if ($("#group").open) draw();
}

export async function openGroup() {
  if (!(await load())) return;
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

export async function imDone() {
  try {
    group = await api("POST", `/group/${encodeURIComponent(code)}/done`);
    draw();
    $("#group").scrollTop = 0;
  } catch (error) {
    toast(safe(error.message));
  }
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

// The lines of the group, sorted into people
function people() {
  const found = [];
  for (const line of group.lines) {
    let person = found.at(-1);
    if (!person || person.name !== line.added_by || person.mine !== line.mine) {
      person = { name: line.added_by, mine: line.mine, items: [], total: 0 };
      found.push(person);
    }
    person.items.push(line);
    person.total += line.price * line.quantity;
  }
  return found;
}

function doneButton(owner) {
  if (group.you_are_done) {
    return `<p class="ready" role="status">✓ ${U(
      `We told ${owner} that you're done. Now ${owner} has to place the order. You can still change your dishes.`,
      `हमने ${owner} को बता दिया है। अब ऑर्डर ${owner} करेंगे। आप अपनी डिश अभी भी बदल सकते हैं।`,
    )}</p>`;
  }
  if (!group.lines.some((line) => line.mine)) return "";
  return `<button class="cta" data-im-done style="width:100%;margin:12px 0">${U(`I'm done, tell ${owner} to order`, `मेरा हो गया, ${owner} को बताएँ`)}</button>`;
}

function draw() {
  const owner = safe(group.owner);
  const place = group.restaurant;
  const box = $("#group");
  const scroll = box.scrollTop;
  const byDiet = (a, b) => Boolean(a.blocked_reason) - Boolean(b.blocked_reason) || b.rating - a.rating;
  const lines = `${peopleRows(people())}
    <div class="row sum"><span>${U("Total for everyone", "सबका कुल")}</span><b>${rupees(group.total)}</b></div>`;
  box.innerHTML = `
    <div class="head"><h2>${U(`${owner}'s group order`, `${owner} का ग्रुप ऑर्डर`)}</h2>
      <button class="plain" data-leave-group>${U("Close", "बंद करें")}</button></div>
    ${
      group.open
        ? `<p style="margin:8px 0">${U(
            `Add what you want from ${place.name}. We check it against your own diet and allergies. <b>Only ${owner} can place the order.</b>`,
            `${place.name} से जो चाहिए, जोड़िए। हम आपकी पसंद और एलर्जी का ध्यान रखते हैं। <b>ऑर्डर सिर्फ़ ${owner} कर सकते हैं।</b>`,
          )}</p>
          ${lines}${doneButton(owner)}
          <div class="cgrid one"><ul>${[...place.dishes].sort(byDiet).map(menuRow).join("")}</ul></div>`
        : `<img src="/static/img/carpet.webp" alt="" width="260" style="margin:20px auto"><h3>${U(...STATUS[group.order_status])}</h3>
          <p class="soft">${U(`${owner} placed the order for everyone.`, `${owner} ने सबका ऑर्डर कर दिया है।`)}</p>${group.lines.length ? lines : ""}`
    }`;
  box.scrollTop = scroll;
}

export function leaveGroup() {
  $("#group").close();
  // Someone who added food still wants to know when the order is placed
  if (!group?.open || !group.lines.some((line) => line.mine)) leave();
}

export function startGroups() {
  setInterval(() => {
    lookForFriends();
    lookForOrder();
  }, LOOK_AGAIN);
}
