// Si le serveur demande le mot de passe (session verrouillée ou expirée), on revient à la page de déverrouillage.
const nativeFetch = window.fetch.bind(window);
window.fetch = async (...args) => {
  const response = await nativeFetch(...args);
  if (response.status === 401) {
    const body = await response.clone().json().catch(() => ({}));
    if (body.auth_required) { window.location.replace("./login.html"); return new Promise(() => {}); }
  }
  return response;
};

const session = { connected: false, remoteLocked: false };
const state = { similar: new Map(), files: [], filter: "all", mode: "post", mediaLimit: 48, selected: new Set(), selectMode: false, previewIndex: 0, sort: "post-desc", lightboxItems: null, pendingArchive: null, pendingLightbox: null };
const SORTS = {
  "post-desc": (a, b) => cmpBig(postId(b), postId(a)) || byName(a, b),
  "post-asc": (a, b) => cmpBig(postId(a), postId(b)) || byName(a, b),
  "dl-desc": (a, b) => b.downloaded - a.downloaded || byName(a, b),
  "dl-asc": (a, b) => a.downloaded - b.downloaded || byName(a, b),
  "size-desc": (a, b) => b.size - a.size || byName(a, b),
  "size-asc": (a, b) => a.size - b.size || byName(a, b),
};
function byName(a, b) { return a.name.localeCompare(b.name, undefined, { numeric: true }); }
function cmpBig(x, y) { return x < y ? -1 : x > y ? 1 : 0; }
function postId(file) {
  const match = file.name.match(/^(\d{5,30})/);
  return match ? BigInt(match[1]) : 0n;
}
function sortMedia(files) { return [...files].sort(SORTS[state.sort] || SORTS["post-desc"]); }
const $ = (selector) => document.querySelector(selector);

function escapeHtml(value) {
  return String(value).replace(/[&<>'"]/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    "'": "&#39;",
    '"': "&quot;",
  }[char]));
}

function fileType(name) {
  const ext = name.split(".").pop().toLowerCase();
  if (["jpg", "jpeg", "png", "gif", "webp"].includes(ext)) return "image";
  if (["mp4", "mov", "webm"].includes(ext)) return "video";
  if (ext === "zip") return "archive";
  return "other";
}

function fileUrl(name) { return `./${encodeURIComponent(name)}`; }

function formatBytes(bytes) {
  if (!bytes) return "ZIP";
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} Go`;
  if (bytes >= 1024 ** 2) return `${Math.round(bytes / 1024 ** 2)} Mo`;
  return `${Math.max(1, Math.round(bytes / 1024))} Ko`;
}

function formatUpdated() {
  return new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" }).format(new Date());
}

// Bouton « en cours » : texte effacé, loader qui tourne (voir .btn[aria-busy]).
function setBusy(button, busy) {
  button.disabled = busy;
  if (busy) button.setAttribute("aria-busy", "true"); else button.removeAttribute("aria-busy");
}

function showToast(message, kind) {
  const toast = $("#toast");
  if (!toast) return;
  toast.textContent = message;
  toast.classList.toggle("is-error", kind === "error");
  toast.setAttribute("role", kind === "error" ? "alert" : "status");
  toast.classList.add("is-visible");
  window.clearTimeout(showToast.timeout);
  showToast.timeout = window.setTimeout(() => toast.classList.remove("is-visible"), kind === "error" ? 4500 : 2800);
}

function archiveInfo(file) {
  const base = file.name.replace(/\.zip$/i, "");
  const match = base.match(/^(.+)-media(?:-(\d+))?$/i);
  if (!match) return { title: base, label: "Archive" };
  const owner = `@${match[1]}`;
  return { title: owner, label: match[2] ? `Partie ${match[2]}` : "Archive unique" };
}

function renderArchives() {
  const grid = $("#archiveGrid");
  const archives = state.files
    .filter((file) => file.type === "archive")
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  $("#archiveCount").textContent = `${archives.length} archive${archives.length === 1 ? "" : "s"}`;
  grid.innerHTML = archives.map((file) => {
    const info = archiveInfo(file);
    return `
      <article class="archive-card">
        <div><p class="eyebrow">${escapeHtml(info.label)}</p><h4 title="${escapeHtml(info.title)}">${escapeHtml(info.title)}</h4></div>
        <div class="archive-meta"><span>${formatBytes(file.size)}</span><div class="archive-actions"><button class="icon-button archive-delete" type="button" data-archive-delete="${escapeHtml(file.name)}" aria-label="Supprimer l’archive ${escapeHtml(info.title)}" title="Supprimer l’archive"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M5 7h14M10 11v6M14 11v6M9 7l.6-2h4.8L15 7M7 7l.8 12h8.4L17 7" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></button><a class="download-button" href="${file.url}" download>Télécharger <span>↗</span></a></div></div>
      </article>
    `;
  }).join("");
}

// Une miniature que le serveur ne peut pas fabriquer (format illisible, fichier disparu) :
// on retombe sur le fichier original, comme avant les miniatures.
$("#mediaGrid").addEventListener("error", (event) => {
  const img = event.target;
  if (!(img instanceof HTMLImageElement) || img.dataset.fallback) return;
  const holder = img.closest("[data-preview-url]");
  if (!holder) return;
  const url = holder.dataset.previewUrl;
  const file = state.files.find((item) => item.url === url);
  if (file && file.type === "video") {
    const video = document.createElement("video");
    video.dataset.src = `${url}#t=0.1`;
    video.muted = true;
    video.preload = "metadata";
    video.playsInline = true;
    img.replaceWith(video);
    lazyLoadVideos();
  } else {
    img.dataset.fallback = "1";
    img.src = url;
  }
}, true);

function renderMedia() {
  const grid = $("#mediaGrid");
  const filtered = sortMedia(state.files
    .filter((file) => file.type === "image" || file.type === "video"))
    .filter(matchesFilter);
  renderDuplicateAction();
  $("#cleanupSimilarButton").hidden = state.filter !== "similar" || state.similar.size === 0;
  const visible = filtered.slice(0, state.mediaLimit);
  const remaining = filtered.length - visible.length;
  $("#fileCount").textContent = `${filtered.length} fichier${filtered.length === 1 ? "" : "s"}`;
  $("#emptyState").hidden = filtered.length !== 0;
  $("#loadMoreButton").hidden = remaining <= 0;
  $("#loadMoreButton").textContent = `Afficher plus · ${remaining} restant${remaining === 1 ? "" : "s"}`;

  grid.innerHTML = visible.map((file, index) => {
    const isImage = file.type === "image";
    const label = isImage ? "Image" : "Vidéo";
    const similarInfo = state.similar.get(file.url);
    const duplicateBadge = file.duplicate
      ? `<span class="duplicate-badge">${file.duplicate_keep ? "Original" : "Doublon"} · ${file.duplicate_count}</span>`
      : similarInfo ? `<span class="duplicate-badge is-similar">${similarInfo.keep ? "Meilleure" : "Similaire"} · ${similarInfo.count}</span>` : "";
    // Miniatures légères fabriquées par le serveur (Pillow / ffmpeg) : plus de lecteurs vidéo ni de gros fichiers dans la grille.
    const thumb = `./api/thumb?u=${encodeURIComponent(file.url)}&v=${file.size}-${file.mtime}`;
    const useThumb = isImage ? (state.thumbs || {}).image : (state.thumbs || {}).video;
    const preview = useThumb
      ? `<img src="${thumb}" alt="${escapeHtml(file.name)}" loading="${index < 24 ? "eager" : "lazy"}" decoding="async">${isImage ? "" : '<span class="play-overlay">▶</span>'}`
      : isImage
        ? `<img src="${file.url}" alt="${escapeHtml(file.name)}" loading="${index < 24 ? "eager" : "lazy"}" decoding="async">`
        : `<video data-src="${file.url}#t=0.1" muted preload="metadata" playsinline></video><span class="play-overlay">▶</span>`;
    const selected = state.selected.has(file.url);
    return `
      <article class="media-card${selected ? " is-selected" : ""}" data-media-url="${escapeHtml(file.url)}">
        <div class="media-preview" data-preview-url="${escapeHtml(file.url)}" role="button" tabindex="0" aria-pressed="${selected}" aria-label="${state.selectMode ? "Sélectionner" : "Ouvrir"} ${escapeHtml(file.name)}">
          ${preview}
          <span class="media-badge">${label}</span>
          ${duplicateBadge}
          ${selected ? '<span class="media-check" aria-hidden="true">✓</span>' : ""}
        </div>
        <div class="media-info">
          <div class="file-meta"><span class="file-name" title="${escapeHtml(file.name)}">${escapeHtml(file.name)}</span><span class="file-kind">${isImage ? "JPG" : "MP4"}</span></div>
          <a class="download-button" href="${file.url}" download>Télécharger <span>↗</span></a>
        </div>
      </article>
    `;
  }).join("");
  lazyLoadVideos();
  prefetchNext(filtered.slice(visible.length, visible.length + 48));
  renderSelectionTools();
}

