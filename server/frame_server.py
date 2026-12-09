from __future__ import annotations

import json
import hashlib
import hmac
import logging
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse


ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = ROOT / "web"
UI_FILES = {"index.html", "app.js", "styles.css", "icon.svg", "manifest.webmanifest", "login.html", "login.js"}
# Seules ces ressources sont accessibles avant d'avoir saisi le mot de passe.
PUBLIC_PATHS = {"/login.html", "/login.js", "/styles.css", "/icon.svg", "/manifest.webmanifest", "/api/login"}


def default_config_dir() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Frame"
    return Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "frame"


# Réglages (variables d'environnement, toutes facultatives)
DOWNLOAD_ROOT = Path(os.environ.get("FRAME_LIBRARY", str(ROOT / "library"))).resolve()   # médias téléchargés
CONFIG_DIR = Path(os.environ.get("FRAME_CONFIG_DIR", str(default_config_dir())))          # session X + cache
TRASH_ROOT = DOWNLOAD_ROOT / ".trash"
COOKIE_PATH = CONFIG_DIR / "x_cookies.json"
HOST = os.environ.get("FRAME_HOST", "127.0.0.1")   # 0.0.0.0 pour ouvrir Frame depuis un téléphone du même Wi-Fi
PORT = int(os.environ.get("FRAME_PORT", "8765"))

# --- Mot de passe (appareils autres que ce PC, donc le téléphone) ---
PASSWORD: str | None = os.environ.get("FRAME_PASSWORD") or None   # vide + mode téléphone = généré au démarrage
PASSWORD_GENERATED = False
NO_PASSWORD = os.environ.get("FRAME_NO_PASSWORD") == "1"          # désactive la protection (déconseillé)
TRUST_LOCAL = os.environ.get("FRAME_TRUST_LOCAL") != "0"   # ce PC (localhost) n'a jamais besoin du mot de passe (le test désactive ça)
AUTH_COOKIE = "frame_auth"
AUTH_DAYS = 30
MAX_FAILS = 5
auth_tokens: dict[str, float] = {}
login_fails: dict[str, tuple[int, float]] = {}
auth_lock = threading.Lock()
LOCAL_IPS: set[str] = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
PASSWORD_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # sans 0/O/1/I/L : facile à taper sur téléphone


def generate_password() -> str:
    raw = "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def auth_required() -> bool:
    return bool(PASSWORD) and not NO_PASSWORD


def password_matches(candidate: str) -> bool:
    """Comparaison en temps constant. Un mot de passe généré se tape sans tenir compte de la casse ni du tiret."""
    if not PASSWORD:
        return False
    expected, given = PASSWORD, candidate.strip()
    if PASSWORD_GENERATED:
        expected = expected.replace("-", "").upper()
        given = given.replace("-", "").replace(" ", "").upper()
    return hmac.compare_digest(expected.encode(), given.encode())


def token_valid(token: str | None) -> bool:
    if not token:
        return False
    with auth_lock:
        expires = auth_tokens.get(token)
        if expires is None:
            return False
        if expires < time.time():
            auth_tokens.pop(token, None)
            return False
        return True
MEDIA_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".mov", ".webm"}
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
ID_RE = re.compile(r"^\d{5,30}$")
ARCHIVE_RE = re.compile(r"^[A-Za-z0-9_]+-media(?:-\d+)?\.zip$", re.IGNORECASE)

jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()
job_queue: list[str] = []          # identifiants en attente, dans l'ordre d'arrivée
queue_cv = threading.Condition(jobs_lock)
worker_started = False
MAX_QUEUED = 30
ACCOUNT_PAUSE = 10                 # secondes de pause entre deux téléchargements de comptes
last_account_end = 0.0
MAX_FINISHED = 12
download_lock = threading.Lock()
hash_cache: dict[tuple[str, int, int], str] = {}
hash_cache_lock = threading.Lock()

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")


def json_response(handler: SimpleHTTPRequestHandler, payload: dict, status: int = 200, headers: dict | None = None) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    for key, value in (headers or {}).items():
        handler.send_header(key, value)
    handler.end_headers()
    handler.wfile.write(body)


def normalize_source(raw_url: str, mode: str = "auto") -> dict:
    value = raw_url.strip()
    if not value:
        raise ValueError("Colle un lien X pour commencer.")
    if ID_RE.fullmatch(value):
        if mode not in {"auto", "post"}:
            raise ValueError("Un compte nécessite un lien de profil X.")
        return {"kind": "post", "key": value, "label": f"Post {value}", "url": f"https://x.com/i/web/status/{value}"}
    if not re.match(r"^https?://", value, re.IGNORECASE):
        value = "https://" + value

    parsed = urlparse(value)
    host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("mobile.")
    if host not in {"x.com", "twitter.com", "fxtwitter.com", "vxtwitter.com"}:
        raise ValueError("Le lien doit venir de x.com, twitter.com, fxtwitter ou vxtwitter.")

    parts = [part for part in parsed.path.split("/") if part]
    lower_parts = [part.lower() for part in parts]
    status_index = next((index for index, part in enumerate(lower_parts) if part in {"status", "statuses"}), None)
    if status_index is not None and status_index + 1 < len(parts) and ID_RE.fullmatch(parts[status_index + 1]):
        if mode == "account":
            raise ValueError("Ce lien est un post. Passe en mode « Un post ».")
        username = parts[0] if parts[0].lower() not in {"i", "web"} else "post"
        if not USERNAME_RE.fullmatch(username):
            username = "post"
        tweet_id = parts[status_index + 1]
        return {
            "kind": "post",
            "key": tweet_id,
            "label": f"Post de @{username}" if username != "post" else f"Post {tweet_id}",
            "url": f"https://x.com/{username}/status/{tweet_id}" if username != "post" else f"https://x.com/i/web/status/{tweet_id}",
        }

    if mode == "post":
        raise ValueError("Ce lien ressemble à un profil. Passe en mode « Un compte ».")
    if not parts or parts[0].lower() in {"i", "home", "explore", "search", "compose", "settings"}:
        raise ValueError("Ce lien ne correspond pas à un profil X.")
    username = parts[0].lstrip("@").strip()
    if not USERNAME_RE.fullmatch(username):
        raise ValueError("Nom de compte X invalide.")
    return {"kind": "account", "key": username, "label": f"Compte @{username}", "url": f"https://x.com/{username}/media"}


def relative_url(path: Path) -> str:
    relative = path.relative_to(DOWNLOAD_ROOT).as_posix()
    return "./" + quote(relative, safe="/")


HASH_CACHE_PATH = COOKIE_PATH.parent / "hash_cache.json"
hash_cache_dirty = False
SAMPLE = 64 * 1024


def load_hash_cache() -> None:
    try:
        payload = json.loads(HASH_CACHE_PATH.read_text(encoding="utf-8"))
        for key, value in payload.items():
            path, size, mtime = key.rsplit("|", 2)
            hash_cache[(path, int(size), int(mtime))] = value
    except (OSError, ValueError):
        pass


def save_hash_cache(live_paths: set[str]) -> None:
    """Enregistre les empreintes sur disque (sans les fichiers disparus) pour ne pas tout relire au prochain démarrage."""
    global hash_cache_dirty
    with hash_cache_lock:
        if not hash_cache_dirty:
            return
        payload = {f"{p}|{s}|{m}": v for (p, s, m), v in hash_cache.items() if p in live_paths}
        hash_cache_dirty = False
    try:
        HASH_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        HASH_CACHE_PATH.write_text(json.dumps(payload), encoding="utf-8")
    except OSError:
        pass


