// The main page and the page of one restaurant.

import { $, $$, rupees, state } from "./core.js";
import * as words from "./words.js";
import { U, foodOf } from "./words.js";
import * as shop from "./shop.js";
import { bowl, picture } from "./shop.js";
import { drawToday } from "./today.js";

const CUISINE_FACES = {
  "North Indian": "Butter Chicken",
  "South Indian": "Masala Dosa",
  Chinese: "Veg Hakka Noodles",
  Biryani: "Hyderabadi Chicken Biryani",
  "Street Food": "Pani Puri",
  Healthy: "Quinoa Salad",
  Desserts: "Gulab Jamun",
  Seafood: "Crab Masala",
};
const PROMPTS = [
  ["Something spicy under ₹300", "₹300 के अंदर कुछ तीखा"],
  ["I want something sweet", "कुछ मीठा चाहिए"],
  ["Kids ke liye kuch mild", "बच्चों के लिए कुछ हल्का"],
];

const filters = { food: "", text: "", chips: new Set() };
let restaurant = null; // the one on the restaurant page

const KIND = {
  veg: ["", "Vegetarian"],
  egg: ["non", "Has egg"],
  nonveg: ["non", "Non-vegetarian"],
};
export const vegMark = (vegType) =>
  `<span class="mark ${KIND[vegType][0]}" role="img" aria-label="${KIND[vegType][1]}"></span>`;

export const quantityButtons = (dish) => `
  <span class="qty">
    <button data-q="${dish.id}" data-n="-1" aria-label="One less ${dish.name}">−</button>
    <span>${dish.quantity}</span>
    <button data-q="${dish.id}" data-n="1" aria-label="One more ${dish.name}">+</button>
  </span>`;

const nameButton = (dish) =>
  `<button class="nm" data-dish="${dish.id}">${words.dishName(dish.name)}</button>`;

// ---- filters

export function setFilter(change) {
  Object.assign(filters, { food: "", text: "" }, change);
  if (change.text === undefined) $("#find").value = "";
  drawHome();
  scrollToList();
}

export function toggleFood(food) {
  setFilter({ food: filters.food === food ? "" : food });
}

export function toggleChip(chip) {
  const { chips } = filters;
  chips.has(chip) ? chips.delete(chip) : chips.add(chip);
  if (chip === "veg") chips.delete("non");
  if (chip === "non") chips.delete("veg");
  drawHome();
}

export function clearFilters() {
  filters.food = filters.text = "";
  filters.chips.clear();
  $("#find").value = "";
}

const scrollToList = () => $("#rs").scrollIntoView({ behavior: "smooth" });

function fits(dish) {
  const { food, text, chips } = filters;
  const { name, cuisine } = dish.restaurant;
  // Hindi names too, so "पनीर" finds paneer
  const searched = `${dish.name} ${words.dishName(dish.name, "hi")} ${name} ${cuisine}`;
  return (
    !dish.blocked_reason &&
    (!food || foodOf(dish.name) === food) &&
    (!text || searched.toLowerCase().includes(text)) &&
    (!chips.has("veg") || dish.veg_type === "veg") &&
    (!chips.has("non") || dish.veg_type === "nonveg") &&
    (!chips.has("cheap") || dish.price <= 300) &&
    (!chips.has("top") || dish.rating >= 4)
  );
}

// ---- the main page

