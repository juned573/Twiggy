// Front page, sign up, log in, food choices, address and profile.

import { $, $$, announce, calm, rupees, safe, state, wait } from "./core.js";
import { api, setToken } from "./api.js";
import * as words from "./words.js";
import { U, setText } from "./words.js";
import { bowl, loadCity } from "./shop.js";
import { showInfo } from "./menu.js";

const FULL_NAME = /^[^\d<>@]{2,60}$/;
const USERNAME = /^[a-z][a-z0-9_.]{2,19}$/i;
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

const TAGLINES = [
  ["Hungry? Go on, make a wish.", "भूख लगी है? बस एक ख्वाहिश कीजिए।"],
  ["A whole thali of choices, all for you.", "पसंद से भरी पूरी थाली, सिर्फ़ आपके लिए।"],
  ["From first bite to last sweet, we bring it home.", "पहले निवाले से आख़िरी मिठाई तक, सब आपके घर।"],
];
const tagline = TAGLINES[Math.floor(Math.random() * TAGLINES.length)];
export const paintTagline = () => ($("#tag").textContent = U(...tagline));

// ---- the thali animation

const ORBIT = [
  "Hyderabadi Chicken Biryani", "Paneer Butter Masala", "Pani Puri", "Gulab Jamun",
  "Rogan Josh", "Dabeli", "Jeera Rice", "Butter Chicken", "Dal Makhani",
];

function moveThaliToCentre() {
  const stage = $("#stage");
  stage.style.transition = "none";
  stage.classList.add("home");
  const box = stage.getBoundingClientRect();
  stage.style.setProperty("--dx", `${innerWidth / 2 - box.x - box.width / 2}px`);
  stage.style.setProperty("--dy", `${innerHeight / 2 - box.y - box.height / 2}px`);
  stage.classList.remove("home");
  stage.offsetWidth; // makes the browser apply this before the animation starts
  stage.style.transition = "";
}

const pause = (ms) => wait(calm ? 0 : ms);

export async function showFrontPage() {
  $("#front").hidden = false;
  $("#orbit").innerHTML = ORBIT.map(
    (food, i) =>
      `<div style="--pa:${i * 40}deg;--pr:${i % 2 ? 18 : 36}cqw;--ra:${i * 40 + 360}deg">
        <img src="${bowl(food)}" alt=""></div>`,
  ).join("");
  $("#logo").innerHTML = [..."Twiggy"]
    .map((letter, i) => `<span aria-hidden="true" style="--d:${i * 0.07}s">${letter}</span>`)
    .join("");
  moveThaliToCentre();
  await pause(1900);
  $("#stage").classList.add("ring");
  await pause(1500);
  $("#stage").classList.add("home");
  $("#front").classList.add("set");
  await pause(500);
  $("#panel").classList.add("on");
}

async function leaveFrontPage() {
  $("#panel").classList.remove("on");
  $("#front").classList.remove("set");
  await pause(300);
  moveThaliToCentre();
  $("#stage").classList.remove("ring");
  await pause(1500);
  $("#front").classList.add("go");
  await pause(700);
  $("#front").hidden = true;
}

// ---- sign up and log in

let joining = false;
let resetting = false; // the user forgot the password and has a recovery code
let newCode = null; // from the server, to show once after logging in

export function takeNewCode() {
  const code = newCode;
  newCode = null;
  return code;
}

export function showAuthForm(join, reset = false) {
  joining = join;
  resetting = reset;
  showProblem("");
  $$("#auth .reset").forEach((field) => (field.hidden = !reset));
  $("#forgot").hidden = join || reset;
  $("#ucode").value = "";
  $$("#auth .new").forEach((field) => (field.hidden = !join));
  $("#upass").value = "";
  $("#upass").autocomplete = join || reset ? "new-password" : "current-password";
  setText($("#ahead"), join ? "Create your account" : reset ? "Set a new password" : "Log in");
  setText($("#plabel"), reset ? "New password" : "Password");
  setText($("#ulabel"), join ? "Username" : "Username or email");
  setText($("#abtn"), join ? "Create account" : reset ? "Save and log in" : "Log in");
  setText($("#aask"), join ? "Already have an account?" : reset ? "Remember it now?" : "New to Twiggy?");
  setText($("#switch"), join || reset ? "Log in" : "Create an account");
}

function showProblem(text) {
  $("#autherr").hidden = !text;
  $("#autherr").textContent = text;
}

