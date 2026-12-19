// A scalable enamel shield. Edges and reflected highlights stay sharp at all sizes.
export function Emblem() {
  return (
    <svg
      className="emblem"
      aria-hidden="true"
      viewBox="0 0 136 136"
      fill="none"
    >
      <defs>
        <linearGradient id="rim" x1="0" y1=".2" x2=".65" y2="1">
          <stop stopColor="#fff" />
          <stop offset=".32" stopColor="#87c4ff" />
          <stop offset=".54" stopColor="#e5f9ff" />
          <stop offset=".86" stopColor="#297cff" />
          <stop offset="1" stopColor="#aad9ff" />
        </linearGradient>
        <linearGradient id="blue" x1=".1" x2=".78" y2=".96">
          <stop stopColor="#8ceaff" />
          <stop offset=".25" stopColor="#46b6ff" />
          <stop offset=".61" stopColor="#007bfc" />
          <stop offset="1" stopColor="#293bd1" />
        </linearGradient>
        <linearGradient id="shine" x2=".2" y2="1">
          <stop stopColor="#fff" stopOpacity=".75" />
          <stop offset=".54" stopColor="#e9fbff" stopOpacity=".12" />
          <stop offset="1" stopColor="#fff" stopOpacity=".3" />
        </linearGradient>
        <linearGradient id="checkFace" x2=".15" y2="1">
          <stop stopColor="#fff" />
          <stop offset=".7" stopColor="#f9fdff" />
          <stop offset="1" stopColor="#cce7ff" />
        </linearGradient>
        <path
          id="crest"
          d="M63 8q5-3 10 0 18 10.7 38 14.2 8 1.3 8 9.7v23.6q0 45-46.1 70-4.9 2.8-9.8 0Q17 100.5 17 55.5V31.9q0-8.4 8-9.7Q45 18.7 63 8Z"
        />
        <path id="tick" d="m44 64.5 15.6 15.6L93 45.8" />
      </defs>
      <use href="#crest" fill="#2363d7" y="2" />
      <use
        href="#crest"
        fill="url(#rim)"
        stroke="#fff"
        strokeOpacity=".93"
        strokeWidth="1.7"
      />
      <use
        href="#crest"
        transform="translate(68 67) scale(.919) translate(-68 -67)"
        fill="url(#blue)"
        stroke="#1987ec"
        strokeWidth="1.7"
      />
      <use
        href="#crest"
        transform="translate(68 67) scale(.896) translate(-68 -67)"
        stroke="url(#shine)"
        strokeWidth="1.7"
      />
      <path
        d="M25 44V33q0-3 5-4Q50 25 66 16q2-1 4 0 18 9.7 37 13 5 1 5 4v5Q86 71 27 78q-3-10-2-34Z"
        fill="url(#shine)"
        opacity=".65"
      />
      <path
        d="M68 17v103q43-25 44-63V34q0-4-5-5-19-3-39-12Z"
        fill="#013dde"
        opacity=".1"
      />
      <g strokeWidth="12" strokeLinejoin="round" strokeLinecap="round">
        <use href="#tick" y="3" stroke="#00289f" opacity=".32" />
        <use href="#tick" y="1.5" stroke="#88b6ff" />
        <use href="#tick" stroke="url(#checkFace)" />
      </g>
    </svg>
  );
}