def sample_digest(path: Path, size: int) -> str:
    """Empreinte rapide : début, milieu et fin du fichier. Écarte vite les fichiers de même taille mais différents."""
    digest = hashlib.sha1(str(size).encode())
    with path.open("rb") as stream:
        for offset in (0, max(0, size // 2 - SAMPLE // 2), max(0, size - SAMPLE)):
            stream.seek(offset)
            digest.update(stream.read(SAMPLE))
    return digest.hexdigest()


def file_digest(path: Path) -> str:
    global hash_cache_dirty
    stat = path.stat()
    cache_key = (str(path), stat.st_size, stat.st_mtime_ns)
    with hash_cache_lock:
        cached = hash_cache.get(cache_key)
    if cached:
        return cached

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    value = digest.hexdigest()
    with hash_cache_lock:
        hash_cache[cache_key] = value
        hash_cache_dirty = True
    return value


def find_duplicates(media_paths: list[Path]) -> tuple[dict[Path, dict], list[dict]]:
    """Doublons = même contenu exact, où qu'ils soient. Trois étapes de plus en plus coûteuses :
    taille identique -> échantillon (début/milieu/fin) -> empreinte complète. Les fichiers vides sont ignorés.
    Dans chaque groupe, l'exemplaire le plus ancien est l'original (celui à garder)."""
    by_size: dict[int, list[tuple[Path, os.stat_result]]] = {}
    for path in media_paths:
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_size > 0:
            by_size.setdefault(stat.st_size, []).append((path, stat))

    duplicate_info: dict[Path, dict] = {}
    groups: list[dict] = []
    for size, candidates in by_size.items():
        if len(candidates) < 2:
            continue
        by_sample: dict[str, list[tuple[Path, os.stat_result]]] = {}
        for item in candidates:
            try:
                by_sample.setdefault(sample_digest(item[0], size), []).append(item)
            except OSError:
                continue
        for sampled in by_sample.values():
            if len(sampled) < 2:
                continue
            by_digest: dict[str, list[tuple[Path, os.stat_result]]] = {}
            for item in sampled:
                try:
                    by_digest.setdefault(file_digest(item[0]), []).append(item)
                except OSError:
                    continue
            for matches in by_digest.values():
                if len(matches) < 2:
                    continue
                matches.sort(key=lambda m: (int(getattr(m[1], "st_birthtime", m[1].st_ctime)), m[0].name.lower(), str(m[0])))
                group_id = f"duplicate-{len(groups) + 1}"
                groups.append({"id": group_id, "count": len(matches)})
                for position, (path, _stat) in enumerate(matches):
                    duplicate_info[path] = {"group": group_id, "count": len(matches), "keep": position == 0}
    save_hash_cache({str(path) for path in media_paths})
    return duplicate_info, groups


def list_files() -> tuple[list[dict], list[dict]]:
    media_paths = []
    other_paths = []
    if not DOWNLOAD_ROOT.exists():
        return [], []

    for path in sorted(DOWNLOAD_ROOT.rglob("*"), key=lambda item: item.name.lower()):
        if not path.is_file():
            continue
        if ".trash" in path.parts:
            continue
        extension = path.suffix.lower()
        if extension in MEDIA_EXTENSIONS:
            kind = "video" if extension in {".mp4", ".mov", ".webm"} else "image"
        elif extension == ".zip" and ARCHIVE_RE.fullmatch(path.name):
            kind = "archive"
        else:
            continue
        if kind in {"image", "video"}:
            media_paths.append(path)
        else:
            other_paths.append(path)

    duplicate_info, duplicate_groups = find_duplicates(media_paths)
    items = []
    for path in [*media_paths, *other_paths]:
        extension = path.suffix.lower()
        kind = "video" if extension in {".mp4", ".mov", ".webm"} else "image"
        if extension == ".zip":
            kind = "archive"
        try:
            stat = path.stat()
        except OSError:
            continue  # supprimé pendant le listage
        item = {
            "name": path.name,
            "type": kind,
            "url": relative_url(path),
            "size": stat.st_size,
            "mtime": int(stat.st_mtime),
            "downloaded": int(getattr(stat, "st_birthtime", stat.st_ctime)),
        }
        if path in duplicate_info:
            item["duplicate"] = True
            item["duplicate_group"] = duplicate_info[path]["group"]
            item["duplicate_count"] = duplicate_info[path]["count"]
            item["duplicate_keep"] = duplicate_info[path]["keep"]
        items.append(item)
    sim_attach([i for i in items if i["type"] in {"image", "video"}], {relative_url(p): p for p in media_paths})
    return items, duplicate_groups


# ---- Empreintes visuelles (images similaires) calculées par le serveur, en arrière-plan ----
# Même principe que dans le navigateur (dHash 256 bits). Pillow est optionnel (images) ; ffmpeg l'est aussi (vidéos).
try:
    from PIL import Image as PILImage
    from PIL import ImageOps as PILImageOps
except ImportError:  # pas de Pillow : le navigateur fait l'analyse lui-même
    PILImage = None
    PILImageOps = None
FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
SIM_CACHE_PATH = COOKIE_PATH.parent / "similar_cache.json"
sim_lock = threading.Lock()
sim_cache: dict[str, object] = {}
sim_loaded = False
sim_running = False
sim_pending = 0


def sim_engine() -> dict:
    return {"image": PILImage is not None, "video": PILImage is not None and bool(FFMPEG and FFPROBE), "pending": sim_pending}


def sim_key(path: Path) -> str:
    stat = path.stat()
    return f"{relative_url(path)}|{stat.st_size}|{int(stat.st_mtime)}"


def dhash_image(image) -> str | int:
    """Empreinte 256 bits d'une image PIL ; 0 si elle est quasi unie."""
    if image.mode in {"RGBA", "LA", "P"}:
        image = image.convert("RGBA")
        base = PILImage.new("RGB", image.size, (255, 255, 255))
        base.paste(image, mask=image.getchannel("A"))
        image = base
    small = image.convert("RGB").resize((34, 32), PILImage.LANCZOS)
    pixels = small.load()
    gray = []
    for y in range(16):
        row = []
        for x in range(17):
            total = 0.0
            for dy in range(2):
                for dx in range(2):
                    r, g, b = pixels[x * 2 + dx, y * 2 + dy]
                    total += r * 0.299 + g * 0.587 + b * 0.114
            row.append(total / 4)
        gray.append(row)
    flat = [value for row in gray for value in row]
    mean = sum(flat) / len(flat)
    if (sum((value - mean) ** 2 for value in flat) / len(flat)) ** 0.5 < 6:
        return 0
    bits = 0
    for y in range(16):
        for x in range(16):
            if gray[y][x] < gray[y][x + 1]:
                bits |= 1 << (y * 16 + x)
    words = [(bits >> (32 * k)) & 0xFFFFFFFF for k in range(8)]
    return "".join(f"{word:08x}" for word in words)


def fingerprint_image(path: Path):
    with PILImage.open(path) as image:
        width, height = image.size
        if not width or not height:
            return 0
        image.draft("RGB", (256, 256))
        digest = dhash_image(image)
    return [digest, width, height] if digest else 0


def fingerprint_video(path: Path):
    import io
    import subprocess
    probe = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                            "-of", "json", str(path)], capture_output=True, timeout=60, check=True)
    info = json.loads(probe.stdout)
    duration = float(info["format"]["duration"])
    stream = info["streams"][0]
    if duration <= 0:
        return 0
    frames = []
    for part in (0.1, 0.5, 0.9):
        out = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{duration * part:.3f}", "-i", str(path), "-frames:v", "1",
                              "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, timeout=120, check=True)
        with PILImage.open(io.BytesIO(out.stdout)) as frame:
            frames.append(dhash_image(frame))
    if sum(1 for frame in frames if frame) < 2:
        return 0
    return [frames, int(stream["width"]), int(stream["height"]), round(duration, 1)]