// Préparation en arrière-plan du prochain lot (celui d’« Afficher plus ») :
// un fichier à la fois, avec une pause entre chaque, pour ne jamais faire laguer la page.
// Le navigateur garde les données en cache : au clic, les miniatures sont déjà prêtes.
// Pendant la visualisation (ou si l’onglet est caché), tout chargement de fond est mis en pause.
function backgroundPaused() {
  return !$("#lightbox").hidden || document.hidden;
}
let prefetchRun = 0;
function prefetchNext(files) {
  prefetchRun += 1;
  const run = prefetchRun;
  const queue = files.filter((file) => !prefetched.has(file.url));
  const idle = window.requestIdleCallback || ((fn) => window.setTimeout(fn, 300));
  const step = () => {
    if (run !== prefetchRun) return;
    if (backgroundPaused()) { window.setTimeout(step, 1000); return; }
    const file = queue.shift();
    if (!file) return;
    prefetched.add(file.url);
    let finished = false;
    let cleanup = () => {};
    const done = () => {
      if (finished) return;
      finished = true;
      cleanup();
      window.setTimeout(() => idle(step), 500);
    };
    if (file.type === "image") {
      const img = new Image();
      img.decoding = "async";
      cleanup = () => { img.onload = img.onerror = null; };
      img.onload = img.onerror = done;
      img.src = file.url;
    } else {
      const video = document.createElement("video");
      video.muted = true;
      video.preload = "metadata";
      cleanup = () => { video.removeAttribute("src"); video.load(); };
      video.addEventListener("loadeddata", done);
      video.addEventListener("error", done);
      video.src = file.url + "#t=0.1";
    }
    window.setTimeout(done, 8000);
  };
  window.setTimeout(() => idle(step), 4000);
}
const prefetched = new Set();

// Chargement anticipé des miniatures vidéo :
//  1) grande avance (≈ 2 écrans) : une vidéo se charge bien avant d’être visible ;
//  2) en arrière-plan, les vidéos de la page se chargent 2 par 2 pendant que le navigateur est au repos.
// Jamais tout d’un coup : des dizaines de fichiers de plusieurs centaines de Mo saturent réseau, mémoire et connexions.
let videoObserver = null;
let videoQueueRun = 0;
function attachVideo(video) {
  if (!video.dataset.src) return;
  video.src = video.dataset.src;
  video.removeAttribute("data-src");
  if (!video.poster) video.addEventListener("loadeddata", () => captureVideoPoster(video), { once: true });
}

// Garde une petite image de la miniature : quand les lecteurs vidéo sont libérés (visualisateur ouvert),
// la carte garde son image au lieu de devenir noire.
function capturePosterNow(video) {
  try {
    if (video.poster || !video.videoWidth || !video.videoHeight || video.readyState < 2) return;
    const width = 360;
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = Math.max(1, Math.round(width * video.videoHeight / video.videoWidth));
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    video.poster = canvas.toDataURL("image/jpeg", 0.7);
  } catch (error) { /* pas de poster : la carte restera sombre pendant la visualisation */ }
}

function captureVideoPoster(video) {
  const idle = window.requestIdleCallback || ((fn) => window.setTimeout(fn, 300));
  idle(() => capturePosterNow(video));
}

function lazyLoadVideos() {
  // Une vidéo qui a déjà son image de miniature (poster) n'a pas besoin d'être rechargée.
  const videos = [...$("#mediaGrid").querySelectorAll("video[data-src]:not([poster])")];
  if (videoObserver) videoObserver.disconnect();
  videoQueueRun += 1;
  if (!("IntersectionObserver" in window)) { videos.forEach(attachVideo); return; }

  videoObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      videoObserver.unobserve(entry.target);
      attachVideo(entry.target);
    });
  }, { rootMargin: "1600px 0px" });
  videos.forEach((video) => videoObserver.observe(video));

  // Chargement de fond, 2 vidéos à la fois, dans l’ordre d’affichage.
  const run = videoQueueRun;
  const queue = [...videos];
  const idle = window.requestIdleCallback || ((fn) => window.setTimeout(fn, 200));
  const next = () => {
    if (run !== videoQueueRun) return;
    if (backgroundPaused()) { window.setTimeout(next, 1000); return; }
    const video = queue.shift();
    if (!video) return;
    if (!video.isConnected) return next();
    if (!video.dataset.src) return next();
    attachVideo(video);
    const done = () => { video.removeEventListener("loadeddata", done); video.removeEventListener("error", done); idle(next); };
    video.addEventListener("loadeddata", done);
    video.addEventListener("error", done);
    window.setTimeout(done, 6000);
  };
  idle(() => { next(); next(); });
}

function renderSelectionTools() {
  const count = state.selected.size;
  $("#selectionTools").hidden = !state.selectMode;
  $("#deleteSelectedButton").disabled = count === 0;
  $("#selectToggle").textContent = state.selectMode ? "Annuler" : "Sélectionner";
  $("#selectToggle").setAttribute("aria-pressed", String(state.selectMode));
  $("#mediaGrid").classList.toggle("is-selecting", state.selectMode);
  $("#selectionCount").textContent = `${count} sélectionné${count === 1 ? "" : "s"}`;
}

function renderDuplicateAction() {
  const hasDuplicates = state.files.some((file) => file.duplicate);
  $("#cleanupDuplicatesButton").hidden = state.filter !== "duplicate" || !hasDuplicates;
}

function duplicateGroups() {
  const groups = new Map();
  state.files.filter((file) => file.duplicate).forEach((file) => {
    const group = file.duplicate_group || file.url;
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(file);
  });
  // L’original (le plus ancien, choisi par le serveur) passe en premier : c’est lui qu’on garde.
  return [...groups.values()].map((files) => [...files].sort((a, b) => (b.duplicate_keep ? 1 : 0) - (a.duplicate_keep ? 1 : 0) || a.name.localeCompare(b.name, undefined, { numeric: true })));
}

function prepareDuplicateCleanup() {
  const groups = duplicateGroups();
  prepareCleanup(groups, `Un exemplaire sera conservé dans chacun des ${groups.length} groupes. Les autres fichiers seront déplacés dans la corbeille locale de Frame.`, ["doublon", "doublons"]);
}

function prepareSimilarCleanup() {
  const groups = similarGroups();
  prepareCleanup(groups, `Dans chacun des ${groups.length} groupes, le fichier de meilleure qualité (le plus grand) est conservé. Les autres sont sélectionnés : vérifie-les, puis ils seront déplacés dans la corbeille locale de Frame.`, ["fichier similaire", "fichiers similaires"]);
}

function prepareCleanup(groups, description, [singular, plural]) {
  state.selectMode = true;
  state.selected = new Set(groups.flatMap((files) => files.slice(1).map((file) => file.url)));
  renderMedia();
  if (!state.selected.size) return;
  const count = state.selected.size;
  openDeleteDialog(`Supprimer ${count} ${count === 1 ? singular : plural} ?`, description);
}

function mediaFiles() {
  return state.lightboxItems || sortMedia(state.files.filter((file) => file.type === "image" || file.type === "video"));
}

// Liste suivie dans l’aperçu : même filtre et même tri que la grille, et uniquement le type du fichier ouvert (photos avec photos, vidéos avec vidéos).
function lightboxListFor(url) {
  const all = sortMedia(state.files.filter((file) => file.type === "image" || file.type === "video"));
  const opened = all.find((file) => file.url === url);
  if (!opened) return all;
  return all.filter((file) => {
    if (state.filter === "duplicate") return file.duplicate;
    if (state.filter === "similar") return state.similar.has(file.url) && file.type === opened.type;
    return file.type === opened.type;
  });
}

function renderLightbox() {
  const items = mediaFiles();
  if (!items.length) return;
  const file = items[state.previewIndex] || items[0];
  state.previewIndex = items.indexOf(file);
  const isImage = file.type === "image";
  $("#lightboxTitle").textContent = file.name;
  $("#lightboxMeta").textContent = `${isImage ? "Image" : "Vidéo"} · ${formatBytes(file.size)} · ${state.previewIndex + 1} / ${items.length}`;
  $("#lightboxDownload").href = file.url;
  $("#lightboxStage").innerHTML = isImage
    ? `<img src="${escapeHtml(file.url)}" alt="${escapeHtml(file.name)}">`
    : `<video src="${escapeHtml(file.url)}" controls autoplay playsinline></video>`;
  const shownImage = $("#lightboxStage").querySelector("img");
  if (shownImage) shownImage.classList.add("is-zoomable");
  fitLightboxMedia();
  resetZoom();
  preloadNeighbours(items);
}

// Charge d’avance l’image suivante et la précédente : le passage de l’une à l’autre devient instantané.
const preloaded = [];
function preloadNeighbours(items) {
  preloaded.length = 0;
  [1, -1].forEach((step) => {
    const next = items[(state.previewIndex + step + items.length) % items.length];
    if (next && next.type === "image" && items.length > 1) {
      const image = new Image();
      image.decoding = "async";
      image.src = next.url;
      preloaded.push(image);
    }
  });
}

function fitLightboxMedia() {
  const stage = $("#lightboxStage");
  const media = stage.querySelector("img, video");
  if (!media) return;
  const fit = () => {
    const width = media.naturalWidth || media.videoWidth;
    const height = media.naturalHeight || media.videoHeight;
    if (!width || !height) return;
    const scale = Math.min(stage.clientWidth / width, stage.clientHeight / height);
    media.style.width = Math.floor(width * scale) + "px";
    media.style.height = Math.floor(height * scale) + "px";
    media.classList.add("is-fitted");
  };
  media.addEventListener("load", fit);
  media.addEventListener("loadedmetadata", fit);
  fit();
}

window.addEventListener("resize", () => { if (!$("#lightbox").hidden) fitLightboxMedia(); });

// ---------- Zoom des images dans l’aperçu ----------
const zoom = { scale: 1, x: 0, y: 0, pointers: new Map(), pinchStart: null, dragged: false };
const ZOOM_MAX = 8;

function zoomImage() { return $("#lightboxStage").querySelector("img.is-zoomable"); }

function clampZoomPan() {
  const img = zoomImage();
  const stage = $("#lightboxStage");
  if (!img) return;
  const maxX = Math.max(0, (img.offsetWidth * zoom.scale - stage.clientWidth) / 2);
  const maxY = Math.max(0, (img.offsetHeight * zoom.scale - stage.clientHeight) / 2);
  zoom.x = Math.min(maxX, Math.max(-maxX, zoom.x));
  zoom.y = Math.min(maxY, Math.max(-maxY, zoom.y));
}

