/**
 * Three.js interactive asset viewer bridge (preserves camera across versions,
 * supports PBR/Wireframe/Albedo/Normal/Roughness channels and SkeletonHelper pose testing).
 */
import { ViewerStateStore } from "./viewer_state.js";

const store = new ViewerStateStore();

function resolveApiBase() {
  const params = new URLSearchParams(window.location.search);
  const explicit = params.get("api_base");
  if (explicit !== null) {
    return explicit.replace(/\/+$/, "");
  }
  const marker = "/studio/static/";
  const idx = window.location.pathname.indexOf(marker);
  if (idx > 0) {
    return window.location.pathname.slice(0, idx).replace(/\/+$/, "");
  }
  return "";
}

const API_BASE = resolveApiBase();

const dom = {
  canvasHost: document.getElementById("canvas-host"),
  banner: document.getElementById("status-banner"),
  hudVerts: document.getElementById("hud-verts"),
  hudTris: document.getElementById("hud-tris"),
  hudBones: document.getElementById("hud-bones"),
  hudBbox: document.getElementById("hud-bbox"),
  versionButtons: Array.from(document.querySelectorAll("[data-version]")),
  modeButtons: Array.from(document.querySelectorAll("[data-mode]")),
  skeletonToggle: document.getElementById("toggle-skeleton"),
  envSlider: document.getElementById("env-rotation"),
  boneSelect: document.getElementById("bone-select"),
  boneX: document.getElementById("bone-rot-x"),
  boneY: document.getElementById("bone-rot-y"),
  boneZ: document.getElementById("bone-rot-z"),
  resetBonesBtn: document.getElementById("btn-reset-bones"),
};

function showBanner(msg, isError = false) {
  if (!dom.banner) return;
  dom.banner.textContent = msg;
  dom.banner.classList.toggle("error", isError);
  dom.banner.classList.toggle("hidden", !msg);
}

let THREE = null;
let OrbitControls = null;
let GLTFLoader = null;
let RoomEnvironment = null;

let renderer = null;
let scene = null;
let camera = null;
let controls = null;
let keyLight = null;
let currentModelRoot = null;
let skeletonHelper = null;
let boneMap = new Map();
let boneRestEuler = new Map();
let originalMaterials = new Map();
let loadedVersionUrl = null;

async function initThreeModules() {
  try {
    const [threeMod, orbitMod, gltfMod, envMod] = await Promise.all([
      import("three"),
      import("three/addons/controls/OrbitControls.js"),
      import("three/addons/loaders/GLTFLoader.js"),
      import("three/addons/environments/RoomEnvironment.js"),
    ]);
    THREE = threeMod;
    OrbitControls = orbitMod.OrbitControls;
    GLTFLoader = gltfMod.GLTFLoader;
    RoomEnvironment = envMod.RoomEnvironment;
    return true;
  } catch (err) {
    showBanner(
      `無法載入 Three.js 模組（離線或 CDN 不可用）：${err?.message || err}`,
      true
    );
    return false;
  }
}

function setupScene() {
  const width = dom.canvasHost.clientWidth || 800;
  const height = dom.canvasHost.clientHeight || 520;

  renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  dom.canvasHost.innerHTML = "";
  dom.canvasHost.appendChild(renderer.domElement);

  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x141820);

  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

  camera = new THREE.PerspectiveCamera(45, width / height, 0.05, 500);
  camera.position.set(0, 1.4, 3.2);

  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.target.set(0, 0.8, 0);
  controls.addEventListener("change", () => {
    store.setCameraPose(camera.position.toArray(), controls.target.toArray());
  });

  keyLight = new THREE.DirectionalLight(0xffffff, 1.6);
  keyLight.position.set(3, 5, 4);
  scene.add(keyLight);
  scene.add(new THREE.AmbientLight(0xb0c4de, 0.45));

  const grid = new THREE.GridHelper(10, 10, 0x334155, 0x1e293b);
  scene.add(grid);

  window.addEventListener("resize", () => {
    const w = dom.canvasHost.clientWidth || 800;
    const h = dom.canvasHost.clientHeight || 520;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
  });

  const animate = () => {
    requestAnimationFrame(animate);
    controls.update();
    renderer.render(scene, camera);
  };
  animate();
}

function clearCurrentModel() {
  if (skeletonHelper) {
    scene.remove(skeletonHelper);
    skeletonHelper.dispose?.();
    skeletonHelper = null;
  }
  if (currentModelRoot) {
    scene.remove(currentModelRoot);
    currentModelRoot = null;
  }
  boneMap.clear();
  boneRestEuler.clear();
  originalMaterials.clear();
}