def sim_load() -> None:
    global sim_loaded
    if sim_loaded:
        return
    sim_loaded = True
    try:
        data = json.loads(SIM_CACHE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            sim_cache.update(data)
    except (OSError, ValueError):
        pass


def sim_save() -> None:
    try:
        SIM_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        temp = SIM_CACHE_PATH.with_suffix(".tmp")
        temp.write_text(json.dumps(sim_cache), encoding="utf-8")
        os.replace(temp, SIM_CACHE_PATH)
    except OSError:
        pass


def sim_worker(todo: list[Path]) -> None:
    global sim_running, sim_pending
    try:
        for index, path in enumerate(todo):
            try:
                is_video = path.suffix.lower() in {".mp4", ".mov", ".webm"}
                key = sim_key(path)
                value = fingerprint_video(path) if is_video else fingerprint_image(path)
            except Exception:  # noqa: BLE001 - fichier illisible : on le marque pour ne pas réessayer en boucle
                try:
                    key, value = sim_key(path), 0
                except OSError:
                    continue
            with sim_lock:
                sim_cache[key] = value
                sim_pending = max(0, len(todo) - index - 1)
            if (index + 1) % 25 == 0:
                sim_save()
            time.sleep(0.02)  # laisse de la place au reste du serveur
    finally:
        with sim_lock:
            sim_pending = 0
            sim_running = False
        sim_save()


def sim_attach(items: list[dict], paths: dict[str, Path]) -> None:
    """Ajoute l'empreinte connue à chaque média et lance l'analyse de ce qui manque."""
    global sim_running, sim_pending
    if PILImage is None:
        return
    engine = sim_engine()
    with sim_lock:
        sim_load()
        todo = []
        sizes: dict[Path, int] = {}
        for item in items:
            path = paths.get(item["url"])
            if path is None or not engine.get(item["type"]):
                continue
            try:
                key = sim_key(path)
                sizes[path] = path.stat().st_size
            except OSError:
                continue
            if key in sim_cache:
                item["sim"] = sim_cache[key]
            else:
                todo.append(path)
        todo.sort(key=lambda p: (p.suffix.lower() in {".mp4", ".mov", ".webm"}, sizes.get(p, 0)))
        if todo and not sim_running:
            sim_running = True
            sim_pending = len(todo)
            threading.Thread(target=sim_worker, args=(todo,), daemon=True).start()
        elif not todo and not sim_running:
            sim_pending = 0


# ---- Miniatures : petites images JPEG fabriquées une fois, au lieu de charger les fichiers originaux dans la grille ----
THUMB_DIR = CONFIG_DIR / "thumbs"
THUMB_SIZE = (480, 600)
thumb_gate = threading.Semaphore(2)  # au plus 2 miniatures fabriquées en même temps


def thumb_engine() -> dict:
    return {"image": PILImage is not None, "video": bool(FFMPEG)}


def resolve_media(raw: str) -> Path | None:
    relative = unquote(urlparse(str(raw)).path).lstrip("/")
    if relative.startswith("./"):
        relative = relative[2:]
    candidate = (DOWNLOAD_ROOT / relative).resolve()
    try:
        candidate.relative_to(DOWNLOAD_ROOT.resolve())
    except ValueError:
        return None
    if candidate.suffix.lower() not in MEDIA_EXTENSIONS or not candidate.is_file():
        return None
    return candidate


THUMB_RETRY_AFTER = 600          # secondes avant de retenter une miniature qui a échoué
THUMB_KEEP_DAYS = 30             # une miniature non demandée depuis ce temps est supprimée au démarrage
thumb_failed: dict[str, float] = {}  # clé de miniature -> instant de l'échec (cache négatif, en mémoire)


def thumb_key(path: Path, stat: os.stat_result) -> str:
    return hashlib.sha1(f"{path}|{stat.st_size}|{int(stat.st_mtime)}".encode("utf-8")).hexdigest()


def prune_thumbnails() -> None:
    """Au démarrage : retire les miniatures orphelines (fichier modifié ou supprimé) non utilisées depuis longtemps."""
    limit = time.time() - THUMB_KEEP_DAYS * 86400
    try:
        for item in THUMB_DIR.glob("*.jpg"):
            try:
                if item.stat().st_mtime < limit:
                    item.unlink()
            except OSError:
                continue
    except OSError:
        pass


def make_thumbnail(path: Path) -> Path | None:
    import subprocess
    try:
        stat = path.stat()
    except OSError:
        return None  # fichier disparu entre-temps
    key = thumb_key(path, stat)
    target = THUMB_DIR / f"{key}.jpg"
    if target.is_file():
        try:
            if time.time() - target.stat().st_mtime > 86400:
                os.utime(target)  # « utilisée récemment » : la sauve du nettoyage
        except OSError:
            pass
        return target
    is_video = path.suffix.lower() in {".mp4", ".mov", ".webm"}
    if is_video and not FFMPEG or not is_video and PILImage is None:
        return None
    failed_at = thumb_failed.get(key)
    if failed_at is not None and time.time() - failed_at < THUMB_RETRY_AFTER:
        return None  # échec récent : inutile de refaire le même travail à chaque affichage
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    temp = THUMB_DIR / f"{key}.{uuid.uuid4().hex[:6]}.tmp.jpg"
    with thumb_gate:
        if target.is_file():
            return target
        try:
            if is_video:
                for seek in ("0.5", "0"):  # un très court clip n'a pas d'image à 0,5 s
                    subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", seek, "-i", str(path), "-frames:v", "1",
                                    "-vf", f"scale={THUMB_SIZE[0]}:-2", "-q:v", "5", str(temp)], capture_output=True, timeout=120)
                    if temp.is_file() and temp.stat().st_size > 0:
                        break
            else:
                with PILImage.open(path) as image:
                    image.draft("RGB", (THUMB_SIZE[0] * 2, THUMB_SIZE[1] * 2))
                    image = PILImageOps.exif_transpose(image)  # une photo de téléphone garde son sens, comme dans le visualisateur
                    if image.mode in {"RGBA", "LA", "P"}:
                        image = image.convert("RGBA")
                        base = PILImage.new("RGB", image.size, (255, 255, 255))
                        base.paste(image, mask=image.getchannel("A"))
                        image = base
                    image = image.convert("RGB")
                    image.thumbnail(THUMB_SIZE, PILImage.LANCZOS)
                    image.save(temp, "JPEG", quality=80)
            if temp.is_file() and temp.stat().st_size > 0:
                os.replace(temp, target)
                thumb_failed.pop(key, None)
                return target
        except Exception:  # noqa: BLE001 - pas de miniature : le navigateur affichera l'original
            logging.exception("Miniature impossible pour %s", path.name)
        finally:
            temp.unlink(missing_ok=True)
        thumb_failed[key] = time.time()
    return None


# ---- Archives : après une suppression, le ZIP du compte est reconstruit avec ce qui reste ----
archive_lock = threading.Lock()
archives_updating: set[str] = set()   # comptes dont le ZIP est en cours de reconstruction
archives_progress: dict[str, dict] = {}  # compte -> {done, total} pendant la reconstruction
archives_dirty: set[str] = set()      # comptes modifiés pendant une reconstruction : on recommence ensuite


def archive_owner(path: Path) -> str | None:
    """Compte (« nom » de « nom-media ») auquel appartient un média, ou None s'il est hors d'un dossier de compte."""
    try:
        parts = path.resolve().relative_to(DOWNLOAD_ROOT.resolve()).parts
    except ValueError:
        return None
    if parts and parts[0].lower().endswith("-media") and USERNAME_RE.fullmatch(parts[0][:-6]):
        return parts[0][:-6]
    return None


def archives_of(owner: str) -> list[Path]:
    found = [DOWNLOAD_ROOT / f"{owner}-media.zip", *sorted(DOWNLOAD_ROOT.glob(f"{owner}-media-*.zip"))]
    return [path for path in found if path.is_file() and ARCHIVE_RE.fullmatch(path.name)]


