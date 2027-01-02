import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { normalizeLayers, patternFor } from "../lib/layers.js";
import { renderPattern } from "../lib/patterns.js";

const METAL = new Set(["copper", "steel", "standing_seam", "cast_iron"]);

// Pattern tile size in feet for each layer in the 3D view.
const TILE = {
  excavation: 5,
  foundation: 4,
  plumbing: 1.4,
  electrical: 1.4,
  framing: 3,
  insulation: 3,
  drywall: 4,
  exterior: 3.5,
  roofing: 3,
};

function disposeMaterial(m) {
  if (m.map) m.map.dispose();
  m.dispose();
}

function clearGroup(group) {
  while (group.children.length) {
    const child = group.children.pop();
    child.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) {
        if (Array.isArray(o.material)) o.material.forEach(disposeMaterial);
        else disposeMaterial(o.material);
      }
    });
  }
}

export default function Viewer3D({ plan, settings, height = 520, site = null }) {
  const mountRef = useRef(null);
  const engineRef = useRef(null);

  useEffect(() => {
    const mount = mountRef.current;
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0b0d10);

    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 5000);

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    mount.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.maxPolarAngle = Math.PI / 2 - 0.03;
    controls.minDistance = 4;
    controls.maxDistance = 900;

    scene.add(new THREE.HemisphereLight(0xffffff, 0x333844, 1.15));
    const sun = new THREE.DirectionalLight(0xffffff, 1.6);
    sun.position.set(45, 90, 60);
    scene.add(sun);
    const fill = new THREE.DirectionalLight(0x88aaff, 0.45);
    fill.position.set(-50, 30, -40);
    scene.add(fill);

    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(2400, 2400),
      new THREE.MeshStandardMaterial({ color: 0x12161b, roughness: 1 })
    );
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.52;
    scene.add(ground);

    const group = new THREE.Group();
    scene.add(group);

    const eng = {
      scene,
      camera,
      controls,
      renderer,
      group,
      grid: null,
      dims: { W: 40, D: 28, H: 9 },
      fitted: false,
      fit: () => {},
    };
    engineRef.current = eng;

    const resize = () => {
      const w = mount.clientWidth || 640;
      const h = mount.clientHeight || 420;
      renderer.setSize(w, h, false);
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(mount);

    let raf = 0;
    const tick = () => {
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(tick);
    };
    tick();

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      clearGroup(group);
      if (eng.grid) {
        scene.remove(eng.grid);
        eng.grid.geometry.dispose();
        eng.grid.material.dispose();
      }
      ground.geometry.dispose();
      ground.material.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === mount) {
        mount.removeChild(renderer.domElement);
      }
      engineRef.current = null;
    };
  }, []);

  useEffect(() => {
    const eng = engineRef.current;
    if (!eng || !plan) return;
    const { group, camera, controls, scene } = eng;

    clearGroup(group);
    if (eng.grid) {
      scene.remove(eng.grid);
      eng.grid.geometry.dispose();
      eng.grid.material.dispose();
      eng.grid = null;
    }

    const layers = normalizeLayers(settings);
    const W = Math.max(1, Number(plan.width_ft) || 40);
    const D = Math.max(1, Number(plan.depth_ft) || 28);
    const H = Math.max(1, Number(settings?.wall_height_ft) || 9);
    const roofType = settings?.roof_type || "gable";
    const pitch = Number(settings?.roof_pitch ?? 6);

    const ox = -W / 2;
    const oz = -D / 2;
    const X = (x) => x + ox;
    const Z = (y) => y + oz;

    const baseTex = {};
    const matFor = (layerId, uFt = 3, vFt = 3) => {
      const layer = layers[layerId];
      const pat = patternFor(layerId, layer.material);
      if (!baseTex[pat]) {
        const tex = new THREE.CanvasTexture(renderPattern(pat));
        tex.wrapS = THREE.RepeatWrapping;
        tex.wrapT = THREE.RepeatWrapping;
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.anisotropy = 4;
        baseTex[pat] = tex;
      }
      const map = baseTex[pat].clone();
      map.needsUpdate = true;
      const tile = TILE[layerId] || 3;
      map.repeat.set(
        Math.max(1, Math.round(uFt / tile)),
        Math.max(1, Math.round(vFt / tile))
      );
      return new THREE.MeshStandardMaterial({
        color: new THREE.Color(layer.color),
        map,
        roughness: METAL.has(layer.material) ? 0.42 : 0.85,
        metalness: METAL.has(layer.material) ? 0.45 : 0,
      });
    };

    // Box placed in centered world coordinates.
    const addBox = (layerId, w, h, d, x, y, z, rot = {}) => {
      if (!layers[layerId]?.visible) return;
      const mesh = new THREE.Mesh(
        new THREE.BoxGeometry(w, h, d),
        matFor(layerId, Math.max(w, d), h)
      );
      mesh.position.set(x, y, z);
      if (rot.x) mesh.rotation.x = rot.x;
      if (rot.y) mesh.rotation.y = rot.y;
      if (rot.z) mesh.rotation.z = rot.z;
      group.add(mesh);
    };

    // Wall band from plan feet coordinates.
    const addBand = (layerId, x1, y1, x2, y2, thickness, yBottom, h, extend = 0) => {
      if (!layers[layerId]?.visible) return;
      const dx = x2 - x1;
      const dz = y2 - y1;
      const len = Math.hypot(dx, dz);
      if (len < 0.01) return;
      const mesh = new THREE.Mesh(
        new THREE.BoxGeometry(len + extend, h, thickness),
        matFor(layerId, len + extend, h)
      );
      mesh.position.set(X((x1 + x2) / 2), yBottom + h / 2, Z((y1 + y2) / 2));
      mesh.rotation.y = -Math.atan2(dz, dx);
      group.add(mesh);
    };

    const addPipe = (layerId, x1, y1, z1, x2, y2, z2, r) => {
      if (!layers[layerId]?.visible) return;
      const a = new THREE.Vector3(X(x1), y1, Z(z1));
      const b = new THREE.Vector3(X(x2), y2, Z(z2));
      const dir = new THREE.Vector3().subVectors(b, a);
      const len = dir.length();
      if (len < 0.01) return;
      const mesh = new THREE.Mesh(
        new THREE.CylinderGeometry(r, r, len, 12),
        matFor(layerId, r * 6, len)
      );
      mesh.position.copy(a).addScaledVector(dir, 0.5);
      mesh.quaternion.setFromUnitVectors(
        new THREE.Vector3(0, 1, 0),
        dir.clone().normalize()
      );
      group.add(mesh);
    };

    const extT = 0.67;
    const intT = 0.42;
    const interior = plan.interior_walls || [];
    const extWalls = [
      [0, 0, W, 0],
      [W, 0, W, D],
      [W, D, 0, D],
      [0, D, 0, 0],
    ];

    // ---- Excavation: dug pit and soil berms around the footprint ----
    if (layers.excavation.visible) {
      const pad = 5;
      addBox("excavation", W + pad * 2, 0.12, D + pad * 2, 0, -0.45, 0);
      addBox("excavation", W + pad * 2 + 2, 0.4, 1.4, 0, -0.3, D / 2 + pad);
      addBox("excavation", W + pad * 2 + 2, 0.4, 1.4, 0, -0.3, -(D / 2 + pad));
      addBox("excavation", 1.4, 0.4, D + pad * 2, W / 2 + pad, -0.3, 0);
      addBox("excavation", 1.4, 0.4, D + pad * 2, -(W / 2 + pad), -0.3, 0);
    }

    // ---- Foundation: slab and concrete stem walls ----
    if (layers.foundation.visible) {
      addBox("foundation", W + 0.6, 0.5, D + 0.6, 0, -0.25, 0);
      for (const [x1, y1, x2, y2] of extWalls) {
        addBand("foundation", x1, y1, x2, y2, 0.95, -0.45, 1.0, 0.95);
      }
    }

    // ---- Framing: studs and top plates along every wall ----
    if (layers.framing.visible) {
      const frameWall = (x1, y1, x2, y2, thickness, extend) => {
        const dx = x2 - x1;
        const dz = y2 - y1;
        const len = Math.hypot(dx, dz);
        if (len < 0.01) return;
        const ang = -Math.atan2(dz, dx);
        const ux = dx / len;
        const uz = dz / len;
        const n = Math.min(40, Math.max(1, Math.round(len / 1.3333)));
        for (let i = 0; i <= n; i++) {
          const t = (len * i) / n;
          const stud = new THREE.Mesh(
            new THREE.BoxGeometry(0.16, H - 0.3, thickness),
            matFor("framing", 1, H - 0.3)
          );
          stud.position.set(X(x1 + ux * t), (H - 0.3) / 2, Z(y1 + uz * t));
          stud.rotation.y = ang;
          group.add(stud);
        }
        const top = new THREE.Mesh(
          new THREE.BoxGeometry(len + extend, 0.3, thickness),
          matFor("framing", len + extend, 1)
        );
        top.position.set(X((x1 + x2) / 2), H - 0.15, Z((y1 + y2) / 2));
        top.rotation.y = ang;
        group.add(top);
      };
      for (const [x1, y1, x2, y2] of extWalls) {
        frameWall(x1, y1, x2, y2, 0.3, 0.3);
      }
      for (const w of interior) {
        frameWall(Number(w.x1), Number(w.y1), Number(w.x2), Number(w.y2), 0.3, 0);
      }
    }

    // ---- Insulation: wall cavity batts ----
    if (layers.insulation.visible) {
      for (const [x1, y1, x2, y2] of extWalls) {
        addBand("insulation", x1, y1, x2, y2, 0.16, 0.15, H - 0.5, 0.16);
      }
      for (const w of interior) {
        addBand(
          "insulation",
          Number(w.x1),
          Number(w.y1),
          Number(w.x2),
          Number(w.y2),
          0.14,
          0.15,
          H - 0.5
        );
      }
    }

    // ---- Drywall and ceilings: wall faces and the ceiling plane ----
    if (layers.drywall.visible) {
      for (const [x1, y1, x2, y2] of extWalls) {
        addBand("drywall", x1, y1, x2, y2, extT, 0, H, extT);
      }
      for (const w of interior) {
        addBand(
          "drywall",
          Number(w.x1),
          Number(w.y1),
          Number(w.x2),
          Number(w.y2),
          intT,
          0,
          H
        );
      }
      addBox("drywall", W, 0.12, D, 0, H - 0.06, 0);
    }

    // ---- Exterior: siding or masonry skin around the outside ----
    if (layers.exterior.visible) {
      for (const [x1, y1, x2, y2] of extWalls) {
        addBand("exterior", x1, y1, x2, y2, 0.95, 0, H, 0.95);
      }
    }

    // ---- Plumbing: drain lines, two stacks, and a vent ----
    if (layers.plumbing.visible) {
      const sx = W * 0.25;
      const sz = D * 0.3;
      addPipe("plumbing", sx, 0.3, 1, sx, 0.3, D - 1, 0.16);
      addPipe("plumbing", 1, 0.3, sz, W - 1, 0.3, sz, 0.16);
      addPipe("plumbing", sx, 0.3, sz, sx, H + 0.3, sz, 0.18);
      addPipe("plumbing", W * 0.72, 0.3, D * 0.66, W * 0.72, H + 0.3, D * 0.66, 0.14);
      addPipe("plumbing", sx, 0.9, D * 0.66, W * 0.72, 0.9, D * 0.66, 0.12);
    }

    // ---- Electrical: conduits, drops, and the panel ----
    if (layers.electrical.visible) {
      const ey = Math.min(H * 0.55, 4.5);
      addPipe("electrical", 1, ey, D * 0.5, W - 1, ey, D * 0.5, 0.07);
      addPipe("electrical", W * 0.5, ey, 1, W * 0.5, ey, D - 1, 0.07);
      for (const fx of [0.15, 0.85]) {
        for (const fz of [0.2, 0.8]) {
          addPipe("electrical", W * fx, 0.4, D * fz, W * fx, H * 0.82, D * fz, 0.06);
        }
      }
      addBox("electrical", 1.3, 1.8, 0.25, X(W - 0.8), 4.2, Z(D * 0.25));
    }

    // ---- Roofing ----
    if (layers.roofing.visible) {
      const roofMat = matFor("roofing", W + 1.2, D + 1.2);
      if (roofType === "flat") {
        const roof = new THREE.Mesh(
          new THREE.BoxGeometry(W + 1.2, 0.35, D + 1.2),
          roofMat
        );
        roof.position.set(0, H + 0.18, 0);
        group.add(roof);
      } else if (roofType === "hip") {
        const rise = Math.max(0.5, (Math.min(W, D) / 2) * (pitch / 12));
        const roof = new THREE.Mesh(new THREE.ConeGeometry(1, 1, 4), roofMat);
        roof.rotation.y = Math.PI / 4;
        roof.scale.set((W + 1.2) / Math.SQRT2, rise, (D + 1.2) / Math.SQRT2);
        roof.position.set(0, H + rise / 2, 0);
        group.add(roof);
      } else if (W >= D) {
        const half = D / 2;
        const rise = Math.max(0.4, half * (pitch / 12));
        const slope = Math.hypot(half, rise);
        const ang = Math.atan2(rise, half);
        for (const sign of [1, -1]) {
          const plane = new THREE.Mesh(
            new THREE.BoxGeometry(W + 1.2, 0.3, slope + 0.4),
            matFor("roofing", W + 1.2, slope)
          );
          plane.position.set(0, H + rise / 2 + 0.1, (sign * half) / 2);
          plane.rotation.x = sign * ang;
          group.add(plane);
        }
      } else {
        const half = W / 2;
        const rise = Math.max(0.4, half * (pitch / 12));
        const slope = Math.hypot(half, rise);
        const ang = Math.atan2(rise, half);
        for (const sign of [1, -1]) {
          const plane = new THREE.Mesh(
            new THREE.BoxGeometry(slope + 0.4, 0.3, D + 1.2),
            matFor("roofing", slope, D + 1.2)
          );
          plane.position.set((sign * half) / 2, H + rise / 2 + 0.1, 0);
          plane.rotation.z = -sign * ang;
          group.add(plane);
        }
      }
    }

    // Satellite ground plane from site capture (optional)
    if (site && site.image_data_url) {
      const sizeFt = Math.max(20, (Number(site.width_m) || 100) * 3.280839895);
      const texture = new THREE.TextureLoader().load(site.image_data_url);
      texture.colorSpace = THREE.SRGBColorSpace;
      const sitePlane = new THREE.Mesh(
        new THREE.PlaneGeometry(sizeFt, sizeFt),
        new THREE.MeshBasicMaterial({ map: texture })
      );
      sitePlane.rotation.x = -Math.PI / 2;
      sitePlane.position.set(0, -0.505, 0);
      group.add(sitePlane);
    }

    // Ground grid
    const span = Math.max(W, D) * 3 + 40;
    const gridSize = Math.max(120, span);
    const grid = new THREE.GridHelper(
      gridSize,
      Math.round(gridSize / 5),
      0x2c3440,
      0x1a2028
    );
    grid.position.y = -0.48;
    scene.add(grid);
    eng.grid = grid;

    eng.dims = { W, D, H };
    eng.fit = () => {
      const { W: w, D: d, H: h } = eng.dims;
      const radius = Math.max(w, d, h * 2);
      const dist = radius * 1.75 + 12;
      camera.position.set(dist * 0.72, dist * 0.62, dist * 0.72);
      controls.target.set(0, h * 0.35, 0);
      controls.update();
    };
    if (!eng.fitted) {
      eng.fit();
      eng.fitted = true;
    }
  }, [plan, settings, site]);

  return (
    <div className="viewer-wrap" style={{ height }}>
      <div ref={mountRef} className="viewer-mount" />
      <button
        className="btn btn-sm btn-ghost viewer-reset"
        onClick={() => engineRef.current?.fit?.()}
      >
        Reset view
      </button>
    </div>
  );
}