function collectModelInfo(root) {
  let vertices = 0;
  let triangles = 0;
  const bones = [];

  root.traverse((obj) => {
    if (obj.isMesh && obj.geometry) {
      const pos = obj.geometry.attributes?.position;
      if (pos) vertices += pos.count;
      if (obj.geometry.index) {
        triangles += Math.floor(obj.geometry.index.count / 3);
      } else if (pos) {
        triangles += Math.floor(pos.count / 3);
      }
      originalMaterials.set(obj, obj.material);
    }
    if (obj.isBone) {
      bones.push(obj);
      if (!boneMap.has(obj.name)) {
        boneMap.set(obj.name, obj);
        boneRestEuler.set(obj.name, obj.rotation.clone());
      }
    }
  });

  const box = new THREE.Box3().setFromObject(root);
  const size = new THREE.Vector3();
  box.getSize(size);

  return {
    vertices,
    triangles,
    bones: bones.length,
    bbox: [
      Number(size.x.toFixed(3)),
      Number(size.y.toFixed(3)),
      Number(size.z.toFixed(3)),
    ],
    box,
  };
}

function buildChannelMaterial(origMat, mode) {
  if (mode === "pbr") {
    return origMat;
  }
  if (mode === "wireframe") {
    const cloned = origMat.clone();
    cloned.wireframe = true;
    return cloned;
  }
  if (mode === "albedo") {
    return new THREE.MeshBasicMaterial({
      map: origMat.map || null,
      color: origMat.map ? 0xffffff : origMat.color || 0xd946ef,
    });
  }
  if (mode === "normal") {
    if (origMat.normalMap) {
      return new THREE.MeshBasicMaterial({ map: origMat.normalMap });
    }
    return new THREE.MeshNormalMaterial();
  }
  if (mode === "roughness") {
    return new THREE.MeshBasicMaterial({
      map: origMat.roughnessMap || null,
      color: origMat.roughnessMap ? 0xffffff : 0x64748b,
    });
  }
  return origMat;
}

function applyRenderMode(mode) {
  for (const [mesh, origMat] of originalMaterials.entries()) {
    if (Array.isArray(origMat)) {
      mesh.material = origMat.map((m) => buildChannelMaterial(m, mode));
    } else if (origMat) {
      mesh.material = buildChannelMaterial(origMat, mode);
    }
  }
}

function rebuildBoneSelector() {
  if (!dom.boneSelect) return;
  dom.boneSelect.innerHTML = "";
  const names = Array.from(boneMap.keys());
  if (names.length === 0) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "（無骨架）";
    dom.boneSelect.appendChild(opt);
    return;
  }
  for (const name of names) {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    dom.boneSelect.appendChild(opt);
  }
  store.setSelectedBone(names[0]);
}

function applyBoneRotations(state) {
  for (const [name, bone] of boneMap.entries()) {
    const rest = boneRestEuler.get(name);
    if (!rest) continue;
    const delta = state.boneRotations[name] || { x: 0, y: 0, z: 0 };
    bone.rotation.set(
      rest.x + THREE.MathUtils.degToRad(delta.x),
      rest.y + THREE.MathUtils.degToRad(delta.y),
      rest.z + THREE.MathUtils.degToRad(delta.z)
    );
  }
}

async function loadActiveVersion(state) {
  const url = state.versionUrls[state.activeVersion];
  if (!url) {
    clearCurrentModel();
    loadedVersionUrl = null;
    showBanner(`目前資產尚未產出「${state.activeVersion}」版本模型`, false);
    return;
  }
  if (url === loadedVersionUrl) {
    return;
  }

  const savedPose = state.cameraPose;
  showBanner(`正在載入 ${state.activeVersion} 模型...`, false);

  const loader = new GLTFLoader();
  try {
    const gltf = await loader.loadAsync(url);
    clearCurrentModel();
    currentModelRoot = gltf.scene;
    scene.add(currentModelRoot);
    loadedVersionUrl = url;

    const info = collectModelInfo(currentModelRoot);
    store.setMetrics(info);
    rebuildBoneSelector();

    if (info.bones > 0) {
      skeletonHelper = new THREE.SkeletonHelper(currentModelRoot);
      skeletonHelper.visible = state.showSkeleton;
      scene.add(skeletonHelper);
    }

    applyRenderMode(state.renderMode);

    if (savedPose) {
      camera.position.fromArray(savedPose.position);
      controls.target.fromArray(savedPose.target);
      controls.update();
    } else {
      const center = new THREE.Vector3();
      const size = new THREE.Vector3();
      info.box.getCenter(center);
      info.box.getSize(size);
      const radius = Math.max(size.length() * 0.5, 0.5);
      controls.target.copy(center);
      camera.position.set(center.x, center.y + radius * 0.35, center.z + radius * 2.2);
      controls.update();
    }
    showBanner("", false);
  } catch (err) {
    showBanner(`載入模型失敗：${err?.message || err}`, true);
  }
}

