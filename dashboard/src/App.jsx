// Live dashboard: junction list, live signals, operator controls, history.
// Module owner: Nitesh Sharma (Frontend, React)
import { useCallback, useEffect, useState } from "react";
import { call, loadSession, saveSession, subscribe } from "./api.js";
import HistoryChart from "./HistoryChart.jsx";
import Intersection from "./Intersection.jsx";
import Login from "./Login.jsx";

const MODES = {
  adaptive: "Adaptive", fixed: "Fixed time", emergency: "Emergency priority",
  fallback: "Fallback cycle",
};
const RANGES = [[15, "15 minutes"], [60, "1 hour"], [360, "6 hours"], [1440, "24 hours"]];
const CLASSES = {
  car: ["car", "cars"], two_wheeler: ["two-wheeler", "two-wheelers"], auto: ["auto", "autos"],
  lcv: ["light goods vehicle", "light goods vehicles"], bus: ["bus", "buses"],
  truck: ["truck", "trucks"], bicycle: ["bicycle", "bicycles"], ambulance: ["ambulance", "ambulances"],
};
const time = (date) => date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const describe = (counts) =>
  Object.entries(counts).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1])
    .map(([kind, n]) => `${n} ${(CLASSES[kind] || [kind, kind])[n === 1 ? 0 : 1]}`).join(", ") || "none";

export default function App() {
  const [session, setSession] = useState(loadSession);
  const [notice, setNotice] = useState("");
  const change = useCallback((next, message = "") => {
    saveSession(next);
    setSession(next);
    setNotice(message);
  }, []);
  if (!session) return <Login onLogin={change} notice={notice} />;
  return <Dashboard session={session} onLogout={change} />;
}

function Dashboard({ session, onLogout }) {
  const [state, setState] = useState(null);
  const [updated, setUpdated] = useState(null);
  const [online, setOnline] = useState(true);
  const [selected, setSelected] = useState("J1");
  const [message, setMessage] = useState("");
  const [actions, setActions] = useState(0);
  const expired = useCallback(() => onLogout(null, "Your session ended. Please sign in again."), [onLogout]);

  useEffect(() => subscribe(session, {
    onData: (data) => { setState(data); setUpdated(new Date()); setOnline(true); },
    onDown: () => setOnline(false),
    onExpired: expired,
  }), [session, expired]);

  async function act(path, body, done) {
    try {
      await call(session, path, body);
      setMessage(done);
      setTimeout(() => setActions((n) => n + 1), 1500); // the server saves once a second
    } catch (problem) {
      if (problem.status === 401) return expired();
      setMessage(problem.message);
    }
  }

  const junction = state?.junctions.find((j) => j.id === selected);
  const canControl = session.role !== "viewer";
  return (
    <>
      <header>
        <h1>Traffic control</h1>
        <span className="muted">{session.username} ({session.role})</span>
        <button onClick={() => onLogout(null)}>Sign out</button>
      </header>
      {!online && (
        <p role="alert" className="banner critical">
          <b>Data unavailable.</b> {updated ? `Last update ${time(updated)}.` : ""} Reconnecting…
        </p>
      )}
      {state?.warning && <p role="alert" className="banner warning"><b>Warning:</b> {state.warning}.</p>}
      {state?.safety_faults.length > 0 && (
        <p role="alert" className="banner critical"><b>Safety stop:</b> {state.safety_faults.at(-1)}</p>
      )}
      {!junction ? <p className="muted loading">Waiting for live data…</p> : (
        <main className={online ? "" : "dim"}>
          <nav aria-label="Junctions">
            {state.junctions.map((j) => (
              <button key={j.id} aria-pressed={j.id === selected} onClick={() => { setSelected(j.id); setMessage(""); }}>
                <b>{j.id}</b> {j.name}
                <small>{j.approaches.reduce((n, a) => n + a.vehicles, 0)} waiting, {MODES[j.mode].toLowerCase()}</small>
              </button>
            ))}
          </nav>
          <Live junction={junction} clock={state.simulated_time} />
          {canControl && <Controls junction={junction} act={act} message={message} />}
          <History session={session} junction={junction} expired={expired} refresh={actions} />
        </main>
      )}
    </>
  );
}

