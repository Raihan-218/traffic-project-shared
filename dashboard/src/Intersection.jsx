// Plan view of a junction: queue length and signal on each arm.
// Module owner: Nitesh Sharma (UI/UX)

const LETTER = { RED: "R", YELLOW: "Y", GREEN: "G" };
const FULL_QUEUE = 80; // PCU drawn as a completely full arm

export default function Intersection({ junction }) {
  return (
    <svg viewBox="0 0 400 400" className="intersection" role="img"
      aria-label={junction.approaches.map((a) => `${a.name}: ${a.signal}, ${a.vehicles} waiting`).join("; ")}>
      <rect x="160" y="0" width="80" height="400" className="road" />
      <rect x="0" y="160" width="400" height="80" className="road" />
      {junction.approaches.map((approach, index) => {
        const length = Math.min(approach.density_pcu / FULL_QUEUE, 1) * 118;
        const angle = index * 90;
        const [x, y] = [[200, 14], [386, 200], [200, 386], [14, 200]][index];
        const anchor = ["middle", "end", "middle", "start"][index];
        return (
          <g key={approach.name}>
            <g transform={`rotate(${angle} 200 200)`}>
              <line x1="200" x2="200" y1="24" y2="150" className="lane" />
              <rect x="206" y={146 - length} width="26" height={length} rx="3" className="queue" />
              <line x1="203" x2="237" y1="151" y2="151" className="stopline" />
              <g transform={`translate(219 170) rotate(${-angle})`}>
                <circle r="14" className={`lamp ${approach.signal.toLowerCase()}`} />
                <text className="lamp-letter" textAnchor="middle" dy="5">{LETTER[approach.signal]}</text>
              </g>
            </g>
            <text x={x} y={index % 2 ? y - 48 : y} textAnchor={anchor} className="arm-name">
              {approach.name}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
