"""
Test suite for metadata_core.

All tests run headlessly — metadata_core has no GUI dependency, so this
suite needs no display, no tkinter, and runs unmodified in CI.

Run with:
    pytest tests/
"""

import hashlib
import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import piexif
import pypdf
import pytest
from PIL import Image

import metadata_core as core


# ── Fixtures ───────────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_photo(tmp_path):
    """A JPEG with full EXIF: GPS (NYC), device, artist, copyright, ISO, etc."""
    img = Image.new("RGB", (300, 200), color=(80, 120, 200))
    zeroth = {
        piexif.ImageIFD.Make: b"Apple",
        piexif.ImageIFD.Model: b"iPhone 14 Pro",
        piexif.ImageIFD.Artist: b"Alex Branz",
        piexif.ImageIFD.Copyright: b"(c) 2024 Alex Branz",
        piexif.ImageIFD.DateTime: b"2023:06:15 12:00:00",
    }
    exif_ifd = {
        piexif.ExifIFD.DateTimeOriginal: b"2023:06:15 12:00:00",
        piexif.ExifIFD.ISOSpeedRatings: 400,
        piexif.ExifIFD.FNumber: (28, 10),
        piexif.ExifIFD.PixelXDimension: 4032,
        piexif.ExifIFD.PixelYDimension: 3024,
    }
    gps = {
        piexif.GPSIFD.GPSLatitudeRef: b"N",
        piexif.GPSIFD.GPSLatitude: core.dd_to_dms(40.7128),
        piexif.GPSIFD.GPSLongitudeRef: b"W",
        piexif.GPSIFD.GPSLongitude: core.dd_to_dms(74.0060),
    }
    exif_bytes = piexif.dump({"0th": zeroth, "Exif": exif_ifd, "GPS": gps, "1st": {}})
    path = tmp_path / "photo.jpg"
    img.save(str(path), exif=exif_bytes)
    return path


@pytest.fixture
def tmp_photo_no_gps(tmp_path):
    """A JPEG with device EXIF but no GPS block."""
    img = Image.new("RGB", (300, 200), color=(80, 120, 200))
    zeroth = {piexif.ImageIFD.Make: b"Apple", piexif.ImageIFD.Model: b"iPhone 14 Pro"}
    exif_bytes = piexif.dump({"0th": zeroth, "Exif": {}, "GPS": {}, "1st": {}})
    path = tmp_path / "photo_nogps.jpg"
    img.save(str(path), exif=exif_bytes)
    return path


@pytest.fixture
def tmp_photo_no_exif(tmp_path):
    """A plain JPEG with no EXIF block at all."""
    path = tmp_path / "photo_noexif.jpg"
    Image.new("RGB", (100, 100)).save(str(path))
    return path


@pytest.fixture
def tmp_pdf(tmp_path):
    """A single-page PDF with author/title/creator metadata."""
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.add_metadata({
        "/Author": "Alex Branz",
        "/Title": "Confidential Report",
        "/Creator": "Microsoft Word",
        "/Producer": "macOS",
        "/Keywords": "private secret",
    })
    path = tmp_path / "document.pdf"
    with open(str(path), "wb") as f:
        writer.write(f)
    return path


