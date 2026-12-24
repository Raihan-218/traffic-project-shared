// Density over time, one line per approach, with a table for the same data.
// Module owner: Nitesh Sharma (Frontend, React)
import { useState } from "react";

const W = 760, H = 240, LEFT = 40, RIGHT = 12, TOP = 12, BOTTOM = 28;
const clock = (seconds, exact) => new Date(seconds * 1000).toLocaleTimeString([], {
  hour: "2-digit", minute: "2-digit", ...(exact && { second: "2-digit" }) });

function niceMax(value) {
  const step = [5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].find((s) => value / s <= 4) || 2000;
  return { step, max: Math.max(step, Math.ceil(value / step) * step) };
}

export default function HistoryChart({ points, names }) {
  const [hover, setHover] = useState(null);
  if (points.length < 2) {
    return <p className="muted empty">History appears here after about 30 seconds of running.</p>;
  }
  const start = points[0].at, end = points[points.length - 1].at;
  const { step, max } = niceMax(Math.max(...points.flatMap((p) => Object.values(p.values))));
  const x = (at) => LEFT + ((at - start) / (end - start)) * (W - LEFT - RIGHT);
  const y = (value) => TOP + (1 - value / max) * (H - TOP - BOTTOM);
  const ticks = Array.from({ length: max / step + 1 }, (_, i) => i * step);
  const index = hover === null ? null : Math.min(hover, points.length - 1);
  const point = index === null ? null : points[index];

  function move(event) {
    const box = event.currentTarget.getBoundingClientRect();
    const at = start + (((event.clientX - box.left) / box.width) * W - LEFT) /
      (W - LEFT - RIGHT) * (end - start);
    let best = 0;
    points.forEach((p, i) => { if (Math.abs(p.at - at) < Math.abs(points[best].at - at)) best = i; });
    setHover(best);
  }
  function key(event) {
    const change = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!change) return;
    event.preventDefault();
    setHover((i) => Math.min(points.length - 1, Math.max(0, (i ?? points.length) + change)));
  }

  return (
    <div className="chart">
      <ul className="legend">
        {names.map((name, i) => <li key={name}><i className={`key s${i}`} />{name}</li>)}
      </ul>
      <div className="plot">
        <svg viewBox={`0 0 ${W} ${H}`} tabIndex="0" role="img" onPointerMove={move}
          onPointerLeave={() => setHover(null)} onKeyDown={key} onBlur={() => setHover(null)}
          aria-label="Traffic density per approach over time. Use the arrow keys to read values.">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={LEFT} x2={W - RIGHT} y1={y(t)} y2={y(t)} className="grid" />
              <text x={LEFT - 8} y={y(t) + 4} textAnchor="end" className="tick">{t}</text>
            </g>
          ))}
          {[0, 0.5, 1].map((f) => (
            <text key={f} x={x(start + f * (end - start))} y={H - 8} className="tick"
              textAnchor={["start", "middle", "end"][f * 2]}>{clock(start + f * (end - start), end - start < 300)}</text>
          ))}
          {names.map((name, i) => (
            <polyline key={name} className={`line s${i}`}
              points={points.filter((p) => name in p.values)
                .map((p) => `${x(p.at).toFixed(1)},${y(p.values[name]).toFixed(1)}`).join(" ")} />
          ))}
          {point && <line x1={x(point.at)} x2={x(point.at)} y1={TOP} y2={H - BOTTOM} className="cross" />}
          {point && names.map((name, i) => name in point.values && (
            <circle key={name} cx={x(point.at)} cy={y(point.values[name])} r="4" className={`dot s${i}`} />
          ))}
        </svg>
        {point && (
          <div className={`tip ${x(point.at) > W / 2 ? "left" : ""}`}
            style={{ left: `${(x(point.at) / W) * 100}%` }}>
            <span className="muted">{clock(point.at, true)}</span>
            {names.map((name, i) => (
              <div key={name}><i className={`key s${i}`} /><b>{point.values[name] ?? "–"}</b> {name}</div>
            ))}
          </div>
        )}
      </div>
      <details>
        <summary>Show as table</summary>
        <div className="scroll">
          <table>
            <thead><tr><th>Time</th>{names.map((n) => <th key={n} className="num">{n}</th>)}</tr></thead>
            <tbody>{[...points].reverse().map((p) => (
              <tr key={p.at}><td>{clock(p.at, true)}</td>
                {names.map((n) => <td key={n} className="num">{p.values[n] ?? "–"}</td>)}</tr>
            ))}</tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
