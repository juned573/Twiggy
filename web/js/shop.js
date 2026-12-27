// The restaurants and dishes of the user's city.

import { state } from "./core.js";
import { api } from "./api.js";
import { goesWith } from "./food.js";
import { foodOf } from "./words.js";

const NO_PHOTO = ["Prawn Curry"];
const photoKey = (name) => foodOf(name).toLowerCase().replace(/[^a-z]/g, "");
const photo = (kind) => (name) =>
  NO_PHOTO.includes(foodOf(name))
    ? "/static/img/brass.webp"
    : `/static/img/${kind}${photoKey(name)}.webp`;
export const bowl = photo("b"); // the food in a brass bowl
export const picture = photo("d"); // the food filling the frame

export async function loadCity() {
  const restaurants = await api("GET", "/catalogue");
  state.restaurants = new Map();
  state.dishes = new Map();
  for (const restaurant of restaurants) {
    state.restaurants.set(restaurant.id, restaurant);
    for (const dish of restaurant.dishes) {
      dish.restaurant = restaurant;
      state.dishes.set(dish.id, dish);
    }
  }
}

export const restaurants = () => [...state.restaurants.values()];
export const dishes = () => [...state.dishes.values()];
export const byRating = (a, b) => b.rating - a.rating || a.price - b.price;

export const canOrder = (dish) => dish.restaurant.is_open && !dish.blocked_reason;
export const inBudget = () =>
  dishes().filter((dish) => canOrder(dish) && dish.price <= state.user.budget);
export const safeMenu = (restaurant) =>
  restaurant.dishes.filter((dish) => !dish.blocked_reason);

// The different foods in a list of dishes, in the same order
export const foodsIn = (list) => [...new Set(list.map((dish) => foodOf(dish.name)))];

// Dishes grouped by food: Map of "Pav Bhaji" -> its sizes
export function groupByFood(list) {
  const groups = new Map();
  for (const dish of list) {
    const food = foodOf(dish.name);
    if (!groups.has(food)) groups.set(food, []);
    groups.get(food).push(dish);
  }
  return groups;
}

// ---- the cart

// [{...dish, quantity, friend}]. friend is a name if someone else added it.
export const cartLines = () =>
  [...state.cart]
    .filter(([id]) => state.dishes.has(id))
    .map(([id, quantity]) => ({ ...state.dishes.get(id), quantity }))
    .concat(
      state.friendItems.map((item) => ({
        ...state.dishes.get(item.dish_id),
        quantity: item.quantity,
        friend: item.added_by,
      })),
    );
export const cartTotal = () =>
  cartLines().reduce((sum, line) => sum + line.price * line.quantity, 0);
export const cartCount = () => cartLines().reduce((sum, line) => sum + line.quantity, 0);
export const cartRestaurant = () => cartLines()[0]?.restaurant;
export const budgetLeft = () => state.user.budget - cartTotal();

// Cooking plus travel. The kitchen cooks everything at once, so the slowest dish counts.
export function timeFor(lines) {
  const cook = Math.max(...lines.map((line) => line.prep_minutes));
  const travel = lines[0].eta_minutes - lines[0].prep_minutes;
  return { cook, travel, total: cook + travel };
}

// ---- what goes well together

// Matching dishes from the same restaurant that are not in the cart yet
export function matches(dish, { fill = false } = {}) {
  const have = new Set(cartLines().map((line) => foodOf(line.name)));
  // Only what still fits the budget. With nothing in the cart yet, the dish itself counts.
  const left = cartCount() ? budgetLeft() : state.user.budget - dish.price;
  const menu = safeMenu(dish.restaurant)
    .filter((other) => other.price <= left)
    .sort(byRating);
  const foods = goesWith(foodOf(dish.name));
  if (fill) foods.push(...foodsIn(menu));
  return [...new Set(foods)]
    .filter((food) => !have.has(food))
    .map((food) => menu.find((other) => foodOf(other.name) === food))
    .filter(Boolean);
}

// After an order: food that goes with it first, then the best rated in the city
export function nextIdeas(order) {
  const had = new Set(foodsIn(order.items));
  const good = [...new Set([...had].flatMap(goesWith))].filter((food) => !had.has(food));
  const available = inBudget().sort(byRating);
  const matching = good.flatMap((food) =>
    available.filter((dish) => foodOf(dish.name) === food).slice(0, 3),
  );
  const top = available.filter(
    (dish) => dish.rating >= 4.7 && !had.has(foodOf(dish.name)) && !matching.includes(dish),
  );
  return { dishes: [...matching, ...top], goodMatch: matching.length > 0 };
}
