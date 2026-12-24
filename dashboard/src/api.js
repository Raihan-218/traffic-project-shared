// Calls to the FastAPI backend.
// Module owner: Nitesh Sharma (Frontend, React)

// sessionStorage: the login ends when the browser tab is closed.
const KEY = "traffic-session";

export const loadSession = () => JSON.parse(sessionStorage.getItem(KEY) || "null");
export const saveSession = (session) =>
  session ? sessionStorage.setItem(KEY, JSON.stringify(session)) : sessionStorage.removeItem(KEY);

export async function login(username, password) {
  const response = await fetch("/api/login", {
    method: "POST",
    body: new URLSearchParams({ username, password }),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || "The server is not reachable.");
  return body;
}

export async function call(session, path, body) {
  const response = await fetch(`/api${path}`, {
    method: body ? "POST" : "GET",
    headers: {
      Authorization: `Bearer ${session.access_token}`,
      ...(body && { "Content-Type": "application/json" }),
    },
    body: body && JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "The request failed.");
    error.status = response.status;
    throw error;
  }
  return data;
}

// Live updates. Reconnects by itself; returns a function that stops it.
export function subscribe(session, { onData, onDown, onExpired }) {
  let socket, timer, stopped = false;
  const open = () => {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocket(`${scheme}://${location.host}/api/live`);
    socket.onopen = () => socket.send(session.access_token);
    socket.onmessage = (event) => onData(JSON.parse(event.data));
    socket.onclose = (event) => {
      if (stopped) return;
      if (event.code === 4401) return onExpired();
      onDown();
      timer = setTimeout(open, 2000);
    };
  };
  open();
  return () => {
    stopped = true;
    clearTimeout(timer);
    socket.close();
  };
}