async function fetchManifestAndBind(assetId, preferredVersion = null) {
  if (!assetId) {
    showBanner("請從左側選擇資產或建立任務以檢視 3D 模型", false);
    return;
  }
  try {
    const resp = await fetch(`${API_BASE}/studio/jobs/${encodeURIComponent(assetId)}`);
    if (!resp.ok) {
      showBanner(`無法讀取資產清單（HTTP ${resp.status}）`, true);
      return;
    }
    const manifest = await resp.json();
    const art = manifest.artifacts || {};
    const urls = {
      raw: art.raw_highpoly_glb ? `${API_BASE}/studio/assets/${assetId}/${art.raw_highpoly_glb}` : null,
      baked: art.lowpoly_baked_glb ? `${API_BASE}/studio/assets/${assetId}/${art.lowpoly_baked_glb}` : null,
      rigged: art.rigged_final_glb ? `${API_BASE}/studio/assets/${assetId}/${art.rigged_final_glb}` : null,
    };
    store.setAsset(assetId, urls, preferredVersion);
  } catch (err) {
    showBanner(`讀取資產失敗：${err?.message || err}`, true);
  }
}

function bindDomEvents() {
  for (const btn of dom.versionButtons) {
    btn.addEventListener("click", () => store.setActiveVersion(btn.dataset.version));
  }
  for (const btn of dom.modeButtons) {
    btn.addEventListener("click", () => store.setRenderMode(btn.dataset.mode));
  }
  dom.skeletonToggle?.addEventListener("change", (e) => {
    store.setShowSkeleton(e.target.checked);
  });
  dom.envSlider?.addEventListener("input", (e) => {
    store.setEnvRotationDeg(Number(e.target.value));
  });
  dom.boneSelect?.addEventListener("change", (e) => {
    store.setSelectedBone(e.target.value);
  });
  const bindAxis = (el, axis) => {
    el?.addEventListener("input", (e) => {
      const boneName = store.getState().selectedBoneName;
      store.setBoneRotationDeg(boneName, axis, Number(e.target.value));
    });
  };
  bindAxis(dom.boneX, "x");
  bindAxis(dom.boneY, "y");
  bindAxis(dom.boneZ, "z");
  dom.resetBonesBtn?.addEventListener("click", () => {
    store.resetBones();
    if (dom.boneX) dom.boneX.value = "0";
    if (dom.boneY) dom.boneY.value = "0";
    if (dom.boneZ) dom.boneZ.value = "0";
  });

  window.addEventListener("message", (event) => {
    const msg = event.data;
    if (!msg || typeof msg !== "object") return;
    if (msg.type === "loadAsset" && msg.assetId) {
      fetchManifestAndBind(msg.assetId, msg.version || null);
    } else if (msg.type === "setVersion" && msg.version) {
      store.setActiveVersion(msg.version);
    } else if (msg.type === "setMode" && msg.mode) {
      store.setRenderMode(msg.mode);
    }
  });
}

store.subscribe((state, changeType) => {
  for (const btn of dom.versionButtons) {
    const v = btn.dataset.version;
    btn.classList.toggle("active", v === state.activeVersion);
    btn.disabled = !state.versionUrls[v];
  }
  for (const btn of dom.modeButtons) {
    btn.classList.toggle("active", btn.dataset.mode === state.renderMode);
  }
  if (dom.hudVerts) dom.hudVerts.textContent = String(state.metrics.vertices);
  if (dom.hudTris) dom.hudTris.textContent = String(state.metrics.triangles);
  if (dom.hudBones) dom.hudBones.textContent = String(state.metrics.bones);
  if (dom.hudBbox) {
    dom.hudBbox.textContent = `${state.metrics.bbox[0]} x ${state.metrics.bbox[1]} x ${state.metrics.bbox[2]} m`;
  }

  if (!THREE) return;
  if (changeType === "asset" || changeType === "version") {
    loadActiveVersion(state);
  } else if (changeType === "renderMode") {
    applyRenderMode(state.renderMode);
  } else if (changeType === "skeleton" && skeletonHelper) {
    skeletonHelper.visible = state.showSkeleton;
  } else if (changeType === "envRotation" && keyLight) {
    const rad = THREE.MathUtils.degToRad(state.envRotationDeg);
    keyLight.position.set(Math.sin(rad) * 5, 5, Math.cos(rad) * 5);
  } else if (changeType === "boneRotation" || changeType === "boneReset") {
    applyBoneRotations(state);
  }
});

(async function bootstrap() {
  bindDomEvents();
  const ok = await initThreeModules();
  if (!ok) return;
  setupScene();

  const params = new URLSearchParams(window.location.search);
  const assetId = params.get("asset_id") || "";
  const version = params.get("version") || null;
  await fetchManifestAndBind(assetId, version);
})();
