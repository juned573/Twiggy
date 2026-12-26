// The boxes that open above the page: a full menu, one dish, and plain information.

import { $, closeOnOutsideClick, rupees, safe, state } from "./core.js";
import * as words from "./words.js";
import { U, foodOf } from "./words.js";
import * as shop from "./shop.js";
import { bowl } from "./shop.js";
import { INGREDIENTS } from "./food.js";
import { quantityButtons, vegMark } from "./home.js";

export function showInfo(html) {
  $("#info").innerHTML =
    html + `<button class="cta" data-close style="margin-top:20px">${U("Close", "बंद करें")}</button>`;
  if (!$("#info").open) $("#info").showModal();
}

export async function showCredits() {
  const photos = await (await fetch("/static/credits.json")).json();
  showInfo(
    `<h2>Photo credits</h2>
    <p style="margin:8px 0 14px">Food photos are from Wikimedia Commons, cropped and brightened.
      Bowls and thali are composed from them.</p>` +
      photos
        .map(
          (photo) => `<p style="margin-bottom:6px">
            <a href="${safe(photo.page)}" target="_blank" rel="noopener">${safe(photo.name)}</a>
            <span class="soft">${safe(photo.author || "Unknown author")}, ${safe(photo.license)}</span></p>`,
        )
        .join(""),
  );
}

// ---- the full menu of a restaurant: unsafe dishes stay visible, greyed, with the reason

let menuId = "";

export function openMenu(id) {
  const place =
    state.restaurants.get(id) ||
    shop.cartRestaurant() ||
    shop.restaurants().filter((r) => r.is_open).sort((a, b) => b.rating - a.rating)[0];
  const box = $("#card");
  const changed = menuId !== place.id;
  menuId = place.id;
  drawMenu();
  if (!box.open) box.showModal();
  if (changed) box.scrollTop = 0;
}

function menuRow(dish, orderable) {
  const problem = words.problemWith(dish);
  const quantity = state.cart.get(dish.id);
  const details = problem
    ? `<span class="no">${problem}</span>`
    : `★ ${dish.rating}, ${words.spiceName(dish)}, ${dish.eta_minutes} ${U("min", "मिनट")}`;
  let button = "<i></i>";
  if (!problem && orderable) {
    button = quantity
      ? quantityButtons({ ...dish, quantity })
      : `<button class="pick" data-q="${dish.id}" data-n="1" aria-label="Add ${dish.name}">${U("Add", "जोड़ें")}</button>`;
  }
  return `
    <li class="${problem ? "off" : ""}">
      <div>${vegMark(dish.veg_type)}
        <button class="nm" data-dish="${dish.id}">${words.dishName(dish.name)}</button>
        <small>${details}</small></div>
      <b>${rupees(dish.price)}</b>${button}
    </li>`;
}

