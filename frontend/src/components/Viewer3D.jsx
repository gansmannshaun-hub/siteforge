import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

function clearGroup(group) {
  while (group.children.length) {
    const child = group.children.pop();
    child.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) {
        if (Array.isArray(o.material)) o.material.forEach((m) => m.dispose());
        else o.material.dispose();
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

    const W = Math.max(1, Number(plan.width_ft) || 40);
    const D = Math.max(1, Number(plan.depth_ft) || 28);
    const H = Math.max(1, Number(settings?.wall_height_ft) || 9);
    const wallColor = new THREE.Color(settings?.wall_color || "#d8d2c4");
    const roofColor = new THREE.Color(settings?.roof_color || "#4b515a");
    const roofType = settings?.roof_type || "gable";
    const pitch = Number(settings?.roof_pitch ?? 6);

    const ox = -W / 2;
    const oz = -D / 2;
    const X = (x) => x + ox;
    const Z = (y) => y + oz;

    const mat = (color, rough = 0.85) =>
      new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: 0 });

    // Floor slab
    const slab = new THREE.Mesh(
      new THREE.BoxGeometry(W + 1.2, 0.5, D + 1.2),
      mat(0x767d88, 0.95)
    );
    slab.position.set(0, -0.25, 0);
    group.add(slab);

    // Walls
    const wallMat = mat(wallColor, 0.9);
    const addWall = (x1, y1, x2, y2, thickness, extend = 0) => {
      const dx = x2 - x1;
      const dz = y2 - y1;
      const len = Math.hypot(dx, dz);
      if (len < 0.01) return;
      const mesh = new THREE.Mesh(
        new THREE.BoxGeometry(len + extend, H, thickness),
        wallMat
      );
      mesh.position.set(X((x1 + x2) / 2), H / 2, Z((y1 + y2) / 2));
      mesh.rotation.y = -Math.atan2(dz, dx);
      group.add(mesh);
    };

    const extT = 0.67;
    const intT = 0.42;
    addWall(0, 0, W, 0, extT, extT);
    addWall(W, 0, W, D, extT, extT);
    addWall(W, D, 0, D, extT, extT);
    addWall(0, D, 0, 0, extT, extT);

    for (const w of plan.interior_walls || []) {
      addWall(Number(w.x1), Number(w.y1), Number(w.x2), Number(w.y2), intT);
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

    // Roof
    const roofMat = mat(roofColor, 0.8);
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
          roofMat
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
          roofMat
        );
        plane.position.set((sign * half) / 2, H + rise / 2 + 0.1, 0);
        plane.rotation.z = -sign * ang;
        group.add(plane);
      }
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
