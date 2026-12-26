// "Connect to Claude": the MCP address and a token for the user's own account.

import { $, safe, toast } from "./core.js";
import { api } from "./api.js";
import { showInfo } from "./menu.js";
import { U } from "./words.js";

let token = ""; // only while the box is open, the server can't show it again

export async function openConnect() {
  token = "";
  draw(0);
  const { active } = await api("GET", "/connect").catch(() => ({ active: 0 }));
  if ($("#mcpbox") && !token) draw(active);
}

const copyRow = (id, label, value) => `
  <label class="field">${label}
    <span class="copyrow"><input id="${id}" readonly value="${safe(value)}">
      <button type="button" class="plain" data-copy="${id}">${U("Copy", "कॉपी करें")}</button></span>
  </label>`;

function draw(active) {
  showInfo(`
    <div id="mcpbox">
      <h2>${U("Connect to Claude", "Claude से जोड़ें")}</h2>
      <p>${U(
        "Order from Twiggy inside Claude, or any MCP app that accepts a bearer token. It uses your own profile, so your diet, allergies, city and budget apply there too.",
        "Claude या bearer token लेने वाले किसी भी MCP ऐप से Twiggy पर ऑर्डर कीजिए। वहाँ भी आपकी पसंद, एलर्जी, शहर और बजट लागू रहेंगे।",
      )}</p>
      ${copyRow("mcpurl", U("Server URL", "सर्वर का पता (Server URL)"), `${location.origin}/mcp`)}
      ${token ? copyRow("mcptoken", U("Your token", "आपका टोकन"), token) : ""}
      ${
        token
          ? `<p class="soft small">${U(
              "Copy it now, it won't be shown again. Keep it private: anyone who has it can order as you. It works for 30 days.",
              "इसे अभी कॉपी कर लीजिए, यह दोबारा नहीं दिखेगा। किसी को न दें, क्योंकि इससे कोई भी आपके नाम से ऑर्डर कर सकता है। यह 30 दिन चलेगा।",
            )}</p>`
          : `<button type="button" class="cta" data-new-token>${U("Create my token", "मेरा टोकन बनाएँ")}</button>`
      }
      <h3>${U("In Claude", "Claude में")}</h3>
      <ol>
        <li>${U("Open Settings, then Connectors, and add a custom connector.", "Settings में Connectors खोलें और custom connector जोड़ें।")}</li>
        <li>${U("Paste the server URL.", "सर्वर का पता पेस्ट करें।")}</li>
        <li>${U("Choose API key, paste the token and send it as Authorization: Bearer.", "API key चुनें, टोकन पेस्ट करें और Authorization: Bearer चुनें।")}</li>
        <li>${U('In a new chat, try "Use Twiggy to find something spicy under 300".', 'नई चैट में लिखें: "Use Twiggy to find something spicy under 300"')}</li>
      </ol>
      ${
        active
          ? `<div class="row"><span>${U(`Active tokens: ${active}`, `चालू टोकन: ${active}`)}</span>
              <button type="button" class="rm" data-disconnect>${U("Disconnect all", "सब हटाएँ")}</button></div>`
          : ""
      }
    </div>`);
}

export async function newToken(_, button) {
  button.disabled = true;
  try {
    token = (await api("POST", "/connect")).token;
    const { active } = await api("GET", "/connect");
    if ($("#info").open) draw(active);
  } catch (error) {
    button.disabled = false;
    toast(safe(error.message));
  }
}

export async function disconnect() {
  try {
    await api("DELETE", "/connect");
    token = "";
    draw(0);
    toast(U("All AI apps are disconnected", "सभी AI ऐप हटा दिए गए"));
  } catch (error) {
    toast(safe(error.message));
  }
}

export async function copy(id, button) {
  const input = $(`#${id}`);
  input.select();
  try {
    await navigator.clipboard.writeText(input.value);
    button.textContent = U("Copied", "कॉपी हो गया");
  } catch {
    toast(U("Press Ctrl+C to copy it", "कॉपी करने के लिए Ctrl+C दबाएँ"));
  }
}

export function startConnect() {
  // The token shouldn't stay on the page after the box is closed
  $("#info").addEventListener("close", () => {
    token = "";
    if ($("#mcpbox")) $("#info").innerHTML = "";
  });
}