export function drawMenu() {
  const place = state.restaurants.get(menuId);
  if (!place) return;
  const from = shop.cartRestaurant();
  const sameCart = !from || from === place;
  const blocked = (dish) => Boolean(dish.blocked_reason);
  const groups = [...shop.groupByFood(place.dishes)]
    .map(([food, list]) => [
      food,
      list.sort((a, b) => blocked(a) - blocked(b) || a.price - b.price),
    ])
    .sort(([, a], [, b]) => blocked(a[0]) - blocked(b[0]) || b[0].rating - a[0].rating);

  const options = shop
    .restaurants()
    .sort((a, b) => b.is_open - a.is_open || a.name.localeCompare(b.name))
    .map(
      (r) => `<option value="${r.id}" ${r === place ? "selected" : ""}>
        ${r.name} (${words.cuisineName(r.cuisine)}${r.is_open ? "" : U(", closed", ", बंद")})</option>`,
    );
  const open = place.is_open
    ? U("Open", "खुला है")
    : U("Closed now, so you can only look", "अभी बंद है, सिर्फ़ देख सकते हैं");
  const safeCount = shop.safeMenu(place).length;
  const box = $("#card");
  const scroll = box.scrollTop;
  box.innerHTML = `
    <div class="cbar">
      <label class="soft" for="cpick">${U("Menu of", "मेन्यू")}</label>
      <select id="cpick">${options.join("")}</select>
      <button class="cx" data-close aria-label="${U("Close", "बंद करें")}">×</button>
    </div>
    <div class="chead">
      <h2>${place.name}</h2>
      <p class="soft"><span class="star">★ ${place.rating}</span> ${words.cuisineName(place.cuisine)}.
        ${open}, ${place.open_hours}.
        ${U(
          `${place.dishes.length} dishes, ${safeCount} right for you.`,
          `${place.dishes.length} डिश, ${safeCount} आपके लिए सही।`,
        )}</p>
    </div>
    ${sameCart ? "" : otherCartNote(place, from)}
    <div class="cgrid">
      ${groups
        .map(
          ([food, list]) => `
          <section class="${blocked(list[0]) ? "off" : ""}">
            <img src="${bowl(food)}" alt="" loading="lazy">
            <div><h3>${words.dishName(food)}</h3>
              <ul>${list.map((dish) => menuRow(dish, sameCart && place.is_open)).join("")}</ul></div>
          </section>`,
        )
        .join("")}
    </div>
    ${sameCart && shop.cartCount() ? menuFooter() : ""}`;
  box.scrollTop = scroll;
  $("#cpick").onchange = (event) => openMenu(event.target.value);
}

const otherCartNote = (place, from) => `
  <div class="cnote">
    <p>${U(
      `Your cart has food from ${from.name}. One order comes from one restaurant, so order that first and come back here.`,
      `आपके कार्ट में ${from.name} का खाना है। एक ऑर्डर एक ही रेस्टोरेंट से होता है, इसलिए पहले उसे ऑर्डर करें, फिर यहाँ आएँ।`,
    )}</p>
    <button class="plain" data-card="${from.id}">${U(`Menu of ${from.name}`, `${from.name} का मेन्यू`)}</button>
    ${
      place.is_open
        ? `<button class="rm" data-empty>${U("Empty cart and order from here", "कार्ट खाली करके यहाँ से मँगाएँ")}</button>`
        : ""
    }
  </div>`;

const menuFooter = () => `
  <div class="cfoot">
    <span><b>${rupees(shop.cartTotal())}</b>
      <span class="soft">${U(`${shop.cartCount()} in your cart`, `कार्ट में ${shop.cartCount()}`)}</span></span>
    <button class="plain" data-close>${U("Done", "हो गया")}</button>
    <button class="cta" data-go="cart">${U("Open cart", "कार्ट खोलें")}</button>
  </div>`;

// ---- one dish

let dishId = "";

export function openDish(id) {
  if (!state.dishes.has(id)) return;
  dishId = id;
  $("#dmini").hidden = true;
  drawDish();
  if (!$("#dish").open) $("#dish").showModal();
  $("#dish").scrollTop = 0;
}

