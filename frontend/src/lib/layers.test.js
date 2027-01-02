import { describe, expect, it } from "vitest";
import {
  LAYERS,
  MATERIAL_PATTERN,
  normalizeLayers,
  patternFor,
  setAllLayers,
  updateLayer,
} from "./layers.js";
import { patternShapes } from "./patterns.js";

describe("building layers", () => {
  it("lists all nine layers with unique ids", () => {
    const ids = LAYERS.map((l) => l.id);
    expect(ids).toEqual([
      "excavation",
      "foundation",
      "plumbing",
      "electrical",
      "framing",
      "insulation",
      "drywall",
      "exterior",
      "roofing",
    ]);
    expect(new Set(ids).size).toBe(9);
  });

  it("fills defaults when settings have no layers", () => {
    const layers = normalizeLayers({ wall_color: "#112233", roof_color: "#445566" });
    expect(Object.keys(layers).length).toBe(9);
    expect(layers.framing.visible).toBe(false);
    expect(layers.drywall.visible).toBe(true);
    expect(layers.exterior.visible).toBe(true);
    expect(layers.exterior.color).toBe("#112233");
    expect(layers.roofing.color).toBe("#445566");
    expect(layers.roofing.material).toBe("shingles");
  });

  it("keeps saved values and rejects an unknown material", () => {
    const layers = normalizeLayers({
      layers: {
        plumbing: { visible: true, color: "#123456", material: "copper" },
        roofing: { visible: false, color: "bad", material: "nope" },
      },
    });
    expect(layers.plumbing).toEqual({
      visible: true,
      color: "#123456",
      material: "copper",
    });
    expect(layers.roofing.visible).toBe(false);
    expect(layers.roofing.material).toBe("shingles");
    expect(layers.roofing.color).toBe("#4b515a");
  });

  it("updates one layer and toggles all layers", () => {
    const base = normalizeLayers({});
    const next = updateLayer(base, "framing", { visible: true, color: "#abcdef" });
    expect(next.framing.visible).toBe(true);
    expect(next.framing.color).toBe("#abcdef");
    expect(base.framing.visible).toBe(false);
    const hidden = setAllLayers(base, false);
    expect(Object.values(hidden).every((l) => l.visible === false)).toBe(true);
  });

  it("gives every material a pattern with shapes", () => {
    for (const def of LAYERS) {
      for (const m of def.materials) {
        expect(MATERIAL_PATTERN[m.id], m.id).toBeTruthy();
        const pat = patternFor(def.id, m.id);
        expect(pat).toBeTruthy();
        expect(patternShapes(pat).length, pat).toBeGreaterThan(0);
      }
    }
  });
});
