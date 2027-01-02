// Pattern tiles for layer materials.
// Every pattern is drawn in a 0..1 tile space as a list of simple shapes.
// The same shapes feed the 2D SVG patterns and the 3D canvas textures.
// Ink tokens: "d" = dark ink, "l" = light ink.

function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const R = (x, y, w, h, o = {}) => ({
  k: "r", x, y, w, h, s: null, f: null, sw: 0.05, o: 0.45, ...o,
});
const L = (x1, y1, x2, y2, o = {}) => ({
  k: "l", x1, y1, x2, y2, s: "d", f: null, sw: 0.05, o: 0.45, ...o,
});
const C = (cx, cy, r, o = {}) => ({
  k: "c", cx, cy, r, s: null, f: null, sw: 0.05, o: 0.45, ...o,
});

function scatter(seed, count, rMin, rMax, o, lightShare = 0.45) {
  const rnd = rng(seed);
  const out = [];
  for (let i = 0; i < count; i++) {
    out.push(
      C(rnd(), rnd(), rMin + rnd() * (rMax - rMin), {
        f: rnd() > lightShare ? "d" : "l",
        o,
      })
    );
  }
  return out;
}

function wavyRows(rows, steps, amp, seed, o) {
  const rnd = rng(seed);
  const out = [];
  for (let r = 0; r < rows; r++) {
    const base = (r + 0.5) / rows;
    const freq = 1 + (r % 2);
    const phase = rnd() * Math.PI * 2;
    for (let i = 0; i < steps; i++) {
      const x1 = i / steps;
      const x2 = (i + 1) / steps;
      const y1 = base + amp * Math.sin(x1 * Math.PI * 2 * freq + phase);
      const y2 = base + amp * Math.sin(x2 * Math.PI * 2 * freq + phase);
      out.push(L(x1, y1, x2, y2, { s: r % 2 ? "l" : "d", sw: 0.04, o }));
    }
  }
  return out;
}