def rebuild_archive(owner: str) -> None:
    """Reconstruit le ZIP du compte avec les médias restants (écrit à côté puis remplace : jamais de ZIP à moitié écrit).
    Si le compte n'a plus aucun média, le ZIP part à la corbeille avec le reste."""
    existing = archives_of(owner)
    if not existing:
        return  # pas de ZIP pour ce compte : rien à tenir à jour
    folder = DOWNLOAD_ROOT / f"{owner}-media"
    media = sorted((p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in MEDIA_EXTENSIONS), key=lambda p: p.name) if folder.is_dir() else []
    if not media:
        batch = TRASH_ROOT / f"{int(time.time())}-{uuid.uuid4().hex[:8]}"
        batch.mkdir(parents=True, exist_ok=True)
        for old in existing:
            shutil.move(str(old), str(batch / old.name))
        return
    main = DOWNLOAD_ROOT / f"{owner}-media.zip"
    temp = DOWNLOAD_ROOT / f".{owner}-media.zip.tmp"
    try:
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
            archives_progress[owner] = {"done": 0, "total": len(media)}
            for index, path in enumerate(media, 1):
                try:
                    archive.write(path, arcname=path.name)
                except FileNotFoundError:
                    pass  # supprimé pendant la reconstruction : une nouvelle passe suit (archives_dirty)
                archives_progress[owner]["done"] = index
        for attempt in range(6):  # un téléchargement du ZIP en cours peut le verrouiller un instant (Windows)
            try:
                os.replace(temp, main)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(5)
        for old in existing:  # anciennes archives en plusieurs parties : remplacées par le ZIP unique
            if old != main:
                old.unlink(missing_ok=True)
    finally:
        temp.unlink(missing_ok=True)


def archive_worker(owner: str) -> None:
    while True:
        try:
            rebuild_archive(owner)
        except Exception:  # noqa: BLE001 - une archive qui ne se met pas à jour ne doit rien casser d'autre
            logging.exception("Mise à jour de l'archive de %s impossible", owner)
        with archive_lock:
            if owner in archives_dirty:
                archives_dirty.discard(owner)
                continue
            archives_updating.discard(owner)
            archives_progress.pop(owner, None)
            return


def refresh_archives(owners: set[str]) -> None:
    for owner in owners:
        if not archives_of(owner):
            continue
        with archive_lock:
            if owner in archives_updating:
                archives_dirty.add(owner)
                continue
            archives_updating.add(owner)
        threading.Thread(target=archive_worker, args=(owner,), daemon=True).start()



MOVE_WAIT = 5.0  # secondes d'attente au total, pour toute une demande de suppression


def move_file(source: Path, destination: Path, deadline: float | None = None) -> None:
    """Déplace un fichier ; sous Windows, un fichier lu un instant par ailleurs (aperçu, ZIP, analyse) est réessayé
    jusqu'à l'échéance (instant `time.monotonic()`), avec au moins un essai."""
    if deadline is None:
        deadline = time.monotonic() + MOVE_WAIT
    while True:
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            pass
        except FileNotFoundError:
            raise
        except OSError:  # autre disque : copie puis suppression
            try:
                shutil.move(str(source), str(destination))
                return
            except PermissionError:
                pass
        if time.monotonic() >= deadline:
            raise PermissionError(f"{source.name} est utilisé par un autre programme.")
        time.sleep(0.5)


