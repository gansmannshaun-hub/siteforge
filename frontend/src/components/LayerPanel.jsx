import { LAYERS, setAllLayers, updateLayer } from "../lib/layers.js";

// Show or hide building layers and change the color and material of each one.
export default function LayerPanel({ layers, onChange, readOnly = false }) {
  const set = (id, patch) => onChange(updateLayer(layers, id, patch));

  return (
    <div className="layer-panel">
      <div className="layer-panel-head">
        <span className="mono accent">LAYERS</span>
        <div className="layer-actions">
          <button
            className="btn btn-sm btn-ghost"
            onClick={() => onChange(setAllLayers(layers, true))}
            disabled={readOnly}
          >
            Show all
          </button>
          <button
            className="btn btn-sm btn-ghost"
            onClick={() => onChange(setAllLayers(layers, false))}
            disabled={readOnly}
          >
            Hide all
          </button>
        </div>
      </div>
      <div className="layer-list">
        {LAYERS.map((def) => {
          const layer = layers[def.id];
          const on = layer.visible;
          return (
            <div key={def.id} className={`layer-row ${on ? "" : "off"}`}>
              <div className="layer-head">
                <label className="layer-toggle">
                  <input
                    type="checkbox"
                    checked={on}
                    disabled={readOnly}
                    onChange={(e) => set(def.id, { visible: e.target.checked })}
                  />
                  <span>{def.label}</span>
                </label>
                <input
                  className="layer-color"
                  type="color"
                  value={layer.color}
                  aria-label={`${def.label} color`}
                  title={`${def.label} color`}
                  disabled={readOnly}
                  onChange={(e) => set(def.id, { color: e.target.value })}
                />
              </div>
              <select
                className="input input-sm layer-material"
                value={layer.material}
                aria-label={`${def.label} material`}
                disabled={readOnly}
                onChange={(e) => set(def.id, { material: e.target.value })}
              >
                {def.materials.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
          );
        })}
      </div>
    </div>
  );
}
