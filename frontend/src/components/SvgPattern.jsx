import { patternShapes } from "../lib/patterns.js";

const ink = (token, opacity) =>
  token === "l" ? `rgba(255,255,255,${opacity})` : `rgba(0,0,0,${opacity})`;

// An SVG <pattern> that fills with the layer color and draws the material
// pattern on top. Tile size is in plan feet.
export default function SvgPattern({ id, patternId, color, tile = 2.4 }) {
  const shapes = patternShapes(patternId);
  return (
    <pattern id={id} width={tile} height={tile} patternUnits="userSpaceOnUse">
      <rect width={tile} height={tile} fill={color} />
      {shapes.map((s, i) => {
        const sw = (s.sw ?? 0.05) * tile;
        const o = s.o ?? 0.45;
        if (s.k === "l") {
          return (
            <line
              key={i}
              x1={s.x1 * tile}
              y1={s.y1 * tile}
              x2={s.x2 * tile}
              y2={s.y2 * tile}
              stroke={ink(s.s, o)}
              strokeWidth={sw}
              strokeLinecap="round"
              fill="none"
            />
          );
        }
        if (s.k === "c") {
          return (
            <circle
              key={i}
              cx={s.cx * tile}
              cy={s.cy * tile}
              r={s.r * tile}
              fill={s.f ? ink(s.f, o) : "none"}
              stroke={s.s ? ink(s.s, o) : "none"}
              strokeWidth={s.s ? sw : 0}
            />
          );
        }
        return (
          <rect
            key={i}
            x={s.x * tile}
            y={s.y * tile}
            width={s.w * tile}
            height={s.h * tile}
            fill={s.f ? ink(s.f, o) : "none"}
            stroke={s.s ? ink(s.s, o) : "none"}
            strokeWidth={s.s ? sw : 0}
          />
        );
      })}
    </pattern>
  );
}
