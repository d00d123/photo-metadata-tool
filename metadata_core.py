"""
metadata_core.py

Core metadata read/write/spoof logic for the Photo Metadata Tool.

This module has NO GUI dependencies (no tkinter import). It can be
imported and tested headlessly — in CI, in scripts, or from a future
CLI — without a display.

The main application (photo_metadata_tool.py) imports everything it
needs from here and adds only presentation logic on top.
"""

import json
import random
import hashlib
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import piexif
from PIL import Image

# ── Optional dependency detection ─────────────────────────────────────────────

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIC_OK = True
except ImportError:
    HEIC_OK = False

try:
    import pypdf
    PDF_OK = True
except ImportError:
    PDF_OK = False

try:
    import mutagen
    MUTAGEN_OK = True
except ImportError:
    MUTAGEN_OK = False


# ── Supported file types ────────────────────────────────────────────────────────

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp"}
if HEIC_OK:
    IMAGE_EXTS |= {".heic", ".heif"}

PDF_EXTS   = {".pdf"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv"}
ALL_EXTS   = IMAGE_EXTS | PDF_EXTS | VIDEO_EXTS


# ── Persistent storage locations ──────────────────────────────────────────────

BACKUP_DIR   = Path.home() / ".pmtool_backups"
RECENT_FILE  = Path.home() / ".pmtool_recent.json"
PRESETS_FILE = Path.home() / ".pmtool_presets.json"
BACKUP_DIR.mkdir(exist_ok=True)

MAX_RECENT = 10


# ── Fake data pools (for spoofing) ────────────────────────────────────────────

FAKE_DEVICES = [
    ("Apple", "iPhone 15 Pro"), ("Apple", "iPhone 13"),
    ("Samsung", "Galaxy S23 Ultra"), ("Google", "Pixel 8 Pro"),
    ("Canon", "EOS R5"), ("Nikon", "Z 6III"),
    ("Sony", "Alpha a7 IV"), ("Fujifilm", "X-T5"),
    ("OnePlus", "12 Pro"), ("Leica", "Q3"),
]

FAKE_LENSES = [
    ("Canon", "RF 50mm F1.8 STM"), ("Nikon", "NIKKOR Z 35mm f/1.8 S"),
    ("Sony", "FE 85mm F1.4 GM"), ("Sigma", "35mm F1.4 DG DN Art"),
    ("Tamron", "28-75mm F/2.8 Di III VXD G2"),
    ("Apple", "iPhone Camera 6.86mm"), ("Leica", "Summilux-Q 28mm f/1.7 ASPH"),
]

FAKE_SOFTWARE = [
    "Adobe Lightroom 13.0", "Adobe Photoshop 25.1",
    "GIMP 2.10.36", "Snapseed 2.21", "Capture One 23", "darktable 4.4",
]

FAKE_LOCATIONS = {
    "Paris, France":           ( 48.8584,   2.2945),
    "New York, USA":           ( 40.7128,  -74.0060),
    "Tokyo, Japan":            ( 35.6762,  139.6503),
    "Sydney, Australia":       (-33.8688,  151.2093),
    "London, UK":              ( 51.5074,   -0.1278),
    "Dubai, UAE":              ( 25.2048,   55.2708),
    "Singapore":               (  1.3521,  103.8198),
    "Toronto, Canada":         ( 43.6510,  -79.3470),
    "Berlin, Germany":         ( 52.5200,   13.4050),
    "Cape Town, South Africa": (-33.9249,   18.4241),
    "Mumbai, India":           ( 19.0760,   72.8777),
    "Rio de Janeiro, Brazil":  (-22.9068,  -43.1729),
}


# ── EXIF tag display names ────────────────────────────────────────────────────

TAG_NAMES = {
    piexif.ImageIFD.Make:             "Camera Make",
    piexif.ImageIFD.Model:            "Camera Model",
    piexif.ImageIFD.Software:         "Software",
    piexif.ImageIFD.DateTime:         "Date Modified",
    piexif.ImageIFD.Artist:           "Artist",
    piexif.ImageIFD.Copyright:        "Copyright",
    piexif.ImageIFD.ImageDescription: "Description",
    piexif.ExifIFD.DateTimeOriginal:  "Date Original",
    piexif.ExifIFD.DateTimeDigitized: "Date Digitized",
    piexif.ExifIFD.ExposureTime:      "Exposure Time",
    piexif.ExifIFD.FNumber:           "F-Number",
    piexif.ExifIFD.ISOSpeedRatings:   "ISO Speed",
    piexif.ExifIFD.FocalLength:       "Focal Length",
    piexif.ExifIFD.Flash:             "Flash",
    piexif.ExifIFD.ColorSpace:        "Colour Space",
    piexif.ExifIFD.LensModel:         "Lens Model",
    piexif.ExifIFD.LensMake:          "Lens Make",
    piexif.GPSIFD.GPSLatitude:        "GPS Latitude",
    piexif.GPSIFD.GPSLongitude:       "GPS Longitude",
    piexif.GPSIFD.GPSAltitude:        "GPS Altitude",
    piexif.GPSIFD.GPSDateStamp:       "GPS Date",
}

# Which fields are high/medium privacy risk (used for UI colour coding)
HIGH_RISK_FIELDS = {"GPS Latitude", "GPS Longitude", "GPS Altitude", "GPS Date"}
MEDIUM_RISK_FIELDS = {
    "Camera Make", "Camera Model", "Date Original",
    "Date Modified", "Date Digitized", "Artist", "Copyright",
}


# ── GPS coordinate conversion ─────────────────────────────────────────────────

def rational(v):
    """Convert a float to a piexif rational (numerator, 10000)."""
    d = 10000
    return (int(v * d), d)


def dd_to_dms(dd):
    """Convert decimal degrees to piexif degrees/minutes/seconds rationals."""
    dd = abs(dd)
    d = int(dd)
    m = int((dd - d) * 60)
    s = ((dd - d) * 60 - m) * 60
    return (rational(d), rational(m), rational(s))


def dms_to_dd(dms, ref):
    """Convert piexif DMS rationals back to signed decimal degrees."""
    def r(t):
        return t[0] / t[1] if t[1] else 0
    dd = r(dms[0]) + r(dms[1]) / 60 + r(dms[2]) / 3600
    return -dd if ref in ("S", "W") else dd


def fmt_rational(r):
    """Human-readable display of a piexif rational (e.g. exposure time)."""
    if r[1] == 0:
        return "N/A"
    v = r[0] / r[1]
    return f"1/{round(1/v)}" if v < 1 else f"{v:.3f}".rstrip("0").rstrip(".")


def fmt_gps(coords, ref):
    """Human-readable DMS + decimal display of a GPS coordinate."""
    dd = dms_to_dd(coords, ref)
    deg = int(abs(dd))
    mn = (abs(dd) - deg) * 60
    sec = (mn - int(mn)) * 60
    return f"{deg}\u00b0 {int(mn)}' {sec:.1f}\" {ref}  ({dd:.6f}\u00b0)"


# ── EXIF read ──────────────────────────────────────────────────────────────────

def load_exif(path):
    """Load EXIF data from an image. Returns {} on failure (no EXIF, etc.)."""
    try:
        return piexif.load(str(path))
    except Exception:
        return {}


def exif_to_rows(exif_data):
    """Flatten an EXIF dict into a list of (label, display_value) rows."""
    rows = []
    for ifd_key in ("0th", "Exif", "GPS"):
        ifd = exif_data.get(ifd_key, {})
        for tag, raw in ifd.items():
            name = TAG_NAMES.get(tag)
            if not name:
                continue
            if ifd_key == "GPS":
                if tag == piexif.GPSIFD.GPSLatitude:
                    ref = ifd.get(piexif.GPSIFD.GPSLatitudeRef, b"N").decode()
                    rows.append((name, fmt_gps(raw, ref)))
                    continue
                if tag == piexif.GPSIFD.GPSLongitude:
                    ref = ifd.get(piexif.GPSIFD.GPSLongitudeRef, b"E").decode()
                    rows.append((name, fmt_gps(raw, ref)))
                    continue
                if tag in (piexif.GPSIFD.GPSLatitudeRef,
                           piexif.GPSIFD.GPSLongitudeRef):
                    continue
            if isinstance(raw, tuple) and len(raw) == 2 and all(isinstance(x, int) for x in raw):
                display = fmt_rational(raw)
            elif isinstance(raw, bytes):
                display = raw.decode("utf-8", errors="ignore").strip("\x00")
            else:
                display = str(raw)
            if display:
                rows.append((name, display))
    return rows


def get_risks(exif_data):
    """
    Return a list of (label, severity, lat_or_None, lon_or_None) tuples
    describing privacy-relevant fields found in exif_data.
    severity is 'high' (GPS) or 'medium' (device/timestamp/identity).
    """
    risks = []
    gps = exif_data.get("GPS", {})
    if gps.get(piexif.GPSIFD.GPSLatitude):
        lat = dms_to_dd(gps[piexif.GPSIFD.GPSLatitude],
                        gps.get(piexif.GPSIFD.GPSLatitudeRef, b"N").decode())
        lon = dms_to_dd(gps[piexif.GPSIFD.GPSLongitude],
                        gps.get(piexif.GPSIFD.GPSLongitudeRef, b"E").decode())
        risks.append((f"GPS: {lat:.4f}, {lon:.4f}", "high", lat, lon))
    ifd0 = exif_data.get("0th", {})
    if ifd0.get(piexif.ImageIFD.Make):
        make  = ifd0[piexif.ImageIFD.Make].decode(errors="ignore")
        model = ifd0.get(piexif.ImageIFD.Model, b"").decode(errors="ignore")
        risks.append((f"Device: {make} {model}", "medium", None, None))
    exif = exif_data.get("Exif", {})
    if exif.get(piexif.ExifIFD.DateTimeOriginal):
        ts = exif[piexif.ExifIFD.DateTimeOriginal].decode(errors="ignore")
        risks.append((f"Timestamp: {ts}", "medium", None, None))
    if ifd0.get(piexif.ImageIFD.Artist):
        risks.append((f"Artist: {ifd0[piexif.ImageIFD.Artist].decode(errors='ignore')}",
                      "medium", None, None))
    if ifd0.get(piexif.ImageIFD.Copyright):
        risks.append((f"Copyright: {ifd0[piexif.ImageIFD.Copyright].decode(errors='ignore')}",
                      "medium", None, None))
    return risks


# ── EXIF write (spoof) ────────────────────────────────────────────────────────

def build_exif(make, model, fake_dt, software,
               lens_make=None, lens_model=None,
               artist="", copyright_="", description="",
               lat=None, lon=None, add_gps=True):
    """
    Build a complete piexif-compatible EXIF byte string from the given
    fields. Used by both 'scramble' (random params) and 'custom spoof'
    (user-chosen params).

    Sensor pixel dimensions are always randomised from a pool of real
    camera resolutions, to avoid fingerprinting the original device.
    """
    ts = fake_dt.strftime("%Y:%m:%d %H:%M:%S").encode()

    zeroth = {
        piexif.ImageIFD.Make:             make.encode(),
        piexif.ImageIFD.Model:            model.encode(),
        piexif.ImageIFD.Software:         software.encode(),
        piexif.ImageIFD.DateTime:         ts,
        piexif.ImageIFD.ImageDescription: description.encode(),
        piexif.ImageIFD.Artist:           artist.encode(),
        piexif.ImageIFD.Copyright:        copyright_.encode(),
    }
    exif_ifd = {
        piexif.ExifIFD.DateTimeOriginal:  ts,
        piexif.ExifIFD.DateTimeDigitized: ts,
        piexif.ExifIFD.ExposureTime:      (1, random.choice([30, 60, 125, 250, 500, 1000])),
        piexif.ExifIFD.FNumber:           (random.choice([18, 20, 28, 40, 56]), 10),
        piexif.ExifIFD.ISOSpeedRatings:   random.choice([100, 200, 400, 800, 1600]),
        piexif.ExifIFD.FocalLength:       (random.choice([24, 28, 35, 50, 85]) * 10, 10),
        piexif.ExifIFD.Flash: 0,
        piexif.ExifIFD.ColorSpace: 1,
    }
    if lens_make:
        exif_ifd[piexif.ExifIFD.LensMake] = lens_make.encode()
    if lens_model:
        exif_ifd[piexif.ExifIFD.LensModel] = lens_model.encode()

    # Spoof sensor pixel dimensions to avoid fingerprinting the original camera
    fake_w = random.choice([4032, 4096, 4256, 4608, 6000, 6240])
    fake_h = random.choice([3024, 3072, 2848, 3456, 4000, 4160])
    exif_ifd[piexif.ExifIFD.PixelXDimension] = fake_w
    exif_ifd[piexif.ExifIFD.PixelYDimension] = fake_h

    gps_ifd = {}
    if add_gps and lat is not None and lon is not None:
        gps_ifd = {
            piexif.GPSIFD.GPSLatitudeRef:  b"N" if lat >= 0 else b"S",
            piexif.GPSIFD.GPSLatitude:     dd_to_dms(lat),
            piexif.GPSIFD.GPSLongitudeRef: b"E" if lon >= 0 else b"W",
            piexif.GPSIFD.GPSLongitude:    dd_to_dms(lon),
            piexif.GPSIFD.GPSAltitude:     rational(random.uniform(0, 400)),
            piexif.GPSIFD.GPSAltitudeRef:  0,
            piexif.GPSIFD.GPSDateStamp:    fake_dt.strftime("%Y:%m:%d").encode(),
        }

    return piexif.dump({"0th": zeroth, "Exif": exif_ifd, "GPS": gps_ifd, "1st": {}})


def random_params():
    """Generate a fully-randomised parameter dict suitable for build_exif()."""
    _, (lat, lon) = random.choice(list(FAKE_LOCATIONS.items()))
    lm, ln = random.choice(FAKE_LENSES)
    make, model = random.choice(FAKE_DEVICES)
    return dict(
        make=make, model=model,
        fake_dt=datetime.now() - timedelta(days=random.randint(1, 730),
                                           hours=random.randint(0, 23)),
        software=random.choice(FAKE_SOFTWARE),
        lens_make=lm, lens_model=ln,
        artist="", copyright_="", description="", add_gps=True,
        lat=lat + random.uniform(-0.04, 0.04),
        lon=lon + random.uniform(-0.04, 0.04),
    )


# ── Backup / recent files ─────────────────────────────────────────────────────

def backup_file(path: Path) -> Path:
    """Copy `path` into BACKUP_DIR with a stem__hash__timestamp filename."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    h  = hashlib.md5(path.read_bytes()).hexdigest()[:6]
    dst = BACKUP_DIR / f"{path.stem}__{h}__{ts}{path.suffix}"
    shutil.copy2(str(path), str(dst))
    return dst


def list_backups(path: Path) -> list:
    """List all backups for a given source path, newest first."""
    return sorted(BACKUP_DIR.glob(f"{path.stem}__*{path.suffix}"), reverse=True)


def load_recent() -> list:
    """Return the list of recently-opened file paths that still exist."""
    try:
        data = json.loads(RECENT_FILE.read_text())
        return [p for p in data if Path(p).exists()]
    except Exception:
        return []


def save_recent(path: Path):
    """Push `path` to the front of the recent-files list (max MAX_RECENT)."""
    recent = [str(path)] + [p for p in load_recent() if p != str(path)]
    RECENT_FILE.write_text(json.dumps(recent[:MAX_RECENT]))


def export_report(path: Path, rows: list, risks: list) -> Path:
    """Write a plain-text metadata + risk report alongside `path`."""
    out = path.with_name(f"{path.stem}_metadata_report.txt")
    lines = [
        "=" * 60,
        "  METADATA REPORT",
        f"  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"  File: {path.name}",
        "=" * 60, "",
    ]
    lines += ["  METADATA FIELDS", "  " + "-" * 56]
    for label, value in rows:
        lines.append(f"  {label:<26}  {value}")
    lines += ["", "  PRIVACY RISKS", "  " + "-" * 56]
    if risks:
        for r, sev, *_ in risks:
            lines.append(f"  [{sev.upper()}]  {r}")
    else:
        lines.append("  No significant risks detected.")
    lines += ["", "=" * 60]
    out.write_text("\n".join(lines))
    return out


# ── PDF helpers ────────────────────────────────────────────────────────────────

def read_pdf_metadata(path: Path) -> list:
    """Return list of (field, value) rows describing a PDF's metadata."""
    if not PDF_OK:
        return [("PDF support", "Install pypdf:  pip3 install pypdf")]
    try:
        reader = pypdf.PdfReader(str(path))
        info   = reader.metadata or {}
        rows   = []
        key_map = {
            "/Title":        "Title",
            "/Author":       "Author",
            "/Subject":      "Subject",
            "/Creator":      "Creator / App",
            "/Producer":     "Producer",
            "/CreationDate": "Created",
            "/ModDate":      "Modified",
            "/Keywords":     "Keywords",
        }
        for k, label in key_map.items():
            v = info.get(k)
            if v:
                rows.append((label, str(v).strip()))
        rows.append(("Pages", str(len(reader.pages))))
        return rows
    except Exception as e:
        return [("Error", str(e))]


def scrub_pdf(src_path: Path, out_path: Path):
    """Write a copy of the PDF with all metadata fields cleared."""
    if not PDF_OK:
        raise RuntimeError("pypdf not installed")
    reader = pypdf.PdfReader(str(src_path))
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.add_metadata({
        "/Title": "", "/Author": "", "/Subject": "",
        "/Creator": "", "/Producer": "", "/Keywords": "",
    })
    with open(str(out_path), "wb") as f:
        writer.write(f)


# ── Video helpers ──────────────────────────────────────────────────────────────

def read_video_metadata(path: Path) -> list:
    """Return list of (field, value) rows describing a video's metadata."""
    rows = []
    if MUTAGEN_OK:
        try:
            from mutagen import File as MFile
            mf = MFile(str(path))
            if mf:
                tag_map = {
                    "\xa9nam": "Title",
                    "\xa9ART": "Artist",
                    "\xa9alb": "Album",
                    "\xa9day": "Year",
                    "\xa9cmt": "Comment",
                    "\xa9too": "Encoder",
                    "cprt":    "Copyright",
                    "desc":    "Description",
                    "ldes":    "Long Description",
                    "keyw":    "Keywords",
                }
                for tag, label in tag_map.items():
                    val = mf.get(tag)
                    if val:
                        rows.append((label, str(val[0]) if isinstance(val, list) else str(val)))
                if hasattr(mf, "info"):
                    info = mf.info
                    if hasattr(info, "length"):
                        mins, secs = divmod(int(info.length), 60)
                        rows.append(("Duration", f"{mins}:{secs:02d}"))
                    if hasattr(info, "bitrate"):
                        rows.append(("Bitrate", f"{info.bitrate // 1000} kbps"))
        except Exception:
            pass
    # ffprobe for GPS and deeper container tags
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, timeout=10)
        if r.returncode == 0:
            data = json.loads(r.stdout)
            tags = data.get("format", {}).get("tags", {})
            useful = {
                "location":      "GPS Location",
                "creation_time": "Creation Time",
                "com.apple.quicktime.make":     "Device Make",
                "com.apple.quicktime.model":    "Device Model",
                "com.apple.quicktime.software": "Software",
                "encoder":       "Encoder",
                "major_brand":   "Format Brand",
            }
            for tag, label in useful.items():
                v = tags.get(tag) or tags.get(tag.lower())
                if v:
                    rows.append((label, str(v)))
    except Exception:
        pass
    if not rows:
        rows.append(("Info", "No readable metadata found"))
    return rows


