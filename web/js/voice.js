// Talking to Genie. The browser turns speech into text, and text into speech.
// Nothing we hear is sent by itself: the user checks the words and clicks "Yes, send".

import { $, toast } from "./core.js";
import { U, language } from "./words.js";

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const speech = window.speechSynthesis;

let listening = null;
let muted = localStorage.twiggySpeak === "no";
let aloud = false; // true only while Genie answers a message that was spoken

function drawButtons() {
  const mic = $("#mic");
  mic.classList.toggle("on", Boolean(listening));
  mic.ariaLabel = mic.title = listening ? U("Stop listening", "सुनना बंद करें") : U("Speak", "बोलिए");
  const speaker = $("#speaker");
  speaker.setAttribute("aria-pressed", String(!muted));
  speaker.ariaLabel = speaker.title = muted
    ? U("Voice is off. Tap to turn it on", "आवाज़ बंद है। चालू करने के लिए दबाएँ")
    : U("Voice is on: Genie answers aloud when you speak. Tap to mute", "आवाज़ चालू है: आप बोलेंगे तो जिनी बोलकर जवाब देगा। बंद करने के लिए दबाएँ");
}

function setMuted(on) {
  muted = on;
  localStorage.twiggySpeak = on ? "no" : "yes";
  if (on) hush();
  drawButtons();
}

function listen() {
  if (listening) return listening.stop();
  if (!Recognition) {
    toast(U("Voice works in Chrome and Edge. Please type here instead.", "आवाज़ Chrome और Edge में चलती है। यहाँ लिखकर बताइए।"));
    return;
  }
  hush(); // or Genie would hear itself
  hideCheck();
  const input = $("#type input");
  listening = new Recognition();
  // Indian English also writes Hinglish in English letters
  listening.lang = language.page === "hi" ? "hi-IN" : "en-IN";
  listening.interimResults = true;
  let heard = "";
  listening.onresult = (event) => {
    heard = [...event.results].map((result) => result[0].transcript).join("");
    input.value = heard;
  };
  listening.onerror = ({ error }) => {
    if (error === "not-allowed" || error === "service-not-allowed") {
      toast(U("Please allow the microphone for this page.", "कृपया इस पेज को माइक की अनुमति दीजिए।"));
    } else if (error !== "aborted") {
      toast(U("I couldn't hear that. Please try again.", "सुनाई नहीं दिया। फिर से बोलिए।"));
    }
  };
  listening.onend = () => {
    listening = null;
    drawButtons();
    if (heard.trim()) showCheck();
  };
  listening.start();
  drawButtons();
}

// ---- "Did I hear you right?"

function showCheck() {
  $("#heard span").textContent = U("Did I hear you right?", "क्या मैंने सही सुना?");
  $("#heardyes").textContent = U("Yes, send", "हाँ, भेजें");
  $("#heardagain").textContent = U("Say it again", "फिर से बोलें");
  $("#heardno").textContent = U("Cancel", "रद्द करें");
  $("#heard").hidden = false;
  $("#heardyes").focus();
}

function hideCheck() {
  $("#heard").hidden = true;
}

function cancelHeard() {
  hideCheck();
  $("#type input").value = "";
}

function beforeSubmit() {
  // The words in the box were spoken if we are still asking about them
  aloud = !muted && !$("#heard").hidden;
  setTimeout(() => {
    if (!$("#type input").value) hideCheck(); // else Genie was still busy
  });
}

// ---- Genie's voice

let warned = false;

const MEN = /prabhat|madhur|मधुर|rishi/i; // on Edge, and on iPhones

/** An Indian voice for this text. Hindi letters need a Hindi voice. */
function indianVoice(hindi) {
  const voices = speech.getVoices();
  for (const lang of hindi ? ["hi-IN"] : ["en-IN", "hi-IN"]) {
    // A Hindi voice reads English with an Indian accent. Chrome only has that one
    const found = voices.filter((voice) => voice.lang.replace("_", "-") === lang);
    // Genie is a man. Next best: voices that sound human
    const best =
      found.find((voice) => MEN.test(voice.name)) ||
      found.find((voice) => /natural|google/i.test(voice.name)) ||
      found[0];
    if (best) return best;
  }
  return null;
}

/** Stops Genie's voice. */
export function hush() {
  speech?.cancel();
}

function play(text, whenDone) {
  hush();
  queue(text, whenDone);
}

function queue(text, whenDone) {
  const hindi = /[\u0900-\u097f]/.test(text);
  const voice = indianVoice(hindi);
  if (!voice && !warned) {
    warned = true;
    toast(U("This browser has no Indian voice. Please use Chrome or Edge.", "इस ब्राउज़र में भारतीय आवाज़ नहीं है। Chrome या Edge इस्तेमाल कीजिए।"));
  }
  const easyToSay = text.replace(
    /₹\s?([\d,]+)/g,
    (_, amount) => `${amount.replace(/,/g, "")} ${hindi ? "रुपये" : "rupees"}`,
  );
  // One sentence at a time, because Chrome stops in the middle of long texts
  const sentences = easyToSay.split(/(?<=[.!?।])\s+|\n+/).filter((part) => part.trim());
  sentences.forEach((sentence, index) => {
    const words = new SpeechSynthesisUtterance(sentence.trim());
    words.lang = voice?.lang || (hindi ? "hi-IN" : "en-IN");
    if (voice) words.voice = voice;
    if (voice && !MEN.test(voice.name)) words.pitch = 0.6; // Chrome only has a woman
    if (index === sentences.length - 1) words.onend = whenDone;
    words.onerror = whenDone; // also when it is stopped
    speech.speak(words); // waits for its turn if Genie is still speaking
  });
}

/** Says a part of the answer, but only if the user's own message was spoken. */
export function speak(text) {
  if (aloud && speech && text && !$("#genie").hidden) queue(text);
}

/** The answer is complete. Later news, like "being cooked", stays silent. */
export function endAnswer() {
  aloud = false;
}

/** A small button to hear one message, also when it was typed. */
export function addListenButton(message, text) {
  if (!speech) return;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "hear";
  button.innerHTML = $("#speaker").innerHTML;
  const draw = (playing) => {
    button.classList.toggle("on", playing);
    button.ariaLabel = button.title = playing ? U("Stop", "रोकें") : U("Listen", "सुनिए");
  };
  button.onclick = () => {
    if (button.classList.contains("on")) return hush();
    play(text, () => draw(false));
    draw(true);
  };
  draw(false);
  message.append(button);
}

export function startVoice() {
  $("#mic").onclick = listen;
  $("#speaker").onclick = () => setMuted(!muted);
  $("#heardyes").onclick = () => $("#type").requestSubmit();
  $("#heardagain").onclick = listen;
  $("#heardno").onclick = cancelHeard;
  $("#type").addEventListener("submit", beforeSubmit);
  speech?.getVoices(); // the browser loads its voices only after the first question
  drawButtons();
}

export { drawButtons as drawVoiceButtons };