function Live({ junction, clock }) {
  const moving = junction.phase !== "RED";
  return (
    <section className="panel live">
      <div>
        <Intersection junction={junction} />
      </div>
      <div>
        <p className="muted">{MODES[junction.mode]}</p>
        <h2>
          {moving ? `${junction.active} is ${junction.phase.toLowerCase()}` : "All red"}
          <span className="countdown">{Math.ceil(junction.remaining_s)} s</span>
        </h2>
        <p>Reason: {junction.reason}.</p>
        <table>
          <thead>
            <tr><th>Approach</th><th>Signal</th><th className="num">Waiting</th>
              <th className="num">Density (PCU)</th><th className="num">Red for</th>
              <th className="num">Passed</th></tr>
          </thead>
          <tbody>
            {junction.approaches.map((a) => (
              <tr key={a.name}>
                <td>{a.name}<small>{describe(a.counts)}</small></td>
                <td><span className={`chip ${a.signal.toLowerCase()}`}>{a.signal.toLowerCase()}</span></td>
                <td className="num">{a.vehicles}</td>
                <td className="num">{a.density_pcu.toFixed(1)}</td>
                <td className="num">{a.red_for_s ? `${a.red_for_s} s` : "–"}</td>
                <td className="num">{a.passed}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted facts">
          {junction.source === "simulation" ? `Simulated traffic, simulated time ${clock}` : "Camera counts"}
          {" · "}Signal hardware {junction.hardware_online ? "connected" : "not connected"}
        </p>
      </div>
    </section>
  );
}

function Controls({ junction, act, message }) {
  const [approach, setApproach] = useState("");
  const names = junction.approaches.map((a) => a.name);
  const chosen = names.includes(approach) ? approach : names[0];
  const other = junction.selected_mode === "adaptive" ? "fixed" : "adaptive";
  return (
    <section className="panel controls" aria-label="Operator controls">
      <button onClick={() => act(`/junctions/${junction.id}/control`, { mode: other }, `${junction.id} is now ${MODES[other].toLowerCase()}.`)}>
        Switch to {MODES[other].toLowerCase()}
      </button>
      {junction.source === "camera" && (
        <button onClick={() => act(`/junctions/${junction.id}/control`, { source: "simulation" }, "Using simulated traffic.")}>
          Use simulated traffic
        </button>
      )}
      <label>Ambulance from
        <select value={chosen} onChange={(e) => setApproach(e.target.value)}>
          {names.map((n) => <option key={n}>{n}</option>)}
        </select>
      </label>
      <button className="primary" onClick={() => act("/emergency", { junction: junction.id, approach: chosen }, `Priority given to ${chosen}.`)}>
        Give priority
      </button>
      <span role="status">{message}</span>
    </section>
  );
}

function History({ session, junction, expired, refresh }) {
  const [minutes, setMinutes] = useState(15);
  const [data, setData] = useState(null);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState("");
  const id = junction.id;

  useEffect(() => {
    let current = true;
    async function load() {
      try {
        const [history, emergencies] = await Promise.all([
          call(session, `/history/${id}?minutes=${minutes}`), call(session, "/emergencies")]);
        if (!current) return;
        setData(history);
        setEvents(emergencies);
        setError("");
      } catch (problem) {
        if (!current) return;
        if (problem.status === 401) expired();
        else setError("History could not be loaded.");
      }
    }
    load();
    const timer = setInterval(load, 15000);
    return () => { current = false; clearInterval(timer); };
  }, [session, id, minutes, expired, refresh]);

  const fresh = data?.junction === id;
  return (
    <section className="panel">
      <div className="row">
        <h2>History</h2>
        <label>Period
          <select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            {RANGES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        {error && <span role="alert" className="error">{error}</span>}
      </div>
      {fresh && (
        <>
          <h3>Traffic density per approach (PCU)</h3>
          <HistoryChart points={data.density} names={data.approaches.map((a) => a.name)} />
          <div className="columns">
            <div>
              <h3>Totals for this period</h3>
              <table>
                <thead><tr><th>Approach</th><th className="num">Vehicles passed</th>
                  <th className="num">Green phases</th><th className="num">Average planned green</th></tr></thead>
                <tbody>{data.approaches.map((a) => (
                  <tr key={a.name}><td>{a.name}</td><td className="num">{a.passed}</td>
                    <td className="num">{a.greens}</td>
                    <td className="num">{a.greens ? `${a.average_planned_green_s} s` : "–"}</td></tr>
                ))}</tbody>
              </table>
            </div>
            <div>
              <h3>Latest emergency requests, all junctions</h3>
              {events.length === 0 ? <p className="muted">None yet.</p> : (
                <table>
                  <thead><tr><th>Time</th><th>Where</th><th>Requested by</th><th>Result</th></tr></thead>
                  <tbody>{events.slice(0, 6).map((e, i) => (
                    <tr key={i}><td>{time(new Date(e.at * 1000))}</td><td>{e.junction} {e.approach}</td>
                      <td>{e.source}</td><td>{e.accepted ? "accepted" : "refused"}</td></tr>
                  ))}</tbody>
                </table>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
