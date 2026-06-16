# Limitations
**Author:** Alex Branz

This tool operates at the metadata layer. It does not provide complete anonymisation. The following are outside its scope.

---

## Out of Scope

**Steganographic watermarks**
Invisible watermarks embedded in pixel data by cameras, printers, and stock agencies (Canon, Getty, Digimarc). These survive all metadata operations. Undetectable without the original embedding algorithm.

**Visual fingerprinting**
AI-based reverse image search and perceptual hashing identify content regardless of metadata. If the image is visually identifiable, stripping metadata does not prevent identification.

**Sensor noise fingerprinting (PRNU)**
Every camera sensor has unique manufacturing imperfections producing a traceable noise pattern. Forensic tools can match an image to a specific device using this pattern, independent of metadata.

**Platform re-injection**
Social media platforms and cloud services strip incoming metadata and replace it with their own — upload timestamp, account ID, processing data. Output files are no longer the files this tool produced.

**File system attributes**
Creation date, modification date, and extended attributes are OS-level, not EXIF. They reset to current timestamps on save — generally acceptable, but worth understanding.

**Network-layer exposure**
IP addresses, HTTP headers, upload timing, and TLS fingerprints are outside this tool's scope entirely.

---

## Effective Against

- Automated EXIF harvesting by platforms, bots, and recipients
- OSINT extraction of GPS coordinates, device identity, and timestamps
- Author and identity exposure via PDF and document metadata
- Timestamp correlation attacks using capture time

---

## High-Threat Scenarios

If facing a sophisticated adversary: screenshot rather than share originals, use a dedicated device for sensitive captures, and apply appropriate OPSEC practices beyond metadata removal.
