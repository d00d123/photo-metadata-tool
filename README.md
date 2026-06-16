# Photo Metadata Tool
**Author:** Alex Branz

A macOS desktop application for reading, removing, and replacing hidden metadata in photos, PDFs, and videos — before sharing them.

---

## Overview

Every digital file carries embedded metadata invisible to the naked eye. Photos contain GPS coordinates, device fingerprints, and timestamps. PDFs expose author names and software. Videos embed creation time and device identity. This tool strips or replaces that data before it can be used against you.

Built for cybersecurity professionals, journalists, researchers, and privacy-conscious users.

---

## Features

- **Read** — full metadata report with colour-coded privacy risk analysis
- **Scrub** — two-pass removal covering EXIF, embedded thumbnails, and GPS
- **Spoof** — replace all fields with realistic fake data (device, location, timestamp, lens)
- **Batch** — process entire folders; supports images, PDFs, and videos with a live progress bar
- **Presets** — save and reuse named spoof configurations
- **Before/After Diff** — visual comparison of every change made
- **Backup/Restore** — automatic backup before every operation; fully reversible
- **HEIC support** — native iPhone format handled transparently
- **Multi-file** — drop or select multiple files and step through a queue

---

## Installation

Requires macOS and Python 3.9+.

```bash
git clone https://github.com/alexbranz/photo-metadata-tool.git
cd photo-metadata-tool
pip3 install -r requirements.txt
brew install ffmpeg
python3 photo_metadata_tool.py
```

---

## Supported Formats

| Type   | Formats                                      |
|--------|----------------------------------------------|
| Images | `.jpg` `.jpeg` `.png` `.tiff` `.webp` `.heic` |
| PDF    | `.pdf`                                        |
| Video  | `.mp4` `.mov` `.m4v` `.avi` `.mkv`           |

---

## Dependencies

`Pillow` · `piexif` · `pypdf` · `mutagen` · `pillow-heif` · `tkinterdnd2` · `ffmpeg`

---

## Limitations

See [LIMITATIONS.md](LIMITATIONS.md) for a full breakdown of what this tool does and does not protect against.

---

## Project Structure

```
photo-metadata-tool/
├── photo_metadata_tool.py   # GUI application
├── metadata_core.py         # Core logic — EXIF, PDF, video, presets (no GUI deps)
├── tests/
│   └── test_metadata_core.py
├── .github/workflows/
│   └── tests.yml            # CI — runs pytest on every push
├── README.md
├── LIMITATIONS.md
├── requirements.txt
└── LICENSE
```

`metadata_core.py` has zero GUI dependencies and is fully unit-tested —
63 tests covering EXIF read/write, GPS conversion, risk detection,
spoofing, PDF, presets, and backups. Run locally with:

```bash
pip3 install pytest
pytest tests/ -v
```

---

## License

MIT © Alex Branz
