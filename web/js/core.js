// Small helpers and the shared state. Every other file uses these.

export const $ = (selector) => document.querySelector(selector);
export const $$ = (selector) => [...document.querySelectorAll(selector)];
export const wait = (ms) => new Promise((done) => setTimeout(done, ms));
export const rupees = (number) => "₹" + number.toLocaleString("en-IN");
export const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

// Text typed by people must pass through this before it goes into HTML
export const safe = (text) =>
  String(text).replace(/[&<>"']/g, (letter) => `&#${letter.charCodeAt()};`);

export const state = {
  user: null, // the profile from the server
  restaurants: new Map(), // id -> restaurant, for the user's city
  dishes: new Map(), // id -> dish, with dish.restaurant
  cart: new Map(), // dish id -> quantity
  friendItems: [], // what friends added to a shared cart
  friends: [], // who they are, and who is done: {name, done}
  sharing: null, // the code of the shared link
  orders: [], // newest first
  usual: null, // the meal ordered most often, if the user can still have it
  page: "home",
};

// Files tell each other what changed with events, so they don't depend on each other
export const announce = (name, detail) =>
  document.dispatchEvent(new CustomEvent(name, { detail }));
export const on = (name, action) =>
  document.addEventListener(name, (event) => action(event.detail));

let hideToast;
export function toast(html) {
  $("#toast").innerHTML = html;
  $("#toast").hidden = false;
  clearTimeout(hideToast);
  hideToast = setTimeout(() => ($("#toast").hidden = true), 5500);
}

export const clock = (ms) => {
  const seconds = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
};

// Closes a dialog when the click is outside its box
export function closeOnOutsideClick(dialog) {
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    const inside =
      event.clientX >= box.left &&
      event.clientX <= box.right &&
      event.clientY >= box.top &&
      event.clientY <= box.bottom;
    if (!inside) dialog.close();
  });
}
