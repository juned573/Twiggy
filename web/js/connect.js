// Connecting AI apps: a token to copy, or the "Allow" question from an app like ChatGPT.

import { $, safe, state, toast } from "./core.js";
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
        "Order from Twiggy inside Claude, ChatGPT or any other app that supports MCP. It uses your own profile, so your diet, allergies, city and budget apply there too.",
        "Claude, ChatGPT या MCP वाले किसी भी ऐप से Twiggy पर ऑर्डर कीजिए। वहाँ भी आपकी पसंद, एलर्जी, शहर और बजट लागू रहेंगे।",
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
      <h3>${U("In ChatGPT and other apps", "ChatGPT और दूसरे ऐप में")}</h3>
      <p>${U(
        "You don't need a token. Add the server URL, choose OAuth, and Twiggy will ask you to allow it.",
        "टोकन की ज़रूरत नहीं है। सर्वर का पता डालें, OAuth चुनें, फिर Twiggy आपसे अनुमति माँगेगा।",
      )}</p>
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

// ---- an AI app asks for permission. It sends the user here with ?allow=... in the address.

export function rememberRequest() {
  const found = new URLSearchParams(location.search).get("allow");
  if (!found) return;
  sessionStorage.twiggyAllow = found; // the user may have to log in first
  history.replaceState(null, "", "/");
}

export const hasRequest = () => Boolean(sessionStorage.twiggyAllow);

export async function openRequest() {
  let asking;
  try {
    asking = await api("GET", `/connect/requests/${encodeURIComponent(sessionStorage.twiggyAllow)}`);
  } catch (error) {
    delete sessionStorage.twiggyAllow;
    return toast(safe(error.message));
  }
  const app = safe(asking.app);
  $("#info").innerHTML = `
    <div id="mcpbox">
      <h2>${U(`Allow ${app} to use Twiggy?`, `${app} को Twiggy इस्तेमाल करने दें?`)}</h2>
      <p>${U("You are logged in as", "आप इस अकाउंट में हैं:")} <b>${safe(state.user.name)}</b> (${safe(state.user.email)}).</p>
      <ul>
        <li>${U("It can see your name, address, diet, allergies and budget.", "यह आपका नाम, पता, खाने की पसंद, एलर्जी और बजट देख सकेगा।")}</li>
        <li>${U("It can change your cart and budget, place orders and cancel them.", "यह कार्ट और बजट बदल सकेगा, ऑर्डर कर सकेगा और कैंसल कर सकेगा।")}</li>
        <li>${U("It can't see your password or change your address or allergies.", "यह आपका पासवर्ड नहीं देख सकता, और पता या एलर्जी नहीं बदल सकता।")}</li>
      </ul>
      <p>${U("You will go back to", "इसके बाद आप यहाँ जाएँगे:")} <b>${safe(asking.goes_to)}</b>.
        ${U("If you didn't start this yourself, choose Don't allow.", "अगर यह आपने शुरू नहीं किया, तो अनुमति न दें।")}</p>
      <div class="copyrow">
        <button type="button" class="cta" data-answer="yes">${U("Allow", "अनुमति दें")}</button>
        <button type="button" class="plain" data-answer="no">${U("Don't allow", "अनुमति न दें")}</button>
      </div>
      <button type="button" class="link" data-go="out">${U("Use another account", "दूसरा अकाउंट इस्तेमाल करें")}</button>
    </div>`;
  $("#info").showModal();
}

export async function answer(choice, button) {
  button.disabled = true;
  try {
    const { url } = await api("POST", `/connect/requests/${encodeURIComponent(sessionStorage.twiggyAllow)}`, {
      allow: choice === "yes",
    });
    delete sessionStorage.twiggyAllow;
    location.assign(url);
  } catch (error) {
    button.disabled = false;
    toast(safe(error.message));
  }
}

export function startConnect() {
  // The token shouldn't stay on the page after the box is closed
  $("#info").addEventListener("close", () => {
    token = "";
    if ($("#mcpbox")) $("#info").innerHTML = "";
  });
}