// Quick checks in the user's language. The server checks everything again.
function formProblem({ name, username, email, password, code }) {
  if (joining && !FULL_NAME.test(name)) {
    return U("Please enter your full name, letters only.", "अपना पूरा नाम लिखिए, सिर्फ़ अक्षर।");
  }
  if (joining && !USERNAME.test(username)) {
    return U(
      "A username has 3 to 20 letters or numbers, no spaces, and starts with a letter.",
      "यूज़रनेम में 3 से 20 अक्षर या अंक हों, जगह न हो, और अक्षर से शुरू हो।",
    );
  }
  if (joining && !EMAIL.test(email)) {
    return U("Please enter a full email address, like name@example.com.", "पूरा ईमेल लिखिए, जैसे name@example.com।");
  }
  if (resetting && !code) {
    return U(
      "Enter the recovery code you saved when you signed up.",
      "वह रिकवरी कोड लिखिए, जो आपने अकाउंट बनाते समय सेव किया था।",
    );
  }
  if ((joining || resetting) && password.length < 8) {
    return U("The password needs at least 8 characters.", "पासवर्ड में कम से कम 8 अक्षर हों।");
  }
  if (!username || !password) {
    return U("Please fill in both boxes.", "दोनों जगह भरिए।");
  }
  return "";
}

let sending = false;

async function submitAuth(event) {
  event.preventDefault();
  if (sending) return;
  const form = {
    name: $("#fname").value.trim(),
    username: $("#uname").value.trim(),
    email: $("#email").value.trim(),
    password: $("#upass").value,
    code: $("#ucode").value.trim(),
    city: $("#acity").value,
  };
  const problem = formProblem(form);
  if (problem) return showProblem(problem);

  sending = true;
  $("#abtn").disabled = true;
  showProblem("");
  try {
    const { username: login, password, code } = form;
    const reply = joining
      ? await api("POST", "/auth/signup", form)
      : resetting
        ? await api("POST", "/auth/reset", { login, code, password })
        : await api("POST", "/auth/login", { login, password });
    newCode = reply.recovery_code;
    setToken(reply.token);
    await Promise.all([new Promise((ready) => announce("signed-in", ready)), leaveFrontPage()]);
    $("#upass").value = $("#ucode").value = "";
  } catch (error) {
    if (error.status === 401 && resetting) {
      showProblem(
        U(
          "This username or recovery code is not right. A code works only once.",
          "यूज़रनेम या रिकवरी कोड सही नहीं है। एक कोड एक ही बार चलता है।",
        ),
      );
    } else if (error.status === 401) {
      showProblem(
        U(
          "This username, email or password is not right. New here? Create an account below.",
          "यूज़रनेम, ईमेल या पासवर्ड सही नहीं है। नए हैं? नीचे अकाउंट बनाइए।",
        ),
      );
    } else {
      showProblem(error.message);
    }
  } finally {
    sending = false;
    $("#abtn").disabled = false;
  }
}

export async function logOut() {
  await api("POST", "/auth/logout").catch(() => {});
  setToken(null);
  delete sessionStorage.twiggyGroup;
  location.reload();
}

// ---- food choices: diet, allergies and the budget

let diet = null;
let allergens = null; // null means the user has not answered yet
let afterChoices = null;
let budget = 900; // the slider moves in steps of 50, so it can't show a budget like 272

export const loadProfile = () => api("GET", "/profile");

// main.js loads the dishes again here, so no box closes over an old list
let reload = async () => {};
export const whenProfileChanges = (action) => (reload = action);

export async function saveProfile(changes) {
  const { city, budget } = state.user;
  const profile = { diet: state.user.diet, allergens: state.user.allergens, city, budget };
  state.user = await api("PUT", "/profile", { ...profile, ...changes });
  await reload();
  if (state.user.budget !== budget) announce("budget-changed");
}

// Genie saved something in the profile, so the dishes have to be marked again
export async function refreshProfile() {
  state.user = await loadProfile();
  await loadCity();
}

export function openChoices(then = null) {
  afterChoices = then;
  const known = state.user.choices_made;
  diet = known ? state.user.diet : null;
  allergens = known ? [...state.user.allergens] : null;
  budget = known ? state.user.budget : 900;
  $("#budget").value = budget;
  drawChoices();
  if (!$("#prefs").open) $("#prefs").showModal();
}

