// Building layers: what each layer is, its default look, and the materials
// you can pick for it. Each material maps to one pattern in patterns.js.

export const LAYERS = [
  {
    id: "excavation",
    label: "Excavation",
    color: "#8a6f4d",
    material: "soil",
    visible: false,
    materials: [
      { id: "soil", label: "Soil" },
      { id: "gravel", label: "Gravel" },
      { id: "sand", label: "Sand" },
      { id: "clay", label: "Clay" },
    ],
  },
  {
    id: "foundation",
    label: "Foundation",
    color: "#9aa1a8",
    material: "concrete",
    visible: true,
    materials: [
      { id: "concrete", label: "Concrete" },
      { id: "block", label: "Concrete block" },
      { id: "stone", label: "Stone" },
      { id: "brick", label: "Brick" },
    ],
  },
  {
    id: "plumbing",
    label: "Plumbing",
    color: "#2f86d6",
    material: "pvc",
    visible: false,
    materials: [
      { id: "pvc", label: "PVC pipe" },
      { id: "copper", label: "Copper pipe" },
      { id: "pex", label: "PEX pipe" },
      { id: "cast_iron", label: "Cast iron" },
    ],
  },
  {
    id: "electrical",
    label: "Electrical",
    color: "#e0b23c",
    material: "conduit",
    visible: false,
    materials: [
      { id: "conduit", label: "Metal conduit" },
      { id: "copper", label: "Copper wire" },
      { id: "armored", label: "Armored cable" },
    ],
  },
  {
    id: "framing",
    label: "Framing",
    color: "#c79a5b",
    material: "lumber",
    visible: false,
    materials: [
      { id: "lumber", label: "Lumber" },
      { id: "engineered", label: "Engineered wood" },
      { id: "steel", label: "Steel stud" },
    ],
  },
  {
    id: "insulation",
    label: "Insulation",
    color: "#f0d08a",
    material: "fiberglass",
    visible: false,
    materials: [
      { id: "fiberglass", label: "Fiberglass batt" },
      { id: "mineral_wool", label: "Mineral wool" },
      { id: "rigid_foam", label: "Rigid foam" },
      { id: "cellulose", label: "Cellulose" },
    ],
  },
  {
    id: "drywall",
    label: "Drywall / ceilings",
    color: "#e8e4d9",
    material: "gypsum",
    visible: true,
    materials: [
      { id: "gypsum", label: "Gypsum board" },
      { id: "plaster", label: "Plaster" },
      { id: "ceiling_tile", label: "Ceiling tile" },
    ],
  },
  {
    id: "exterior",
    label: "Exterior",
    color: "#d8d2c4",
    material: "siding",
    visible: true,
    materials: [
      { id: "siding", label: "Lap siding" },
      { id: "brick", label: "Brick" },
      { id: "stucco", label: "Stucco" },
      { id: "stone", label: "Stone" },
      { id: "board_batten", label: "Board and batten" },
    ],
  },
  {
    id: "roofing",
    label: "Roofing",
    color: "#4b515a",
    material: "shingles",
    visible: true,
    materials: [
      { id: "shingles", label: "Asphalt shingles" },
      { id: "standing_seam", label: "Standing seam metal" },
      { id: "tile", label: "Clay tile" },
      { id: "membrane", label: "Flat membrane" },
    ],
  },
];

export const LAYER_BY_ID = Object.fromEntries(LAYERS.map((l) => [l.id, l]));

// One pattern per material. Shared materials (copper, stone, brick) keep the
// same pattern in every layer.
export const MATERIAL_PATTERN = {
  soil: "dots",
  gravel: "gravel",
  sand: "sand",
  clay: "dashes",
  concrete: "splatter",
  block: "block",
  stone: "stone",
  brick: "brick",
  pvc: "stripesH",
  copper: "ribbed",
  pex: "rings",
  cast_iron: "cast",
  conduit: "ticks",
  armored: "cross",
  lumber: "wood",
  engineered: "stripesV",
  steel: "bars",
  fiberglass: "zigzag",
  mineral_wool: "waves",
  rigid_foam: "grid",
  cellulose: "fluff",
  gypsum: "gypsum",
  plaster: "swirl",
  ceiling_tile: "tiles",
  siding: "lap",
  stucco: "stucco",
  board_batten: "batten",
  shingles: "scallop",
  standing_seam: "seamsV",
  tile: "claytile",
  membrane: "membrane",
};

const HEX = /^#[0-9a-f]{6}$/i;

// Fill in defaults for any layer the saved settings do not have yet. Old
// projects keep their wall and roof colors as the exterior and roofing colors.
export function normalizeLayers(settings) {
  const saved = (settings && settings.layers) || {};
  const out = {};
  for (const def of LAYERS) {
    const cur = saved[def.id] || {};
    let color = def.color;
    if (def.id === "exterior" && HEX.test(settings?.wall_color || "")) {
      color = settings.wall_color;
    }
    if (def.id === "roofing" && HEX.test(settings?.roof_color || "")) {
      color = settings.roof_color;
    }
    if (HEX.test(cur.color || "")) color = cur.color;
    const material = def.materials.some((m) => m.id === cur.material)
      ? cur.material
      : def.material;
    out[def.id] = {
      visible: typeof cur.visible === "boolean" ? cur.visible : def.visible,
      color: color.toLowerCase(),
      material,
    };
  }
  return out;
}

export function updateLayer(layers, id, patch) {
  if (!layers[id]) return layers;
  return { ...layers, [id]: { ...layers[id], ...patch } };
}

export function setAllLayers(layers, visible) {
  const out = {};
  for (const key of Object.keys(layers)) {
    out[key] = { ...layers[key], visible };
  }
  return out;
}

export function patternFor(layerId, material) {
  const def = LAYER_BY_ID[layerId];
  const id = material || def?.material;
  return MATERIAL_PATTERN[id] || MATERIAL_PATTERN[def?.material] || "dots";
}
