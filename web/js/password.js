// The recovery code, and changing the password from the profile.

import { $, safe, toast } from "./core.js";
import { api, setToken } from "./api.js";
import { showInfo } from "./menu.js";
import { U } from "./words.js";

const copyRow = (code) => `
  <label class="field">${U("Your recovery code", "आपका रिकवरी कोड")}
    <span class="copyrow"><input id="reccode" readonly value="${safe(code)}">
      <button type="button" class="plain" data-copy="reccode">${U("Copy", "कॉपी करें")}</button></span>
  </label>`;

// Shown once: after signing up, after a reset, or when the user asks for a new one
export function showCode(code, then) {
  showInfo(`
    <div id="codebox">
      <h2>${U("Save your recovery code", "अपना रिकवरी कोड सेव करें")}</h2>
      <p>${U(
        "If you forget your password, this code lets you set a new one. Keep it somewhere safe. It won't be shown again.",
        "पासवर्ड भूल जाएँ, तो इसी कोड से नया पासवर्ड बनेगा। इसे सुरक्षित जगह रखें। यह दोबारा नहीं दिखेगा।",
      )}</p>
      ${copyRow(code)}
    </div>`);
  const box = $("#info");
  box.querySelector(".cta[data-close]").textContent = U("I've saved it", "मैंने सेव कर लिया");
  box.addEventListener(
    "close",
    () => {
      box.innerHTML = ""; // the code shouldn't stay on the page
      then?.();
    },
    { once: true },
  );
}

export function openPassword() {
  showInfo(`
    <form id="passform">
      <h2>${U("Password", "पासवर्ड")}</h2>
      <label class="field">${U("Current password", "अभी का पासवर्ड")}
        <input name="current" type="password" required maxlength="128" autocomplete="current-password"></label>
      <label class="field">${U("New password", "नया पासवर्ड")}
        <input name="password" type="password" minlength="8" maxlength="128" autocomplete="new-password"
          placeholder="${U("At least 8 characters", "कम से कम 8 अक्षर")}"></label>
      <p class="no" role="alert" hidden></p>
      <button class="cta" value="change">${U("Change password", "पासवर्ड बदलें")}</button>
      <p class="soft small">${U(
        "This logs out your other devices and AI apps.",
        "इससे आपके दूसरे डिवाइस और AI ऐप लॉग आउट हो जाएँगे।",
      )}</p>
      <button class="link" value="code">${U("Lost your recovery code? Get a new one", "रिकवरी कोड खो गया? नया लीजिए")}</button>
    </form>`);
  $("#passform").onsubmit = submit;
}

async function submit(event) {
  event.preventDefault();
  const form = event.target;
  const wantsCode = event.submitter?.value === "code";
  const { current, password } = Object.fromEntries(new FormData(form));
  const problem = form.querySelector("[role=alert]");
  problem.hidden = true;
  if (!wantsCode && password.length < 8) {
    problem.textContent = U("The password needs at least 8 characters.", "पासवर्ड में कम से कम 8 अक्षर हों।");
    problem.hidden = false;
    return;
  }
  const buttons = [...form.querySelectorAll("button")];
  buttons.forEach((button) => (button.disabled = true));
  try {
    if (wantsCode) {
      showCode((await api("POST", "/auth/recovery-code", { password: current })).recovery_code);
    } else {
      setToken((await api("PUT", "/auth/password", { current, password })).token);
      $("#info").close();
      toast(U("Your password is changed", "आपका पासवर्ड बदल गया"));
    }
  } catch (error) {
    problem.textContent = error.message;
    problem.hidden = false;
  } finally {
    buttons.forEach((button) => (button.disabled = false));
  }
}