def trash_media(relative_urls: list[str]) -> tuple[int, int]:
    """Déplace des médias dans la corbeille locale. Renvoie (déplacés, laissés en place car utilisés ailleurs)."""
    root = DOWNLOAD_ROOT.resolve()
    trash_batch = TRASH_ROOT / f"{int(time.time())}-{uuid.uuid4().hex[:8]}"
    deadline = time.monotonic() + MOVE_WAIT  # attente partagée : 50 fichiers verrouillés ne bloquent pas 50 fois
    moved = 0
    busy = 0
    touched: set[str] = set()
    for raw_url in relative_urls:
        parsed = urlparse(str(raw_url))
        relative = unquote(parsed.path).lstrip("/")
        if relative.startswith("./"):
            relative = relative[2:]
        candidate = (DOWNLOAD_ROOT / relative).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as error:
            raise ValueError("Fichier hors de la bibliothèque locale.") from error
        if candidate.suffix.lower() not in MEDIA_EXTENSIONS or not candidate.is_file():
            continue
        destination = trash_batch / candidate.relative_to(root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        owner = archive_owner(candidate)
        try:  # la clé de miniature dépend de la taille et de la date : à calculer avant le déplacement
            thumb_path = THUMB_DIR / f"{thumb_key(candidate, candidate.stat())}.jpg"
        except OSError:
            thumb_path = None
        try:
            move_file(candidate, destination, deadline)
        except FileNotFoundError:
            continue  # déjà supprimé
        except PermissionError:
            busy += 1  # toujours utilisé après l'attente : laissé en place, à refaire
            continue
        moved += 1
        if thumb_path is not None:
            thumb_path.unlink(missing_ok=True)
        if owner:
            touched.add(owner)
    if touched:
        refresh_archives(touched)
    if moved == 0 and trash_batch.exists():
        shutil.rmtree(trash_batch, ignore_errors=True)
    if busy and moved == 0:
        raise PermissionError(f"{busy} fichier(s) utilisé(s) par un autre programme : réessaie dans un instant.")
    return moved, busy


def move_media_to_trash(relative_urls: list[str]) -> int:
    return trash_media(relative_urls)[0]


def move_archive_to_trash(name: str, with_files: bool = True) -> tuple[bool, int]:
    """Déplace l'archive (et, si demandé, le dossier de médias du même nom) dans la corbeille locale."""
    if not ARCHIVE_RE.fullmatch(name):
        raise ValueError("Nom d’archive invalide.")
    root = DOWNLOAD_ROOT.resolve()
    candidate = (DOWNLOAD_ROOT / name).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as error:
        raise ValueError("Archive hors de la bibliothèque locale.") from error
    if candidate.parent != root or not candidate.is_file():
        return False, 0
    batch = TRASH_ROOT / f"{int(time.time())}-{uuid.uuid4().hex[:8]}"
    batch.mkdir(parents=True, exist_ok=True)
    shutil.move(str(candidate), str(batch / candidate.name))

    moved_files = 0
    if with_files:
        base = re.sub(r"-\d+$", "", candidate.stem)  # nom-media-3.zip -> nom-media
        folder = (DOWNLOAD_ROOT / base).resolve()
        if folder.parent == root and folder.is_dir() and base.lower().endswith("-media"):
            moved_files = sum(1 for item in folder.rglob("*") if item.is_file() and item.suffix.lower() in MEDIA_EXTENSIONS)
            shutil.move(str(folder), str(batch / folder.name))
    return True, moved_files


def load_cookies() -> dict[str, str]:
    if not COOKIE_PATH.exists():
        raise RuntimeError("La session X locale est absente. Reconnecte-toi sur X depuis l’ordinateur.")
    payload = json.loads(COOKIE_PATH.read_text(encoding="utf-8-sig"))
    cookies = payload.get("result", {}).get("cookies", payload.get("cookies", []))
    result = {}
    for cookie in cookies:
        if str(cookie.get("domain", "")).endswith("x.com") and cookie.get("name") and cookie.get("value"):
            result[cookie["name"]] = cookie["value"]
    if not result.get("auth_token"):
        raise RuntimeError("La session X locale ne contient pas de connexion active.")
    return result


AUTH_TOKEN_RE = re.compile(r"^[0-9a-f]{40}$")
CT0_RE = re.compile(r"^[A-Za-z0-9]{32,256}$")


def is_connected() -> bool:
    try:
        return bool(load_cookies().get("auth_token"))
    except (RuntimeError, OSError, ValueError):
        return False


def save_connection(auth_token: str, ct0: str) -> None:
    """Enregistre la session X sur ce PC (elle reste jusqu'à la déconnexion). Les autres cookies déjà présents sont conservés."""
    if not AUTH_TOKEN_RE.fullmatch(auth_token):
        raise ValueError("auth_token invalide : 40 caractères hexadécimaux attendus.")
    if not CT0_RE.fullmatch(ct0):
        raise ValueError("ct0 invalide : copie bien la valeur complète du cookie.")
    cookies = []
    try:
        payload = json.loads(COOKIE_PATH.read_text(encoding="utf-8-sig"))
        cookies = payload.get("result", {}).get("cookies", payload.get("cookies", []))
    except (OSError, ValueError):
        pass
    cookies = [c for c in cookies if c.get("name") not in {"auth_token", "ct0"}]
    cookies += [{"domain": ".x.com", "name": "auth_token", "value": auth_token}, {"domain": ".x.com", "name": "ct0", "value": ct0}]
    COOKIE_PATH.parent.mkdir(parents=True, exist_ok=True)
    COOKIE_PATH.write_text(json.dumps({"cookies": cookies}), encoding="utf-8")


def clear_connection() -> None:
    try:
        COOKIE_PATH.unlink()
    except FileNotFoundError:
        pass


def create_archives(username: str, target: Path, media_files: list[Path]) -> list[Path]:
    """Un téléchargement = un seul ZIP, quelle que soit la taille (ZIP64 géré automatiquement)."""
    if not media_files:
        return []
    for old_archive in [*DOWNLOAD_ROOT.glob(f"{username}-media-*.zip"), DOWNLOAD_ROOT / f"{username}-media.zip"]:
        if old_archive.is_file():
            old_archive.unlink()

    archive_path = DOWNLOAD_ROOT / f"{username}-media.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for path in sorted(media_files, key=lambda item: item.name):
            archive.write(path, arcname=path.name)
    return [archive_path]


def public_job(job: dict) -> dict:
    return {key: value for key, value in job.items() if not key.startswith("_")}


def queue_snapshot() -> list[dict]:
    """File d'attente pour la page : en cours, puis en attente (dans l'ordre), puis terminés (récents d'abord)."""
    with jobs_lock:
        running = [public_job(j) for j in jobs.values() if j.get("state") == "running"]
        queued = []
        for position, job_id in enumerate(job_queue, start=1):
            job = jobs.get(job_id)
            if job and job.get("state") == "queued":
                queued.append({**public_job(job), "position": position})
        finished = sorted((j for j in jobs.values() if j.get("state") in {"done", "error"}), key=lambda j: j.get("_finished", 0), reverse=True)
        return [*running, *queued, *[public_job(j) for j in finished]]


def prune_finished() -> None:
    finished = sorted((j for j in jobs.values() if j.get("state") in {"done", "error"}), key=lambda j: j.get("_finished", 0), reverse=True)
    for old in finished[MAX_FINISHED:]:
        jobs.pop(old["id"], None)


def enqueue_download(source: dict) -> dict:
    """Ajoute un téléchargement à la file ; lève ValueError si c'est un doublon ou si la file est pleine."""
    global worker_started
    with queue_cv:
        for job in jobs.values():
            if job.get("state") in {"queued", "running"} and job.get("_source", {}).get("url") == source["url"]:
                raise ValueError("Ce lien est déjà dans la file d'attente.")
        if len(job_queue) >= MAX_QUEUED:
            raise ValueError(f"La file est pleine ({MAX_QUEUED} téléchargements en attente).")
        job_id = uuid.uuid4().hex[:12]
        busy = any(job.get("state") == "running" for job in jobs.values()) or bool(job_queue)
        jobs[job_id] = {
            "id": job_id,
            "state": "queued",
            "kind": source["kind"],
            "source": source["label"],
            "message": "En attente…" if busy else "Préparation du téléchargement…",
            "_source": source,
        }
        job_queue.append(job_id)
        position = len(job_queue)
        if not worker_started:
            worker_started = True
            threading.Thread(target=queue_worker, daemon=True).start()
        queue_cv.notify()
        return {"id": job_id, "state": "queued", "kind": source["kind"], "source": source["label"], "position": position}


def queue_worker() -> None:
    global last_account_end
    while True:
        with queue_cv:
            while not job_queue:
                queue_cv.wait()
            job_id = job_queue[0]
            job = jobs.get(job_id)
            if not job or job.get("state") != "queued":
                job_queue.pop(0)
                continue
            remaining = 0.0
            if job.get("kind") == "account" and last_account_end:
                remaining = ACCOUNT_PAUSE - (time.time() - last_account_end)
            if remaining > 0:
                # Pause entre deux comptes : espace les requêtes vers X. Le lien reste dans la file (on peut le retirer).
                job["paused"] = True
                job["message"] = f"Pause de {ACCOUNT_PAUSE} s entre deux comptes · reprise dans {min(ACCOUNT_PAUSE, int(remaining) + 1)} s"
            else:
                job_queue.pop(0)
                job["state"] = "running"
                job["paused"] = False
                job["message"] = "Préparation du téléchargement…"
                source = job["_source"]
                controls[job_id] = DownloadControl()  # créé ici : les boutons répondent dès que l'état est « running »
        if remaining > 0:
            time.sleep(min(1.0, remaining))
            continue
        try:
            run_download(job_id, source)
        finally:
            with jobs_lock:
                controls.pop(job_id, None)
                if source.get("kind") == "account":
                    last_account_end = time.time()
                if job_id in jobs:
                    jobs[job_id]["_finished"] = time.time()
                prune_finished()


class DownloadStopped(BaseException):
    """Arrêt demandé par l'utilisateur. Hérite de BaseException pour que gallery-dl ne l'avale pas comme une simple erreur."""


class DownloadControl:
    """Pause / arrêt du téléchargement en cours : gallery-dl passe régulièrement par checkpoint()."""

    def __init__(self) -> None:
        self.stopped = threading.Event()
        self.resumed = threading.Event()
        self.resumed.set()
        self.paused_since = 0.0
        self.paused_total = 0.0

    def pause(self) -> None:
        if self.resumed.is_set():
            self.paused_since = time.time()
            self.resumed.clear()

    def resume(self) -> None:
        if not self.resumed.is_set():
            self.paused_total += time.time() - self.paused_since
            self.resumed.set()

    def stop(self) -> None:
        self.stopped.set()
        self.resume()  # un téléchargement en pause doit se réveiller pour s'arrêter

    def paused_seconds(self) -> float:
        current = 0.0 if self.resumed.is_set() else time.time() - self.paused_since
        return self.paused_total + current

    def checkpoint(self) -> None:
        self.resumed.wait()
        if self.stopped.is_set():
            raise DownloadStopped

    def sleep(self, seconds: float) -> None:
        """Attente (limite de X…) que l'arrêt interrompt tout de suite."""
        until = time.time() + seconds
        while True:
            self.checkpoint()
            remaining = until - time.time()
            if remaining <= 0:
                return
            self.stopped.wait(min(0.5, remaining))


controls: dict[str, DownloadControl] = {}
active = threading.local()  # contrôle du téléchargement exécuté par ce fil


class _InterruptibleTime:
    """Remplace le module time vu par les extracteurs : leurs attentes deviennent interruptibles."""

    def __getattr__(self, name: str):
        return getattr(time, name)

    def sleep(self, seconds: float) -> None:
        control = getattr(active, "control", None)
        if control:
            control.sleep(seconds)
        else:
            time.sleep(seconds)


def controllable_job():
    """DownloadJob qui vérifie pause/arrêt avant chaque média, pendant chaque transfert et pendant les attentes."""
    from gallery_dl import job
    from gallery_dl.downloader import http
    from gallery_dl.extractor import common

    if not isinstance(common.time, _InterruptibleTime):
        common.time = _InterruptibleTime()
        def controlled(receive):
            def wrapper(self, fp, content, bytes_total, bytes_start):
                control = getattr(active, "control", None)

                def chunks():
                    for chunk in content:
                        if control:
                            control.checkpoint()
                        yield chunk

                return receive(self, fp, chunks(), bytes_total, bytes_start)

            return wrapper

        # gallery-dl choisit l'une ou l'autre selon sa configuration (affichage de la progression, débit limité)
        for name in ("receive", "_receive_rate"):
            setattr(http.HttpDownloader, name, controlled(getattr(http.HttpDownloader, name)))

    class ControllableJob(job.DownloadJob):
        def handle_url(self, url, kwdict):
            control = getattr(active, "control", None)
            if control:
                control.checkpoint()
            return super().handle_url(url, kwdict)

    return ControllableJob


def control_job(job_id: str, action: str) -> bool:
    """« pause », « resume » ou « stop » sur le téléchargement en cours. False s'il n'est plus en cours."""
    with jobs_lock:
        job = jobs.get(job_id)
        control = controls.get(job_id)
        if not job or job.get("state") != "running" or not control or control.stopped.is_set():
            return False
        getattr(control, action)()
        job["suspended"] = action == "pause"
        job["stopping"] = action == "stop"
        return True


def remove_job(job_id: str) -> str:
    """Retire un téléchargement en attente ou terminé. Un téléchargement en cours s'arrête avec control_job."""
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            return "missing"
        if job.get("state") == "running":
            return "running"
        if job_id in job_queue:
            job_queue.remove(job_id)
        jobs.pop(job_id, None)
        return "removed"


def clear_finished() -> int:
    with jobs_lock:
        ids = [job_id for job_id, job in jobs.items() if job.get("state") in {"done", "error"}]
        for job_id in ids:
            jobs.pop(job_id, None)
        return len(ids)


def update_job(job_id: str, **values) -> None:
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id].update(values)


