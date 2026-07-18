import { showBedPreview, clearBedPreview, setViewPreset, setViewOptions, showMachineBed } from "./preview3d.js";

const CNC_ROOT = (() => {
  const m = location.pathname.match(/^(\/cnc)(?:\/|$)/);
  return m ? m[1] : "";
})();
const apiUrl = (path) => `${CNC_ROOT}${path}`;

let settings = null;
let selectedFile = null;
let selectedSourceType = null;
let tracedSvgContent = null;
let traceTimer = null;
let lastGcode = null;
let lastFilename = "output.gcode";
let previewTimer = null;
let previewRequestId = 0;

const svgFileInput = document.getElementById("svg-file-input");
const imageFileInput = document.getElementById("image-file-input");
const svgDropzone = document.getElementById("svg-dropzone");
const imageDropzone = document.getElementById("image-dropzone");
const svgFileName = document.getElementById("svg-file-name");
const imageFileName = document.getElementById("image-file-name");
const imageThumb = document.getElementById("image-thumb");
const imageTraceOptions = document.getElementById("image-trace-options");
const traceDetailInput = document.getElementById("trace-detail");
const tracePathomitInput = document.getElementById("trace-pathomit");
const traceSmoothInput = document.getElementById("trace-smooth");
const convertBtn = document.getElementById("convert-btn");
const statusEl = document.getElementById("status");
const previewEl = document.getElementById("preview");
const downloadLink = document.getElementById("download-link");
const settingsForm = document.getElementById("settings-form");
const portSelect = document.getElementById("port-select");
const baudInput = document.getElementById("baud-input");
const portHint = document.getElementById("port-hint");
const sendBtn = document.getElementById("send-btn");
const connectBtn = document.getElementById("connect-btn");
const cancelSendBtn = document.getElementById("cancel-send-btn");
const sendStatus = document.getElementById("send-status");
const sendProgress = document.getElementById("send-progress");
const progressBar = document.getElementById("progress-bar");

const layoutControls = document.getElementById("layout-controls");
const viewportStats = document.getElementById("viewport-stats");
const statFits = document.getElementById("stat-fits");
const statSize = document.getElementById("stat-size");
const statBounds = document.getElementById("stat-bounds");
const statTime = document.getElementById("stat-time");
const statEta = document.getElementById("stat-eta");
const previewInfo = document.getElementById("preview-info");
const fillHatchInput = document.getElementById("fill-hatch");
const profileSelect = document.getElementById("profile-select");
const machineEyebrow = document.getElementById("machine-eyebrow");
const profileBedInfo = document.getElementById("profile-bed-info");

let profilesGrouped = [];

const autoScaleInput = document.getElementById("auto-scale");
const uniformScaleInput = document.getElementById("uniform-scale");
const scaleUniformWrap = document.getElementById("scale-uniform-wrap");
const scaleXyWrap = document.getElementById("scale-xy-wrap");
const scaleSlider = document.getElementById("scale-slider");
const scaleInput = document.getElementById("scale-input");
const scaleXSlider = document.getElementById("scale-x-slider");
const scaleXInput = document.getElementById("scale-x-input");
const scaleYSlider = document.getElementById("scale-y-slider");
const scaleYInput = document.getElementById("scale-y-input");
const rotSlider = document.getElementById("rot-slider");
const rotInput = document.getElementById("rot-input");
const posXSlider = document.getElementById("pos-x-slider");
const posXInput = document.getElementById("pos-x-input");
const posYSlider = document.getElementById("pos-y-slider");
const posYInput = document.getElementById("pos-y-input");
const mirrorXInput = document.getElementById("mirror-x");
const mirrorYInput = document.getElementById("mirror-y");
const showTravelInput = document.getElementById("show-travel");
const showMarginInput = document.getElementById("show-margin");
const showBBoxInput = document.getElementById("show-bbox");

