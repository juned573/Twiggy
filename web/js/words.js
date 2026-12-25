// Languages. "page" is the website's language, "chat" is the one Genie answers in.

import { $$, state } from "./core.js";
import * as hindi from "./hindi.js";

export const language = { page: "en", chat: "en" };

// Page text: English or Hindi
export const U = (english, inHindi) => (language.page === "hi" ? inHindi : english);

// Chat text: English, Hindi or Hinglish
export const S = (english, inHindi, hinglish) =>
  ({ en: english, hi: inHindi, hg: hinglish })[language.chat];

export const chatLanguage = () => S("English", "Hindi", "Hinglish");

const ALLERGEN_NAMES = {
  peanut: "Peanut",
  tree_nut: "Tree nuts",
  dairy: "Dairy",
  gluten: "Gluten",
  egg: "Egg",
  soy: "Soy",
  shellfish: "Shellfish",
};
export const ALLERGENS = Object.keys(ALLERGEN_NAMES);
export const CITY_NAMES = Object.keys(hindi.CITIES);
export const CUISINE_NAMES = Object.keys(hindi.CUISINES);

// "Pav Bhaji (Large)" -> "Pav Bhaji"
export const foodOf = (dishName) => dishName.replace(/ \(.*/, "");

// Genie writes dish names in English. Swap in the Hindi names in a Hindi answer.
const longestFirst = Object.keys(hindi.DISHES).sort((a, b) => b.length - a.length);
const anyDish = new RegExp(`(${longestFirst.join("|")})(?: \\((\\w+)\\))?`, "g");

export const withHindiNames = (text) =>
  /[\u0900-\u097f]/.test(text) ? text.replace(anyDish, (name) => dishName(name, "hi")) : text;

export function dishName(name, to = language.page) {
  if (to !== "hi") return name;
  const [, food, size] = name.match(/^(.*?)(?: \((.*)\))?$/);
  const hindiSize = size ? ` (${hindi.SIZES[size] || size})` : "";
  return (hindi.DISHES[food] || food) + hindiSize;
}

export const cuisineName = (cuisine) => U(cuisine, hindi.CUISINES[cuisine] || cuisine);
export const cityName = (city) => U(city, hindi.CITIES[city] || city);
export const allergenName = (key) => U(ALLERGEN_NAMES[key], hindi.ALLERGENS[key]);
export const ingredientName = (name) =>
  U(name[0].toUpperCase() + name.slice(1), hindi.INGREDIENTS[name] || name);

// "a, b and c"
export function listOf(items, and = U(" and ", " और ")) {
  if (items.length < 2) return items.join("");
  return items.slice(0, -1).join(", ") + and + items.at(-1);
}

export function spiceName(dish) {
  if (dish.spice_level > 3) return U("Very spicy", "बहुत तीखा");
  if (dish.spice_level > 1) return U("Medium spicy", "मध्यम तीखा");
  return U("Mild", "हल्का");
}

export const allergensIn = (dish) => dish.allergens.map(allergenName).join(", ").toLowerCase();

// Why the server blocks this dish for the user, in the page's language
export function problemWith(dish) {
  if (!dish.blocked_reason) return "";
  const clash = dish.allergens.filter((a) => state.user.allergens.includes(a));
  if (clash.length) {
    const names = listOf(clash.map(allergenName)).toLowerCase();
    return U(`Contains ${names}`, `इसमें ${names} है`);
  }
  if (state.user.diet === "jain") return U("Not Jain friendly", "जैन खाना नहीं है");
  return U("Not in your food choices", "आपकी पसंद में नहीं");
}

// Changes the fixed text of index.html. Remembers the English words on each node.
const original = new WeakMap();

export function paintPage() {
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!original.has(node)) original.set(node, node.data.trim());
    const english = original.get(node);
    if (hindi.PAGE[english]) {
      node.data = node.data.replace(node.data.trim(), U(english, hindi.PAGE[english]));
    }
  }
  for (const input of $$("[placeholder]")) {
    input.dataset.english ??= input.placeholder;
    const english = input.dataset.english;
    input.placeholder = U(english, hindi.PAGE[english] || english);
  }
}

// Puts one of the fixed texts into an element, in the right language
export function setText(element, english) {
  element.textContent = U(english, hindi.PAGE[english] || english);
  original.set(element.firstChild, english);
}

// ---- which language is the user writing in?

const HINGLISH = new Set(
  `kuch kuchh mujhe mujhko chahiye chaiye batao bataao dikhao dikha khana khane hai hain
  ho kya kaha kahan nahi nahin mat bina aur ke ka ki ko se mera meri mere karo kar kardo
  dena dedo acha accha thoda bhook bhuk bahut teekha tikha meetha mitha sasta jaldi haan
  han aisa jisme jo wala wali liye abhi yaar bhai hatao hata kitna kitne theek andar kam
  tum aap baat mein bolo`.split(/\s+/),
);
const ENGLISH = new Set(
  `i the a an is are want something show give please my me what where how with without and
  under can you would like need some any have dont not for order to eat food good it this
  that make add remove anything else`.split(/\s+/),
);

export function hear(message) {
  if (/[\u0900-\u097f]/.test(message)) {
    language.chat = "hi";
    return;
  }
  const words = message.toLowerCase().replace(/[’']/g, "").split(/[^a-z]+/);
  // "reply in Hindi please"
  if (words.includes("hinglish")) language.chat = "hg";
  else if (words.includes("hindi")) language.chat = "hi";
  else if (words.includes("english")) language.chat = "en";
  else {
    const hinglish = words.filter((word) => HINGLISH.has(word)).length;
    const english = words.filter((word) => ENGLISH.has(word)).length;
    if (hinglish > english) language.chat = "hg";
    else if (english > hinglish && words.length > 1) language.chat = "en";
  }
}
