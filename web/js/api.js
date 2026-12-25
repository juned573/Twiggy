// Talks to the server. The token proves who the user is.

const KEY = "twiggyToken";
let token = localStorage.getItem(KEY);

export const signedIn = () => Boolean(token);

export function setToken(value) {
  token = value;
  if (value) localStorage.setItem(KEY, value);
  else localStorage.removeItem(KEY);
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function send(method, path, body) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const reply = await fetch(`/api${path}`, {
    method,
    headers,
    body: body && JSON.stringify(body),
  });
  if (reply.ok) return reply;

  const { detail } = await reply.json().catch(() => ({}));
  // Checks on the form fields come back as a list
  const message = Array.isArray(detail) ? detail[0].msg : detail;
  throw new ApiError(reply.status, message || "Something went wrong");
}

export async function api(method, path, body) {
  const reply = await send(method, path, body);
  return reply.status === 204 ? null : reply.json();
}

// Reads events that the server sends one by one (SSE)
export async function* events(method, path, body) {
  const reply = await send(method, path, body);
  const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader();
  let waiting = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) return;
    const parts = (waiting + value).split("\n\n");
    waiting = parts.pop(); // the last part may be incomplete
    for (const part of parts) yield JSON.parse(part.slice("data: ".length));
  }
}
