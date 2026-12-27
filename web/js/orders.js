// Orders: the live map, the bill, cancelling, and the updates the server pushes.

import { $, $$, announce, rupees, safe, state, toast } from "./core.js";
import { api, events } from "./api.js";
import * as words from "./words.js";
import { S, U, dishName, foodOf } from "./words.js";
import * as shop from "./shop.js";
import { bowl } from "./shop.js";

// Demo speed: a whole delivery takes 4 minutes, so the minutes left run down faster
const DELIVERY_SECONDS = 240;
const CANCEL_SECONDS = 90;

const STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const CARPET_AT = [1, 4, 9, 32, 56]; // where the carpet is at each stage, in %

export const stageOf = (order) => STAGES.indexOf(order.status);
export const isLive = (order) => order && !["DELIVERED", "CANCELLED"].includes(order.status);
const age = (order) => (Date.now() - order.startedAt) / 1000;
export const secondsToCancel = (order) =>
  isLive(order) && stageOf(order) < 2 ? Math.max(0, Math.ceil(CANCEL_SECONDS - age(order))) : 0;
export const minutesLeft = (order) =>
  Math.max(1, Math.ceil(order.eta_minutes * (1 - age(order) / DELIVERY_SECONDS)));

// What Genie says at each stage, in the chat language
export const stageLine = (stage) =>
  [
    S("We sent your order to the kitchen.", "आपका ऑर्डर रेस्टोरेंट को भेज दिया है।", "Aapka order restaurant ko bhej diya hai."),
    S("The restaurant accepted your order.", "रेस्टोरेंट ने आपका ऑर्डर ले लिया है।", "Restaurant ne order accept kar liya hai."),
    S("Your food is being cooked now.", "आपका खाना बन रहा है।", "Aapka khana ban raha hai."),
    S("I'm on my carpet with your food!", "मैं अपने कालीन पर आपका खाना लेकर आ रहा हूँ!", "Main apne carpet par aapka khana lekar aa raha hoon!"),
    S("Delivered. Enjoy your meal!", "खाना पहुँच गया। मज़े से खाइए!", "Khana pahunch gaya. Enjoy kijiye!"),
  ][stage];

const pageLine = (stage) =>
  [
    U("We sent your order to the kitchen.", "आपका ऑर्डर रेस्टोरेंट को भेज दिया है।"),
    U("The restaurant accepted your order.", "रेस्टोरेंट ने आपका ऑर्डर ले लिया है।"),
    U("Your food is being cooked.", "आपका खाना बन रहा है।"),
    U("Genie is flying to you with your food.", "जिनी आपका खाना लेकर उड़ रहा है।"),
    U("Delivered. Enjoy your meal!", "खाना पहुँच गया। मज़े से खाइए!"),
  ][stage];

const stepNames = () =>
  U(
    ["Placed", "Accepted", "Being cooked", "On the way", "Delivered"],
    ["ऑर्डर हुआ", "स्वीकार हुआ", "बन रहा है", "रास्ते में", "पहुँच गया"],
  );

// ---- keeping the list up to date

export function keepOrder(order) {
  order.startedAt = Date.now() - order.age_seconds * 1000;
  const index = state.orders.findIndex((old) => old.id === order.id);
  const old = state.orders[index];
  if (index < 0) state.orders.unshift(order);
  else state.orders[index] = order;
  if (state.page === "orders") index < 0 ? drawOrders() : drawProgress();
  if (old && old.status !== order.status) announce("order-moved", order);
}

export async function loadOrders() {
  state.orders = [];
  const [orders] = await Promise.all([api("GET", "/orders"), loadUsual()]);
  orders.reverse().forEach(keepOrder);
  if (state.orders.some(isLive)) watch();
}

export async function loadUsual() {
  const meal = await api("GET", "/orders/usual").catch(() => null);
  state.usual = meal && !meal.problems.length ? meal : null;
}

// The server pushes every new stage. One connection is enough for all orders.
let watching = false;

export async function watch() {
  if (watching) return;
  watching = true;
  try {
    for await (const order of events("GET", "/orders/live")) keepOrder(order);
  } catch (error) {
    console.warn("Live tracking stopped", error);
  }
  watching = false;
  if (state.orders.some(isLive)) setTimeout(watch, 3000); // the connection was lost
}

export async function cancelOrder(order) {
  try {
    keepOrder(await api("POST", `/orders/${order.id}/cancel`));
  } catch (error) {
    toast(safe(error.message));
  }
}

// ---- the page

