// Talking to Genie. The browser turns speech into text, and text into speech.
// A spoken "yes" goes through the same check on the server as a typed one.

import { $, toast } from "./core.js";
import { U, language } from "./words.js";

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const speech = window.speechSynthesis;

let listening = null;
let speakReplies = localStorage.twiggySpeak === "yes";

function drawButtons() {
  const mic = $("#mic");
  mic.classList.toggle("on", Boolean(listening));
  mic.ariaLabel = mic.title = listening ? U("Stop listening", "सुनना बंद करें") : U("Speak", "बोलिए");
  const speaker = $("#speaker");
  speaker.setAttribute("aria-pressed", String(speakReplies));
  speaker.ariaLabel = speaker.title = speakReplies
    ? U("Genie speaks. Tap to mute", "जिनी बोल रहा है। बंद करने के लिए दबाएँ")
    : U("Let Genie speak", "जिनी की आवाज़ चालू करें");
}

function setSpeaking(on) {
  speakReplies = on;
  localStorage.twiggySpeak = on ? "yes" : "no";
  if (!on) speech?.cancel();
  drawButtons();
}

function listen(send) {
  if (listening) return listening.stop();
  if (!Recognition) {
    toast(U("Voice works in Chrome and Edge. Please type here instead.", "आवाज़ Chrome और Edge में चलती है। यहाँ लिखकर बताइए।"));
    return;
  }
  speech?.cancel(); // or Genie would hear itself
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
    if (!heard.trim()) return;
    if (!speakReplies) setSpeaking(true); // someone who speaks wants to hear the answer
    if (send(heard)) input.value = "";
  };
  listening.start();
  drawButtons();
}

export function speak(text) {
  if (!speakReplies || !speech || $("#genie").hidden || !text) return;
  const hindi = /[\u0900-\u097f]/.test(text);
  const words = new SpeechSynthesisUtterance(
    text.replace(/₹\s?([\d,]+)/g, (_, amount) => `${amount.replace(/,/g, "")} ${hindi ? "रुपये" : "rupees"}`),
  );
  words.lang = hindi ? "hi-IN" : "en-IN";
  const voice = speech.getVoices().find((option) => option.lang.replace("_", "-") === words.lang);
  if (voice) words.voice = voice;
  speech.speak(words); // waits for its turn if Genie is still speaking
}

export function startVoice(send) {
  $("#mic").onclick = () => listen(send);
  $("#speaker").onclick = () => setSpeaking(!speakReplies);
  drawButtons();
}

export { drawButtons as drawVoiceButtons };
