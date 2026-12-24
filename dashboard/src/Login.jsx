// Module owner: Nitesh Sharma (Frontend, React)
import { useState } from "react";
import { login } from "./api.js";

export default function Login({ onLogin, notice }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    setBusy(true);
    setError("");
    try {
      onLogin(await login(form.get("username"), form.get("password")));
    } catch (problem) {
      setError(problem.message);
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <form onSubmit={submit} className="panel">
        <h1>Traffic control</h1>
        <p className="muted">Sign in to see live signals.</p>
        <label>Username<input name="username" autoComplete="username" required autoFocus /></label>
        <label>Password
          <input name="password" type="password" autoComplete="current-password" required />
        </label>
        {(error || notice) && <p role="alert" className="error">{error || notice}</p>}
        <button className="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
    </main>
  );
}
