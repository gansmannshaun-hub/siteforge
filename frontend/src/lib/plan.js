export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

export const snap = (v) => Math.round(v);

export const wallLength = (w) => Math.hypot(w.x2 - w.x1, w.y2 - w.y1);

export function fmtFtIn(v) {
  const totalIn = Math.round(v * 12);
  const ft = Math.floor(totalIn / 12);
  const inch = totalIn % 12;
  return inch ? `${ft}' ${inch}"` : `${ft}'`;
}

export const money = (v) =>
  (Number(v) || 0).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  });