def scan_stats(target: Path) -> tuple[int, int]:
    count = 0
    size = 0
    for path in target.rglob("*"):
        if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS:
            count += 1
            size += path.stat().st_size
    return count, size


class RateLimitHandler(logging.Handler):
    """Écoute gallery-dl : quand X impose une limite de débit, l'outil attend puis reprend tout seul.
    On le dit à l'utilisateur au lieu de laisser croire que le téléchargement est bloqué."""

    def __init__(self, job_id: str) -> None:
        super().__init__(logging.INFO)
        self.job_id = job_id

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if not str(record.msg).startswith("Waiting for") or not record.args or len(record.args) < 2:
                return
            duration, clock = str(record.args[0]), str(record.args[1])
            duration = duration.replace(" seconds", " s").replace(" minutes", " min")
            hours, minutes, seconds = (int(part) for part in clock.split(":"))
            now = time.time()
            local = time.localtime(now)
            until = time.mktime(local[:3] + (hours, minutes, seconds, 0, 0, local.tm_isdst))
            if until < now:
                until += 86400
            update_job(
                self.job_id,
                waiting=True,
                wait_until=until,
                message=f"Limite de X atteinte · reprise automatique dans {duration} (vers {hours:02d}:{minutes:02d})",
            )
        except Exception:  # noqa: BLE001 - un message d'information ne doit jamais interrompre le téléchargement
            pass


def refresh_wait(job_id: str) -> bool:
    """Quand l'attente est finie, le message reprend son texte normal. Renvoie True si une attente est en cours."""
    with jobs_lock:
        job = jobs.get(job_id)
        if not job or not job.get("waiting"):
            return False
        if time.time() < job.get("wait_until", 0):
            return True
        job["waiting"] = False
        job["message"] = "Récupération des médias…"
        return False


def track_stats(job_id: str, target: Path, stop: threading.Event, control: DownloadControl) -> None:
    started = time.time()
    while not stop.is_set():
        count, size = scan_stats(target)
        update_job(job_id, files=count, bytes=size, elapsed=int(time.time() - started - control.paused_seconds()))
        refresh_wait(job_id)
        stop.wait(1.0)


# Nom des médias : « <id du post>_<n°>_@<auteur>_<AAAA-MM-JJ>.ext ». L'identifiant reste en tête : le tri « plus récents »
# et la détection de doublons le lisent. La date au format ISO se classe dans l'ordre alphabétique.
MEDIA_FILENAME = "{tweet_id}_{num}_@{author[name]}_{date:%Y-%m-%d}.{extension}"
LEGACY_NAME_RE = re.compile(r"^(\d{15,30})_(\d+)\.([A-Za-z0-9]+)$")
TWITTER_EPOCH_MS = 1288834974657


def snowflake_date(tweet_id: int) -> str:
    return datetime.fromtimestamp(((tweet_id >> 22) + TWITTER_EPOCH_MS) / 1000, tz=timezone.utc).strftime("%Y-%m-%d")


def adopt_legacy_names(folder: Path, owner: str) -> int:
    """Renomme « <id>_<n>.ext » (ancien format) au nouveau format, d'après l'identifiant du post (la date y est encodée).
    Sans cela, gallery-dl ne reconnaîtrait pas ces fichiers et les retélécharge tous. Un fichier déjà au nouveau nom reste intact."""
    renamed = 0
    for path in folder.iterdir() if folder.is_dir() else []:
        match = LEGACY_NAME_RE.match(path.name)
        if not match or not path.is_file() or path.suffix.lower() not in MEDIA_EXTENSIONS:
            continue
        tweet_id, number, extension = match.groups()
        target = path.with_name(f"{tweet_id}_{number}_@{owner}_{snowflake_date(int(tweet_id))}.{extension}")
        if target.exists():
            continue
        try:
            path.rename(target)
            renamed += 1
        except OSError:
            continue  # fichier utilisé : il sera simplement retéléchargé
    return renamed


def run_download(job_id: str, source: dict) -> None:
    kind = source["kind"]
    key = source["key"]
    target = DOWNLOAD_ROOT / f"{key}-media" if kind == "account" else DOWNLOAD_ROOT / "posts" / key

    control = controls.get(job_id) or DownloadControl()
    active.control = control
    stopped = False
    try:
        with download_lock:
            cookies = load_cookies()
            target.mkdir(parents=True, exist_ok=True)
            if kind == "account":
                adopt_legacy_names(target, key)
            from gallery_dl import config

            config.clear()
            config.set(("extractor", "twitter"), "cookies", cookies)
            config.set(("extractor", "twitter"), "cookies-update", False)
            config.set(("extractor", "twitter"), "directory", ())
            config.set(("extractor", "twitter"), "filename", MEDIA_FILENAME)
            config.set(("extractor", "twitter"), "retweets", True)
            config.set(("extractor", "twitter"), "quoted", False)
            config.set(("extractor", "twitter"), "size", "orig")
            config.set(("extractor", "twitter"), "videos", True)
            config.set(("extractor", "twitter"), "unique", True)
            config.setg("base-directory", str(target))
            config.set(("output",), "mode", "null")

            verb = "du compte" if kind == "account" else "du post"
            update_job(job_id, message=f"Récupération des médias {verb}…")
            stop_stats = threading.Event()
            threading.Thread(target=track_stats, args=(job_id, target, stop_stats, control), daemon=True).start()
            rate_handler = RateLimitHandler(job_id)
            twitter_log = logging.getLogger("twitter")
            previous_log = (twitter_log.level, twitter_log.propagate)
            twitter_log.setLevel(logging.INFO)
            twitter_log.propagate = False
            twitter_log.addHandler(rate_handler)
            try:
                control.checkpoint()
                status = controllable_job()(source["url"]).run()
            except DownloadStopped:
                status, stopped = 0, True  # ce qui est déjà téléchargé est conservé et archivé
            finally:
                stop_stats.set()
                twitter_log.removeHandler(rate_handler)
                twitter_log.setLevel(previous_log[0])
                twitter_log.propagate = previous_log[1]
            media_files = [path for path in target.rglob("*") if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS]
            if not media_files and not stopped:
                raise RuntimeError("Aucun média accessible pour ce lien.")

            archives = create_archives(key, target, media_files) if kind == "account" and media_files else []
            warning = status not in (None, 0)
            message = f"{len(media_files)} média(s) prêt(s)."
            if warning:
                message += " Certains médias ne sont plus accessibles chez X."
            if stopped:
                message = f"Arrêté · {len(media_files)} média(s) conservé(s)."
            update_job(
                job_id,
                state="done",
                message=message,
                files=len(media_files),
                bytes=sum(path.stat().st_size for path in media_files),
                archives=len(archives),
                kind=kind,
                source=source["label"],
                stopped=stopped,
                suspended=False,
                stopping=False,
                waiting=False,
            )
    except Exception as error:  # noqa: BLE001 - surfaced in the local app status
        update_job(job_id, state="error", message=str(error), kind=kind, source=source.get("label", ""), suspended=False, stopping=False, waiting=False)
    finally:
        active.control = None


class FrameHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        """L'interface vient de web/, les médias de la bibliothèque : les deux dossiers restent séparés."""
        name = unquote(urlparse(path).path).lstrip("/")
        if name == "":
            name = "index.html"
        if name in UI_FILES:
            return str(WEB_ROOT / name)
        return super().translate_path(path)

    # ---------- mot de passe ----------
    def is_local(self) -> bool:
        return TRUST_LOCAL and self.client_address[0] in LOCAL_IPS

    def auth_cookie(self) -> str | None:
        match = re.search(r"(?:^|;[ ]*)%s=([A-Za-z0-9_-]+)" % AUTH_COOKIE, self.headers.get("Cookie", ""))
        return match.group(1) if match else None

    def gate(self) -> bool:
        """True = la requête peut continuer. Sinon la réponse (page de connexion ou 401) est déjà envoyée."""
        if not auth_required() or self.is_local() or token_valid(self.auth_cookie()):
            return True
        path = urlparse(self.path).path
        if path in PUBLIC_PATHS:
            return True
        if path.startswith("/api/") or self.command == "POST":
            json_response(self, {"message": "Mot de passe requis.", "auth_required": True}, 401)
        else:
            self.send_response(302)
            self.send_header("Location", "/login.html")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
        return False

    def handle_login(self) -> None:
        ip = self.client_address[0]
        now = time.time()
        with auth_lock:
            fails, locked_until = login_fails.get(ip, (0, 0.0))
        if locked_until > now:
            json_response(self, {"message": f"Trop d'essais. Réessaie dans {int(locked_until - now) + 1} s."}, 429)
            return
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 1024)
            candidate = str(json.loads(self.rfile.read(length).decode("utf-8")).get("password", ""))
        except (ValueError, UnicodeDecodeError):
            json_response(self, {"message": "Requête invalide."}, 400)
            return
        if password_matches(candidate):
            token = secrets.token_urlsafe(32)
            with auth_lock:
                login_fails.pop(ip, None)
                auth_tokens[token] = now + AUTH_DAYS * 86400
                for old, expires in list(auth_tokens.items()):
                    if expires < now:
                        auth_tokens.pop(old, None)
            cookie = f"{AUTH_COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={AUTH_DAYS * 86400}"
            json_response(self, {"ok": True}, 200, {"Set-Cookie": cookie})
            return
        fails += 1
        locked = now + min(900, 30 * 2 ** (fails - MAX_FAILS)) if fails >= MAX_FAILS else 0.0
        with auth_lock:
            login_fails[ip] = (fails, locked)
        time.sleep(0.4)  # ralentit les essais en rafale
        left = max(0, MAX_FAILS - fails)
        message = "Mot de passe incorrect." if left else "Trop d'essais. Patiente un peu avant de réessayer."
        json_response(self, {"message": message, "left": left}, 401)

    def handle_lock(self) -> None:
        token = self.auth_cookie()
        with auth_lock:
            auth_tokens.pop(token or "", None)
        json_response(self, {"ok": True}, 200, {"Set-Cookie": f"{AUTH_COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})

    def do_HEAD(self) -> None:  # noqa: N802 - stdlib handler API
        if self.gate():
            super().do_HEAD()

    def list_directory(self, path):
        self.send_error(404, "Not found")  # pas de liste des dossiers de la bibliothèque
        return None

    def send_head(self):
        """Serve local media with HTTP byte ranges so video seeking works."""
        self._range_remaining = None
        request_path = urlparse(self.path).path
        candidate = Path(self.translate_path(request_path))
        if not candidate.is_file() or candidate.suffix.lower() not in MEDIA_EXTENSIONS:
            return super().send_head()

        stat = candidate.stat()
        size = stat.st_size
        etag = f'"{stat.st_size:x}-{stat.st_mtime_ns:x}"'
        if self.headers.get("If-None-Match") == etag and not self.headers.get("Range"):
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "public, max-age=604800")
            self.end_headers()
            return None
        start = 0
        end = size - 1
        range_header = self.headers.get("Range", "")
        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return None
            requested_start, requested_end = match.groups()
            if requested_start:
                start = int(requested_start)
                if requested_end:
                    end = min(int(requested_end), size - 1)
            elif requested_end:
                suffix_length = int(requested_end)
                start = max(0, size - suffix_length)
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return None

        length = end - start + 1
        self.send_response(206 if range_header else 200)
        self.send_header("Content-Type", self.guess_type(str(candidate)))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "public, max-age=604800")
        self.send_header("Content-Length", str(length))
        if range_header:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Last-Modified", self.date_time_string(candidate.stat().st_mtime))
        self.end_headers()
        stream = candidate.open("rb")
        stream.seek(start)
        self._range_remaining = length
        return stream

    def copyfile(self, source, outputfile):
        remaining = self._range_remaining
        if remaining is None:
            return super().copyfile(source, outputfile)
        while remaining:
            chunk = source.read(min(64 * 1024, remaining))
            if not chunk:
                break
            outputfile.write(chunk)
            remaining -= len(chunk)

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        if not self.gate():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/api/files":
            files, duplicates = list_files()
            with archive_lock:
                updating = sorted(archives_updating)
            json_response(self, {"files": files, "duplicates": duplicates, "archives_updating": updating, "archives_progress": {k: dict(v) for k, v in archives_progress.items()}, "similar_engine": sim_engine(), "thumbs": thumb_engine()})
            return
        if parsed.path == "/api/thumb":
            media = resolve_media(parse_qs(parsed.query).get("u", [""])[0])
            try:
                thumb = make_thumbnail(media) if media else None
                body = thumb.read_bytes() if thumb else None
            except OSError:  # fichier disparu ou miniature retirée pendant la lecture
                body = None
            if body is None:
                json_response(self, {"message": "Pas de miniature."}, 404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "private, max-age=31536000, immutable")
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/status":
            job_id = parse_qs(parsed.query).get("id", [""])[0]
            with jobs_lock:
                payload = jobs.get(job_id)
            if payload is None:
                json_response(self, {"message": "Job introuvable."}, 404)
            else:
                json_response(self, public_job(payload))
            return
        if parsed.path == "/api/queue":
            json_response(self, {"jobs": queue_snapshot()})
            return
        if parsed.path == "/api/session":
            json_response(self, {"connected": is_connected(), "remote_locked": auth_required() and not self.is_local()})
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
        if not self.gate():
            return
        route = urlparse(self.path).path
        if route == "/api/login":
            self.handle_login()
            return
        if route == "/api/lock":
            self.handle_lock()
            return
        if route not in {"/api/download", "/api/delete", "/api/delete-archive", "/api/queue-remove", "/api/queue-clear", "/api/queue-control", "/api/connect", "/api/disconnect"}:
            json_response(self, {"message": "Route inconnue."}, 404)
            return

        try:
            length = min(int(self.headers.get("Content-Length", "0")), 16_384)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if route == "/api/connect":
                save_connection(str(payload.get("auth_token", "")).strip(), str(payload.get("ct0", "")).strip())
                json_response(self, {"connected": True})
                return
            if route == "/api/disconnect":
                clear_connection()
                json_response(self, {"connected": False})
                return
            if route == "/api/queue-remove":
                result = remove_job(str(payload.get("id", "")))
                if result == "running":
                    json_response(self, {"message": "Ce téléchargement est en cours : utilise le bouton Arrêter."}, 409)
                else:
                    json_response(self, {"removed": result == "removed"})
                return
            if route == "/api/queue-control":
                action = str(payload.get("action", ""))
                if action not in {"pause", "resume", "stop"}:
                    raise ValueError("Action inconnue.")
                if control_job(str(payload.get("id", "")), action):
                    json_response(self, {"ok": True})
                else:
                    json_response(self, {"message": "Ce téléchargement n'est plus en cours."}, 409)
                return
            if route == "/api/queue-clear":
                json_response(self, {"removed": clear_finished()})
                return
            if route == "/api/delete-archive":
                name = str(payload.get("name", ""))
                with_files = bool(payload.get("with_files", True))
                found, moved_files = move_archive_to_trash(name, with_files)
                if not found:
                    raise ValueError("Archive introuvable.")
                extra = f" et {moved_files} fichier(s)" if with_files else ""
                json_response(self, {"deleted": 1, "files": moved_files, "message": f"{name}{extra} déplacé(s) dans la corbeille locale."})
                return
            if route == "/api/delete":
                files = payload.get("files", [])
                if not isinstance(files, list) or not files:
                    raise ValueError("Sélectionne au moins un média.")
                deleted, busy = trash_media([str(item) for item in files])
                message = f"{deleted} média(s) déplacé(s) dans la corbeille locale."
                if busy:
                    message += f" {busy} fichier(s) utilisé(s) par un autre programme sont restés en place : réessaie dans un instant."
                json_response(self, {"deleted": deleted, "busy": busy, "message": message})
                return
            source = normalize_source(str(payload.get("url", "")), str(payload.get("mode", "auto")))
            if not is_connected():
                json_response(self, {"message": "Connecte ton compte X avant de télécharger."}, 401)
                return
        except (ValueError, json.JSONDecodeError) as error:
            json_response(self, {"message": str(error)}, 400)
            return
        except PermissionError as error:  # fichier utilisé par un autre programme (Windows)
            json_response(self, {"message": str(error) or "Fichier utilisé par un autre programme : réessaie."}, 409)
            return

        try:
            result = enqueue_download(source)
        except ValueError as error:
            json_response(self, {"message": str(error)}, 409)
            return
        json_response(self, result, 202)

    def log_message(self, format: str, *args) -> None:
        logging.info("%s - %s", self.address_string(), format % args)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def handle_error(self, request, client_address) -> None:
        """Le navigateur coupe souvent une vidéo en cours d'envoi (défilement, fermeture) : ce n'est pas une erreur."""
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def lan_addresses() -> list[str]:
    """Adresses du PC sur le réseau local, la plus probable (Wi-Fi/Ethernet maison, 192.168.x.x) en premier.
    Un VPN peut en ajouter d'autres (10.x.x.x) : on les liste toutes plutôt que d'en deviner une."""
    found: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))  # n'envoie rien : sert à connaître l'interface par défaut
            found.add(probe.getsockname()[0])
    except OSError:
        pass

    def private(ip: str) -> bool:
        a, b = (int(part) for part in ip.split(".")[:2])
        return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)

    ordered = sorted((ip for ip in found if private(ip)), key=lambda ip: (not ip.startswith("192.168."), ip))
    return ordered