const GEN = {
  dots: () => scatter(11, 26, 0.016, 0.04, 0.42),
  sand: () => scatter(5, 60, 0.009, 0.02, 0.36),
  dashes: () => {
    const rnd = rng(7);
    const out = [];
    for (let i = 0; i < 12; i++) {
      const x = rnd();
      const y = rnd();
      const len = 0.07 + rnd() * 0.1;
      out.push(L(x, y, x + len, y + (rnd() - 0.5) * 0.06, { sw: 0.03, o: 0.4 }));
    }
    return out;
  },
  gravel: () => {
    const rnd = rng(9);
    const out = [];
    for (let i = 0; i < 9; i++) {
      out.push(
        C(rnd(), rnd(), 0.06 + rnd() * 0.06, {
          s: "d", f: "l", sw: 0.03, o: 0.45,
        })
      );
    }
    return out;
  },
  splatter: () => {
    const rnd = rng(13);
    const out = [];
    for (let i = 0; i < 20; i++) {
      const x = rnd();
      const y = rnd();
      const a = rnd() * Math.PI;
      const len = 0.03 + rnd() * 0.06;
      out.push(
        L(x, y, x + Math.cos(a) * len, y + Math.sin(a) * len, {
          s: rnd() > 0.5 ? "d" : "l",
          sw: 0.03,
          o: 0.35,
        })
      );
    }
    return out;
  },
  cast: () => {
    const rnd = rng(17);
    const out = [];
    for (let i = 0; i < 10; i++) {
      out.push(C(rnd(), rnd(), 0.04 + rnd() * 0.05, { f: "d", o: 0.26 }));
    }
    return out.concat(scatter(19, 8, 0.012, 0.025, 0.3, 0));
  },
  block: () => [
    L(0, 0.5, 1, 0.5, { sw: 0.06, o: 0.5 }),
    L(0, 0.53, 1, 0.53, { s: "l", sw: 0.03, o: 0.3 }),
    L(0.25, 0.5, 0.25, 1, { sw: 0.05, o: 0.45 }),
    L(0.75, 0.5, 0.75, 1, { sw: 0.05, o: 0.45 }),
    L(0.5, 0, 0.5, 0.5, { sw: 0.05, o: 0.45 }),
  ],
  stone: () => {
    const rnd = rng(29);
    const out = [];
    for (let r = 0; r < 3; r++) {
      out.push(L(0, r / 3, 1, r / 3, { sw: 0.05, o: 0.45 }));
      for (let j = 0; j < 2; j++) {
        const x = rnd();
        out.push(L(x, r / 3, x, (r + 1) / 3, { sw: 0.04, o: 0.4 }));
      }
    }
    return out;
  },
  brick: () => {
    const out = [];
    for (let r = 0; r < 4; r++) {
      const y = r / 4;
      out.push(L(0, y, 1, y, { sw: 0.04, o: 0.45 }));
      const off = r % 2 ? 0.25 : 0;
      out.push(L(off, y, off, y + 0.25, { sw: 0.035, o: 0.4 }));
      out.push(L(off + 0.5, y, off + 0.5, y + 0.25, { sw: 0.035, o: 0.4 }));
    }
    return out;
  },
  wood: () => {
    const out = [];
    for (let i = 0; i < 5; i++) {
      const base = (i + 0.5) / 5;
      const freq = 1 + (i % 2);
      for (let k = 0; k < 12; k++) {
        const x1 = k / 12;
        const x2 = (k + 1) / 12;
        out.push(
          L(
            x1,
            base + 0.035 * Math.sin(x1 * Math.PI * 2 * freq + i),
            x2,
            base + 0.035 * Math.sin(x2 * Math.PI * 2 * freq + i),
            { s: i % 2 ? "l" : "d", sw: 0.035, o: 0.4 }
          )
        );
      }
    }
    return out;
  },
  stripesH: () => {
    const out = [];
    for (let i = 0; i < 4; i++) {
      const y = i / 4;
      out.push(L(0, y, 1, y, { sw: 0.09, o: 0.4 }));
      out.push(L(0, y + 0.07, 1, y + 0.07, { s: "l", sw: 0.04, o: 0.35 }));
    }
    return out;
  },
  stripesV: () => {
    const out = [];
    for (let i = 0; i < 4; i++) {
      const x = i / 4;
      out.push(L(x, 0, x, 1, { sw: 0.07, o: 0.4 }));
      out.push(L(x + 0.06, 0, x + 0.06, 1, { s: "l", sw: 0.035, o: 0.32 }));
    }
    return out;
  },
  bars: () => {
    const out = [];
    for (let i = 0; i < 4; i++) {
      const x = (i + 0.5) / 4;
      out.push(L(x - 0.06, 0, x - 0.06, 1, { sw: 0.045, o: 0.45 }));
      out.push(L(x + 0.06, 0, x + 0.06, 1, { sw: 0.03, o: 0.35 }));
      out.push(R(x - 0.03, 0, 0.06, 1, { f: "d", o: 0.16 }));
    }
    return out;
  },
  ribbed: () => {
    const out = [];
    for (let i = 0; i < 4; i++) {
      const x = (i + 0.5) / 4;
      out.push(L(x, 0, x, 1, { sw: 0.06, o: 0.45 }));
      out.push(L(x + 0.045, 0, x + 0.045, 1, { s: "l", sw: 0.05, o: 0.4 }));
      out.push(L(x - 0.04, 0, x - 0.04, 1, { s: "l", sw: 0.025, o: 0.25 }));
    }
    return out;
  },
  rings: () => {
    const out = [];
    for (const cx of [0.25, 0.75]) {
      for (const cy of [0.25, 0.75]) {
        out.push(C(cx, cy, 0.17, { s: "d", sw: 0.05, o: 0.42 }));
        out.push(C(cx, cy, 0.07, { s: "l", sw: 0.045, o: 0.4 }));
      }
    }
    return out;
  },
  ticks: () => {
    const out = [L(0, 0.5, 1, 0.5, { sw: 0.08, o: 0.45 })];
    out.push(L(0, 0.56, 1, 0.56, { s: "l", sw: 0.04, o: 0.35 }));
    for (const x of [0, 0.25, 0.5, 0.75]) {
      out.push(L(x, 0.18, x, 0.82, { sw: 0.05, o: 0.4 }));
    }
    return out;
  },
  cross: () => {
    const out = [];
    for (const gx of [0, 0.5]) {
      for (const gy of [0, 0.5]) {
        out.push(L(gx, gy, gx + 0.5, gy + 0.5, { sw: 0.04, o: 0.4 }));
        out.push(L(gx + 0.5, gy, gx, gy + 0.5, { sw: 0.04, o: 0.4 }));
      }
    }
    return out;
  },
  zigzag: () => {
    const out = [];
    for (let r = 0; r < 3; r++) {
      const top = r / 3;
      const pts = 8;
      for (let k = 0; k < pts; k++) {
        const x1 = k / pts;
        const x2 = (k + 1) / pts;
        const y1 = top + (k % 2 ? 0.11 : 0.03);
        const y2 = top + (k % 2 ? 0.03 : 0.11);
        out.push(L(x1, y1, x2, y2, { s: r % 2 ? "l" : "d", sw: 0.045, o: 0.42 }));
      }
    }
    return out;
  },
  waves: () => wavyRows(6, 4, 0.04, 41, 0.42),
  grid: () => [
    L(0, 0.5, 1, 0.5, { sw: 0.06, o: 0.42 }),
    L(0.5, 0, 0.5, 1, { sw: 0.06, o: 0.42 }),
    L(0, 0.54, 1, 0.54, { s: "l", sw: 0.03, o: 0.3 }),
    L(0.54, 0, 0.54, 1, { s: "l", sw: 0.03, o: 0.3 }),
  ],
  fluff: () => scatter(53, 44, 0.008, 0.024, 0.38, 0.4),
  gypsum: () => {
    const out = [
      L(0, 0.5, 1, 0.5, { sw: 0.025, o: 0.22 }),
      L(0, 0.53, 1, 0.53, { s: "l", sw: 0.02, o: 0.3 }),
    ];
    for (const x of [0.1, 0.35, 0.6, 0.85]) {
      out.push(C(x, 0.25, 0.026, { f: "d", o: 0.38 }));
      out.push(C(x, 0.78, 0.026, { f: "d", o: 0.38 }));
    }
    return out;
  },
  swirl: () => {
    const rnd = rng(59);
    const out = [];
    for (let i = 0; i < 5; i++) {
      out.push(
        C(rnd(), rnd(), 0.16 + rnd() * 0.14, {
          s: rnd() > 0.5 ? "d" : "l",
          sw: 0.035,
          o: 0.34,
        })
      );
    }
    return out;
  },
  tiles: () => {
    const out = [
      L(0, 0.5, 1, 0.5, { sw: 0.07, o: 0.45 }),
      L(0.5, 0, 0.5, 1, { sw: 0.07, o: 0.45 }),
    ];
    for (const gx of [0.125, 0.375, 0.625, 0.875]) {
      for (const gy of [0.125, 0.375, 0.625, 0.875]) {
        out.push(C(gx, gy, 0.022, { f: "d", o: 0.34 }));
      }
    }
    return out;
  },
  lap: () => {
    const out = [];
    for (let i = 0; i < 4; i++) {
      const y = i / 4;
      out.push(L(0, y, 1, y, { sw: 0.07, o: 0.45 }));
      out.push(L(0, y + 0.05, 1, y + 0.05, { s: "l", sw: 0.05, o: 0.4 }));
    }
    out.push(L(0.3, 0.25, 0.3, 0.5, { sw: 0.04, o: 0.35 }));
    out.push(L(0.7, 0.5, 0.7, 0.75, { sw: 0.04, o: 0.35 }));
    return out;
  },
  stucco: () => scatter(67, 36, 0.012, 0.03, 0.35),
  batten: () => {
    const out = [];
    for (const x of [0.24, 0.74]) {
      out.push(R(x, 0, 0.07, 1, { f: "d", o: 0.28 }));
      out.push(L(x + 0.07, 0, x + 0.07, 1, { s: "l", sw: 0.035, o: 0.35 }));
    }
    for (const x of [0, 0.5]) {
      out.push(L(x, 0, x, 1, { sw: 0.035, o: 0.35 }));
    }
    return out;
  },
  scallop: () => {
    const out = [];
    for (let r = 0; r < 3; r++) {
      const top = r / 3;
      out.push(L(0, top, 1, top, { s: "l", sw: 0.03, o: 0.3 }));
      const shift = r % 2 ? 0.5 : 0;
      for (let c = 0; c < 3; c++) {
        const cx = (c + shift + 0.25) / 3;
        out.push(
          C(cx, top + 0.19, 0.16, { s: "d", sw: 0.045, o: 0.42 })
        );
      }
    }
    return out;
  },
  claytile: () => {
    const out = [];
    for (let r = 0; r < 2; r++) {
      const top = r / 2;
      out.push(L(0, top, 1, top, { sw: 0.05, o: 0.4 }));
      for (let c = 0; c < 2; c++) {
        const cx = (c + (r % 2 ? 0.5 : 0) + 0.25) / 2;
        out.push(C(cx, top + 0.26, 0.22, { s: "d", f: "l", sw: 0.045, o: 0.38 }));
      }
    }
    return out;
  },
  seamsV: () => {
    const out = [];
    for (let i = 0; i < 2; i++) {
      const x = i / 2;
      out.push(L(x, 0, x, 1, { sw: 0.07, o: 0.45 }));
      out.push(L(x + 0.05, 0, x + 0.05, 1, { s: "l", sw: 0.06, o: 0.42 }));
    }
    return out;
  },
  membrane: () => {
    const out = [L(0, 0, 1, 0, { sw: 0.05, o: 0.35 })];
    out.push(L(0, 0.03, 1, 0.03, { s: "l", sw: 0.03, o: 0.3 }));
    for (const x of [0.25, 0.75]) {
      for (const y of [0.25, 0.75]) {
        out.push(C(x, y, 0.03, { f: "d", o: 0.3 }));
      }
    }
    return out;
  },
};