function skyline() {
  // Three rows of buildings. The sizes look random but are the same every time.
  const row = (top, colour, seed) => {
    let path = `M-20 400V${top}`;
    for (let x = -20, n = seed; x < 820; ) {
      n = (n * 73 + 41) % 97;
      const width = 30 + (n % 44);
      const roof = top - ((n * 7) % 80);
      path += n % 5 === 0 ? `V${roof}q${width / 2} -${width * 0.9} ${width} 0` : `V${roof}h${width}`;
      x += width;
    }
    return `<path d="${path}V400z" fill="${colour}"/>`;
  };
  const mist = (y) => `<rect y="${y}" width="800" height="${400 - y}" fill="url(#mist)"/>`;
  return `
    <svg viewBox="0 0 800 400" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
      <defs>
        <radialGradient id="sun"><stop offset="0" stop-color="#fffaf0"/>
          <stop offset=".25" stop-color="#fff0d4" stop-opacity=".9"/>
          <stop offset="1" stop-color="#ffe9cf" stop-opacity="0"/></radialGradient>
        <linearGradient id="mist" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#fff" stop-opacity="0"/>
          <stop offset="1" stop-color="#fff6ee" stop-opacity=".85"/></linearGradient>
      </defs>
      <circle cx="590" cy="150" r="170" fill="url(#sun)"/>
      ${row(300, "#c4d5de", 5)}${mist(200)}${row(335, "#a5bfca", 23)}${mist(240)}${row(372, "#7fa2ae", 61)}${mist(300)}
    </svg>
    <i class="cloud" style="left:6%;top:20%;width:24%;height:9%"></i>
    <i class="cloud" style="left:15%;top:14%;width:14%;height:12%"></i>
    <i class="cloud" style="left:62%;top:52%;width:28%;height:9%;animation-duration:34s"></i>`;
}

export const billRows = (items) =>
  items
    .map(
      (item) => `<div class="row"><b>${item.quantity}</b><span>${dishName(item.name)}</span>
        <b>${rupees(item.price * item.quantity)}</b></div>`,
    )
    .join("");

// A group order: each person's dishes, with their own total
export const peopleRows = (people) =>
  people
    .map(
      (person) => `<div class="person"><h4>${safe(person.name)}${person.mine ? ` (${U("you", "आप")})` : ""}</h4>
        ${billRows(person.items)}
        <div class="row part"><span>${U(`${safe(person.name)}'s total`, `${safe(person.name)} का कुल`)}</span><b>${rupees(person.total)}</b></div></div>`,
    )
    .join("");

export function drawOrders() {
  const [order, ...earlier] = state.orders;
  if (!order) {
    $("#page-orders").innerHTML = `
      <div style="text-align:center;padding:40px 0 120px">
        <img src="/static/img/genie.webp" alt="" width="250" class="float" style="margin:auto">
        <h2>${U("No orders yet", "अभी कोई ऑर्डर नहीं")}</h2>
        <p style="margin:8px 0 18px">${U("Order something, then watch Genie fly it to your door.", "कुछ मँगाइए, फिर जिनी को उड़कर आते देखिए।")}</p>
        <button class="cta" data-go="home">${U("Find food", "खाना देखें")}</button>
      </div>`;
    return;
  }
  const address = safe(order.address);
  $("#page-orders").innerHTML = `
    <div id="live">
      <div>
        <h2 id="now" style="font-size:2.5rem"></h2>
        <p class="soft" style="margin:6px 0 20px">${U(`${order.restaurant_name} to ${address}`, `${order.restaurant_name} से ${address}`)}</p>
        <p id="eta"><b></b><span class="soft">${U("until it reaches you", "में पहुँचेगा")}</span></p>
        <div id="scene" role="img" aria-label="Genie flying your food on a carpet over the city">
          ${skyline()}
          <span class="pin" style="left:16px">${order.restaurant_name}</span>
          <span class="pin" style="right:16px">${U("Your home", "आपका घर")}</span>
          <div id="rider"><img src="/static/img/carpet.webp" alt=""></div>
        </div>
        <ol id="steps">${stepNames().map((name) => `<li>${name}</li>`).join("")}</ol>
        <p class="soft small">${U(
          "Demo speed: this delivery is simulated and takes about 4 minutes.",
          "डेमो स्पीड: यह डिलीवरी सिर्फ़ दिखाने के लिए है और करीब 4 मिनट में पूरी होती है।",
        )}</p>
        <div id="late" class="glass">
          <div id="ring">
            <svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="27"/><circle id="arc" cx="32" cy="32" r="27"/></svg>
            <b id="secs"></b>
          </div>
          <div><h3 id="lateh"></h3><p id="latep"></p></div>
          <button class="plain" id="stop">${U("Cancel order", "ऑर्डर कैंसल करें")}</button>
        </div>
        ${moreFood(order)}
        <button class="plain" data-go="home" style="margin-top:16px">${U("Order more", "और मँगाएँ")}</button>
        ${earlier.length ? earlierOrders(earlier) : ""}
      </div>
      ${bill(order, address)}
    </div>`;
  drawProgress();
}

