import { useEffect, useRef, useState } from "react";
import { clamp, fmtFtIn, snap, wallLength } from "../lib/plan.js";

const PAD = 4;
const uid = () => `w_${Math.random().toString(36).slice(2, 9)}`;

export default function PlanEditor({ plan, onChange, readOnly = false }) {
  const [tool, setTool] = useState("draw");
  const [selectedId, setSelectedId] = useState(null);
  const [draft, setDraft] = useState(null);
  const [dims, setDims] = useState({
    w: String(plan.width_ft),
    d: String(plan.depth_ft),
  });
  const [, setHistTick] = useState(0);
  const svgRef = useRef(null);
  const dragRef = useRef(null);
  const pastRef = useRef([]);
  const futureRef = useRef([]);
  const planRef = useRef(plan);
  planRef.current = plan;

  const W = plan.width_ft;
  const D = plan.depth_ft;
  const walls = plan.interior_walls || [];

  useEffect(() => {
    setDims({ w: String(plan.width_ft), d: String(plan.depth_ft) });
  }, [plan.width_ft, plan.depth_ft]);

  useEffect(() => {
    pastRef.current = [];
    futureRef.current = [];
    setSelectedId(null);
    setDraft(null);
  }, []);

  const pushHistory = (wallsBefore) => {
    pastRef.current.push(wallsBefore);
    if (pastRef.current.length > 100) pastRef.current.shift();
    futureRef.current = [];
    setHistTick((t) => t + 1);
  };

  const deleteWall = (id) => {
    if (readOnly) return;
    const current = planRef.current;
    const next = (current.interior_walls || []).filter((w) => w.id !== id);
    if (next.length === (current.interior_walls || []).length) return;
    pushHistory(current.interior_walls || []);
    onChange({ ...current, interior_walls: next });
    setSelectedId(null);
  };

  const undo = () => {
    if (readOnly) return;
    const prev = pastRef.current.pop();
    if (!prev) return;
    futureRef.current.push(planRef.current.interior_walls || []);
    onChange({ ...planRef.current, interior_walls: prev });
    setSelectedId(null);
    setHistTick((t) => t + 1);
  };

  const redo = () => {
    if (readOnly) return;
    const next = futureRef.current.pop();
    if (!next) return;
    pastRef.current.push(planRef.current.interior_walls || []);
    onChange({ ...planRef.current, interior_walls: next });
    setSelectedId(null);
    setHistTick((t) => t + 1);
  };

  const undoRef = useRef(undo);
  const redoRef = useRef(redo);
  undoRef.current = undo;
  redoRef.current = redo;

  useEffect(() => {
    const onKey = (e) => {
      if (readOnly) return;
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const key = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && key === "z") {
        e.preventDefault();
        if (e.shiftKey) redoRef.current();
        else undoRef.current();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && key === "y") {
        e.preventDefault();
        redoRef.current();
        return;
      }
      if ((e.key === "Delete" || e.key === "Backspace") && selectedId) {
        e.preventDefault();
        deleteWall(selectedId);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const toSvg = (e) => {
    const svg = svgRef.current;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM().inverse());
    return { x: p.x, y: p.y };
  };

  const toGrid = (e) => {
    const p = toSvg(e);
    const cur = planRef.current;
    return {
      x: clamp(snap(p.x), 0, cur.width_ft),
      y: clamp(snap(p.y), 0, cur.depth_ft),
    };
  };

  const onPointerDown = (e) => {
    if (readOnly || e.button !== 0) return;
    if (tool === "draw") {
      const p = toGrid(e);
      setDraft({ x1: p.x, y1: p.y, x2: p.x, y2: p.y });
      svgRef.current.setPointerCapture(e.pointerId);
    } else {
      const t = e.target;
      if (t === svgRef.current || (t.dataset && t.dataset.bg)) {
        setSelectedId(null);
      }
    }
  };

  const onPointerMove = (e) => {
    if (readOnly) return;
    if (draft) {
      const p = toGrid(e);
      setDraft((d) => (d ? { ...d, x2: p.x, y2: p.y } : d));
      return;
    }
    if (dragRef.current) {
      const { id, end } = dragRef.current;
      const p = toGrid(e);
      const cur = planRef.current;
      const next = (cur.interior_walls || []).map((w) => {
        if (w.id !== id) return w;
        return end === "a"
          ? { ...w, x1: p.x, y1: p.y }
          : { ...w, x2: p.x, y2: p.y };
      });
      onChange({ ...cur, interior_walls: next });
    }
  };

  const onPointerUp = () => {
    if (draft) {
      const len = Math.hypot(draft.x2 - draft.x1, draft.y2 - draft.y1);
      if (len >= 1) {
        const w = {
          id: uid(),
          x1: draft.x1,
          y1: draft.y1,
          x2: draft.x2,
          y2: draft.y2,
        };
        const cur = planRef.current;
        pushHistory(cur.interior_walls || []);
        onChange({
          ...cur,
          interior_walls: [...(cur.interior_walls || []), w],
        });
        setSelectedId(w.id);
      }
      setDraft(null);
      return;
    }
    if (dragRef.current) {
      pushHistory(dragRef.current.origin);
      dragRef.current = null;
    }
  };

  const startDrag = (e, id, end) => {
    e.stopPropagation();
    if (readOnly || tool !== "select" || e.button !== 0) return;
    setSelectedId(id);
    dragRef.current = {
      id,
      end,
      origin: planRef.current.interior_walls || [],
    };
    svgRef.current.setPointerCapture(e.pointerId);
  };

  const commitDim = (key) => {
    if (readOnly) return;
    const isW = key === "w";
    const raw = Number(dims[key]);
    const n = clamp(Number.isFinite(raw) && raw > 0 ? Math.round(raw) : 40, 8, 400);
    onChange({ ...planRef.current, [isW ? "width_ft" : "depth_ft"]: n });
    setDims((d) => ({ ...d, [key]: String(n) }));
  };

  return (
    <div className="plan-editor">
      <div className="toolbar">
        <div className="tool-group">
          <button
            className={`btn btn-sm ${tool === "draw" ? "btn-primary" : "btn-ghost"}`}
            onClick={() => setTool("draw")}
            disabled={readOnly}
          >
            Draw wall
          </button>
          <button
            className={`btn btn-sm ${tool === "select" ? "btn-primary" : "btn-ghost"}`}
            onClick={() => setTool("select")}
            disabled={readOnly}
          >
            Select
          </button>
        </div>
        <div className="tool-group">
          <label className="dim-label">
            Width
            <input
              className="input input-sm"
              type="number"
              min="8"
              max="400"
              value={dims.w}
              disabled={readOnly}
              onChange={(e) => setDims((d) => ({ ...d, w: e.target.value }))}
              onBlur={() => commitDim("w")}
              onKeyDown={(e) => {
                if (e.key === "Enter") e.currentTarget.blur();
              }}
            />
            ft
          </label>
          <label className="dim-label">
            Depth
            <input
              className="input input-sm"
              type="number"
              min="8"
              max="400"
              value={dims.d}
              disabled={readOnly}
              onChange={(e) => setDims((d) => ({ ...d, d: e.target.value }))}
              onBlur={() => commitDim("d")}
              onKeyDown={(e) => {
                if (e.key === "Enter") e.currentTarget.blur();
              }}
            />
            ft
          </label>
        </div>
        <div className="tool-group">
          <button
            className="btn btn-sm btn-ghost"
            onClick={undo}
            disabled={readOnly || pastRef.current.length === 0}
          >
            Undo
          </button>
          <button
            className="btn btn-sm btn-ghost"
            onClick={redo}
            disabled={readOnly || futureRef.current.length === 0}
          >
            Redo
          </button>
          <button
            className="btn btn-sm btn-danger"
            onClick={() => selectedId && deleteWall(selectedId)}
            disabled={readOnly || !selectedId}
          >
            Delete wall
          </button>
        </div>
        <div className="hint mono">
          {readOnly
            ? "VIEW ONLY · YOU CANNOT CHANGE THIS PLAN"
            : tool === "draw"
            ? "DRAG ON THE PLAN TO DRAW A WALL · 1 FT GRID"
            : "CLICK A WALL TO SELECT · DRAG THE CYAN HANDLES TO MOVE ENDS"}
        </div>
      </div>

      <div className="plan-wrap">
        <svg
          ref={svgRef}
          className="plan-svg"
          viewBox={`${-PAD} ${-PAD} ${W + PAD * 2} ${D + PAD * 2}`}
          preserveAspectRatio="xMidYMid meet"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
        >
          <defs>
            <pattern
              id="grid1"
              width="1"
              height="1"
              patternUnits="userSpaceOnUse"
            >
              <path
                d="M 1 0 L 0 0 0 1"
                fill="none"
                stroke="#ffffff"
                strokeOpacity="0.045"
                strokeWidth="0.04"
              />
            </pattern>
            <pattern
              id="grid5"
              width="5"
              height="5"
              patternUnits="userSpaceOnUse"
            >
              <rect width="5" height="5" fill="url(#grid1)" />
              <path
                d="M 5 0 L 0 0 0 5"
                fill="none"
                stroke="#ffffff"
                strokeOpacity="0.1"
                strokeWidth="0.07"
              />
            </pattern>
          </defs>

          <rect
            data-bg="1"
            x={-PAD}
            y={-PAD}
            width={W + PAD * 2}
            height={D + PAD * 2}
            fill="#0e1014"
          />

          <rect
            x="0"
            y="0"
            width={W}
            height={D}
            fill="url(#grid5)"
            stroke="#6b7482"
            strokeWidth="0.55"
            pointerEvents="none"
          />

          <text x={W / 2} y={-1.2} textAnchor="middle" className="plan-ext-dim">
            {fmtFtIn(W)}
          </text>
          <text
            x={-1.2}
            y={D / 2}
            textAnchor="middle"
            className="plan-ext-dim"
            transform={`rotate(-90 -1.2 ${D / 2})`}
          >
            {fmtFtIn(D)}
          </text>

          {walls.map((w) => {
            const sel = w.id === selectedId;
            const len = wallLength(w);
            const mx = (w.x1 + w.x2) / 2;
            const my = (w.y1 + w.y2) / 2;
            return (
              <g
                key={w.id}
                onPointerDown={(e) => {
                  if (tool === "select") {
                    e.stopPropagation();
                    setSelectedId(w.id);
                  }
                }}
              >
                <line
                  x1={w.x1}
                  y1={w.y1}
                  x2={w.x2}
                  y2={w.y2}
                  stroke="transparent"
                  strokeWidth="2.6"
                  strokeLinecap="round"
                  style={{
                    cursor: tool === "select" ? "pointer" : "crosshair",
                  }}
                />
                <line
                  x1={w.x1}
                  y1={w.y1}
                  x2={w.x2}
                  y2={w.y2}
                  stroke={sel ? "#00E5FF" : "#e8e4d9"}
                  strokeWidth={sel ? 0.6 : 0.45}
                  strokeLinecap="round"
                  pointerEvents="none"
                />
                <text
                  x={mx}
                  y={my - 0.55}
                  textAnchor="middle"
                  className="plan-dim"
                  pointerEvents="none"
                >
                  {fmtFtIn(len)}
                </text>
              </g>
            );
          })}

          {selectedId &&
            walls
              .filter((w) => w.id === selectedId)
              .map((w) => (
                <g key={`handles-${w.id}`}>
                  {["a", "b"].map((end) => {
                    const cx = end === "a" ? w.x1 : w.x2;
                    const cy = end === "a" ? w.y1 : w.y2;
                    return (
                      <circle
                        key={end}
                        cx={cx}
                        cy={cy}
                        r="0.62"
                        fill="#00E5FF"
                        stroke="#0a0a0a"
                        strokeWidth="0.16"
                        style={{ cursor: "grab" }}
                        onPointerDown={(e) => startDrag(e, w.id, end)}
                      />
                    );
                  })}
                </g>
              ))}

          {draft && (
            <g pointerEvents="none">
              <line
                x1={draft.x1}
                y1={draft.y1}
                x2={draft.x2}
                y2={draft.y2}
                stroke="#FFCC00"
                strokeWidth="0.5"
                strokeDasharray="0.7 0.5"
              />
              <text
                x={(draft.x1 + draft.x2) / 2}
                y={(draft.y1 + draft.y2) / 2 - 0.55}
                textAnchor="middle"
                className="plan-dim dim-yellow"
              >
                {fmtFtIn(Math.hypot(draft.x2 - draft.x1, draft.y2 - draft.y1))}
              </text>
            </g>
          )}
        </svg>
        <div className="plan-footer mono">
          EXTERIOR {fmtFtIn(W)} × {fmtFtIn(D)} · {walls.length} INTERIOR WALL
          {walls.length === 1 ? "" : "S"} · EXTERIOR WALLS ARE FIXED
        </div>
      </div>
    </div>
  );
}