export function drawChoices() {
  $("#allergy").innerHTML =
    words.ALLERGENS.map(
      (key) =>
        `<button type="button" class="chip" data-al="${key}">${words.allergenName(key)}</button>`,
    ).join("") +
    `<button type="button" class="chip" data-al="none">${U("No allergies", "कोई एलर्जी नहीं")}</button>`;
  for (const button of $$("[data-diet]")) {
    button.setAttribute("aria-pressed", button.dataset.diet === diet);
  }
  for (const button of $$("[data-al]")) {
    const key = button.dataset.al;
    const chosen = key === "none" ? allergens?.length === 0 : allergens?.includes(key);
    button.setAttribute("aria-pressed", Boolean(chosen));
  }
  $("#bud").textContent = rupees(budget);
  $("#prefok").disabled = !diet || !allergens;
}

function chooseAllergen(key) {
  if (key === "none") {
    allergens = [];
  } else {
    const chosen = new Set(allergens);
    chosen.has(key) ? chosen.delete(key) : chosen.add(key);
    allergens = chosen.size ? [...chosen] : null;
  }
  drawChoices();
}

// ---- delivery address: asked once, then remembered

let afterAddress = null;

export function openAddress({ then = null, cancelText } = {}) {
  afterAddress = then;
  const form = $("#aform");
  form.reset();
  form.elements.city.value = state.user.city;
  $("#acancel").textContent = cancelText || U("Cancel", "रद्द करें");
  $("#address").showModal();
}

async function submitAddress(event) {
  event.preventDefault();
  const form = new FormData(event.target);
  form.delete("city"); // the server uses the city from the profile
  state.user = await api("PUT", "/profile/address", Object.fromEntries(form));
  const then = afterAddress;
  afterAddress = null;
  $("#address").close();
  announce("address-saved");
  then?.();
}

// ---- profile

export function showProfile() {
  const { user, orders } = state;
  const diets = {
    nonveg: U("Non-veg", "नॉन-वेज"),
    eggetarian: U("Veg and egg", "वेज और अंडा"),
    veg: U("Veg", "वेज"),
    jain: U("Jain", "जैन"),
  };
  const rows = [
    [U("Username", "यूज़रनेम"), user.username],
    [U("Email", "ईमेल"), user.email],
    [U("City", "शहर"), words.cityName(user.city)],
    [U("Address", "पता"), user.address || U("Asked when you order", "ऑर्डर करते समय पूछेंगे")],
    [U("I eat", "मैं खाता/खाती हूँ"), diets[user.diet]],
    [U("Allergies", "एलर्जी"), user.allergens.map(words.allergenName).join(", ") || U("None", "कोई नहीं")],
    [U("Budget for one order", "एक ऑर्डर का बजट"), rupees(user.budget)],
    [U("Orders", "ऑर्डर"), orders.length],
  ];
  showInfo(
    `<h2>${safe(user.name)}</h2><div style="margin-top:14px">` +
      rows.map(([label, value]) => `<div class="row"><span>${label}</span><b>${safe(value)}</b></div>`).join("") +
      "</div>",
  );
}

export function startAccount() {
  $("#auth").noValidate = true; // the browser's own messages ignore the page's language
  $("#auth").onsubmit = submitAuth;
  $("#switch").onclick = () => {
    showAuthForm(!joining && !resetting);
    $(joining ? "#fname" : "#uname").focus();
  };
  $("#forgot").onclick = () => {
    showAuthForm(false, true);
    $("#uname").focus();
  };
  $("#budget").oninput = () => {
    budget = Number($("#budget").value);
    $("#bud").textContent = rupees(budget);
  };
  $("#aform").onsubmit = submitAddress;
  $("#address").addEventListener("close", () => {
    if (!afterAddress) return;
    afterAddress = null;
    announce("address-cancelled");
  });
  // New users can't skip this: allergies can't be guessed
  $("#prefs").addEventListener("cancel", (event) => {
    if (!state.user.choices_made) event.preventDefault();
  });
  $("#prefs form").onsubmit = async (event) => {
    event.preventDefault();
    $("#prefok").disabled = true;
    try {
      await saveProfile({ diet, allergens, budget });
      $("#prefs").close();
      afterChoices?.();
    } finally {
      $("#prefok").disabled = false;
    }
  };
  $("#prefs").addEventListener("click", (event) => {
    const data = event.target.closest("button")?.dataset;
    if (data?.diet) {
      diet = data.diet;
      drawChoices();
    }
    if (data?.al) chooseAllergen(data.al);
  });
}
