import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const canvas = document.getElementById("bed-canvas");
const placeholder = document.getElementById("preview-placeholder");

let renderer;
let scene;
let camera;
let controls;
let drawLines = null;
let travelLines = null;
let bboxLines = null;
let bedGroup = null;
let marginLines = null;
let lastBed = null;
let viewOptions = {
  showTravel: true,
  showMargin: true,
  showBBox: true,
};
let lastPreview = null;

function initScene() {
  if (renderer) return;

  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0a0d12);

  camera = new THREE.PerspectiveCamera(45, 1, 1, 2000);
  camera.up.set(0, 0, 1);
  camera.position.set(140, -180, 160);

  controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.target.set(110, 110, 0);
  controls.maxPolarAngle = Math.PI / 2.05;
  controls.minDistance = 60;
  controls.maxDistance = 600;

  const ambient = new THREE.AmbientLight(0xffffff, 0.8);
  scene.add(ambient);

  window.addEventListener("resize", resize);
  resize();
  animate();
}

function resize() {
  if (!renderer || !camera) return;
  const wrap = canvas.parentElement;
  const width = wrap.clientWidth;
  const height = wrap.clientHeight;
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
}

function animate() {
  requestAnimationFrame(animate);
  controls?.update();
  renderer?.render(scene, camera);
}

function disposeObject(obj) {
  if (!obj) return;
  scene.remove(obj);
  obj.geometry?.dispose();
  if (Array.isArray(obj.material)) {
    obj.material.forEach((m) => m.dispose());
  } else {
    obj.material?.dispose();
  }
}

function buildBed(bed, margin) {
  lastBed = { ...bed, margin_mm: margin };
  if (bedGroup) {
    scene.remove(bedGroup);
    while (bedGroup.children.length) {
      const child = bedGroup.children.pop();
      child.geometry?.dispose();
      child.material?.dispose();
    }
  }

  bedGroup = new THREE.Group();
  const w = bed.width;
  const d = bed.depth;

  const edgeMat = new THREE.LineBasicMaterial({ color: 0x4a5a72 });
  const edgePts = [
    new THREE.Vector3(0, 0, 0.05),
    new THREE.Vector3(w, 0, 0.05),
    new THREE.Vector3(w, d, 0.05),
    new THREE.Vector3(0, d, 0.05),
    new THREE.Vector3(0, 0, 0.05),
  ];
  bedGroup.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(edgePts), edgeMat));

  const m = margin ?? 5;
  const marginGeo = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(m, m, 0.08),
    new THREE.Vector3(w - m, m, 0.08),
    new THREE.Vector3(w - m, d - m, 0.08),
    new THREE.Vector3(m, d - m, 0.08),
    new THREE.Vector3(m, m, 0.08),
  ]);
  marginLines = new THREE.Line(marginGeo, new THREE.LineBasicMaterial({ color: 0xff7b7b }));
  marginLines.visible = viewOptions.showMargin;
  bedGroup.add(marginLines);

  const grid = new THREE.GridHelper(Math.max(w, d), 22, 0x2a3344, 0x1a2230);
  grid.rotation.x = Math.PI / 2;
  grid.position.set(w / 2, d / 2, 0);
  bedGroup.add(grid);

  scene.add(bedGroup);
}

function segmentsToGeometry(segments) {
  const positions = [];
  for (const seg of segments) {
    for (let i = 0; i + 5 < seg.length; i += 3) {
      positions.push(seg[i], seg[i + 1], seg[i + 2] + 0.5);
      positions.push(seg[i + 3], seg[i + 4], seg[i + 5] + 0.5);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  return geo;
}

function updateBoundingBox(bounds) {
  disposeObject(bboxLines);
  bboxLines = null;
  if (!bounds || !viewOptions.showBBox) return;

  const z = 1.2;
  const pts = [
    bounds.min_x, bounds.min_y, z,
    bounds.max_x, bounds.min_y, z,
    bounds.max_x, bounds.max_y, z,
    bounds.min_x, bounds.max_y, z,
    bounds.min_x, bounds.min_y, z,
  ];
  bboxLines = new THREE.Line(
    new THREE.BufferGeometry().setAttribute(
      "position",
      new THREE.Float32BufferAttribute(pts, 3),
    ),
    new THREE.LineDashedMaterial({ color: 0xffcc66, dashSize: 3, gapSize: 2 }),
  );
  bboxLines.computeLineDistances();
  scene.add(bboxLines);
}

function updateToolpaths(preview) {
  disposeObject(drawLines);
  disposeObject(travelLines);
  drawLines = null;
  travelLines = null;
  lastPreview = preview;

  if (!preview) {
    updateBoundingBox(null);
    return;
  }

  buildBed(preview.bed, preview.margin_mm);

  if (preview.draw?.length) {
    drawLines = new THREE.LineSegments(
      segmentsToGeometry(preview.draw),
      new THREE.LineBasicMaterial({ color: 0x4fd1a5 }),
    );
    scene.add(drawLines);
  }

  if (preview.travel?.length) {
    travelLines = new THREE.LineSegments(
      segmentsToGeometry(preview.travel),
      new THREE.LineBasicMaterial({ color: 0x5a6a82, transparent: true, opacity: 0.55 }),
    );
    travelLines.visible = viewOptions.showTravel;
    scene.add(travelLines);
  }

  updateBoundingBox(preview.model_bounds);
}

export function showMachineBed(bed) {
  initScene();
  placeholder.classList.add("hidden");
  const margin = bed.margin_mm ?? 5;
  buildBed({ width: bed.width, depth: bed.depth }, margin);
  setViewPreset("iso");
}

export function showBedPreview(preview) {
  initScene();
  placeholder.classList.add("hidden");
  updateToolpaths(preview);
}

export function clearBedPreview() {
  placeholder.classList.remove("hidden");
  lastPreview = null;
  updateToolpaths(null);
}

export function setViewPreset(preset) {
  if (!lastBed) return;
  const w = lastBed.width;
  const d = lastBed.depth;
  const cx = w / 2;
  const cy = d / 2;
  camera.up.set(0, 0, 1);
  controls.target.set(cx, cy, 0);

  if (preset === "top") {
    camera.position.set(cx, cy, Math.max(w, d) * 1.15);
  } else if (preset === "front") {
    camera.position.set(cx, -Math.max(w, d) * 0.95, Math.max(w, d) * 0.35);
  } else {
    camera.position.set(cx + w * 0.55, cy - d * 0.75, Math.max(w, d) * 0.85);
  }
  camera.lookAt(cx, cy, 0);
  controls.update();
}

export function setViewOptions(options) {
  viewOptions = { ...viewOptions, ...options };
  if (travelLines) travelLines.visible = viewOptions.showTravel;
  if (marginLines) marginLines.visible = viewOptions.showMargin;
  if (lastPreview) {
    updateBoundingBox(viewOptions.showBBox ? lastPreview.model_bounds : null);
  }
}
