import { describe, expect, it } from "vitest";
import { clamp, fmtFtIn, money, snap, wallLength } from "./plan.js";

describe("plan helpers", () => {
  it("clamps numbers into a range", () => {
    expect(clamp(5, 0, 10)).toBe(5);
    expect(clamp(-3, 0, 10)).toBe(0);
    expect(clamp(42, 0, 10)).toBe(10);
  });

  it("rounds to the nearest foot", () => {
    expect(snap(3.4)).toBe(3);
    expect(snap(3.5)).toBe(4);
  });

  it("measures a wall", () => {
    expect(wallLength({ x1: 0, y1: 0, x2: 3, y2: 4 })).toBe(5);
    expect(wallLength({ x1: 2, y1: 2, x2: 2, y2: 2 })).toBe(0);
  });

  it("formats feet and inches", () => {
    expect(fmtFtIn(10)).toBe("10'");
    expect(fmtFtIn(10.5)).toBe("10' 6\"");
    expect(fmtFtIn(9.083333)).toBe("9' 1\"");
  });

  it("formats money", () => {
    expect(money(1234.5)).toBe("$1,234.50");
    expect(money(0)).toBe("$0.00");
    expect(money(undefined)).toBe("$0.00");
  });
});