export function drawHome() {
  const { user } = state;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const first = user.name.split(" ")[0] || "friend";
  $("#greet").textContent = U(
    `${greeting}, ${first}. What are you craving?`,
    `हैलो ${first}! आज क्या खाने का मन है?`,
  );
  const places = state.restaurants.size;
  const count = state.dishes.size;
  $("#sub").textContent = U(
    `${places} restaurants and ${count} dishes in ${user.city}, or let Genie find the right one.`,
    `${words.cityName(user.city)} में ${places} रेस्टोरेंट और ${count} डिश। या जिनी से ढूँढने को कहिए।`,
  );
  drawToday();
  drawFoods();
  drawRestaurants();
  drawBest();
  $("#cuis").innerHTML = words.CUISINE_NAMES.map(
    (cuisine) => `
    <button class="glass" data-word="${cuisine}">
      <img src="${bowl(CUISINE_FACES[cuisine])}" alt="" loading="lazy">${words.cuisineName(cuisine)}
    </button>`,
  ).join("");
  $("#prompts").innerHTML = PROMPTS.map((prompt) => {
    const text = U(...prompt);
    return `<button class="chip" data-prompt="${text}">${text}</button>`;
  }).join("");
}

function drawFoods() {
  const seen = new Map();
  for (const dish of shop.dishes().filter(shop.canOrder)) {
    if (!seen.has(foodOf(dish.name))) seen.set(foodOf(dish.name), dish.veg_type);
  }
  // Take turns, so both veg and non-veg food is easy to see
  const all = [...seen];
  const nonveg = all.filter(([, type]) => type === "nonveg");
  const other = all.filter(([, type]) => type !== "nonveg");
  const mixed = [];
  while (nonveg.length || other.length) {
    mixed.push(...nonveg.splice(0, 1), ...other.splice(0, 1));
  }
  $("#foods").innerHTML = mixed
    .map(
      ([food, type]) => `
      <button data-food="${food}" aria-pressed="${filters.food === food}">
        <img src="${bowl(food)}" alt="" loading="lazy">${vegMark(type)}${words.dishName(food)}
      </button>`,
    )
    .join("");
}

function listTitle(count) {
  const city = words.cityName(state.user.city);
  if (!count) return U("Nothing matches. Remove a filter.", "कुछ नहीं मिला। कोई फ़िल्टर हटाइए।");
  const plural = count > 1 ? "s" : "";
  if (filters.food) {
    return U(
      `${count} restaurant${plural} with ${filters.food}`,
      `${words.dishName(filters.food)} वाले ${count} रेस्टोरेंट`,
    );
  }
  if (filters.text) {
    return U(
      `${count} restaurant${plural} for "${filters.text}"`,
      `"${filters.text}" के लिए ${count} रेस्टोरेंट`,
    );
  }
  return U(`${count} restaurant${plural} in ${city}`, `${city} के ${count} रेस्टोरेंट`);
}

function drawRestaurants() {
  const sort = $("#sort").value;
  const rows = shop
    .restaurants()
    .map((place) => {
      const dishes = place.dishes.filter(fits);
      return {
        place,
        dishes,
        eta: Math.min(...dishes.map((dish) => dish.eta_minutes)),
        price: Math.min(...dishes.map((dish) => dish.price)),
      };
    })
    .filter((row) => row.dishes.length)
    .sort(
      (a, b) =>
        b.place.is_open - a.place.is_open ||
        (sort === "rating" ? b.place.rating - a.place.rating : a[sort] - b[sort]),
    );

  $("#count").textContent = listTitle(rows.length);
  for (const button of $$("[data-f]")) {
    button.setAttribute("aria-pressed", filters.chips.has(button.dataset.f));
  }

  const shown = {}; // so that neighbours show different photos
  $("#list").innerHTML = rows
    .map(({ place, dishes, eta, price }) => {
      const foods = shop.foodsIn(dishes).sort((a, b) => (shown[a] || 0) - (shown[b] || 0));
      const face = filters.food || foods[0];
      shown[face] = (shown[face] || 0) + 1;
      return `
      <button class="r ${place.is_open ? "" : "shut"}" data-r="${place.id}">
        <div class="pic">
          <img src="${picture(face)}" alt="" loading="lazy">
          <span>${place.is_open ? eta + U(" min", " मिनट") : U("Closed now", "अभी बंद")}</span>
        </div>
        <h3>${place.name}</h3>
        <p class="soft">
          <span class="star">★ ${place.rating}</span> ${words.cuisineName(place.cuisine)},
          ${U(`from ${rupees(price)}`, `${rupees(price)} से`)}
        </p>
        <span class="mc" data-id="${place.id}">${U("See menu", "मेन्यू देखें")}</span>
      </button>`;
    })
    .join("");
}