export function drawDish() {
  const dish = state.dishes.get(dishId);
  if (!dish) return;
  const problem = words.problemWith(dish);
  const ingredients = INGREDIENTS[foodOf(dish.name)] || [];
  const mates = shop.matches(dish).slice(0, 4);
  const row = (label, value) => `<div class="row"><span>${label}</span><b>${value}</b></div>`;
  const minimize = U("Minimize", "छोटा करें");
  const close = U("Close", "बंद करें");

  $("#dish").innerHTML = `
    <div class="dbar">
      <button data-min aria-label="${minimize}" title="${minimize}">–</button>
      <button data-close aria-label="${close}" title="${close}">×</button>
    </div>
    <div class="dtop">
      <img src="${bowl(dish.name)}" alt="${words.dishName(dish.name)}">
      <div><h2>${vegMark(dish.veg_type)}${words.dishName(dish.name)}</h2>
        <p class="soft">${dish.restaurant.name}</p>
        <p class="price">${rupees(dish.price)} <span class="star">★ ${dish.rating}</span></p></div>
    </div>
    ${problem ? `<p class="no">${problem}. ${U("It can't be added.", "इसे जोड़ा नहीं जा सकता।")}</p>` : ""}
    <h3>${U("Usual ingredients", "आम तौर पर सामग्री")}</h3>
    <div class="picks">${ingredients.map((name) => `<span class="ing">${words.ingredientName(name)}</span>`).join("")}</div>
    ${row(U("Allergens listed", "एलर्जी वाली चीज़ें"), words.allergensIn(dish) || U("None listed", "कोई नहीं लिखी"))}
    ${row(U("Cooking time", "बनने का समय"), dish.prep_minutes + U(" min", " मिनट"))}
    ${row(U("Reaches you in", "आप तक पहुँचेगा"), U(`about ${dish.eta_minutes} min`, `करीब ${dish.eta_minutes} मिनट में`))}
    ${row(U("Spice", "तीखापन"), words.spiceName(dish))}
    ${row(U("Jain friendly", "जैन भोजन"), dish.jain_friendly ? U("Yes", "हाँ") : U("No", "नहीं"))}
    <p class="soft small">${U(
      "Recipes differ from kitchen to kitchen. If your allergy is serious, please ask the restaurant.",
      "हर रसोई की रेसिपी अलग हो सकती है। एलर्जी गंभीर हो तो रेस्टोरेंट से ज़रूर पूछें।",
    )}</p>
    ${mates.length ? goesWellWith(mates) : ""}
    ${shop.canOrder(dish) ? addToCartPart(dish) : ""}`;
}

const goesWellWith = (mates) => `
  <h3>${U("Goes well with it, from the same restaurant", "इसके साथ, इसी रेस्टोरेंट से")}</h3>
  <div class="rail mates">
    ${mates
      .map(
        (dish) => `<button data-dish="${dish.id}"><img src="${bowl(dish.name)}" alt="">
          ${words.dishName(foodOf(dish.name))}<br><span class="soft">${rupees(dish.price)}</span></button>`,
      )
      .join("")}
  </div>`;

function addToCartPart(dish) {
  const from = shop.cartRestaurant();
  const quantity = state.cart.get(dish.id);
  if (from && from !== dish.restaurant) {
    return `
      <p>${U(
        `Your cart has food from ${from.name}. One order comes from one restaurant.`,
        `आपके कार्ट में ${from.name} का खाना है। एक ऑर्डर एक ही रेस्टोरेंट से होता है।`,
      )}</p>
      <button class="cta" data-swap="${dish.id}">${U("Empty cart and add this", "कार्ट खाली करके इसे जोड़ें")}</button>`;
  }
  if (quantity) {
    return `<div class="row" style="align-items:center"><b>${U("In your cart", "आपके कार्ट में")}</b>
      ${quantityButtons({ ...dish, quantity })}</div>`;
  }
  return `<button class="cta" data-q="${dish.id}" data-n="1">${U("Add for", "जोड़ें,")} ${rupees(dish.price)}</button>`;
}

// A minimized dish is a small tab that brings the box back
export function drawMinimized() {
  const dish = state.dishes.get(dishId);
  if (!dish) return;
  $("#dmini").innerHTML = `
    <button data-dish="${dish.id}" aria-label="${U("Open", "खोलें")} ${words.dishName(dish.name)}">
      <img src="${bowl(dish.name)}" alt="">
      <span><b>${words.dishName(dish.name)}</b>
        <small>${rupees(dish.price)}, ${U("tap to open", "खोलने के लिए दबाएँ")}</small></span>
    </button>
    <button class="mx" data-minx aria-label="${U("Close", "बंद करें")}">×</button>`;
}

export function minimizeDish() {
  drawMinimized();
  $("#dish").close();
  $("#card").close();
  $("#dmini").hidden = false;
}

export function startMenus() {
  closeOnOutsideClick($("#card"));
  closeOnOutsideClick($("#dish"));
}