function applyZoom() {
  const img = zoomImage();
  if (!img) return;
  zoom.scale = Math.min(ZOOM_MAX, Math.max(1, zoom.scale));
  if (zoom.scale === 1) { zoom.x = 0; zoom.y = 0; }
  clampZoomPan();
  img.style.setProperty("--zs", zoom.scale);
  img.style.setProperty("--zx", zoom.x + "px");
  img.style.setProperty("--zy", zoom.y + "px");
  $("#lightboxStage").classList.toggle("is-zoomed", zoom.scale > 1);
  $("#zoomReset").textContent = Math.round(zoom.scale * 100) + "%";
}

function resetZoom() {
  zoom.scale = 1; zoom.x = 0; zoom.y = 0; zoom.pointers.clear(); zoom.pinchStart = null; zoom.dragged = false;
  const hasImage = Boolean(zoomImage());
  $("#zoomControls").hidden = !hasImage;
  if (hasImage) applyZoom();
}

// Zoome autour d’un point (cx, cy) exprimé depuis le centre de la zone.
function zoomAt(newScale, cx, cy) {
  const target = Math.min(ZOOM_MAX, Math.max(1, newScale));
  const ratio = target / zoom.scale;
  zoom.x = cx - (cx - zoom.x) * ratio;
  zoom.y = cy - (cy - zoom.y) * ratio;
  zoom.scale = target;
  applyZoom();
}

function stagePoint(event) {
  const rect = $("#lightboxStage").getBoundingClientRect();
  return { x: event.clientX - rect.left - rect.width / 2, y: event.clientY - rect.top - rect.height / 2 };
}

const zoomStage = $("#lightboxStage");
// Molette n’importe où dans l’aperçu : zoom autour du curseur (ou du centre si le curseur est hors de l’image).
function onLightboxWheel(event) {
  event.preventDefault();
  if (!zoomImage()) return;
  let delta = event.deltaY;
  if (event.deltaMode === 1) delta *= 33;
  else if (event.deltaMode === 2) delta *= 400;
  const rate = event.ctrlKey ? 0.01 : 0.0018;
  const rect = zoomStage.getBoundingClientRect();
  const inside = event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom;
  const point = inside ? stagePoint(event) : { x: 0, y: 0 };
  zoomAt(zoom.scale * Math.exp(-delta * rate), point.x, point.y);
}
$("#lightbox").addEventListener("wheel", onLightboxWheel, { passive: false });

zoomStage.addEventListener("dblclick", (event) => {
  if (!event.target.closest("img.is-zoomable")) return;
  const point = stagePoint(event);
  zoomAt(zoom.scale > 1 ? 1 : 2.5, point.x, point.y);
});

zoomStage.addEventListener("pointerdown", (event) => {
  if (!event.target.closest("img.is-zoomable")) return;
  zoomStage.setPointerCapture(event.pointerId);
  zoom.pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
  if (zoom.pointers.size === 2) {
    const [p1, p2] = [...zoom.pointers.values()];
    zoom.pinchStart = { distance: Math.hypot(p1.x - p2.x, p1.y - p2.y), scale: zoom.scale };
  }
  if (zoom.scale > 1) zoomStage.classList.add("is-dragging");
});

zoomStage.addEventListener("pointermove", (event) => {
  const previous = zoom.pointers.get(event.pointerId);
  if (!previous) return;
  const current = { x: event.clientX, y: event.clientY };
  zoom.pointers.set(event.pointerId, current);
  if (zoom.pointers.size === 2 && zoom.pinchStart) {
    const [p1, p2] = [...zoom.pointers.values()];
    const rect = zoomStage.getBoundingClientRect();
    const cx = (p1.x + p2.x) / 2 - rect.left - rect.width / 2;
    const cy = (p1.y + p2.y) / 2 - rect.top - rect.height / 2;
    zoomAt(zoom.pinchStart.scale * (Math.hypot(p1.x - p2.x, p1.y - p2.y) / zoom.pinchStart.distance), cx, cy);
  } else if (zoom.pointers.size === 1 && zoom.scale > 1) {
    zoom.x += current.x - previous.x;
    zoom.y += current.y - previous.y;
    zoom.dragged = true;
    applyZoom();
  }
});

function endZoomPointer(event) {
  zoom.pointers.delete(event.pointerId);
  if (zoom.pointers.size < 2) zoom.pinchStart = null;
  if (zoom.pointers.size === 0) zoomStage.classList.remove("is-dragging");
}
zoomStage.addEventListener("pointerup", endZoomPointer);
zoomStage.addEventListener("pointercancel", endZoomPointer);

$("#zoomIn").addEventListener("click", () => zoomAt(zoom.scale * 1.5, 0, 0));
$("#zoomOut").addEventListener("click", () => zoomAt(zoom.scale / 1.5, 0, 0));
$("#zoomReset").addEventListener("click", () => zoomAt(1, 0, 0));

document.addEventListener("keydown", (event) => {
  if ($("#lightbox").hidden || !zoomImage()) return;
  if (event.key === "+" || event.key === "=") zoomAt(zoom.scale * 1.5, 0, 0);
  if (event.key === "-") zoomAt(zoom.scale / 1.5, 0, 0);
  if (event.key === "0") zoomAt(1, 0, 0);
});

function openLightbox(url) {
  state.lightboxItems = lightboxListFor(url);
  const index = state.lightboxItems.findIndex((file) => file.url === url);
  if (index < 0) return;
  state.previewIndex = index;
  releaseGridVideos();
  lightboxScrollY = window.scrollY;
  $("#lightbox").hidden = false;
  document.body.classList.add("modal-open");
  renderLightbox();
}

function closeLightbox() {
  state.lightboxItems = null;
  $("#zoomControls").hidden = true;
  $("#lightbox").hidden = true;
  $("#lightboxStage").innerHTML = "";
  document.body.classList.remove("modal-open");
  holdPageScroll();
  if (state.renderPending) { state.renderPending = false; renderMedia(); } else lazyLoadVideos();
}

// À la fermeture, la page de fond garde sa position et ne se met pas à défiler (le geste de fermeture
// ou son élan ne doit pas se transmettre à la page) : le défilement est bloqué un court instant.
let lightboxScrollY = 0;
let scrollHoldTimer = 0;
function holdPageScroll() {
  const root = document.documentElement;
  root.classList.add("scroll-hold");
  window.scrollTo(0, lightboxScrollY);
  window.clearTimeout(scrollHoldTimer);
  scrollHoldTimer = window.setTimeout(() => root.classList.remove("scroll-hold"), 250);
}

// Libère les lecteurs vidéo de la grille pendant la visualisation : des dizaines de décodeurs ouverts
// derrière font ramer la vidéo en cours. Ils sont rechargés à la fermeture.
function releaseGridVideos() {
  videoQueueRun += 1;
  prefetchRun += 1;
  if (videoObserver) videoObserver.disconnect();
  $("#mediaGrid").querySelectorAll("video").forEach((video) => {
    const src = video.getAttribute("src");
    if (!src) return;
    capturePosterNow(video); // miniature gardée avant de libérer le lecteur : pas de carte noire, pas de rechargement à la fermeture
    video.dataset.src = src;
    video.pause();
    video.removeAttribute("src");
    video.load();
  });
}

function moveLightbox(step) {
  const items = mediaFiles();
  if (!items.length) return;
  state.previewIndex = (state.previewIndex + step + items.length) % items.length;
  renderLightbox();
}

// ---- Images similaires (même image réencodée, recompressée ou redimensionnée) ----
// Empreinte visuelle « dHash » 256 bits calculée dans le navigateur (aucune installation), en arrière-plan,
// une image à la fois. Les empreintes sont gardées en mémoire locale : une image n’est analysée qu’une fois.
const SIM_KEY = "frame-dhash-v1";
const SIM_THRESHOLD = 16; // bits différents sur 256 (≈ 6 %)
const SIM_ASPECT = 0.03;  // écart de proportions toléré
const SIM_VIDEO_MAX = 26; // vidéo : écart maximal toléré sur chacune des 3 images
const simCache = (() => { try { return JSON.parse(localStorage.getItem(SIM_KEY) || "{}"); } catch (error) { return {}; } })();
let simScanning = false;
let simSignature = "";
const sleep = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));
const simKey = (file) => `${file.url}|${file.size}|${file.mtime}`;

function saveSimCache() {
  const live = new Set(state.files.filter((file) => file.type === "image" || file.type === "video").map(simKey));
  Object.keys(simCache).forEach((key) => { if (!live.has(key)) delete simCache[key]; });
  try { localStorage.setItem(SIM_KEY, JSON.stringify(simCache)); } catch (error) { /* stockage plein ou bloqué : l’analyse sera refaite */ }
}

// Empreinte 256 bits d’une image ou d’une image de vidéo ; 0 si elle est quasi unie (empreinte peu fiable).
async function hashDrawable(drawable) {
  const canvas = document.createElement("canvas");
  canvas.width = 34;
  canvas.height = 32;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.fillStyle = "#fff";
  context.fillRect(0, 0, 34, 32);
  context.imageSmoothingQuality = "high";
  let source = drawable;
  try { source = await createImageBitmap(drawable, { resizeWidth: 34, resizeHeight: 32, resizeQuality: "high" }); } catch (error) { source = drawable; }
  context.drawImage(source, 0, 0, 34, 32);
  if (source.close) source.close();
  const data = context.getImageData(0, 0, 34, 32).data;
  const gray = new Float32Array(17 * 16);
  for (let y = 0; y < 16; y += 1) {
    for (let x = 0; x < 17; x += 1) {
      let sum = 0;
      for (let dy = 0; dy < 2; dy += 1) for (let dx = 0; dx < 2; dx += 1) {
        const i = ((y * 2 + dy) * 34 + (x * 2 + dx)) * 4;
        sum += data[i] * 0.299 + data[i + 1] * 0.587 + data[i + 2] * 0.114;
      }
      gray[y * 17 + x] = sum / 4;
    }
  }
  const mean = gray.reduce((total, value) => total + value, 0) / gray.length;
  const variance = gray.reduce((total, value) => total + (value - mean) ** 2, 0) / gray.length;
  if (Math.sqrt(variance) < 6) return 0;
  const words = new Array(8).fill(0);
  for (let y = 0; y < 16; y += 1) for (let x = 0; x < 16; x += 1) {
    if (gray[y * 17 + x] < gray[y * 17 + x + 1]) { const bit = y * 16 + x; words[bit >> 5] |= 1 << (bit & 31); }
  }
  return words.map((word) => (word >>> 0).toString(16).padStart(8, "0")).join("");
}