function moreFood(order) {
  const { dishes, goodMatch } = shop.nextIdeas(order);
  const title = goodMatch
    ? U(`Goes well with ${foodOf(order.items[0].name)}`, `${dishName(foodOf(order.items[0].name))} के साथ अच्छा`)
    : U("Top rated dishes", "सबसे अच्छी रेटिंग वाली डिश");
  return `
    <div id="more" class="glass" hidden>
      <h3>${U("Would you like to order something more?", "क्या कुछ और मँगाना चाहेंगे?")}</h3>
      <p class="soft">${title}</p>
      <div class="rail">${shop
        .foodsIn(dishes)
        .slice(0, 5)
        .map((food) => `<div><img src="${bowl(food)}" alt="">${dishName(food)}</div>`)
        .join("")}</div>
      <button class="cta" data-more-food>${U("Yes, I will order", "हाँ, और मँगाऊँगा")}</button>
    </div>`;
}

const earlierOrders = (orders) => `
  <h3 style="margin:32px 0 8px">${U("Earlier orders", "पिछले ऑर्डर")}</h3>
  ${orders
    .map((order) => {
      const status = order.status === "CANCELLED" ? U("Cancelled", "कैंसल") : stepNames()[stageOf(order)];
      return `<div class="row"><span>${order.restaurant_name}</span><span>${status}, ${rupees(order.total)}</span></div>`;
    })
    .join("")}`;

const bill = (order, address) => `
  <div class="bill glass">
    <p class="word">Twiggy</p>
    <h3>${U("Your bill", "आपका बिल")}</h3>
    <p class="soft">${order.restaurant_name}<br>${order.id}<br>
      ${new Date(order.placed_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</p>
    <div style="margin-top:12px">${order.people?.length ? peopleRows(order.people) : billRows(order.items)}
      <div class="row sum"><span>${order.people?.length ? U("Total for everyone", "सबका कुल") : U("Total", "कुल")}</span><b>${rupees(order.total)}</b></div></div>
    <p class="no" id="void" hidden>${U("Cancelled. Nothing to pay.", "कैंसल। कुछ नहीं देना है।")}</p>
    <p style="margin:12px 0"><b>${U("Delivery address", "डिलीवरी का पता")}</b><br><span class="soft">${address}</span></p>
    <button class="plain" id="print">${U("Print bill", "बिल प्रिंट करें")}</button>
  </div>`;

// Updates only the moving parts, once a second
export function drawProgress() {
  const [order] = state.orders;
  if (!order || !$("#rider")) return;
  const cancelled = order.status === "CANCELLED";
  const stage = stageOf(order);
  const left = secondsToCancel(order);
  const canCancel = left > 0;

  $("#eta").hidden = !isLive(order);
  $("#eta b").textContent = U(`${minutesLeft(order)} min`, `${minutesLeft(order)} मिनट`);
  $("#more").hidden = cancelled || stage < 3;
  $("#rider").style.setProperty("--at", `${CARPET_AT[Math.max(0, stage)]}%`);
  $("#now").textContent = cancelled ? U("Order cancelled", "ऑर्डर कैंसल हो गया") : pageLine(stage);
  $("#scene").classList.toggle("off", cancelled);
  $$("#steps li").forEach((step, i) => (step.className = !cancelled && i <= stage ? "ok" : ""));
  $("#stop").hidden = $("#ring").hidden = !canCancel;
  $("#late").dataset.live = canCancel ? 1 : "";
  $("#void").hidden = !cancelled;
  $("#secs").textContent = left;
  $("#arc").style.strokeDashoffset = 170 * (1 - left / CANCEL_SECONDS);

  let title = U("Your order is final", "आपका ऑर्डर पक्का है");
  let text = U(
    "The 90 seconds are over and your food is being made, so this order can't be cancelled now.",
    "90 सेकंड पूरे हो गए और खाना बन रहा है, इसलिए अब कैंसल नहीं हो सकता।",
  );
  if (cancelled) {
    title = U("Your order is cancelled", "आपका ऑर्डर कैंसल हो गया");
    text = U("There is nothing to pay.", "आपको कुछ नहीं देना है।");
  } else if (canCancel) {
    title = U("Changed your mind?", "मन बदल गया?");
    text = U(
      "You can cancel within 90 seconds of ordering. After that, the kitchen starts cooking.",
      "ऑर्डर के 90 सेकंड के अंदर कैंसल कर सकते हैं। उसके बाद खाना बनने लगता है।",
    );
  } else if (stage === 4) {
    text = U("Thank you for ordering with Twiggy.", "Twiggy से ऑर्डर करने के लिए धन्यवाद।");
  }
  $("#lateh").textContent = title;
  $("#latep").textContent = text;
}