def parse_args(argv: list[str]) -> None:
    """--phone : ouvre Frame au réseau local pour l'utiliser depuis un téléphone. --port N : change le port."""
    global HOST, PORT, PASSWORD, NO_PASSWORD
    args = list(argv)
    while args:
        arg = args.pop(0)
        if arg in ("--phone", "--lan"):
            HOST = "0.0.0.0"
        elif arg == "--password" and args:
            PASSWORD = args.pop(0)
        elif arg == "--no-password":
            NO_PASSWORD = True
        elif arg == "--port" and args:
            PORT = int(args.pop(0))
        elif arg in ("-h", "--help"):
            print("Usage : python server/frame_server.py [--phone] [--password MOT_DE_PASSE | --no-password] [--port N]\n"
                  "  --phone               accessible depuis un téléphone du même Wi-Fi (sinon : cet ordinateur seulement)\n"
                  "  --password MDP        mot de passe demandé aux autres appareils (généré si absent, ou via FRAME_PASSWORD)\n"
                  "  --no-password         pas de mot de passe (déconseillé)\n"
                  "  --port N              port d'écoute (8765 par défaut)")
            raise SystemExit(0)
        else:
            raise SystemExit(f"Option inconnue : {arg} (voir --help)")


# --- Terminal : même direction artistique que le site (sombre, gris/blanc, un seul accent vert) ---
def _rgb(r: int, g: int, b: int) -> str:
    return f"38;2;{r};{g};{b}"


FG, MUTED, FAINT, LINE = _rgb(250, 250, 250), _rgb(161, 161, 161), _rgb(118, 118, 118), _rgb(58, 58, 58)
GREEN, AMBER = _rgb(34, 197, 94), _rgb(245, 158, 11)
CARD_WIDTH = 52


def make_painter():
    """Couleurs ANSI quand la sortie est un terminal (désactivées si NO_COLOR est défini ou si la sortie est redirigée)."""
    use = sys.stdout.isatty() and "NO_COLOR" not in os.environ
    if use and os.name == "nt":
        os.system("")  # active les séquences ANSI de la console Windows

    def paint(code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if use else text

    return paint, use


def _row(paint, left: list, right: list | None = None, width: int = CARD_WIDTH) -> str:
    """Une ligne de la carte : texte à gauche, texte à droite, bordures arrondies."""
    right = right or []
    used = sum(len(t) for _, t in left) + sum(len(t) for _, t in right)
    gap = " " * max(1, width - used)
    body = "".join(paint(c, t) for c, t in left) + gap + "".join(paint(c, t) for c, t in right)
    return "   " + paint(LINE, "│") + body + paint(LINE, "│")


def _short(path: str, limit: int = 36) -> str:
    return path if len(path) <= limit else "…" + path[-(limit - 1):]


def print_banner(phone_addresses: list[str] | None, password: str | None = None, library: str = "", online: bool = True) -> None:
    paint, color = make_painter()
    bold = lambda c: "1;" + c  # noqa: E731
    if color:
        print("\033]0;Frame\a", end="")  # titre de la fenêtre
    width = CARD_WIDTH
    print()
    print("   " + paint(LINE, "╭" + "─" * width + "╮"))
    print(_row(paint, [(bold(FG), "  ╭↓╮  Frame")], [(GREEN, "●"), (FAINT, " EN LIGNE  ")] if online else None))
    print(_row(paint, [(bold(FG), "  ╰─╯  "), (MUTED, "Garde tout. Télécharge mieux.")]))
    print("   " + paint(LINE, "╰" + "─" * width + "╯"))
    print()

    def line(label: str, value: str, value_code: str = FG, note: str = "") -> None:
        text = "   " + paint(FAINT, f"{label:<14}") + paint(value_code, value)
        print(text + (("  " + paint(FAINT, note)) if note else ""))

    line("ORDINATEUR", f"http://localhost:{PORT}", bold(FG))
    if phone_addresses is not None:
        for index, ip in enumerate(phone_addresses or ["<adresse-du-pc>"]):
            line("TÉLÉPHONE" if index == 0 else "", f"http://{ip}:{PORT}", bold(GREEN))
        if password:
            line("MOT DE PASSE", password, bold(AMBER), "demandé au téléphone")
        else:
            line("ATTENTION", "aucun mot de passe", bold(AMBER))
    line("BIBLIOTHÈQUE", _short(library or str(DOWNLOAD_ROOT)), MUTED)
    print()
    print("   " + paint(LINE, "─" * (width + 2)))
    if phone_addresses is None:
        print("   " + paint(FAINT, "Téléphone ? Relance avec --phone, ou start.bat puis T."))
    elif password:
        print("   " + paint(FAINT, "Téléphone : même Wi-Fi que ce PC."))
        print("   " + paint(FAINT, "Ce PC n'a pas besoin du mot de passe."))
    else:
        print("   " + paint(AMBER, "Toute personne de ce réseau peut voir ta"))
        print("   " + paint(AMBER, "bibliothèque et utiliser ta session X."))
    print("   " + paint(FAINT, "Ctrl+C ou fermer cette fenêtre pour arrêter Frame."))
    print(flush=True)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # accents et symboles, quelle que soit la console
        except (AttributeError, OSError):
            pass
    parse_args(sys.argv[1:])
    global PASSWORD, PASSWORD_GENERATED
    if HOST == "0.0.0.0" and not NO_PASSWORD and not PASSWORD:
        PASSWORD, PASSWORD_GENERATED = generate_password(), True   # protégé par défaut dès qu'on ouvre au réseau
    threading.Thread(target=prune_thumbnails, daemon=True).start()
    LOCAL_IPS.update(lan_addresses())  # ouvrir Frame par l'adresse du réseau depuis ce PC reste « local »
    DOWNLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    load_hash_cache()
    handler = lambda *args, **kwargs: FrameHandler(*args, directory=str(DOWNLOAD_ROOT), **kwargs)
    server = ReusableThreadingHTTPServer((HOST, PORT), handler)
    print_banner(lan_addresses() if HOST == "0.0.0.0" else None, PASSWORD if auth_required() else None)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n   Frame arrêté. À bientôt !\n")


if __name__ == "__main__":
    main()