async function hashImage(url) {
  const img = new Image();
  img.decoding = "async";
  img.src = url;
  await img.decode();
  const width = img.naturalWidth;
  const height = img.naturalHeight;
  if (!width || !height) return 0;
  const hash = await hashDrawable(img);
  return hash ? [hash, width, height] : 0;
}

// Vidéo : 3 images prises à 10 %, 50 % et 90 % de la durée. Résultat : [[3 empreintes ou 0], largeur, hauteur, durée].
function waitFor(target, type, timeout = 20000) {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => { target.removeEventListener(type, onEvent); reject(new Error("délai dépassé")); }, timeout);
    const onEvent = () => { window.clearTimeout(timer); target.removeEventListener(type, onEvent); resolve(); };
    target.addEventListener(type, onEvent);
  });
}

async function hashVideo(url) {
  const video = document.createElement("video");
  video.muted = true;
  video.preload = "auto";
  video.playsInline = true;
  try {
    const ready = waitFor(video, "loadedmetadata");
    video.src = url;
    await ready;
    if (!Number.isFinite(video.duration)) {
      // Certains fichiers (webm enregistrés) n’annoncent pas leur durée : un saut à la fin la révèle.
      const known = waitFor(video, "durationchange", 8000).catch(() => {});
      video.currentTime = 1e9;
      await known;
      await sleep(100);
    }
    const duration = video.duration;
    if (!Number.isFinite(duration) || duration <= 0 || !video.videoWidth) return 0;
    const frames = [];
    for (const part of [0.1, 0.5, 0.9]) {
      const seeked = waitFor(video, "seeked");
      video.currentTime = duration * part;
      await seeked;
      await sleep(60);
      frames.push(await hashDrawable(video));
    }
    if (frames.filter(Boolean).length < 2) return 0;
    return [frames, video.videoWidth, video.videoHeight, Math.round(duration * 10) / 10];
  } finally {
    video.removeAttribute("src");
    video.load();
  }
}

function toWords(hex) { return hex.match(/.{8}/g).map((word) => parseInt(word, 16)); }

function hashDistance(a, b) {
  let distance = 0;
  for (let k = 0; k < 8; k += 1) distance += popcount((a[k] ^ b[k]) >>> 0);
  return distance;
}

function areSimilar(a, b) {
  if (a.file.type !== b.file.type) return false;
  const ratioA = a.width / a.height;
  const ratioB = b.width / b.height;
  if (Math.abs(ratioA - ratioB) / ratioA > SIM_ASPECT) return false;
  if (a.file.type === "image") return hashDistance(a.frames[0], b.frames[0]) <= SIM_THRESHOLD;
  if (Math.abs(a.duration - b.duration) > Math.max(1, 0.03 * Math.max(a.duration, b.duration))) return false;
  const distances = [];
  for (let k = 0; k < 3; k += 1) if (a.frames[k] && b.frames[k]) distances.push(hashDistance(a.frames[k], b.frames[k]));
  if (distances.length < 2) return false;
  const mean = distances.reduce((total, value) => total + value, 0) / distances.length;
  return Math.max(...distances) <= SIM_VIDEO_MAX && mean <= SIM_THRESHOLD + 2;
}

function popcount(value) {
  value -= (value >>> 1) & 0x55555555;
  value = (value & 0x33333333) + ((value >>> 2) & 0x33333333);
  return (((value + (value >>> 4)) & 0x0f0f0f0f) * 0x01010101) >>> 24;
}

function rebuildSimilar() {
  const items = [];
  state.files.forEach((file) => {
    if (file.type !== "image" && file.type !== "video") return;
    const entry = Array.isArray(file.sim) ? file.sim : simCache[simKey(file)];
    if (!Array.isArray(entry)) return;
    if (file.type === "image") items.push({ file, width: entry[1], height: entry[2], duration: 0, frames: [toWords(entry[0])] });
    else if (Array.isArray(entry[0])) items.push({ file, width: entry[1], height: entry[2], duration: entry[3], frames: entry[0].map((hex) => (hex ? toWords(hex) : null)) });
  });
  const parent = items.map((_, index) => index);
  const find = (index) => { while (parent[index] !== index) { parent[index] = parent[parent[index]]; index = parent[index]; } return index; };
  for (let i = 0; i < items.length; i += 1) {
    for (let j = i + 1; j < items.length; j += 1) {
      if (areSimilar(items[i], items[j])) parent[find(i)] = find(j);
    }
  }
  const groups = new Map();
  items.forEach((item, index) => { const root = find(index); if (!groups.has(root)) groups.set(root, []); groups.get(root).push(item); });
  const similar = new Map();
  let groupCount = 0;
  groups.forEach((members) => {
    if (members.length < 2) return;
    const exact = members[0].file.duplicate_group;
    if (exact && members.every((member) => member.file.duplicate_group === exact)) return; // déjà couvert par « Doublons »
    members.sort((a, b) => (b.width * b.height - a.width * a.height) || (b.file.size - a.file.size) || a.file.name.localeCompare(b.file.name, undefined, { numeric: true }));
    groupCount += 1;
    members.forEach((member, position) => similar.set(member.file.url, { group: groupCount, count: members.length, keep: position === 0 }));
  });
  const signature = [...similar].map(([url, info]) => `${url}:${info.group}:${info.keep ? 1 : 0}`).join("|");
  const changed = signature !== simSignature;
  simSignature = signature;
  state.similar = similar;
  const filter = $("#similarFilter");
  filter.hidden = similar.size === 0;
  filter.textContent = `Similaires · ${similar.size}`;
  $("#cleanupSimilarButton").hidden = state.filter !== "similar" || similar.size === 0;
  if (state.filter === "similar" && similar.size === 0) {
    state.filter = "all";
    document.querySelectorAll("[data-filter]").forEach((item) => {
      const active = item.dataset.filter === "all";
      item.classList.toggle("is-active", active);
      item.setAttribute("aria-selected", String(active));
    });
  }
  return { changed, groups: groupCount, files: similar.size };
}

function similarGroups() {
  const groups = new Map();
  state.files.filter((file) => state.similar.has(file.url)).forEach((file) => {
    const group = state.similar.get(file.url).group;
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(file);
  });
  return [...groups.values()].map((files) => files.sort((a, b) => (state.similar.get(b.url).keep ? 1 : 0) - (state.similar.get(a.url).keep ? 1 : 0)));
}

function showSimilarSummary(result, progress) {
  const chip = $("#similarSummary");
  chip.hidden = false;
  if (progress) chip.textContent = `Similaires : analyse ${progress}`;
  else chip.textContent = result.files ? `${result.files} fichiers similaires · ${result.groups} groupe${result.groups === 1 ? "" : "s"}` : "Similaires : aucune";
}

async function scanSimilar() {
  if (simScanning) return;
  simScanning = true;
  try {
    // Images d’abord, puis vidéos des plus légères aux plus lourdes.
    const todo = state.files
      .filter((file) => (file.type === "image" || file.type === "video") && !(state.simEngine || {})[file.type] && simCache[simKey(file)] === undefined)
      .sort((a, b) => (a.type === b.type ? a.size - b.size : a.type === "image" ? -1 : 1));
    for (let index = 0; index < todo.length; index += 1) {
      while (!$("#lightbox").hidden) await sleep(1000);
      const file = todo[index];
      try { simCache[simKey(file)] = file.type === "image" ? await hashImage(file.url) : await hashVideo(file.url); } catch (error) { simCache[simKey(file)] = 0; }
      let found = null;
      // Résultats progressifs : badges et filtre se mettent à jour pendant l’analyse, sans attendre la fin.
      if ((index + 1) % 10 === 0) {
        saveSimCache();
        found = rebuildSimilar();
        if (found.changed && !state.selectMode && $("#lightbox").hidden) renderMedia();
      }
      showSimilarSummary(null, `${index + 1}/${todo.length}${state.similar.size ? ` · ${state.similar.size} similaires` : ""}`);
      await sleep(file.type === "video" ? 300 : 150);
    }
    if (todo.length) saveSimCache();
  } finally {
    simScanning = false;
    const result = rebuildSimilar();
    showSimilarSummary(result);
    if (result.changed && !state.selectMode && $("#lightbox").hidden) renderMedia();
  }
}

function matchesFilter(file) {
  if (state.filter === "duplicate") return file.duplicate;
  if (state.filter === "similar") return state.similar.has(file.url);
  return state.filter === "all" || file.type === state.filter;
}