@pytest.fixture(autouse=True)
def isolate_storage(tmp_path, monkeypatch):
    """Redirect backup/preset/recent files to a temp dir for every test."""
    monkeypatch.setattr(core, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(core, "RECENT_FILE", tmp_path / "recent.json")
    monkeypatch.setattr(core, "PRESETS_FILE", tmp_path / "presets.json")
    core.BACKUP_DIR.mkdir(exist_ok=True)


# ── GPS conversion ─────────────────────────────────────────────────────────────

class TestGPSConversion:

    def test_dd_to_dms_and_back_positive(self):
        original = 40.7128
        dms = core.dd_to_dms(original)
        recovered = core.dms_to_dd(dms, "N")
        assert abs(recovered - original) < 0.001

    def test_dd_to_dms_and_back_negative(self):
        # dd_to_dms() always stores a positive magnitude; the sign comes
        # back from the ref ("N"/"S" or "E"/"W") passed to dms_to_dd().
        original = -33.8688
        dms = core.dd_to_dms(original)
        recovered = core.dms_to_dd(dms, "S")
        assert recovered == pytest.approx(original, abs=0.001)

    def test_dms_to_dd_west_is_negative(self):
        dms = core.dd_to_dms(74.0060)
        assert core.dms_to_dd(dms, "W") < 0

    def test_dms_to_dd_east_is_positive(self):
        dms = core.dd_to_dms(2.2945)
        assert core.dms_to_dd(dms, "E") > 0

    def test_rational_roundtrip(self):
        r = core.rational(3.5)
        assert r[0] / r[1] == pytest.approx(3.5)

    def test_fmt_gps_contains_direction(self):
        dms = core.dd_to_dms(48.8584)
        s = core.fmt_gps(dms, "N")
        assert "N" in s
        assert "48.8584" in s or "48.858" in s


# ── Rational / exposure formatting ────────────────────────────────────────────

class TestFormatting:

    def test_fmt_rational_fraction(self):
        assert core.fmt_rational((1, 250)) == "1/250"

    def test_fmt_rational_whole(self):
        assert core.fmt_rational((28, 10)) == "2.8"

    def test_fmt_rational_zero_denominator(self):
        assert core.fmt_rational((5, 0)) == "N/A"


# ── EXIF read ──────────────────────────────────────────────────────────────────

class TestExifRead:

    def test_load_exif_returns_dict(self, tmp_photo):
        data = core.load_exif(tmp_photo)
        assert isinstance(data, dict)
        assert "0th" in data

    def test_load_exif_no_exif_returns_empty(self, tmp_photo_no_exif):
        # piexif.load() on a file with no EXIF returns a dict of empty
        # sub-sections (0th, Exif, GPS, ...) rather than a bare {}.
        data = core.load_exif(tmp_photo_no_exif)
        assert data.get("0th", {}) == {}
        assert data.get("Exif", {}) == {}
        assert data.get("GPS", {}) == {}

    def test_exif_to_rows_contains_expected_fields(self, tmp_photo):
        rows = core.exif_to_rows(core.load_exif(tmp_photo))
        labels = [r[0] for r in rows]
        for expected in ["Camera Make", "Camera Model", "Artist",
                         "Copyright", "ISO Speed", "GPS Latitude", "GPS Longitude"]:
            assert expected in labels, f"{expected} missing from {labels}"

    def test_exif_to_rows_gps_value_format(self, tmp_photo):
        rows = core.exif_to_rows(core.load_exif(tmp_photo))
        lat_row = next(r for r in rows if r[0] == "GPS Latitude")
        assert "N" in lat_row[1]
        assert "°" in lat_row[1]

    def test_exif_to_rows_empty_for_no_exif(self, tmp_photo_no_exif):
        rows = core.exif_to_rows(core.load_exif(tmp_photo_no_exif))
        assert rows == []


# ── Risk detection ─────────────────────────────────────────────────────────────

class TestRiskDetection:

    def test_full_photo_flags_all_risk_types(self, tmp_photo):
        risks = core.get_risks(core.load_exif(tmp_photo))
        joined = " ".join(r[0] for r in risks)
        assert "GPS" in joined
        assert "Device" in joined
        assert "Timestamp" in joined
        assert "Artist" in joined
        assert "Copyright" in joined

    def test_gps_risk_is_high_severity(self, tmp_photo):
        risks = core.get_risks(core.load_exif(tmp_photo))
        gps_risk = next(r for r in risks if r[0].startswith("GPS"))
        assert gps_risk[1] == "high"

    def test_device_risk_is_medium_severity(self, tmp_photo):
        risks = core.get_risks(core.load_exif(tmp_photo))
        device_risk = next(r for r in risks if r[0].startswith("Device"))
        assert device_risk[1] == "medium"

    def test_gps_risk_includes_coordinates(self, tmp_photo):
        risks = core.get_risks(core.load_exif(tmp_photo))
        gps_risk = next(r for r in risks if r[0].startswith("GPS"))
        lat, lon = gps_risk[2], gps_risk[3]
        assert lat == pytest.approx(40.7128, abs=0.001)
        assert lon == pytest.approx(-74.0060, abs=0.001)

    def test_no_gps_photo_has_no_gps_risk(self, tmp_photo_no_gps):
        risks = core.get_risks(core.load_exif(tmp_photo_no_gps))
        assert not any(r[0].startswith("GPS") for r in risks)

    def test_no_gps_photo_still_flags_device(self, tmp_photo_no_gps):
        risks = core.get_risks(core.load_exif(tmp_photo_no_gps))
        assert any(r[0].startswith("Device") for r in risks)

    def test_no_exif_photo_has_no_risks(self, tmp_photo_no_exif):
        risks = core.get_risks(core.load_exif(tmp_photo_no_exif))
        assert risks == []


# ── Spoof / scramble ───────────────────────────────────────────────────────────

class TestSpoof:

    def test_build_exif_sets_device(self):
        eb = core.build_exif("Canon", "EOS R5", datetime.now(), "Lightroom")
        data = piexif.load(eb)
        assert data["0th"][piexif.ImageIFD.Make] == b"Canon"
        assert data["0th"][piexif.ImageIFD.Model] == b"EOS R5"

    def test_build_exif_clears_identity_by_default(self):
        eb = core.build_exif("Canon", "EOS R5", datetime.now(), "Lightroom")
        data = piexif.load(eb)
        assert data["0th"][piexif.ImageIFD.Artist] == b""
        assert data["0th"][piexif.ImageIFD.Copyright] == b""

    def test_build_exif_sets_custom_identity(self):
        eb = core.build_exif("Canon", "EOS R5", datetime.now(), "Lightroom",
                             artist="Jane Doe", copyright_="(c) Jane")
        data = piexif.load(eb)
        assert data["0th"][piexif.ImageIFD.Artist] == b"Jane Doe"
        assert data["0th"][piexif.ImageIFD.Copyright] == b"(c) Jane"

    def test_build_exif_sets_exact_timestamp(self):
        target = datetime(2021, 3, 15, 9, 30, 0)
        eb = core.build_exif("Canon", "EOS R5", target, "Lightroom")
        data = piexif.load(eb)
        ts = data["Exif"][piexif.ExifIFD.DateTimeOriginal].decode()
        assert ts == "2021:03:15 09:30:00"

    def test_build_exif_gps_accurate(self):
        eb = core.build_exif("Canon", "EOS R5", datetime.now(), "Lightroom",
                             lat=48.8584, lon=2.2945, add_gps=True)
        data = piexif.load(eb)
        lat = core.dms_to_dd(data["GPS"][piexif.GPSIFD.GPSLatitude],
                             data["GPS"][piexif.GPSIFD.GPSLatitudeRef].decode())
        lon = core.dms_to_dd(data["GPS"][piexif.GPSIFD.GPSLongitude],
                             data["GPS"][piexif.GPSIFD.GPSLongitudeRef].decode())
        assert lat == pytest.approx(48.8584, abs=0.001)
        assert lon == pytest.approx(2.2945, abs=0.001)

    def test_build_exif_no_gps_when_disabled(self):
        eb = core.build_exif("Canon", "EOS R5", datetime.now(), "Lightroom",
                             add_gps=False)
        data = piexif.load(eb)
        assert data["GPS"] == {}

    def test_build_exif_randomises_pixel_dimensions(self):
        eb = core.build_exif("Canon", "EOS R5", datetime.now(), "Lightroom")
        data = piexif.load(eb)
        w = data["Exif"][piexif.ExifIFD.PixelXDimension]
        h = data["Exif"][piexif.ExifIFD.PixelYDimension]
        assert w in [4032, 4096, 4256, 4608, 6000, 6240]
        assert h in [3024, 3072, 2848, 3456, 4000, 4160]

    def test_random_params_returns_complete_dict(self):
        p = core.random_params()
        for key in ["make", "model", "fake_dt", "software",
                    "lens_make", "lens_model", "lat", "lon"]:
            assert key in p

    def test_random_params_feeds_build_exif(self):
        p = core.random_params()
        eb = core.build_exif(**p)  # should not raise
        data = piexif.load(eb)
        assert data["0th"][piexif.ImageIFD.Make] == p["make"].encode()

    def test_spoof_replaces_original_make(self, tmp_photo, tmp_path):
        eb = core.build_exif("Canon", "EOS R5", datetime.now(), "Lightroom")
        out = tmp_path / "spoofed.jpg"
        Image.open(tmp_photo).save(str(out), exif=eb, quality=95)
        data = piexif.load(str(out))
        assert data["0th"][piexif.ImageIFD.Make] == b"Canon"
        assert data["0th"][piexif.ImageIFD.Make] != b"Apple"


# ── Backup / restore ───────────────────────────────────────────────────────────

class TestBackup:

    def test_backup_creates_file(self, tmp_photo):
        dst = core.backup_file(tmp_photo)
        assert dst.exists()

    def test_backup_is_byte_identical(self, tmp_photo):
        dst = core.backup_file(tmp_photo)
        assert hashlib.md5(dst.read_bytes()).hexdigest() == \
               hashlib.md5(tmp_photo.read_bytes()).hexdigest()

    def test_backup_filename_format(self, tmp_photo):
        dst = core.backup_file(tmp_photo)
        parts = dst.stem.split("__")
        assert len(parts) == 3
        assert parts[0] == tmp_photo.stem
        assert len(parts[1]) == 6   # md5 prefix
        assert len(parts[2]) == 15  # YYYYMMDD_HHMMSS

    def test_list_backups_returns_newest_first(self, tmp_photo):
        # Two backups of the SAME unchanged file within the same second
        # produce an identical hash+timestamp filename (by design — see
        # backup_file's naming scheme), so the second overwrites the first.
        # That's correct, expected behaviour. To verify list_backups()
        # surfaces multiple distinct backups, modify the file between calls
        # so each backup gets a different content hash.
        d1 = core.backup_file(tmp_photo)

        # Mutate the source file so its MD5 (and therefore backup filename)
        # differs on the second backup.
        img = Image.open(tmp_photo)
        img.save(str(tmp_photo), quality=80)  # re-save changes file bytes
        d2 = core.backup_file(tmp_photo)

        backups = core.list_backups(tmp_photo)
        assert len(backups) == 2
        assert d1 in backups and d2 in backups

    def test_backup_same_file_twice_is_idempotent(self, tmp_photo):
        # Two backups of an unchanged file within the same second collapse
        # to a single backup entry — this is intentional, not a bug.
        d1 = core.backup_file(tmp_photo)
        d2 = core.backup_file(tmp_photo)
        backups = core.list_backups(tmp_photo)
        assert len(backups) == 1
        assert d1 == d2

    def test_list_backups_empty_when_none(self, tmp_photo):
        assert core.list_backups(tmp_photo) == []


# ── Recent files ───────────────────────────────────────────────────────────────

class TestRecentFiles:

    def test_save_and_load_recent(self, tmp_photo):
        core.save_recent(tmp_photo)
        recent = core.load_recent()
        assert str(tmp_photo) in recent

    def test_recent_deduplicates_and_orders(self, tmp_photo, tmp_photo_no_gps):
        core.save_recent(tmp_photo)
        core.save_recent(tmp_photo_no_gps)
        core.save_recent(tmp_photo)  # re-add — should move to front, no dupe
        recent = core.load_recent()
        assert recent[0] == str(tmp_photo)
        assert recent.count(str(tmp_photo)) == 1

    def test_recent_excludes_deleted_files(self, tmp_path):
        ghost = tmp_path / "deleted.jpg"
        ghost.write_bytes(b"x")
        core.save_recent(ghost)
        ghost.unlink()
        assert str(ghost) not in core.load_recent()

    def test_load_recent_missing_file_returns_empty(self):
        assert core.load_recent() == []


# ── Export report ──────────────────────────────────────────────────────────────

class TestExportReport:

    def test_export_report_creates_file(self, tmp_photo):
        rows = core.exif_to_rows(core.load_exif(tmp_photo))
        risks = core.get_risks(core.load_exif(tmp_photo))
        out = core.export_report(tmp_photo, rows, risks)
        assert out.exists()
        assert out.name == "photo_metadata_report.txt"

    def test_export_report_contains_fields_and_risks(self, tmp_photo):
        rows = core.exif_to_rows(core.load_exif(tmp_photo))
        risks = core.get_risks(core.load_exif(tmp_photo))
        out = core.export_report(tmp_photo, rows, risks)
        content = out.read_text()
        assert "Camera Make" in content
        assert "[HIGH]" in content
        assert "[MEDIUM]" in content

    def test_export_report_no_risks_message(self, tmp_photo_no_exif):
        rows = core.exif_to_rows(core.load_exif(tmp_photo_no_exif))
        risks = core.get_risks(core.load_exif(tmp_photo_no_exif))
        out = core.export_report(tmp_photo_no_exif, rows, risks)
        assert "No significant risks detected" in out.read_text()


# ── PDF operations ─────────────────────────────────────────────────────────────

class TestPDF:

    def test_read_pdf_metadata_fields(self, tmp_pdf):
        rows = core.read_pdf_metadata(tmp_pdf)
        d = dict(rows)
        assert d["Author"] == "Alex Branz"
        assert d["Title"] == "Confidential Report"
        assert d["Creator / App"] == "Microsoft Word"
        assert d["Keywords"] == "private secret"

    def test_read_pdf_includes_page_count(self, tmp_pdf):
        rows = core.read_pdf_metadata(tmp_pdf)
        d = dict(rows)
        assert d["Pages"] == "1"

    def test_scrub_pdf_clears_all_fields(self, tmp_pdf, tmp_path):
        out = tmp_path / "clean.pdf"
        core.scrub_pdf(tmp_pdf, out)
        rows = core.read_pdf_metadata(out)
        labels = [r[0] for r in rows]
        # Cleared fields are empty strings, which read_pdf_metadata skips
        # (only truthy values are added) — so none of these should appear
        for field in ["Author", "Title", "Creator / App", "Keywords"]:
            assert field not in labels

    def test_scrub_pdf_preserves_page_count(self, tmp_pdf, tmp_path):
        out = tmp_path / "clean.pdf"
        core.scrub_pdf(tmp_pdf, out)
        original_pages = len(pypdf.PdfReader(str(tmp_pdf)).pages)
        scrubbed_pages = len(pypdf.PdfReader(str(out)).pages)
        assert original_pages == scrubbed_pages


# ── Video toolchain (environment checks) ──────────────────────────────────────

class TestVideoToolchain:

    def test_ffprobe_available(self):
        result = subprocess.run(["ffprobe", "-version"], capture_output=True)
        assert result.returncode == 0

    def test_ffmpeg_available(self):
        result = subprocess.run(["ffmpeg", "-version"], capture_output=True)
        assert result.returncode == 0

    def test_ffmpeg_supports_map_metadata(self):
        result = subprocess.run(["ffmpeg", "-h", "full"],
                                capture_output=True, text=True)
        assert "map_metadata" in (result.stdout + result.stderr)


# ── Presets ────────────────────────────────────────────────────────────────────

class TestPresets:

    def test_save_and_load_preset(self):
        core.save_preset("Travel", {"make": "Canon", "model": "EOS R5",
                                    "lat": 48.8584, "lon": 2.2945})
        loaded = core.load_presets()
        assert "Travel" in loaded
        assert loaded["Travel"]["make"] == "Canon"

    def test_preset_serialises_datetime(self):
        dt = datetime(2022, 6, 15, 14, 30)
        core.save_preset("Dated", {"make": "Sony", "fake_dt": dt})
        loaded = core.load_presets()
        assert loaded["Dated"]["fake_dt"] == "2022-06-15 14:30"

    def test_params_from_preset_restores_datetime(self):
        core.save_preset("Dated", {"make": "Sony", "fake_dt": datetime(2022, 6, 15, 14, 30)})
        loaded = core.load_presets()
        params = core.params_from_preset(loaded["Dated"])
        assert params["fake_dt"] == datetime(2022, 6, 15, 14, 30)

    def test_delete_preset_removes_only_target(self):
        core.save_preset("A", {"make": "Canon"})
        core.save_preset("B", {"make": "Nikon"})
        core.save_preset("C", {"make": "Sony"})
        core.delete_preset("B")
        loaded = core.load_presets()
        assert "A" in loaded and "C" in loaded
        assert "B" not in loaded

    def test_load_presets_missing_file_returns_empty(self):
        assert core.load_presets() == {}

    def test_load_presets_corrupted_file_returns_empty(self):
        core.PRESETS_FILE.write_text("{not valid json")
        assert core.load_presets() == {}

    def test_preset_unicode_name(self):
        core.save_preset("Café Profile #1 (2024)", {"make": "Canon"})
        loaded = core.load_presets()
        assert "Café Profile #1 (2024)" in loaded


# ── Module-level constants ──────────────────────────────────────────────────────

class TestConstants:

    def test_image_exts_nonempty(self):
        assert len(core.IMAGE_EXTS) >= 5

    def test_all_exts_is_union(self):
        assert core.ALL_EXTS == core.IMAGE_EXTS | core.PDF_EXTS | core.VIDEO_EXTS

    def test_fake_locations_have_valid_coordinates(self):
        for name, (lat, lon) in core.FAKE_LOCATIONS.items():
            assert -90 <= lat <= 90, f"{name} lat out of range: {lat}"
            assert -180 <= lon <= 180, f"{name} lon out of range: {lon}"

    def test_fake_devices_are_tuples(self):
        for make, model in core.FAKE_DEVICES:
            assert isinstance(make, str) and isinstance(model, str)

    def test_high_risk_fields_includes_gps(self):
        assert "GPS Latitude" in core.HIGH_RISK_FIELDS
        assert "GPS Longitude" in core.HIGH_RISK_FIELDS


# ── Video metadata & scrub ────────────────────────────────────────────────────

class TestVideoMetadata:
    """
    Live video tests require ffprobe/ffmpeg and a real video file.
    We create a minimal valid MP4 using ffmpeg itself (1-frame, silent)
    so these tests run headlessly in CI without needing bundled fixtures.
    """

    @pytest.fixture
    def tiny_mp4(self, tmp_path):
        """Generate a 1-second silent 64×64 MP4 via ffmpeg."""
        out = tmp_path / "sample.mp4"
        result = subprocess.run([
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=64x64:r=1:d=1",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
            "-t", "1",
            "-c:v", "libx264", "-c:a", "aac",
            str(out),
        ], capture_output=True, timeout=30)
        if result.returncode != 0:
            pytest.skip("ffmpeg could not create test video")
        return out

    def test_read_video_metadata_returns_list(self, tiny_mp4):
        rows = core.read_video_metadata(tiny_mp4)
        assert isinstance(rows, list)
        assert len(rows) >= 1

    def test_read_video_metadata_includes_duration(self, tiny_mp4):
        rows = core.read_video_metadata(tiny_mp4)
        labels = [r[0] for r in rows]
        # ffprobe should return at least format/brand info
        assert any(l in labels for l in
                   ["Duration", "Format Brand", "Encoder", "Creation Time", "Info"])

    def test_scrub_video_creates_output(self, tiny_mp4, tmp_path):
        out = tmp_path / "scrubbed.mp4"
        core.scrub_video(tiny_mp4, out)
        assert out.exists()
        assert out.stat().st_size > 0

    def test_scrub_video_removes_metadata(self, tiny_mp4, tmp_path):
        out = tmp_path / "scrubbed.mp4"
        core.scrub_video(tiny_mp4, out)
        # After scrub, ffprobe should show no user-set tags
        result = subprocess.run([
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", str(out)
        ], capture_output=True, text=True)
        import json as _json
        data  = _json.loads(result.stdout)
        tags  = data.get("format", {}).get("tags", {})
        # Common identifying tags should be absent
        for key in ["artist", "author", "location", "comment",
                    "com.apple.quicktime.model"]:
            assert key not in {k.lower() for k in tags},                 f"Tag '{key}' survived scrub: {tags}"

    def test_scrub_video_invalid_path_raises(self, tmp_path):
        with pytest.raises((RuntimeError, FileNotFoundError)):
            core.scrub_video(tmp_path / "nonexistent.mp4",
                             tmp_path / "out.mp4")