def scrub_video(src_path: Path, out_path: Path):
    """Strip all metadata from a video using ffmpeg (stream-copy, no re-encode)."""
    r = subprocess.run([
        "ffmpeg", "-y", "-i", str(src_path),
        "-map_metadata", "-1",
        "-c:v", "copy", "-c:a", "copy",
        str(out_path)
    ], capture_output=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors="ignore")[-200:])


# ── Preset profile helpers ────────────────────────────────────────────────────

def load_presets() -> dict:
    """Load saved spoof presets. Returns {} if file is missing/corrupted."""
    try:
        return json.loads(PRESETS_FILE.read_text())
    except Exception:
        return {}


def save_preset(name: str, params: dict):
    """Save `params` under `name`, serialising fake_dt to a string."""
    presets = load_presets()
    p = dict(params)
    if "fake_dt" in p and hasattr(p["fake_dt"], "strftime"):
        p["fake_dt"] = p["fake_dt"].strftime("%Y-%m-%d %H:%M")
    presets[name] = p
    PRESETS_FILE.write_text(json.dumps(presets, indent=2))


def delete_preset(name: str):
    """Remove a named preset, if it exists."""
    presets = load_presets()
    presets.pop(name, None)
    PRESETS_FILE.write_text(json.dumps(presets, indent=2))


def params_from_preset(preset: dict) -> dict:
    """Convert a saved preset dict back into build_exif()-ready kwargs."""
    p = dict(preset)
    if "fake_dt" in p and isinstance(p["fake_dt"], str):
        try:
            p["fake_dt"] = datetime.strptime(p["fake_dt"], "%Y-%m-%d %H:%M")
        except Exception:
            p["fake_dt"] = datetime.now()
    return p
