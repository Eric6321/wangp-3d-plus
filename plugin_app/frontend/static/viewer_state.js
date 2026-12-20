/**
 * Pure state store for the Three.js Asset Viewer (zero DOM / Three.js dependencies).
 */
export class ViewerStateStore {
  constructor() {
    this._listeners = new Set();
    this._state = {
      assetId: "",
      activeVersion: "baked",
      versionUrls: {
        raw: null,
        baked: null,
        rigged: null,
      },
      renderMode: "pbr",
      showSkeleton: false,
      envRotationDeg: 0,
      selectedBoneName: "",
      boneRotations: {},
      cameraPose: null,
      metrics: {
        vertices: 0,
        triangles: 0,
        bones: 0,
        bbox: [0, 0, 0],
      },
    };
  }

  getState() {
    return {
      ...this._state,
      versionUrls: { ...this._state.versionUrls },
      boneRotations: { ...this._state.boneRotations },
      metrics: { ...this._state.metrics, bbox: [...this._state.metrics.bbox] },
      cameraPose: this._state.cameraPose
        ? {
            position: [...this._state.cameraPose.position],
            target: [...this._state.cameraPose.target],
          }
        : null,
    };
  }

  subscribe(listener) {
    this._listeners.add(listener);
    return () => this._listeners.delete(listener);
  }

  _emit(changeType) {
    const snapshot = this.getState();
    for (const fn of this._listeners) {
      fn(snapshot, changeType);
    }
  }

  setAsset(assetId, versionUrls, preferredVersion = null) {
    this._state.assetId = assetId || "";
    this._state.versionUrls = {
      raw: versionUrls?.raw || null,
      baked: versionUrls?.baked || null,
      rigged: versionUrls?.rigged || null,
    };
    if (preferredVersion && this._state.versionUrls[preferredVersion]) {
      this._state.activeVersion = preferredVersion;
    } else if (this._state.versionUrls.rigged) {
      this._state.activeVersion = "rigged";
    } else if (this._state.versionUrls.baked) {
      this._state.activeVersion = "baked";
    } else if (this._state.versionUrls.raw) {
      this._state.activeVersion = "raw";
    }
    this._state.selectedBoneName = "";
    this._state.boneRotations = {};
    this._emit("asset");
  }

  setActiveVersion(version) {
    if (!["raw", "baked", "rigged"].includes(version)) {
      return;
    }
    this._state.activeVersion = version;
    this._emit("version");
  }

  setRenderMode(mode) {
    if (!["pbr", "wireframe", "albedo", "normal", "roughness"].includes(mode)) {
      return;
    }
    this._state.renderMode = mode;
    this._emit("renderMode");
  }

  setShowSkeleton(show) {
    this._state.showSkeleton = Boolean(show);
    this._emit("skeleton");
  }

  setEnvRotationDeg(deg) {
    this._state.envRotationDeg = Number(deg) || 0;
    this._emit("envRotation");
  }

  setCameraPose(position, target) {
    this._state.cameraPose = {
      position: [...position],
      target: [...target],
    };
  }

  setSelectedBone(boneName) {
    this._state.selectedBoneName = boneName || "";
    this._emit("boneSelection");
  }

  setBoneRotationDeg(boneName, axis, deg) {
    if (!boneName || !["x", "y", "z"].includes(axis)) {
      return;
    }
    const prev = this._state.boneRotations[boneName] || { x: 0, y: 0, z: 0 };
    this._state.boneRotations[boneName] = { ...prev, [axis]: Number(deg) || 0 };
    this._emit("boneRotation");
  }

  resetBones() {
    this._state.boneRotations = {};
    this._emit("boneReset");
  }

  setMetrics(metrics) {
    this._state.metrics = {
      vertices: Number(metrics?.vertices || 0),
      triangles: Number(metrics?.triangles || 0),
      bones: Number(metrics?.bones || 0),
      bbox: Array.isArray(metrics?.bbox) ? [...metrics.bbox] : [0, 0, 0],
    };
    this._emit("metrics");
  }
}