async function loadFiles() {
  try {
    let response = await fetch(`./api/files?t=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error("Réponse réseau invalide");
    const payload = await response.json();
    state.files = (payload.files || [])
      .map((file) => ({
      name: file.name,
      type: file.type || fileType(file.name),
      url: file.url || fileUrl(file.name),
      size: Number(file.size || 0),
      mtime: Number(file.mtime || 0),
      downloaded: Number(file.downloaded || file.mtime || 0),
      duplicate: Boolean(file.duplicate),
      duplicate_group: file.duplicate_group || "",
      duplicate_count: Number(file.duplicate_count || 0),
      duplicate_keep: Boolean(file.duplicate_keep),
      sim: file.sim,
      }));
    state.simEngine = payload.similar_engine || {};
    state.thumbs = payload.thumbs || {};
    const availableUrls = new Set(state.files.map((file) => file.url));
    state.selected = new Set([...state.selected].filter((url) => availableUrls.has(url)));
    const duplicateGroups = payload.duplicates || [];
    const duplicateFiles = state.files.filter((file) => file.duplicate).length;
    $("#duplicateSummary").textContent = duplicateFiles
      ? `${duplicateFiles} fichiers en doublon · ${duplicateGroups.length} groupes`
      : "Aucun doublon";
    const duplicateFilter = $("#duplicateFilter");
    duplicateFilter.hidden = duplicateFiles === 0;
    duplicateFilter.textContent = `Doublons · ${duplicateFiles}`;
    renderDuplicateAction();
    if (state.filter === "duplicate" && duplicateFiles === 0) {
      state.filter = "all";
      document.querySelectorAll("[data-filter]").forEach((item) => {
        const active = item.dataset.filter === "all";
        item.classList.toggle("is-active", active);
        item.setAttribute("aria-selected", String(active));
      });
    }
    const media = state.files.filter((file) => file.type === "image" || file.type === "video");
    const images = media.filter((file) => file.type === "image").length;
    const videos = media.filter((file) => file.type === "video").length;
    $("#heroCopy").textContent = `${media.length} médias disponibles · ${images} images · ${videos} vidéos · fichiers locaux sur ce PC.`;
    $("#updatedAt").textContent = `Mis à jour à ${formatUpdated()}`;
    const similarResult = rebuildSimilar();
    showSimilarSummary(similarResult);
    renderArchives();
    // Après un nettoyage, le serveur reconstruit les ZIP en arrière-plan : on le dit et on actualise jusqu'à la fin.
    window.clearTimeout(loadFiles.archiveTimer);
    if ((state.simEngine || {}).pending > 0) { window.clearTimeout(loadFiles.simTimer); loadFiles.simTimer = window.setTimeout(loadFiles, 5000); }
    if ((payload.archives_updating || []).length) {
      const progress = payload.archives_progress || {};
      const parts = payload.archives_updating.map((name) => {
        const item = progress[name];
        return item && item.total ? `@${name} ${item.done}/${item.total} (${Math.round((item.done / item.total) * 100)} %)` : `@${name} …`;
      });
      $("#archiveCount").textContent = `Mise à jour des archives · ${parts.join(" · ")}`;
      loadFiles.archiveTimer = window.setTimeout(loadFiles, 3000);
    }
    // La grille n'est reconstruite que si quelque chose a changé, et jamais derrière le visualisateur :
    // la refaire recharge toutes les miniatures (flash + ralentissement, surtout pendant une vidéo).
    const mediaSignature = state.files
      .filter((file) => file.type === "image" || file.type === "video")
      .map((file) => `${file.url}|${file.size}|${file.mtime}|${file.duplicate ? file.duplicate_keep ? 2 : 1 : 0}|${state.similar.get(file.url)?.group ?? ""}|${state.similar.get(file.url)?.keep ? 1 : 0}|${state.similar.get(file.url)?.count ?? ""}`)
      .join("\n");
    if (!$("#lightbox").hidden) {
      if (mediaSignature !== state.mediaSignature) { state.renderPending = true; state.mediaSignature = mediaSignature; }
    } else if (mediaSignature !== state.mediaSignature || !$("#mediaGrid").children.length) {
      state.mediaSignature = mediaSignature;
      renderMedia();
    }
    window.setTimeout(scanSimilar, 5000);
  } catch (error) {
    $("#heroCopy").textContent = "La bibliothèque est momentanément indisponible. Vérifie que l’ordinateur est allumé et sur le même Wi‑Fi.";
    console.error("loadFiles", error);
    showToast("Impossible d’actualiser la bibliothèque");
  }
}

function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll("[data-source-mode]").forEach((button) => {
    const active = button.dataset.sourceMode === mode;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-selected", String(active));
  });
  if (mode === "account") {
    $("#inputLabel").textContent = "Lien du compte X";
    $("#accountUrl").placeholder = "https://x.com/nomducompte";
    $("#submitButton").innerHTML = "<span>Récupérer</span><i>↗</i>";
    $("#formHint").textContent = "Tous les médias accessibles du profil seront récupérés, regroupés dans un seul fichier ZIP, quelle que soit sa taille.";
  } else {
    $("#inputLabel").textContent = "Lien du post X";
    $("#accountUrl").placeholder = "https://x.com/nom/status/…";
    $("#submitButton").innerHTML = "<span>Récupérer</span><i>↗</i>";
    $("#formHint").textContent = "Colle le lien d’un post : tu pourras télécharger chaque photo ou vidéo séparément.";
  }
}

async function submitDownload(event) {
  event.preventDefault();
  const input = $("#accountUrl");
  const submit = $("#submitButton");
  const url = input.value.trim();
  if (!url) {
    input.focus();
    return;
  }
  if (!session.connected) { openConnectDialog(); return; }
  setBusy(submit, true);
  try {
    const response = await fetch("./api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, mode: state.mode }),
    });
    const payload = await response.json();
    if (response.status === 401) { await refreshSession(); openConnectDialog(); }
    if (!response.ok) throw new Error(payload.message || "Impossible de lancer le téléchargement.");
    input.value = "";
    $("#clearUrl").hidden = true;
    showToast(payload.position > 1 ? `Ajouté à la file · n°${payload.position}` : "Téléchargement lancé");
    await refreshQueue();
  } catch (error) {
    showToast(error.message, "error");
  } finally {
    setBusy(submit, false);
  }
}

function formatDuration(seconds) {
  const minutes = Math.floor(seconds / 60);
  return minutes + ":" + String(seconds % 60).padStart(2, "0");
}

// ---- File d’attente des téléchargements ----
// Le serveur traite les téléchargements un par un, dans l’ordre. La page affiche la file et se met à jour toutes les secondes
// tant qu’il reste quelque chose à faire ; elle reprend toute seule si on recharge la page.
const queueState = { jobs: [], timer: 0, seen: new Set(), ready: false };

async function refreshQueue() {
  window.clearTimeout(queueState.timer);
  let jobs = [];
  try {
    const response = await fetch(`./api/queue?t=${Date.now()}`, { cache: "no-store" });
    if (response.ok) jobs = (await response.json()).jobs || [];
  } catch (error) {
    queueState.timer = window.setTimeout(refreshQueue, 3000);
    return;
  }
  let finishedNow = 0;
  jobs.forEach((job) => {
    if ((job.state === "done" || job.state === "error") && !queueState.seen.has(job.id)) {
      queueState.seen.add(job.id);
      if (queueState.ready) {
        finishedNow += 1;
        showToast(job.stopped ? `${job.source} : arrêté, ${job.files || 0} média(s) conservé(s)` : job.state === "done" ? `${job.source} : ${job.files || 0} média(s) prêt(s)` : `${job.source} : échec`);
      }
    }
  });
  queueState.ready = true;
  queueState.jobs = jobs;
  renderQueue();
  if (finishedNow) loadFiles();
  if (jobs.some((job) => job.state === "running" || job.state === "queued")) queueState.timer = window.setTimeout(refreshQueue, 1000);
}

// La file ne doit jamais dépasser du bloc d’accueil (elle passerait sous la bibliothèque) : sa hauteur suit l’espace restant.
function fitQueue() {
  const box = $("#queue");
  const hero = $("#downloadCard");
  if (!box || box.hidden || !hero) return;
  const room = hero.getBoundingClientRect().bottom - box.getBoundingClientRect().top - 20;
  box.style.setProperty("--queue-max", Math.max(110, Math.floor(room)) + "px");
}
window.addEventListener("resize", fitQueue);

const CONTROL_ICONS = {
  pause: '<path d="M8 5v14M16 5v14"/>',
  resume: '<path d="M8 5l11 7-11 7z"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
};

function runningControls(job) {
  const button = (action, label) => `<button type="button" class="queue-remove" data-queue-control="${action}" data-queue-id="${escapeHtml(job.id)}" aria-label="${label}" title="${label}"${job.stopping ? " disabled" : ""}><svg viewBox="0 0 24 24" aria-hidden="true">${CONTROL_ICONS[action]}</svg></button>`;
  return `<span class="queue-controls">${job.suspended ? button("resume", "Reprendre") : button("pause", "Mettre en pause")}${button("stop", "Arrêter")}</span>`;
}

function renderQueue() {
  const box = $("#queue");
  const jobs = queueState.jobs;
  box.hidden = jobs.length === 0;
  if (!jobs.length) { box.innerHTML = ""; return; }
  if (box.querySelector("button:active")) return;  // refaire la liste sous le doigt ferait perdre le clic
  const waiting = jobs.filter((job) => job.state === "queued").length;
  const active = jobs.filter((job) => job.state === "running").length;
  const finished = jobs.filter((job) => job.state === "done" || job.state === "error").length;
  const title = active + waiting ? `File d’attente · ${active + waiting}` : "Téléchargements terminés";
  const scrolled = box.querySelector(".queue-list")?.scrollTop || 0;  // la liste est refaite chaque seconde
  const focused = box.contains(document.activeElement) ? document.activeElement.dataset : {};
  box.innerHTML = `
    <div class="queue-head"><span>${title}</span>${finished ? '<button type="button" class="queue-clear" data-queue-clear>Vider</button>' : ""}</div>
    <ul class="queue-list">${jobs.map((job) => {
      const stats = job.state === "running"
        ? `<span class="queue-stats"><b>${Number(job.files || 0)} média${Number(job.files || 0) > 1 ? "s" : ""}</b><b>${escapeHtml(formatBytes(Number(job.bytes || 0)).replace(/^ZIP$/, "0 Ko"))}</b><b>${escapeHtml(formatDuration(Number(job.elapsed || 0)))}</b></span>`
        : job.state === "done" ? `<span class="queue-stats"><b>${Number(job.files || 0)} média${Number(job.files || 0) > 1 ? "s" : ""}</b></span>` : "";
      const note = job.state === "queued" && !job.paused ? `En attente · n°${job.position || 1}`
        : job.stopping ? "Arrêt en cours…" : job.suspended ? "En pause" : job.message || "";
      const action = job.state === "running" ? runningControls(job) : `<button type="button" class="queue-remove" data-queue-remove="${escapeHtml(job.id)}" aria-label="${job.state === "queued" ? "Retirer de la file" : "Masquer"}" title="${job.state === "queued" ? "Retirer de la file" : "Masquer"}">×</button>`;
      return `<li class="queue-item is-${job.state}${job.waiting && !job.suspended ? " is-waiting" : ""}${job.suspended ? " is-suspended" : ""}"><span class="queue-status" aria-hidden="true"></span><div class="queue-main"><b>${escapeHtml(job.source || "Téléchargement")}</b><small>${escapeHtml(note)}</small></div>${stats}${action}</li>`;
    }).join("")}</ul>`;
  fitQueue();
  box.querySelector(".queue-list").scrollTop = scrolled;  // sinon elle remonterait toute seule pendant qu'on la parcourt
  syncSpinners(box);
  // le rendu remplace les boutons : on rend le focus clavier à celui qui l'avait
  if (focused.queueControl) {
    const action = { pause: "resume", resume: "pause", stop: "stop" }[focused.queueControl];
    const same = box.querySelector(`[data-queue-control="${focused.queueControl}"]`) || box.querySelector(`[data-queue-control="${action}"]`);
    same?.focus({ preventScroll: true });
  }
}

// La file est reconstruite à chaque actualisation (chaque seconde) : sans précaution, chaque loader repartirait de zéro
// et saccaderait. On cale toutes les animations sur l'horloge de la page : la rotation reste continue d'un rendu à l'autre.
function syncSpinners(root) {
  if (!root.getAnimations) return;
  try {
    root.getAnimations({ subtree: true }).forEach((animation) => { if (animation.effect && animation.effect.getTiming().iterations === Infinity) animation.startTime = 0; });
  } catch (error) { /* animation non réglable : le loader tourne quand même */ }
}

$("#queue").addEventListener("click", async (event) => {
  const remove = event.target.closest("[data-queue-remove]");
  const clear = event.target.closest("[data-queue-clear]");
  const control = event.target.closest("[data-queue-control]");
  if (!remove && !clear && !control) return;
  const [route, body] = control ? ["./api/queue-control", { id: control.dataset.queueId, action: control.dataset.queueControl }]
    : remove ? ["./api/queue-remove", { id: remove.dataset.queueRemove }] : ["./api/queue-clear", {}];
  try {
    const response = await fetch(route, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) showToast((await response.json()).message || "Action impossible");
  } catch (error) {
    showToast("Action impossible");
  }
  refreshQueue();
});

const DEFAULT_DELETE_TEXT = {
  title: "Supprimer les médias sélectionnés ?",
  description: "Ils seront déplacés dans la corbeille locale de Frame. Rien ne sera supprimé automatiquement.",
};
function archiveFolderFiles(archiveName) {
  const base = archiveName.replace(/\.zip$/i, "").replace(/-\d+$/, "");
  const prefix = "./" + base + "/";
  return state.files.filter((file) => (file.type === "image" || file.type === "video") && decodeURIComponent(file.url).startsWith(prefix));
}

function openDeleteDialog(title, description, archiveName = null, extraFiles = 0) {
  state.pendingArchive = archiveName;
  state.pendingLightbox = null;
  $("#confirmDelete").textContent = archiveName && extraFiles > 0
    ? "Supprimer l’archive et " + extraFiles + " fichier" + (extraFiles === 1 ? "" : "s")
    : "Déplacer vers la corbeille";
  $("#deleteTitle").textContent = title;
  $("#deleteDescription").textContent = description;
  $("#deleteDialog").hidden = false;
}

async function deleteArchive(name, withFiles = true) {
  $("#deleteDialog").hidden = true;
  setBusy($("#confirmDelete"), true);
  try {
    const response = await fetch("./api/delete-archive", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, with_files: withFiles }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.message || "Impossible de supprimer l’archive.");
    await loadFiles();
    showToast(withFiles ? "Archive et fichiers déplacés dans la corbeille" : "Archive déplacée dans la corbeille");
  } catch (error) {
    showToast(error.message);
  } finally {
    state.pendingArchive = null;
    setBusy($("#confirmDelete"), false);
  }
}

async function deleteFromLightbox(url) {
  $("#deleteDialog").hidden = true;
  setBusy($("#confirmDelete"), true);
  try {
    const response = await fetch("./api/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ files: [url] }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.message || "Impossible de supprimer ce fichier.");
    const index = state.previewIndex;
    if (payload.deleted) {
      state.lightboxItems = (state.lightboxItems || []).filter((file) => file.url !== url);
      state.selected.delete(url);
    }
    await loadFiles();
    showToast(payload.busy ? payload.message : "Fichier déplacé dans la corbeille");
    if (!state.lightboxItems.length) { closeLightbox(); return; }
    state.previewIndex = Math.min(index, state.lightboxItems.length - 1);
    renderLightbox();
  } catch (error) {
    showToast(error.message);
  } finally {
    state.pendingLightbox = null;
    setBusy($("#confirmDelete"), false);
  }
}

function confirmDeletion() {
  if (state.pendingLightbox) deleteFromLightbox(state.pendingLightbox);
  else if (state.pendingArchive) deleteArchive(state.pendingArchive, true);
  else deleteSelected();
}

async function deleteSelected() {
  const files = [...state.selected];
  if (!files.length) return;
  $("#deleteDialog").hidden = true;
  setBusy($("#confirmDelete"), true);
  try {
    const response = await fetch("./api/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ files }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.message || "Impossible de déplacer les fichiers.");
    state.selected.clear();
    state.selectMode = false;
    await loadFiles();
    showToast(payload.busy ? payload.message : `${payload.deleted || 0} média(s) déplacé(s) dans la corbeille`);
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy($("#confirmDelete"), false);
  }
}

document.querySelectorAll("[data-source-mode]").forEach((button) => button.addEventListener("click", () => setMode(button.dataset.sourceMode)));
document.querySelectorAll("[data-filter]").forEach((button) => button.addEventListener("click", () => {
  state.filter = button.dataset.filter;
  state.mediaLimit = 48;
  document.querySelectorAll("[data-filter]").forEach((item) => {
    const active = item === button;
    item.classList.toggle("is-active", active);
    item.setAttribute("aria-selected", String(active));
  });
  renderMedia();
}));

$("#mediaGrid").addEventListener("click", (event) => {
  const preview = event.target.closest("[data-preview-url]");
  if (preview) activateMedia(preview.dataset.previewUrl);
});

// Glisser pour sélectionner (souris / stylet, en mode « Sélectionner ») : on appuie sur une miniature et on glisse.
// Toutes les miniatures entre la première et celle sous le curseur prennent l'état inverse de la première
// (la première était non sélectionnée : on sélectionne ; elle l'était : on désélectionne). Reculer annule ce qui dépasse.
// Au doigt, le glissement sert à défiler : on garde le toucher simple.
const dragSelect = { active: false, moved: false, cards: [], base: null, mode: true, from: 0, last: 0, x: 0, y: 0, raf: 0, swallowClick: false };

function dragRange(index) {
  const lo = Math.min(dragSelect.from, index);
  const hi = Math.max(dragSelect.from, index);
  return [lo, hi];
}

function dragApply(index) {
  const [oldLo, oldHi] = dragRange(dragSelect.last);
  const [lo, hi] = dragRange(index);
  dragSelect.last = index;
  const selected = new Set(dragSelect.base);
  for (let i = lo; i <= hi; i += 1) {
    const url = dragSelect.cards[i].dataset.mediaUrl;
    if (dragSelect.mode) selected.add(url); else selected.delete(url);
  }
  state.selected = selected;
  for (let i = Math.min(lo, oldLo); i <= Math.max(hi, oldHi); i += 1) syncCard(dragSelect.cards[i]);
  renderSelectionTools();
}

function dragCardAt(x, y) {
  const card = document.elementFromPoint(x, y)?.closest(".media-card");
  return card ? dragSelect.cards.indexOf(card) : -1;
}

function dragStep() {
  dragSelect.raf = 0;
  if (!dragSelect.active) return;
  const margin = 70;
  const speed = dragSelect.y < margin ? -Math.ceil((margin - dragSelect.y) / 4) : dragSelect.y > window.innerHeight - margin ? Math.ceil((dragSelect.y - (window.innerHeight - margin)) / 4) : 0;
  if (speed) {
    window.scrollBy(0, speed);
    const index = dragCardAt(dragSelect.x, dragSelect.y);
    if (index >= 0 && index !== dragSelect.last) dragApply(index);
    dragSelect.raf = requestAnimationFrame(dragStep);
  }
}

function dragStop(cancel) {
  if (!dragSelect.active) return;
  window.removeEventListener("pointermove", dragMove);
  window.removeEventListener("pointerup", dragUp);
  window.removeEventListener("pointercancel", dragUp);
  window.removeEventListener("keydown", dragKey, true);
  if (dragSelect.raf) cancelAnimationFrame(dragSelect.raf);
  dragSelect.raf = 0;
  dragSelect.active = false;
  if (cancel && dragSelect.moved) {
    state.selected = dragSelect.base;
    dragSelect.cards.forEach(syncCard);
    renderSelectionTools();
  }
  if (dragSelect.moved) {
    dragSelect.swallowClick = true;  // le « clic » qui suit le relâchement ne doit pas rebasculer une miniature
    window.setTimeout(() => { dragSelect.swallowClick = false; }, 0);
  }
  document.body.classList.remove("is-drag-selecting");
}

function dragMove(event) {
  dragSelect.x = event.clientX;
  dragSelect.y = event.clientY;
  const index = dragCardAt(event.clientX, event.clientY);
  if (!dragSelect.moved) {
    if (index < 0 || index === dragSelect.from && Math.hypot(event.clientX - dragSelect.startX, event.clientY - dragSelect.startY) < 8) return;
    dragSelect.moved = true;
    document.body.classList.add("is-drag-selecting");
    window.getSelection()?.removeAllRanges();
    dragApply(dragSelect.from);  // la première miniature prend son nouvel état dès que le glissement commence
  }
  if (index >= 0 && index !== dragSelect.last) dragApply(index);
  if (!dragSelect.raf) dragSelect.raf = requestAnimationFrame(dragStep);
}

function dragUp() { dragStop(false); }
function dragKey(event) { if (event.key === "Escape") { event.stopPropagation(); dragStop(true); } }

$("#mediaGrid").addEventListener("pointerdown", (event) => {
  if (!state.selectMode || event.button !== 0 || event.pointerType === "touch") return;
  const preview = event.target.closest(".media-preview");
  const card = preview?.closest(".media-card");
  if (!card) return;
  dragSelect.cards = [...$("#mediaGrid").querySelectorAll(".media-card")];
  dragSelect.from = dragSelect.last = dragSelect.cards.indexOf(card);
  dragSelect.base = new Set(state.selected);
  dragSelect.mode = !state.selected.has(card.dataset.mediaUrl);
  dragSelect.active = true;
  dragSelect.moved = false;
  dragSelect.startX = event.clientX;
  dragSelect.startY = event.clientY;
  dragSelect.x = event.clientX;
  dragSelect.y = event.clientY;
  window.addEventListener("pointermove", dragMove);
  window.addEventListener("pointerup", dragUp);
  window.addEventListener("pointercancel", dragUp);
  window.addEventListener("keydown", dragKey, true);
});
$("#mediaGrid").addEventListener("click", (event) => {
  if (dragSelect.swallowClick) { event.stopPropagation(); event.preventDefault(); dragSelect.swallowClick = false; }
}, true);
$("#mediaGrid").addEventListener("dragstart", (event) => { if (state.selectMode) event.preventDefault(); });

// Mise à jour « en place » : on ne reconstruit jamais la grille pour une sélection, donc aucun clignotement.
function syncCard(card) {
  const url = card.dataset.mediaUrl;
  const selected = state.selected.has(url);
  const preview = card.querySelector(".media-preview");
  card.classList.toggle("is-selected", selected);
  preview.setAttribute("aria-pressed", String(selected));
  const check = preview.querySelector(".media-check");
  if (selected && !check) {
    const badge = document.createElement("span");
    badge.className = "media-check";
    badge.setAttribute("aria-hidden", "true");
    badge.textContent = "✓";
    preview.appendChild(badge);
  } else if (!selected && check) {
    check.remove();
  }
  const label = preview.getAttribute("aria-label") || "";
  preview.setAttribute("aria-label", label.replace(/^(Sélectionner|Ouvrir)/, state.selectMode ? "Sélectionner" : "Ouvrir"));
}

function syncAllCards() {
  $("#mediaGrid").querySelectorAll(".media-card").forEach(syncCard);
  renderSelectionTools();
}

function activateMedia(url) {
  if (!state.selectMode) return openLightbox(url);
  if (state.selected.has(url)) state.selected.delete(url);
  else state.selected.add(url);
  const card = [...$("#mediaGrid").querySelectorAll(".media-card")].find((item) => item.dataset.mediaUrl === url);
  if (card) syncCard(card);
  renderSelectionTools();
}

function setSelectMode(on) {
  state.selectMode = on;
  if (!on) state.selected.clear();
  syncAllCards();
}
try { const saved = localStorage.getItem("frame-sort"); if (saved && SORTS[saved]) state.sort = saved; } catch (error) { /* stockage indisponible */ }
function renderSortMenu() {
  const selected = document.querySelector("#sortList [data-sort=\"" + state.sort + "\"]");
  $("#sortLabel").textContent = selected ? selected.textContent.trim() : "Trier";
  document.querySelectorAll("#sortList [data-sort]").forEach((item) => item.setAttribute("aria-selected", String(item.dataset.sort === state.sort)));
}
function toggleSortMenu(open) {
  $("#sortList").hidden = !open;
  $("#sortButton").setAttribute("aria-expanded", String(open));
}
function chooseSort(value) {
  state.sort = value;
  state.mediaLimit = 48;
  try { localStorage.setItem("frame-sort", state.sort); } catch (error) { /* stockage indisponible */ }
  renderSortMenu();
  toggleSortMenu(false);
  renderMedia();
}
renderSortMenu();
$("#sortButton").addEventListener("click", () => toggleSortMenu($("#sortList").hidden));
$("#sortList").addEventListener("click", (event) => {
  const item = event.target.closest("[data-sort]");
  if (item) chooseSort(item.dataset.sort);
});
$("#sortList").addEventListener("keydown", (event) => {
  const items = [...document.querySelectorAll("#sortList [data-sort]")];
  const index = items.indexOf(document.activeElement);
  if (event.key === "ArrowDown") { event.preventDefault(); items[(index + 1) % items.length].focus(); }
  if (event.key === "ArrowUp") { event.preventDefault(); items[(index - 1 + items.length) % items.length].focus(); }
  if (event.key === "Enter" || event.key === " ") { event.preventDefault(); if (document.activeElement.dataset.sort) chooseSort(document.activeElement.dataset.sort); }
  if (event.key === "Escape") { toggleSortMenu(false); $("#sortButton").focus(); }
});
document.addEventListener("click", (event) => { if (!event.target.closest("#sortMenu")) toggleSortMenu(false); });
$("#selectToggle").addEventListener("click", () => setSelectMode(!state.selectMode));

$("#mediaGrid").addEventListener("keydown", (event) => {
  if ((event.key === "Enter" || event.key === " ") && event.target.matches("[data-preview-url]")) {
    event.preventDefault();
    activateMedia(event.target.dataset.previewUrl);
  }
});

$("#selectionTools").addEventListener("click", (event) => {
  if (event.target.closest("#deleteSelectedButton")) openDeleteDialog(DEFAULT_DELETE_TEXT.title, DEFAULT_DELETE_TEXT.description);
});
$("#cleanupDuplicatesButton").addEventListener("click", prepareDuplicateCleanup);
$("#cleanupSimilarButton").addEventListener("click", prepareSimilarCleanup);
$("#cancelDelete").addEventListener("click", () => { $("#deleteDialog").hidden = true; state.pendingArchive = null; state.pendingLightbox = null; });
$("#confirmDelete").addEventListener("click", confirmDeletion);
$("#archiveGrid").addEventListener("click", (event) => {
  const button = event.target.closest("[data-archive-delete]");
  if (!button) return;
  const name = button.dataset.archiveDelete;
  const file = state.files.find((item) => item.name === name);
  const info = file ? archiveInfo(file) : { title: name };
  const size = file ? ` (${formatBytes(file.size)})` : "";
  const inside = archiveFolderFiles(name);
  const insideSize = inside.reduce((sum, item) => sum + item.size, 0);
  const detail = inside.length
    ? ` Les ${inside.length} fichier${inside.length === 1 ? "" : "s"} individuel${inside.length === 1 ? "" : "s"} de ce compte (${formatBytes(insideSize)}) seront supprimés avec elle.`
    : "";
  openDeleteDialog("Supprimer cette archive ?", `L’archive ${info.title}${size} sera déplacée dans la corbeille locale de Frame.${detail}`, name, inside.length);
});
// Fermeture : uniquement via le fond sombre autour de la fenêtre, la croix ou Échap.
$("#closeLightbox").addEventListener("click", closeLightbox);
$("#lightboxDelete").addEventListener("click", () => {
  const file = mediaFiles()[state.previewIndex];
  if (!file) return;
  openDeleteDialog("Supprimer ce fichier ?", file.name + " sera déplacé dans la corbeille locale de Frame. Tu pourras le récupérer à la main dans le dossier .trash.");
  state.pendingLightbox = file.url;
  $("#confirmDelete").className = "btn btn-danger-solid";
  $("#confirmDelete").textContent = "Déplacer vers la corbeille";
});
$("[data-lightbox-close]").addEventListener("click", closeLightbox);
$("#previousMedia").addEventListener("click", () => moveLightbox(-1));
$("#nextMedia").addEventListener("click", () => moveLightbox(1));
// Après un clic dans la vidéo (barre de lecture…), le focus clavier reste coincé dans les contrôles natifs
// et Échap n’arrive plus à la page. On rend donc le focus à la fenêtre d’aperçu dès que la souris est relâchée.
function releaseVideoFocus() {
  const panel = $("#lightboxPanel");
  if (!$("#lightbox").hidden && document.activeElement && document.activeElement.tagName === "VIDEO") panel.focus({ preventScroll: true });
}
["pointerup", "click", "mouseup"].forEach((type) => $("#lightboxStage").addEventListener(type, () => window.setTimeout(releaseVideoFocus, 0), true));
$("#lightboxStage").addEventListener("seeked", () => window.setTimeout(releaseVideoFocus, 0), true);
$("#lightboxStage").addEventListener("play", () => window.setTimeout(releaseVideoFocus, 0), true);
$("#lightboxStage").addEventListener("pause", () => window.setTimeout(releaseVideoFocus, 0), true);

// En phase de capture : la vidéo (barre de lecture sélectionnée) ne peut plus avaler la touche Échap.
window.addEventListener("keydown", (event) => {
  if ($("#lightbox").hidden) return;
  if (event.key === "Escape" && !$("#deleteDialog").hidden) {
    event.preventDefault();
    event.stopPropagation();
    $("#deleteDialog").hidden = true;
    state.pendingArchive = null;
    state.pendingLightbox = null;
    return;
  }
  if (event.key === "Escape") {
    if (document.fullscreenElement) return; // Échap quitte d’abord le plein écran natif
    event.preventDefault();
    event.stopPropagation();
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    closeLightbox();
    return;
  }
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    moveLightbox(event.key === "ArrowLeft" ? -1 : 1);
  }
}, true);

$("#loadMoreButton").addEventListener("click", () => { state.mediaLimit += 48; renderMedia(); });
$("#refreshButton").addEventListener("click", async () => {
  const button = $("#refreshButton");
  setBusy(button, true);
  try { await loadFiles(); } finally { setBusy(button, false); }
});
$("#downloadForm").addEventListener("submit", submitDownload);

const urlInput = $("#accountUrl");
const clearUrl = $("#clearUrl");
urlInput.addEventListener("input", () => { clearUrl.hidden = !urlInput.value; });
clearUrl.addEventListener("click", () => { urlInput.value = ""; clearUrl.hidden = true; urlInput.focus(); });

setMode("post");
loadFiles();
refreshQueue();


// La barre du lien prend exactement la largeur de la ligne la plus large du titre.
function fitFormToTitle() {
  const title = document.querySelector(".hero-title");
  const form = $("#downloadForm");
  if (!title || !form) return;
  const range = document.createRange();
  range.selectNodeContents(title);
  const widest = Math.max(...[...range.getClientRects()].map((rect) => rect.width));
  if (widest > 0 && window.innerWidth > 560) form.style.maxWidth = `${Math.ceil(widest)}px`;
  else form.style.maxWidth = "";
}
window.addEventListener("resize", fitFormToTitle);
window.addEventListener("load", fitFormToTitle);
if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitFormToTitle);
fitFormToTitle();

// Échap : ferme d’abord la boîte de suppression, puis annule le mode sélection.
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || !$("#lightbox").hidden || !$("#sortList").hidden) return;
  if (!$("#deleteDialog").hidden) { $("#deleteDialog").hidden = true; state.pendingArchive = null; return; }
  if (state.selectMode) setSelectMode(false);
});

// Menu du header : la pastille suit le lien cliqué, puis la section visible (comme sur ObsidianUI).
(function initHeaderNav() {
  const links = [...document.querySelectorAll(".site-nav a")];
  const setActive = (link) => links.forEach((item) => {
    item.classList.toggle("is-active", item === link);
    if (item === link) item.setAttribute("aria-current", "page"); else item.removeAttribute("aria-current");
  });
  links.forEach((link) => link.addEventListener("click", () => setActive(link)));
  const library = document.querySelector("#library");
  if (!library) return;
  let pending = false;
  window.addEventListener("scroll", () => {
    if (pending) return;
    pending = true;
    window.requestAnimationFrame(() => {
      pending = false;
      const inLibrary = library.getBoundingClientRect().top < window.innerHeight * 0.4;
      const last = links[links.length - 1];
      if (inLibrary) setActive(last);
      else if (last.classList.contains("is-active")) setActive(links[0]);
    });
  }, { passive: true });
})();

// Visualisateur : glisser (doigt) vers la gauche ou le haut = média suivant, vers la droite = précédent,
// vers le bas = quitter. Désactivé quand l’image est zoomée, au pinch, et sur la barre de lecture des vidéos.
(function initLightboxSwipe() {
  const stage = $("#lightboxStage");
  let start = null;
  stage.addEventListener("touchstart", (event) => {
    if (event.touches.length !== 1 || zoom.scale > 1.01) { start = null; return; }
    const touch = event.touches[0];
    const video = stage.querySelector("video");
    if (video) {
      const rect = video.getBoundingClientRect();
      if (touch.clientY > rect.bottom - 72) { start = null; return; } // barre de lecture
    }
    start = { x: touch.clientX, y: touch.clientY, time: Date.now() };
  }, { passive: true });
  stage.addEventListener("touchmove", (event) => { if (event.touches.length > 1) start = null; }, { passive: true });
  stage.addEventListener("touchend", (event) => {
    if (!start || zoom.scale > 1.01) { start = null; return; }
    const touch = event.changedTouches[0];
    const dx = touch.clientX - start.x;
    const dy = touch.clientY - start.y;
    const quick = Date.now() - start.time < 800;
    start = null;
    if (!quick || Math.max(Math.abs(dx), Math.abs(dy)) < 60) return;
    const horizontal = Math.abs(dx) > Math.abs(dy);
    if (!horizontal && dy > 0) { closeLightbox(); return; } // glisser vers le bas : quitter
    moveLightbox((horizontal ? dx < 0 : true) ? 1 : -1);
  }, { passive: true });
  stage.addEventListener("touchcancel", () => { start = null; });

  // Molette sur une vidéo (pas de zoom possible) : passe au média suivant/précédent.
  let lastWheel = 0;
  $("#lightbox").addEventListener("wheel", (event) => {
    if (zoomImage() || !stage.querySelector("video")) return;
    if (Math.abs(event.deltaY) < 30 || Date.now() - lastWheel < 450) return;
    lastWheel = Date.now();
    moveLightbox(event.deltaY > 0 ? 1 : -1);
  }, { passive: true });
})();


// ---- Connexion du compte X (session enregistrée sur ce PC, sans expiration) ---
async function refreshSession() {
  try {
    const response = await fetch(`./api/session?t=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error("session");
    const payload = await response.json();
    session.connected = Boolean(payload.connected);
    session.remoteLocked = Boolean(payload.remote_locked);
  } catch (error) {
    console.error("refreshSession", error);
  }
  renderSession();
}

function renderSession() {
  $("#accountLabel").textContent = session.connected ? "Compte connecté" : "Non connecté";
  $("#accountMenu").classList.toggle("is-off", !session.connected);
  $("#accountOn").hidden = !session.connected;
  $("#accountOff").hidden = session.connected;
  $("#accountLock").hidden = !session.remoteLocked;
  if (renderSession.last !== session.connected) closeAccountMenu();
  renderSession.last = session.connected;
  $("#connectNotice").hidden = session.connected;
  $("#disconnectButton").hidden = !session.connected;
}

function openConnectDialog() {
  $("#connectError").hidden = true;
  $("#connectDialog").hidden = false;
  window.setTimeout(() => $("#authToken").focus(), 30);
}

function closeConnectDialog() {
  $("#connectDialog").hidden = true;
  $("#authToken").value = "";
  $("#ct0Token").value = "";
}

$("#connectMenuButton").addEventListener("click", () => { closeAccountMenu(); openConnectDialog(); });
$("#connectNoticeButton").addEventListener("click", openConnectDialog);
$("#connectCancel").addEventListener("click", closeConnectDialog);
$("#connectForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = $("#connectSubmit");
  setBusy(submit, true);
  $("#connectError").hidden = true;
  try {
    const response = await fetch("./api/connect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ auth_token: $("#authToken").value, ct0: $("#ct0Token").value }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.message || "Connexion impossible.");
    closeConnectDialog();
    showToast("Compte X connecté");
    await refreshSession();
  } catch (error) {
    $("#connectError").textContent = error.message;
    $("#connectError").hidden = false;
  } finally {
    setBusy(submit, false);
  }
});
async function logout() {
  await fetch("./api/disconnect", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  closeConnectDialog();
  showToast("Compte X déconnecté");
  await refreshSession();
  refreshQueue();
}
$("#disconnectButton").addEventListener("click", logout);
$("#logoutButton").addEventListener("click", logout);
$("#lockButton").addEventListener("click", async () => {
  await nativeFetch("./api/lock", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  window.location.replace("./login.html");
});

// Menu du compte : même comportement qu’en version publique (clic extérieur, flèches, Échap).
function visibleAccountItems() {
  return [...document.querySelectorAll("#accountPopover .account-item")].filter((item) => !item.closest("[hidden]"));
}
function closeAccountMenu() {
  if ($("#accountPopover").hidden) return;
  $("#accountPopover").hidden = true;
  $("#accountButton").setAttribute("aria-expanded", "false");
}
$("#accountButton").addEventListener("click", (event) => {
  event.stopPropagation();
  if (!$("#accountPopover").hidden) { closeAccountMenu(); return; }
  $("#accountPopover").hidden = false;
  $("#accountButton").setAttribute("aria-expanded", "true");
  if (event.detail === 0) visibleAccountItems()[0].focus();
});
$("#accountPopover").addEventListener("keydown", (event) => {
  const items = visibleAccountItems();
  const at = items.indexOf(document.activeElement);
  if (event.key === "ArrowDown") { event.preventDefault(); items[(at + 1) % items.length].focus(); }
  else if (event.key === "ArrowUp") { event.preventDefault(); items[(at - 1 + items.length) % items.length].focus(); }
  else if (event.key === "Escape") { closeAccountMenu(); $("#accountButton").focus(); }
});
document.addEventListener("click", (event) => { if (!event.target.closest("#accountMenu")) closeAccountMenu(); });
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !$("#connectDialog").hidden) closeConnectDialog(); });
refreshSession();