export const PATTERN_IDS = Object.keys(GEN);

export function patternShapes(patternId) {
  const make = GEN[patternId] || GEN.dots;
  return make();
}

// Draw a pattern onto a canvas for a 3D texture. The background is light gray
// and the layer color tints it.
export function renderPattern(patternId, size = 96) {
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#dadada";
  ctx.fillRect(0, 0, size, size);
  const ink = (token, alpha) =>
    token === "l" ? `rgba(255,255,255,${alpha})` : `rgba(0,0,0,${alpha})`;
  for (const s of patternShapes(patternId)) {
    const o = s.o ?? 0.45;
    const sw = Math.max(1, (s.sw ?? 0.05) * size);
    if (s.k === "l") {
      ctx.strokeStyle = ink(s.s, o);
      ctx.lineWidth = sw;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(s.x1 * size, s.y1 * size);
      ctx.lineTo(s.x2 * size, s.y2 * size);
      ctx.stroke();
    } else if (s.k === "c") {
      ctx.beginPath();
      ctx.arc(s.cx * size, s.cy * size, s.r * size, 0, Math.PI * 2);
      if (s.f) {
        ctx.fillStyle = ink(s.f, o);
        ctx.fill();
      }
      if (s.s) {
        ctx.strokeStyle = ink(s.s, o);
        ctx.lineWidth = sw;
        ctx.stroke();
      }
    } else {
      if (s.f) {
        ctx.fillStyle = ink(s.f, o);
        ctx.fillRect(s.x * size, s.y * size, s.w * size, s.h * size);
      }
      if (s.s) {
        ctx.strokeStyle = ink(s.s, o);
        ctx.lineWidth = sw;
        ctx.strokeRect(s.x * size, s.y * size, s.w * size, s.h * size);
      }
    }
  }
  return canvas;
}