function drawBest() {
  const best = new Map();
  for (const dish of shop.dishes().filter(shop.canOrder).sort(shop.byRating)) {
    if (!best.has(foodOf(dish.name))) best.set(foodOf(dish.name), dish);
  }
  $("#best").innerHTML = [...best.values()]
    .slice(0, 12)
    .map(
      (dish) => `
      <article class="best" data-d="${dish.id}">
        <div class="ph">
          <img src="${picture(dish.name)}" alt="" loading="lazy">
          <button class="plus" data-q="${dish.id}" data-n="1" aria-label="Add ${dish.name}">+</button>
        </div>
        <h3>${vegMark(dish.veg_type)}${nameButton(dish)}</h3>
        <p class="soft">
          <b style="color:var(--ink)">${rupees(dish.price)}</b>
          <span class="star">★ ${dish.rating}</span><br>${dish.restaurant.name}
        </p>
      </article>`,
    )
    .join("");
}

// ---- one restaurant

export const showRestaurant = (id) => (restaurant = id);

export function drawRestaurant() {
  const place = state.restaurants.get(restaurant);
  if (!place) return;
  const open = place.is_open ? U("Open", "खुला है") : U("Closed now", "अभी बंद");
  const dishes = [...place.dishes].sort(
    (a, b) => Boolean(a.blocked_reason) - Boolean(b.blocked_reason),
  );
  $("#page-rest").innerHTML = `
    <div id="rhead" class="glass">
      <div>
        <button class="back" data-go="home">${U("All restaurants", "सभी रेस्टोरेंट")}</button>
        <h1>${place.name}</h1>
        <p><span class="star">★ ${place.rating}</span> ${words.cuisineName(place.cuisine)}.
          ${open}, ${place.open_hours}. ${dishes.length} ${U("dishes", "डिश")}.</p>
      </div>
      <img src="${bowl(dishes[0].name)}" alt="">
    </div>
    <div id="dishes">${dishes.map(dishCard).join("")}</div>`;
}

function dishCard(dish) {
  const quantity = state.cart.get(dish.id);
  const problem = words.problemWith(dish);
  let note = "";
  if (problem) note = `<p class="no">${problem}</p>`;
  else if (dish.allergens.length) {
    const names = words.allergensIn(dish);
    note = `<p class="soft">${U(`Contains ${names}`, `इसमें है: ${names}`)}</p>`;
  }
  let add = "";
  if (shop.canOrder(dish)) {
    add = quantity
      ? `<button data-q="${dish.id}" data-n="-1" aria-label="One less">−</button>${quantity}
         <button data-q="${dish.id}" data-n="1" aria-label="One more">+</button>`
      : `<button data-q="${dish.id}" data-n="1">${U("Add", "जोड़ें")}</button>`;
    add = `<div class="add">${add}</div>`;
  }
  return `
    <article class="dish" data-d="${dish.id}">
      <div>
        <h3>${vegMark(dish.veg_type)}${nameButton(dish)}</h3>
        <p><b>${rupees(dish.price)}</b> <span class="star">★ ${dish.rating}</span></p>
        <p class="soft">${words.spiceName(dish)}, ${dish.eta_minutes} ${U("min", "मिनट")}</p>
        ${note}
      </div>
      <div class="side"><img src="${picture(dish.name)}" alt="" loading="lazy">${add}</div>
    </article>`;
}

export function startHome() {
  $("#sort").onchange = drawRestaurants;
  $("#sform").onsubmit = (event) => {
    event.preventDefault();
    setFilter({ text: $("#find").value.trim().toLowerCase() });
  };
}
