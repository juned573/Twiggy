// Ideas that fit the time of day and the weather. The server picks the foods.

import { $, state } from "./core.js";
import { api } from "./api.js";
import { U, cityName, dishName, foodOf } from "./words.js";
import * as shop from "./shop.js";
import { bowl } from "./shop.js";

const NAMES = {
  morning: ["morning", "सुबह"],
  afternoon: ["afternoon", "दोपहर"],
  evening: ["evening", "शाम"],
  night: ["night", "रात"],
  rainy: ["rainy", "बारिश वाली"],
  hot: ["hot", "गर्म"],
  cold: ["cold", "ठंडी"],
};

let today = null;

export async function loadToday() {
  const { city } = state.user;
  today = null; // the old city's weather is no longer right
  const latest = await api("GET", "/today").catch(() => null); // the page works without it
  if (state.user?.city === city) today = latest;
}

export function drawToday() {
  const available = new Set(shop.foodsIn(shop.inBudget()));
  const foods = (today?.foods || []).filter((food) => available.has(foodOf(food))).slice(0, 4);
  $("#today").hidden = !foods.length;
  if (!foods.length) return;

  const moment = [today.weather, today.part_of_day].filter(Boolean).map((key) => U(...NAMES[key]));
  const degrees = today.temperature === null ? "" : `, ${today.temperature}°C`;
  const city = cityName(state.user.city);
  $("#today h2").textContent = U(
    `A ${moment.join(" ")} in ${city}${degrees}`,
    `${city} में ${moment.join(" ")}${degrees}`,
  );
  $("#now-foods").innerHTML = foods
    .map(
      (food) => `<button class="glass" data-food="${food}">
        <img src="${bowl(food)}" alt="" loading="lazy">${dishName(food)}</button>`,
    )
    .join("");
}