let sendPollTimer = null;
let etaTimer = null;
let lastEstimateSeconds = 0;

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}h ${m}m ${s}s`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}

function formatEta(seconds) {
  const done = new Date(Date.now() + seconds * 1000);
  return done.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function updateTimeDisplay(estimate) {
  if (!estimate || !estimate.seconds) {
    lastEstimateSeconds = 0;
    statTime.textContent = "Est. time —";
    statEta.textContent = "ETA —";
    return;
  }
  lastEstimateSeconds = estimate.seconds;
  statTime.textContent = `Est. ${formatDuration(estimate.seconds)}`;
  statEta.textContent = `ETA ${formatEta(estimate.seconds)}`;
}

function startEtaClock() {
  if (etaTimer) clearInterval(etaTimer);
  etaTimer = setInterval(() => {
    if (lastEstimateSeconds > 0) {
      statEta.textContent = `ETA ${formatEta(lastEstimateSeconds)}`;
    }
  }, 1000);
}

const DEFAULT_LAYOUT = {
  auto_scale: true,
  scale: 100,
  scale_x: 100,
  scale_y: 100,
  uniform_scale: true,
  rotation_deg: 0,
  mirror_x: false,
  mirror_y: false,
  translate_x_mm: 0,
  translate_y_mm: 0,
};

function setStatus(message, type = "") {
  statusEl.textContent = message;
  statusEl.className = `status ${type}`.trim();
}

function getByPath(obj, path) {
  return path.split(".").reduce((acc, key) => acc?.[key], obj);
}

function setByPath(obj, path, value) {
  const keys = path.split(".");
  let current = obj;
  for (let i = 0; i < keys.length - 1; i += 1) {
    current[keys[i]] ??= {};
    current = current[keys[i]];
  }
  current[keys[keys.length - 1]] = value;
}

function findProfile(profileId) {
  for (const group of profilesGrouped) {
    const match = group.profiles.find((profile) => profile.id === profileId);
    if (match) return match;
  }
  return null;
}

function applyProfileToSettings(current, profileId) {
  const profile = findProfile(profileId);
  if (!profile) return current;
  const updated = structuredClone(current);
  updated.profile_id = profileId;
  updated.machine = {
    ...updated.machine,
    name: profile.name,
    bed_width_mm: profile.bed_width_mm,
    bed_depth_mm: profile.bed_depth_mm,
    margin_mm: updated.machine?.margin_mm ?? 5,
    park_y_mm: profile.bed_depth_mm,
  };
  return updated;
}

function updateMachineUi(machine, profileId) {
  if (machineEyebrow && machine?.name) {
    machineEyebrow.textContent = machine.name;
  }
  if (profileBedInfo && machine) {
    profileBedInfo.textContent =
      `Printable area ${machine.bed_width_mm} × ${machine.bed_depth_mm} mm · margin ${machine.margin_mm ?? 5} mm`;
  }
  if (profileSelect && profileId) {
    profileSelect.value = profileId;
  }
  updateLayoutRanges(machine);
  if (machine) {
    showMachineBed({
      width: machine.bed_width_mm,
      depth: machine.bed_depth_mm,
      margin_mm: machine.margin_mm ?? 5,
    });
  }
}

function updateLayoutRanges(machine) {
  if (!machine) return;
  const margin = machine.margin_mm ?? 5;
  const rangeX = Math.max(10, machine.bed_width_mm / 2 - margin);
  const rangeY = Math.max(10, machine.bed_depth_mm / 2 - margin);
  [
    [posXSlider, posXInput, rangeX],
    [posYSlider, posYInput, rangeY],
  ].forEach(([slider, input, range]) => {
    slider.min = String(-range);
    slider.max = String(range);
    input.min = String(-range);
    input.max = String(range);
    const value = Math.max(-range, Math.min(range, Number(input.value) || 0));
    slider.value = String(value);
    input.value = String(value);
  });
}

async function loadProfiles() {
  const response = await fetch(apiUrl("/api/profiles"));
  const data = await response.json();
  profilesGrouped = data.groups || [];
  profileSelect.innerHTML = "";
  for (const group of profilesGrouped) {
    const optgroup = document.createElement("optgroup");
    optgroup.label = group.family;
    for (const profile of group.profiles) {
      const option = document.createElement("option");
      option.value = profile.id;
      option.textContent = `${profile.name} (${profile.bed_width_mm}×${profile.bed_depth_mm} mm)`;
      optgroup.appendChild(option);
    }
    profileSelect.appendChild(optgroup);
  }
}

async function applySelectedProfile() {
  const profileId = profileSelect.value;
  if (!profileId) return;

  const updated = applyProfileToSettings(readFormIntoSettings(), profileId);
  const response = await fetch(apiUrl("/api/settings"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(updated),
  });
  if (!response.ok) {
    setStatus("Could not switch printer profile.", "error");
    return;
  }

  settings = await response.json();
  populateForm(settings);
  updateMachineUi(settings.machine, settings.profile_id);
  resetLayoutControls();
  schedulePreview();
  setStatus(`Switched to ${settings.machine.name}.`, "success");
}

function populateForm(data) {
  settingsForm.querySelectorAll("[data-path]").forEach((input) => {
    const value = getByPath(data, input.dataset.path);
    if (input.type === "checkbox") {
      input.checked = Boolean(value);
    } else {
      input.value = value ?? "";
    }
  });
  if (fillHatchInput) {
    fillHatchInput.checked = Boolean(getByPath(data, "svg.fill_hatch"));
  }
}

function readFormIntoSettings() {
  const updated = structuredClone(settings);
  settingsForm.querySelectorAll("[data-path]").forEach((input) => {
    let value;
    if (input.type === "checkbox") {
      value = input.checked;
    } else if (input.type === "number") {
      value = input.value === "" ? 0 : Number(input.value);
    } else {
      value = input.value;
    }
    setByPath(updated, input.dataset.path, value);
  });
  return updated;
}

function pctToScale(value) {
  return Math.max(Number(value) / 100, 0.05);
}

function getLayoutOptions() {
  const uniform = uniformScaleInput.checked;
  return {
    auto_scale: autoScaleInput.checked,
    uniform_scale: uniform,
    scale: pctToScale(scaleInput.value),
    scale_x: pctToScale(uniform ? scaleInput.value : scaleXInput.value),
    scale_y: pctToScale(uniform ? scaleInput.value : scaleYInput.value),
    rotation_deg: Number(rotInput.value),
    mirror_x: mirrorXInput.checked,
    mirror_y: mirrorYInput.checked,
    translate_x_mm: Number(posXInput.value),
    translate_y_mm: Number(posYInput.value),
  };
}

function buildConvertOptions(current) {
  return {
    z_hop: current.pen.z_hop_mm,
    work_z: current.pen.work_z_mm,
    travel_z: current.pen.travel_z_mm,
    pen_offset_x: current.pen.offset_x_mm,
    pen_offset_y: current.pen.offset_y_mm,
    feedrate: current.motion.draw_feedrate_mm_min,
    tolerance: current.svg.tolerance_mm,
    fill_hatch: fillHatchInput.checked,
    hatch_spacing_mm: current.svg.hatch_spacing_mm,
    allow_out_of_bounds: settingsForm.querySelector('[name="allow_out_of_bounds"]').checked,
    calibration_at_start: current.gcode.calibration_at_start,
    present_at_end: current.gcode.present_at_end,
    ...getLayoutOptions(),
  };
}

function stringToBase64(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  bytes.forEach((byte) => {
    binary += String.fromCharCode(byte);
  });
  return btoa(binary);
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("Could not read file"));
    reader.readAsDataURL(file);
  });
}

function getTraceOptions() {
  const detail = Number(traceDetailInput.value);
  const pathomit = Number(tracePathomitInput.value);
  const smooth = traceSmoothInput.checked;
  const lineError = Math.max(11 - detail, 0.5);
  return {
    numberofcolors: 2,
    colorsampling: 0,
    pathomit,
    ltres: lineError,
    qtres: lineError,
    rightangleenhance: false,
    linefilter: smooth,
    blurradius: smooth ? 1 : 0,
    blurdelta: 20,
    strokewidth: 1,
    viewbox: true,
  };
}

function traceImageDataUrl(dataUrl) {
  return new Promise((resolve, reject) => {
    if (!window.ImageTracer) {
      reject(new Error("Image tracer failed to load. Hard refresh the page."));
      return;
    }
    window.ImageTracer.imageToSVG(
      dataUrl,
      (svgString) => {
        if (!svgString || !svgString.includes("<svg")) {
          reject(new Error("Could not trace image — try a higher-contrast photo or logo."));
          return;
        }
        resolve(svgString);
      },
      getTraceOptions(),
    );
  });
}

async function buildUploadPayload(current) {
  if (!selectedFile || !selectedSourceType) {
    throw new Error("No file selected");
  }

  if (selectedSourceType === "image") {
    if (!tracedSvgContent) {
      throw new Error("Image is still being traced");
    }
    return {
      filename: `${selectedFile.name.replace(/\.[^.]+$/i, "") || "upload"}.svg`,
      svg_base64: stringToBase64(tracedSvgContent),
      options: buildConvertOptions(current),
    };
  }

  const svgBase64 = await readFileAsDataUrl(selectedFile).then((url) => url.split(",")[1] || "");
  return {
    filename: selectedFile.name,
    svg_base64: svgBase64,
    options: buildConvertOptions(current),
  };
}

async function readSvgBase64() {
  const payload = await buildUploadPayload(readFormIntoSettings());
  return payload.svg_base64;
}

function applyUniformScaleUi() {
  const uniform = uniformScaleInput.checked;
  scaleUniformWrap.classList.toggle("hidden", !uniform);
  scaleXyWrap.classList.toggle("hidden", uniform);
}

function resetLayoutControls() {
  autoScaleInput.checked = DEFAULT_LAYOUT.auto_scale;
  uniformScaleInput.checked = DEFAULT_LAYOUT.uniform_scale;
  scaleSlider.value = String(DEFAULT_LAYOUT.scale);
  scaleInput.value = String(DEFAULT_LAYOUT.scale);
  scaleXSlider.value = String(DEFAULT_LAYOUT.scale_x);
  scaleXInput.value = String(DEFAULT_LAYOUT.scale_x);
  scaleYSlider.value = String(DEFAULT_LAYOUT.scale_y);
  scaleYInput.value = String(DEFAULT_LAYOUT.scale_y);
  rotSlider.value = String(DEFAULT_LAYOUT.rotation_deg);
  rotInput.value = String(DEFAULT_LAYOUT.rotation_deg);
  posXSlider.value = String(DEFAULT_LAYOUT.translate_x_mm);
  posXInput.value = String(DEFAULT_LAYOUT.translate_x_mm);
  posYSlider.value = String(DEFAULT_LAYOUT.translate_y_mm);
  posYInput.value = String(DEFAULT_LAYOUT.translate_y_mm);
  mirrorXInput.checked = DEFAULT_LAYOUT.mirror_x;
  mirrorYInput.checked = DEFAULT_LAYOUT.mirror_y;
  applyUniformScaleUi();
}

function updatePreviewInfo(data) {
  if (!data) {
    previewInfo.textContent = "";
    previewInfo.className = "field-hint sidebar-hint";
    viewportStats.classList.add("hidden");
    updateTimeDisplay(null);
    return;
  }

  viewportStats.classList.remove("hidden");
  statFits.textContent = data.fits_bed ? "Fits bed" : "Outside margin";
  statFits.className = `stat-badge ${data.fits_bed ? "ok" : "bad"}`;

  const mb = data.preview?.model_bounds;
  if (mb) {
    statSize.textContent = `Size ${mb.width.toFixed(1)} × ${mb.height.toFixed(1)} mm`;
  } else {
    statSize.textContent = "Size —";
  }

  if (data.bounds) {
    const b = data.bounds;
    statBounds.textContent = `Nozzle ${b.min_x.toFixed(1)}–${b.max_x.toFixed(1)} × ${b.min_y.toFixed(1)}–${b.max_y.toFixed(1)} mm`;
  } else {
    statBounds.textContent = "Nozzle —";
  }

  updateTimeDisplay(data.time_estimate);

  const parts = [];
  if (data.auto_scale_factor && data.auto_scale_factor < 0.999) {
    parts.push(`Auto-fit ${(data.auto_scale_factor * 100).toFixed(0)}%`);
  }
  if (data.scale_factor && Math.abs(data.scale_factor - 1) > 0.001) {
    parts.push(`Total scale ${(data.scale_factor * 100).toFixed(0)}%`);
  }
  previewInfo.textContent = parts.join(" · ");
  previewInfo.className = data.fits_bed ? "field-hint sidebar-hint fits" : "field-hint sidebar-hint overflow";
  if (!data.fits_bed) {
    previewInfo.textContent += (previewInfo.textContent ? " · " : "") + "Adjust scale, rotation, or position.";
  }
}

async function refreshPreview() {
  if (!selectedFile || !selectedSourceType) return;
  if (selectedSourceType === "image" && !tracedSvgContent) return;

  const requestId = ++previewRequestId;
  const current = readFormIntoSettings();

  try {
    const payload = await buildUploadPayload(current);
    if (requestId !== previewRequestId) return;

    const response = await fetch(apiUrl("/api/preview"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (requestId !== previewRequestId) return;

    if (!response.ok) {
      throw new Error(data.detail || "Preview failed");
    }

    layoutControls.classList.remove("hidden");
    if (data.preview) {
      showBedPreview(data.preview);
      setViewOptions({
        showTravel: showTravelInput.checked,
        showMargin: showMarginInput.checked,
        showBBox: showBBoxInput.checked,
      });
    }
    updatePreviewInfo(data);
  } catch (error) {
    if (requestId !== previewRequestId) return;
    updatePreviewInfo(null);
    previewInfo.textContent = error.message;
    previewInfo.className = "field-hint sidebar-hint overflow";
  }
}

function schedulePreview() {
  if (!selectedFile || !selectedSourceType) return;
  if (selectedSourceType === "image" && !tracedSvgContent) return;
  clearTimeout(previewTimer);
  previewTimer = setTimeout(() => {
    refreshPreview().catch(() => {});
  }, 280);
}

function linkSliderPair(slider, input, onChange = schedulePreview) {
  slider.addEventListener("input", () => {
    input.value = slider.value;
    onChange();
  });
  input.addEventListener("input", () => {
    slider.value = input.value;
    onChange();
  });
}

function normalizeRotation(value) {
  let angle = Number(value) % 360;
  if (angle > 180) angle -= 360;
  if (angle <= -180) angle += 360;
  rotSlider.value = String(angle);
  rotInput.value = String(angle);
}

async function loadSettings() {
  const response = await fetch(apiUrl("/api/settings"));
  settings = await response.json();
  populateForm(settings);
  updateMachineUi(settings.machine, settings.profile_id);
}

function clearSelection() {
  selectedFile = null;
  selectedSourceType = null;
  tracedSvgContent = null;
  svgFileInput.value = "";
  imageFileInput.value = "";
  svgFileName.textContent = "No file selected";
  imageFileName.textContent = "No file selected";
  imageThumb.classList.add("hidden");
  imageThumb.removeAttribute("src");
  imageTraceOptions.classList.add("hidden");
  svgDropzone.classList.remove("active");
  imageDropzone.classList.remove("active");
  convertBtn.disabled = true;
  downloadLink.classList.add("hidden");
  previewEl.classList.add("hidden");
  lastGcode = null;
  sendBtn.disabled = true;
  layoutControls.classList.add("hidden");
  clearBedPreview();
  updatePreviewInfo(null);
}

function selectSvgFile(file) {
  if (!file) return;
  if (!/\.svg$/i.test(file.name) && file.type !== "image/svg+xml") {
    setStatus("Please choose an SVG file for the vector uploader.", "error");
    return;
  }

  clearSelection();
  selectedFile = file;
  selectedSourceType = "svg";
  svgFileName.textContent = file.name;
  svgDropzone.classList.add("active");
  convertBtn.disabled = false;
  layoutControls.classList.remove("hidden");
  resetLayoutControls();
  setStatus(`Loaded SVG: ${file.name}`, "success");
  schedulePreview();
}

async function selectImageFile(file) {
  if (!file) return;
  if (!file.type.startsWith("image/")) {
    setStatus("Please choose a PNG, JPEG, GIF, or other image file.", "error");
    return;
  }

  clearSelection();
  selectedFile = file;
  selectedSourceType = "image";
  imageFileName.textContent = file.name;
  imageDropzone.classList.add("active");
  imageTraceOptions.classList.remove("hidden");
  convertBtn.disabled = true;
  layoutControls.classList.remove("hidden");
  resetLayoutControls();
  setStatus("Tracing image to SVG…");

  try {
    const dataUrl = await readFileAsDataUrl(file);
    imageThumb.src = dataUrl;
    imageThumb.classList.remove("hidden");
    tracedSvgContent = await traceImageDataUrl(dataUrl);
    convertBtn.disabled = false;
    setStatus(`Traced ${file.name} to SVG paths.`, "success");
    schedulePreview();
  } catch (error) {
    tracedSvgContent = null;
    convertBtn.disabled = true;
    setStatus(error.message, "error");
    clearBedPreview();
    updatePreviewInfo(null);
  }
}

async function retraceImage() {
  if (selectedSourceType !== "image" || !selectedFile) return;
  convertBtn.disabled = true;
  setStatus("Updating trace…");
  try {
    const dataUrl = await readFileAsDataUrl(selectedFile);
    tracedSvgContent = await traceImageDataUrl(dataUrl);
    convertBtn.disabled = false;
    setStatus("Trace updated.", "success");
    schedulePreview();
  } catch (error) {
    tracedSvgContent = null;
    convertBtn.disabled = true;
    setStatus(error.message, "error");
  }
}

function scheduleRetrace() {
  if (selectedSourceType !== "image" || !selectedFile) return;
  clearTimeout(traceTimer);
  traceTimer = setTimeout(() => {
    retraceImage().catch(() => {});
  }, 350);
}

function setupDropzone(zone, input, onFile) {
  zone.addEventListener("dragover", (event) => {
    event.preventDefault();
    zone.classList.add("dragover");
  });

  zone.addEventListener("dragleave", () => {
    zone.classList.remove("dragover");
  });

  zone.addEventListener("drop", (event) => {
    event.preventDefault();
    zone.classList.remove("dragover");
    const file = event.dataTransfer.files?.[0];
    if (file) onFile(file);
  });

  input.addEventListener("change", () => {
    const file = input.files?.[0];
    if (file) onFile(file);
  });
}

[
  autoScaleInput,
  uniformScaleInput,
  mirrorXInput,
  mirrorYInput,
].forEach((el) => el.addEventListener("change", schedulePreview));

uniformScaleInput.addEventListener("change", applyUniformScaleUi);

fillHatchInput.addEventListener("change", schedulePreview);

settingsForm.querySelectorAll("[data-path], [name='allow_out_of_bounds']").forEach((el) => {
  el.addEventListener("change", schedulePreview);
  el.addEventListener("input", schedulePreview);
});

linkSliderPair(scaleSlider, scaleInput);
linkSliderPair(scaleXSlider, scaleXInput);
linkSliderPair(scaleYSlider, scaleYInput);
linkSliderPair(rotSlider, rotInput);
linkSliderPair(posXSlider, posXInput);
linkSliderPair(posYSlider, posYInput);

document.getElementById("rot-m90").addEventListener("click", () => {
  normalizeRotation(Number(rotInput.value) - 90);
  schedulePreview();
});
document.getElementById("rot-p90").addEventListener("click", () => {
  normalizeRotation(Number(rotInput.value) + 90);
  schedulePreview();
});
document.getElementById("rot-180").addEventListener("click", () => {
  normalizeRotation(Number(rotInput.value) + 180);
  schedulePreview();
});

document.getElementById("btn-reset-layout").addEventListener("click", () => {
  resetLayoutControls();
  schedulePreview();
});

document.getElementById("btn-center").addEventListener("click", () => {
  autoScaleInput.checked = true;
  posXSlider.value = "0";
  posXInput.value = "0";
  posYSlider.value = "0";
  posYInput.value = "0";
  schedulePreview();
});

document.querySelectorAll("[data-view]").forEach((btn) => {
  btn.addEventListener("click", () => {
    setViewPreset(btn.dataset.view === "reset" ? "iso" : btn.dataset.view);
  });
});

[showTravelInput, showMarginInput, showBBoxInput].forEach((el) => {
  el.addEventListener("change", () => {
    setViewOptions({
      showTravel: showTravelInput.checked,
      showMargin: showMarginInput.checked,
      showBBox: showBBoxInput.checked,
    });
  });
});

document.getElementById("save-settings").addEventListener("click", async () => {
  const payload = readFormIntoSettings();
  payload.printer = {
    port: portSelect.value,
    baud: baudInput.value ? Number(baudInput.value) : 0,
  };
  const response = await fetch(apiUrl("/api/settings"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    setStatus("Failed to save settings.", "error");
    return;
  }
  settings = await response.json();
  setStatus("Settings saved as default.", "success");
});

document.getElementById("reset-settings").addEventListener("click", async () => {
  await loadSettings();
  schedulePreview();
  setStatus("Settings reset.", "success");
});

convertBtn.addEventListener("click", async () => {
  if (!selectedFile || !selectedSourceType) return;
  if (selectedSourceType === "image" && !tracedSvgContent) return;

  convertBtn.disabled = true;
  setStatus("Converting…");

  const current = readFormIntoSettings();

  try {
    const payload = await buildUploadPayload(current);
    const response = await fetch(apiUrl("/api/convert"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Conversion failed");
    }

    lastGcode = data.gcode;
    lastFilename = data.filename;

    let message = `Done. ${data.moves_adjusted} XY moves adjusted.`;
    if (data.scale_factor && Math.abs(data.scale_factor - 1) > 0.001) {
      message += ` Total scale: ${(data.scale_factor * 100).toFixed(0)}%.`;
    }
    setStatus(message, "success");

    if (data.preview) {
      showBedPreview(data.preview);
      updatePreviewInfo(data);
    }

    previewEl.textContent = `${lastGcode.split("\n").slice(0, 40).join("\n")}\n…`;
    previewEl.classList.remove("hidden");

    const blob = new Blob([lastGcode], { type: "text/plain" });
    downloadLink.href = URL.createObjectURL(blob);
    downloadLink.download = lastFilename;
    downloadLink.classList.remove("hidden");
    sendBtn.disabled = false;
  } catch (error) {
    setStatus(error.message, "error");
    downloadLink.classList.add("hidden");
    previewEl.classList.add("hidden");
  } finally {
    convertBtn.disabled = !selectedFile || (selectedSourceType === "image" && !tracedSvgContent);
  }
});

function setSendStatus(message, type = "") {
  sendStatus.textContent = message;
  sendStatus.className = `status ${type}`.trim();
}

async function loadPorts() {
  const response = await fetch(apiUrl("/api/ports"));
  const data = await response.json();
  const savedPort = settings?.printer?.port || "";

  portSelect.innerHTML = "";
  if (!data.ports.length) {
    portSelect.innerHTML = '<option value="">No port found</option>';
    portHint.textContent =
      "Plug the printer into USB-C with a data cable (not charge-only).";
    return;
  }

  for (const port of data.ports) {
    const option = document.createElement("option");
    option.value = port;
    option.textContent = port;
    portSelect.appendChild(option);
  }

  if (savedPort && data.ports.includes(savedPort)) {
    portSelect.value = savedPort;
  }

  const hint = data.hints[portSelect.value];
  const example = data.example_port || "your printer USB port";
  portHint.textContent = hint || `Printer should appear as ${example}.`;
  baudInput.value = settings?.printer?.baud ? String(settings.printer.baud) : "";
}

function updateSendProgress(sent, total) {
  if (!total) {
    sendProgress.classList.add("hidden");
    progressBar.style.width = "0%";
    return;
  }
  sendProgress.classList.remove("hidden");
  progressBar.style.width = `${Math.round((sent / total) * 100)}%`;
}

async function pollSendStatus() {
  const response = await fetch(apiUrl("/api/send/status"));
  const data = await response.json();
  updateSendProgress(data.sent_lines, data.total_lines);

  if (data.status === "sending") {
    setSendStatus(data.message || "Sending…");
    sendBtn.disabled = true;
    cancelSendBtn.classList.remove("hidden");
    return;
  }

  clearInterval(sendPollTimer);
  sendPollTimer = null;
  cancelSendBtn.classList.add("hidden");
  sendBtn.disabled = !lastGcode;

  if (data.status === "done") {
    setSendStatus(data.message, "success");
  } else if (data.status === "cancelled") {
    setSendStatus(data.message, "error");
  } else if (data.status === "error") {
    setSendStatus(data.message, "error");
  }
}

document.getElementById("refresh-ports").addEventListener("click", () => {
  loadPorts().catch(() => setSendStatus("Could not list serial ports.", "error"));
});

portSelect.addEventListener("change", async () => {
  const response = await fetch(apiUrl("/api/ports"));
  const data = await response.json();
  portHint.textContent = data.hints[portSelect.value] || "";
});

connectBtn.addEventListener("click", async () => {
  connectBtn.disabled = true;
  setSendStatus("Connecting (autodetect baud like OctoPrint)…");

  const payload = {
    port: portSelect.value,
    baud: baudInput.value ? Number(baudInput.value) : null,
  };

  try {
    const response = await fetch(apiUrl("/api/connect"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Connection failed");
    }
    baudInput.value = String(data.baud);
    setSendStatus(
      `${data.message}${data.firmware ? ` — ${data.firmware}` : ""}`,
      "success",
    );
  } catch (error) {
    setSendStatus(error.message, "error");
  } finally {
    connectBtn.disabled = false;
  }
});

sendBtn.addEventListener("click", async () => {
  if (!lastGcode) return;

  sendBtn.disabled = true;
  setSendStatus("Starting…");

  const payload = {
    gcode: lastGcode,
    port: portSelect.value,
    baud: baudInput.value ? Number(baudInput.value) : null,
  };

  try {
    const response = await fetch(apiUrl("/api/send"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Could not start send");
    }

    setSendStatus(`Sending to ${data.port}…`);
    cancelSendBtn.classList.remove("hidden");
    if (sendPollTimer) clearInterval(sendPollTimer);
    sendPollTimer = setInterval(() => {
      pollSendStatus().catch(() => {});
    }, 500);
    pollSendStatus().catch(() => {});
  } catch (error) {
    setSendStatus(error.message, "error");
    sendBtn.disabled = false;
  }
});

cancelSendBtn.addEventListener("click", async () => {
  await fetch(apiUrl("/api/send/cancel"), { method: "POST" });
  setSendStatus("Cancelling…");
});

profileSelect.addEventListener("change", () => {
  applySelectedProfile().catch(() => setStatus("Could not switch printer profile.", "error"));
});

applyUniformScaleUi();
startEtaClock();

setupDropzone(svgDropzone, svgFileInput, selectSvgFile);
setupDropzone(imageDropzone, imageFileInput, selectImageFile);

[traceDetailInput, tracePathomitInput].forEach((el) => {
  el.addEventListener("input", scheduleRetrace);
});
traceSmoothInput.addEventListener("change", scheduleRetrace);

(async () => {
  try {
    await loadProfiles();
    await loadSettings();
    await loadPorts();
  } catch {
    setStatus("Could not load settings.", "error");
  }
})();
