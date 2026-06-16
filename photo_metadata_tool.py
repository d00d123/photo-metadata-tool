#!/usr/bin/env python3
"""
Photo Metadata Tool — GUI Edition
Features: Photo/PDF/Video · Multi-file drop · Scramble · Scrub · Spoof ·
Preset profiles · Batch processing · Before/after diff · Privacy risks

Run:  python3 photo_metadata_tool.py
Deps: pip3 install Pillow piexif pillow-heif tkinterdnd2 pypdf mutagen
"""

import os, sys, shutil, random, hashlib, webbrowser, json, subprocess, threading
from datetime import datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# ── Dependency check ──────────────────────────────────────────────────────────

def check_deps():
    missing = []
    for pkg, imp in [("piexif", "piexif"), ("Pillow", "PIL")]:
        try: __import__(imp)
        except ImportError: missing.append(pkg)
    if missing:
        try:
            r = tk.Tk(); r.withdraw()
            messagebox.showerror("Missing packages",
                f"Run in Terminal:\n\npip3 install {' '.join(missing)}")
            r.destroy()
        except Exception: pass
        sys.exit(1)

check_deps()

import piexif
from PIL import Image, ImageTk

# Core metadata logic — read/write EXIF, PDF, video, presets, backups.
# Pure functions, no GUI dependency. See metadata_core.py.
from metadata_core import (
    # optional-dependency flags
    HEIC_OK,
    # supported extensions
    IMAGE_EXTS, PDF_EXTS, VIDEO_EXTS, ALL_EXTS,
    # storage locations
    BACKUP_DIR, RECENT_FILE,
    # fake data pools
    FAKE_DEVICES, FAKE_LENSES, FAKE_SOFTWARE, FAKE_LOCATIONS,
    # tag metadata
    TAG_NAMES, HIGH_RISK_FIELDS, MEDIUM_RISK_FIELDS,
    # GPS conversion
    rational,
    # EXIF read/write
    load_exif, exif_to_rows, get_risks, build_exif, random_params,
    # backup / recent / report
    backup_file, list_backups, load_recent, save_recent, export_report,
    # PDF
    read_pdf_metadata, scrub_pdf,
    # video
    read_video_metadata, scrub_video,
    # presets
    load_presets, save_preset, delete_preset, params_from_preset,
)

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    _t = TkinterDnD.Tk(); _t.destroy()
    USE_DND = True
except Exception:
    USE_DND = False

# ── Theme ──────────────────────────────────────────────────────────────────────

T = {
    "bg":            "#f2f2f7",
    "card":          "#ffffff",
    "card2":         "#f2f2f7",
    "header_bg":     "#ffffff",
    "header_fg":     "#000000",
    "header_sub":    "#8e8e93",
    "header_sep":    "#e5e5ea",
    "nav_bg":        "#f8f8f8",
    "accent":        "#007aff",
    "accent_hover":  "#0062cc",
    "accent_fg":     "#ffffff",
    "green":         "#34c759",
    "green_hover":   "#28a745",
    "amber":         "#ff9500",
    "amber_hover":   "#cc7800",
    "red":           "#ff3b30",
    "red_hover":     "#cc2f26",
    "row_fill":      "#ffffff",
    "row_alt":       "#f9f9fb",
    "separator":     "#c6c6c8",
    "inset_sep":     "#e5e5ea",
    "text":          "#000000",
    "text2":         "#3c3c43",
    "subtext":       "#8e8e93",
    "placeholder":   "#c7c7cc",
    "btn_primary_bg": "#007aff",
    "btn_primary_fg": "#000000",
    "btn_green_bg":   "#34c759",
    "btn_green_fg":   "#000000",
    "btn_amber_bg":   "#ff9500",
    "btn_amber_fg":   "#000000",
    "btn_muted_bg":   "#e5e5ea",
    "btn_muted_fg":   "#000000",
    "btn_muted_hov":  "#d1d1d6",
    "risk_high":     "#ff3b30",
    "risk_med":      "#ff9500",
    "risk_low":      "#34c759",
    "risk_bg_hi":    "#fff2f1",
    "risk_bg_med":   "#fff8f0",
    "risk_bg_low":   "#f0fff4",
    "drop_bg":       "#eaf1ff",
    "drop_fg":       "#007aff",
    "drop_hover_bg": "#d6e8ff",
    "drop_border":   "#007aff",
    "toast_bg":      "#1c1c1e",
    "toast_fg":      "#ffffff",
    "tree_sel":      "#d6ebff",
    "stats_bg":      "#f2f2f7",
    "stats_pill":    "#e0ecff",
    "shortcut_fg":   "#aeaeb2",
    "border":        "#e5e5ea",
    "muted":         "#e5e5ea",
    "muted_hover":   "#d1d1d6",
    "muted_fg":      "#000000",
}


# ── Font helpers ──────────────────────────────────────────────────────────────

def _resolve_font():
    """Resolve the best available font family for this platform, once."""
    try:
        import tkinter.font as tkfont
        families = set(tkfont.families())
        for name in ["SF Pro Text", "Helvetica Neue", "Arial", "Helvetica"]:
            if name in families:
                return name
    except Exception:
        pass
    return ""

_FONT_FAMILY = _resolve_font()

def FF(key, size, *style):
    """All UI elements use the same font family, varying only size/weight."""
    return (_FONT_FAMILY, size) + style


# ── Tooltip ────────────────────────────────────────────────────────────────────

class Tooltip:
    """Lightweight tooltip that appears after a short hover delay."""
    def __init__(self, widget, text, theme):
        self.widget = widget
        self.text   = text
        self.t      = theme
        self.win    = None
        self._job   = None
        widget.bind("<Enter>",   self._schedule, add="+")
        widget.bind("<Leave>",   self._cancel,   add="+")
        widget.bind("<Destroy>", self._cancel,   add="+")

    def _schedule(self, _=None):
        self._cancel()
        self._job = self.widget.after(600, self._show)

    def _cancel(self, _=None):
        if self._job:
            self.widget.after_cancel(self._job)
            self._job = None
        if self.win:
            self.win.destroy()
            self.win = None

    def _show(self):
        if self.win:
            return
        x = self.widget.winfo_rootx() + 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.win = tk.Toplevel(self.widget)
        self.win.wm_overrideredirect(True)
        self.win.wm_geometry(f"+{x}+{y}")
        tk.Label(self.win,
                 text=self.text,
                 font=FF("small", 10),
                 bg="#1c1c1e", fg="#ffffff",
                 padx=10, pady=5,
                 relief="flat").pack()


# ── Spoof Dialog ──────────────────────────────────────────────────────────────

class SpoofDialog(tk.Toplevel):
    def __init__(self, parent, theme):
        super().__init__(parent)
        self.t = theme
        self.title("Custom Spoof Settings")
        self.configure(bg=self.t["bg"])
        self.resizable(False, False)
        self.result = None
        self._build()
        self.grab_set(); self.transient(parent); self.wait_window()

    def _lbl(self, parent, text, **kw):
        return tk.Label(parent, text=text, bg=self.t["card"],
                        fg=self.t["text"], **kw)

    def _section(self, parent, title, row):
        tk.Label(parent, text=title, bg=self.t["card"],
                 fg=self.t["subtext"], font=("", 10)).grid(
            row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(10,2))

    def _entry(self, parent, var, row, col=1):
        e = tk.Entry(parent, textvariable=var, bg=self.t["bg"],
                     fg=self.t["text"], insertbackground=self.t["text"],
                     relief="flat", bd=4)
        e.grid(row=row, column=col, sticky="ew", padx=8, pady=2)
        return e

    def _build(self):
        frm = tk.Frame(self, bg=self.t["card"], padx=16, pady=12)
        frm.pack(fill="both", expand=True, padx=2, pady=2)
        frm.columnconfigure(1, weight=1)

        tk.Label(frm, text="Custom Spoof Settings", font=("", 14, "bold"),
                 bg=self.t["card"], fg=self.t["text"]).grid(
            row=0, column=0, columnspan=2, pady=(4,12), sticky="w")

        # Device
        self._section(frm, "── DEVICE ──", 1)
        device_opts = ["Random"]+[f"{m} {d}" for m,d in FAKE_DEVICES]+["Custom…"]
        self.device_var = tk.StringVar(value="Random")
        cb = ttk.Combobox(frm, textvariable=self.device_var,
                          values=device_opts, state="readonly", width=34)
        cb.grid(row=2, column=0, columnspan=2, padx=8, pady=2, sticky="ew")
        cb.bind("<<ComboboxSelected>>", self._on_device)
        self.make_var  = tk.StringVar(value="Canon")
        self.model_var = tk.StringVar(value="EOS R5")
        self._lbl(frm,"Make").grid(row=3,column=0,sticky="w",padx=10)
        self._lbl(frm,"Model").grid(row=4,column=0,sticky="w",padx=10)
        self.make_e  = self._entry(frm, self.make_var, 3)
        self.model_e = self._entry(frm, self.model_var, 4)
        self.make_e.grid_remove(); self.model_e.grid_remove()

        # Lens
        self._section(frm, "── LENS ──", 5)
        lens_opts = ["Random"]+[f"{m} {l}" for m,l in FAKE_LENSES]+["Custom…","None"]
        self.lens_var = tk.StringVar(value="Random")
        lcb = ttk.Combobox(frm, textvariable=self.lens_var,
                           values=lens_opts, state="readonly", width=34)
        lcb.grid(row=6,column=0,columnspan=2,padx=8,pady=2,sticky="ew")
        lcb.bind("<<ComboboxSelected>>", self._on_lens)
        self.lmake_var = tk.StringVar(value="Sigma")
        self.lmod_var  = tk.StringVar(value="35mm F1.4 Art")
        self._lbl(frm,"Lens Make").grid(row=7,column=0,sticky="w",padx=10)
        self._lbl(frm,"Lens Model").grid(row=8,column=0,sticky="w",padx=10)
        self.lmake_e = self._entry(frm,self.lmake_var,7)
        self.lmod_e  = self._entry(frm,self.lmod_var,8)
        self.lmake_e.grid_remove(); self.lmod_e.grid_remove()

        # Date
        self._section(frm, "── DATE & TIME ──", 9)
        self.date_rand = tk.BooleanVar(value=True)
        tk.Checkbutton(frm, text="Random date (past 2 years)",
                       variable=self.date_rand, command=self._on_date,
                       bg=self.t["card"], fg=self.t["text"],
                       selectcolor=self.t["bg"],
                       activebackground=self.t["card"]).grid(
            row=10, column=0, columnspan=2, sticky="w", padx=8)
        self.date_var = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d %H:%M"))
        self.date_e = self._entry(frm, self.date_var, 11, col=0)
        self.date_e.grid(row=11,column=0,columnspan=2,padx=8,sticky="w")
        self.date_e.config(state="disabled")

        # GPS
        self._section(frm, "── GPS LOCATION ──", 12)
        gps_opts = ["Random city"]+list(FAKE_LOCATIONS.keys())+["Custom coordinates","No GPS"]
        self.gps_var = tk.StringVar(value="Random city")
        gcb = ttk.Combobox(frm, textvariable=self.gps_var,
                           values=gps_opts, state="readonly", width=34)
        gcb.grid(row=13,column=0,columnspan=2,padx=8,pady=2,sticky="ew")
        gcb.bind("<<ComboboxSelected>>", self._on_gps)
        self.lat_var = tk.StringVar(value="51.5074")
        self.lon_var = tk.StringVar(value="-0.1278")
        self._lbl(frm,"Lat").grid(row=14,column=0,sticky="w",padx=10)
        self._lbl(frm,"Lon").grid(row=15,column=0,sticky="w",padx=10)
        self.lat_e = self._entry(frm,self.lat_var,14)
        self.lon_e = self._entry(frm,self.lon_var,15)
        self.lat_e.grid_remove(); self.lon_e.grid_remove()

        # Extra
        self._section(frm, "── EXTRA FIELDS ──", 16)
        self.artist_var = tk.StringVar()
        self.copy_var   = tk.StringVar()
        self.desc_var   = tk.StringVar()
        for row, label, var in [(17,"Artist",self.artist_var),
                                 (18,"Copyright",self.copy_var),
                                 (19,"Description",self.desc_var)]:
            self._lbl(frm, label).grid(row=row, column=0, sticky="w", padx=10)
            self._entry(frm, var, row)

        # Buttons
        bf = tk.Frame(frm, bg=self.t["card"])
        bf.grid(row=20, column=0, columnspan=2, pady=14)
        b_apply = tk.Button(bf, text="Apply Spoof",
                  bg=self.t["btn_primary_bg"], fg="#000000",
                  relief="flat", padx=16, pady=6, cursor="hand2",
                  command=self._apply)
        b_apply.pack(side="left", padx=6)
        b_cancel = tk.Button(bf, text="Cancel",
                  bg=self.t["btn_muted_bg"], fg="#000000",
                  relief="flat", padx=16, pady=6, cursor="hand2",
                  command=self.destroy)
        b_cancel.pack(side="left", padx=6)
        self.bind("<Return>", lambda _: self._apply())
        self.bind("<Escape>", lambda _: self.destroy())

    def _on_device(self, _=None):
        custom = self.device_var.get() == "Custom…"
        (self.make_e.grid if custom else self.make_e.grid_remove)()
        (self.model_e.grid if custom else self.model_e.grid_remove)()

    def _on_lens(self, _=None):
        custom = self.lens_var.get() == "Custom…"
        (self.lmake_e.grid if custom else self.lmake_e.grid_remove)()
        (self.lmod_e.grid if custom else self.lmod_e.grid_remove)()

    def _on_date(self):
        self.date_e.config(state="normal" if not self.date_rand.get() else "disabled")

    def _on_gps(self, _=None):
        custom = self.gps_var.get() == "Custom coordinates"
        (self.lat_e.grid if custom else self.lat_e.grid_remove)()
        (self.lon_e.grid if custom else self.lon_e.grid_remove)()

    def _apply(self):
        dsel = self.device_var.get()
        if dsel == "Random":
            make, model = random.choice(FAKE_DEVICES)
        elif dsel == "Custom…":
            make, model = self.make_var.get(), self.model_var.get()
        else:
            parts = dsel.split(" ", 1)
            make, model = parts[0], parts[1] if len(parts)>1 else ""

        lsel = self.lens_var.get()
        if lsel == "Random":
            lens_make, lens_model = random.choice(FAKE_LENSES)
        elif lsel in ("None",""):
            lens_make = lens_model = None
        elif lsel == "Custom…":
            lens_make, lens_model = self.lmake_var.get(), self.lmod_var.get()
        else:
            p = lsel.split(" ",1)
            lens_make, lens_model = p[0], p[1] if len(p)>1 else ""

        if self.date_rand.get():
            fake_dt = datetime.now()-timedelta(days=random.randint(1,730),
                                               hours=random.randint(0,23))
        else:
            try:
                fake_dt = datetime.strptime(self.date_var.get(), "%Y-%m-%d %H:%M")
            except ValueError:
                messagebox.showerror("Invalid date","Use YYYY-MM-DD HH:MM"); return

        gsel = self.gps_var.get()
        add_gps = True; lat = lon = None
        if gsel == "Random city":
            _, (lat, lon) = random.choice(list(FAKE_LOCATIONS.items()))
            lat += random.uniform(-0.04,0.04); lon += random.uniform(-0.04,0.04)
        elif gsel == "No GPS":
            add_gps = False
        elif gsel == "Custom coordinates":
            try: lat, lon = float(self.lat_var.get()), float(self.lon_var.get())
            except: messagebox.showerror("Bad coords","Enter decimal lat, lon"); return
        elif gsel in FAKE_LOCATIONS:
            lat, lon = FAKE_LOCATIONS[gsel]
            lat += random.uniform(-0.04,0.04); lon += random.uniform(-0.04,0.04)

        self.result = dict(make=make, model=model, fake_dt=fake_dt,
                           software=random.choice(FAKE_SOFTWARE),
                           lens_make=lens_make, lens_model=lens_model,
                           artist=self.artist_var.get(),
                           copyright_=self.copy_var.get(),
                           description=self.desc_var.get(),
                           add_gps=add_gps, lat=lat, lon=lon)
        self.destroy()

# ── Restore Dialog ────────────────────────────────────────────────────────────

class RestoreDialog(tk.Toplevel):
    def __init__(self, parent, path: Path, theme):
        super().__init__(parent)
        self.t = theme; self.path = path
        self.title("Restore from Backup")
        self.configure(bg=self.t["bg"])
        self.resizable(False, False)
        self._build()
        self.grab_set(); self.transient(parent); self.wait_window()

    def _build(self):
        frm = tk.Frame(self, bg=self.t["card"], padx=16, pady=14)
        frm.pack(fill="both", expand=True, padx=2, pady=2)
        backups = list_backups(self.path)
        tk.Label(frm, text=f"Backups for  {self.path.name}",
                 font=("",13,"bold"), bg=self.t["card"],
                 fg=self.t["text"]).pack(anchor="w", pady=(0,8))
        if not backups:
            tk.Label(frm, text="No backups found.",
                     bg=self.t["card"], fg=self.t["subtext"]).pack()
            tk.Button(frm, text="Close", command=self.destroy,
                      bg=self.t["border"], fg=self.t["text"],
                      relief="flat", padx=12).pack(pady=8)
            return
        lb_f = tk.Frame(frm, bg=self.t["card"])
        lb_f.pack(fill="both", expand=True)
        sb = tk.Scrollbar(lb_f)
        sb.pack(side="right", fill="y")
        self.lb = tk.Listbox(lb_f, yscrollcommand=sb.set, selectmode="single",
                             width=52, height=8, font=("Menlo",11),
                             bg=self.t["bg"], fg=self.t["text"],
                             selectbackground=self.t["accent"],
                             relief="flat", bd=0)
        self.lb.pack(side="left", fill="both")
        sb.config(command=self.lb.yview)
        self.backup_paths = backups
        for bp in backups:
            parts = bp.stem.split("__")
            ts_str = parts[-1] if len(parts)>=3 else ""
            try: ts = datetime.strptime(ts_str,"%Y%m%d_%H%M%S").strftime("%Y-%m-%d  %H:%M:%S")
            except: ts = ts_str
            self.lb.insert("end", f"  {ts}   ({bp.stat().st_size/1024:.1f} KB)")
        self.lb.selection_set(0)
        bf = tk.Frame(frm, bg=self.t["card"])
        bf.pack(pady=10)
        for label, cmd, color in [
            ("Restore", self._restore, self.t["accent"]),
            ("Delete",  self._delete,  self.t["risk_high"]),
            ("Cancel",  self.destroy,  self.t["border"]),
        ]:
            tk.Button(bf, text=label, command=cmd,
                      bg=color, fg="white", relief="flat",
                      padx=12, pady=5, cursor="hand2").pack(side="left",padx=5)

    def _sel(self):
        s = self.lb.curselection()
        return self.backup_paths[s[0]] if s else None

    def _restore(self):
        bp = self._sel()
        if not bp: return
        if messagebox.askyesno("Restore", f"Restore from\n{bp.name}?"):
            shutil.copy2(str(bp), str(self.path))
            messagebox.showinfo("Restored","File restored successfully.")
            self.destroy()

    def _delete(self):
        bp = self._sel()
        if not bp: return
        if messagebox.askyesno("Delete","Permanently delete this backup?"):
            idx = self.backup_paths.index(bp)
            bp.unlink()
            self.backup_paths.pop(idx)
            self.lb.delete(idx)

# ── Compare Window ────────────────────────────────────────────────────────────

class CompareWindow(tk.Toplevel):
    def __init__(self, parent, theme):
        super().__init__(parent)
        self.t = theme
        self.title("Compare Two Photos")
        self.geometry("1050x640")
        self.configure(bg=self.t["bg"])
        self.paths = [None, None]
        self._build()
        self.transient(parent)

    def _build(self):
        hdr = tk.Frame(self, bg=self.t["header_bg"], pady=10)
        hdr.pack(fill="x")
        tk.Label(hdr, text="Compare Two Photos Side by Side",
                 font=("",14,"bold"), bg=self.t["header_bg"],
                 fg=self.t["header_fg"]).pack()
        tk.Label(hdr, text="Load a photo into each column · Highlight shows differences",
                 font=("",10), bg=self.t["header_bg"],
                 fg=self.t["header_sub"]).pack()

        cols = tk.Frame(self, bg=self.t["bg"])
        cols.pack(fill="both", expand=True, padx=16, pady=10)
        cols.columnconfigure(0, weight=1); cols.columnconfigure(1, weight=1)

        self.panels = []
        for i in range(2):
            pnl = tk.Frame(cols, bg=self.t["card"],
                           relief="flat", bd=1, padx=6, pady=6)
            pnl.grid(row=0, column=i, sticky="nsew", padx=6)
            pnl.columnconfigure(0, weight=1)
            pnl.rowconfigure(3, weight=1)

            label = "Photo A" if i==0 else "Photo B"
            tk.Label(pnl, text=label, font=("",13,"bold"),
                     bg=self.t["card"], fg=self.t["text"]).grid(
                row=0, column=0, pady=(6,2))
            tk.Button(pnl, text="Browse…",
                      bg=self.t["accent"], fg="white", relief="flat",
                      padx=10, pady=4, cursor="hand2",
                      command=lambda idx=i: self._load(idx)).grid(
                row=1, column=0, pady=(0,6))
            self.name_labels = getattr(self, "name_labels", [])
            nl = tk.Label(pnl, text="", font=("",9),
                          bg=self.t["card"], fg=self.t["subtext"])
            nl.grid(row=2, column=0)
            self.name_labels.append(nl)

            tree = ttk.Treeview(pnl, columns=("field","value"),
                                show="headings", height=18)
            tree.heading("field", text="Field")
            tree.heading("value", text="Value")
            tree.column("field", width=155, stretch=False)
            tree.column("value", width=265)
            sb2 = ttk.Scrollbar(pnl, command=tree.yview)
            tree.configure(yscrollcommand=sb2.set)
            tree.grid(row=3, column=0, sticky="nsew", padx=2, pady=2)
            sb2.grid(row=3, column=1, sticky="ns", pady=2)
            self.panels.append({"tree": tree})

        bot = tk.Frame(self, bg=self.t["bg"])
        bot.pack(pady=8)
        for label, cmd, bg_col in [
            ("Highlight Differences", self._highlight, self.t["btn_primary_bg"]),
            ("Clear",                 self._clear,     self.t["btn_muted_bg"]),
        ]:
            hover_col = self.t["accent_hover"] if bg_col == self.t["btn_primary_bg"] else self.t["btn_muted_hov"]
            btn = tk.Button(bot, text=label, command=cmd,
                      bg=bg_col, fg="#000000", relief="flat",
                      padx=14, pady=5, cursor="hand2")
            btn.pack(side="left", padx=6)
            btn.bind("<Enter>", lambda e, b=btn, h=hover_col: b.configure(bg=h))
            btn.bind("<Leave>", lambda e, b=btn, c=bg_col: b.configure(bg=c))
        self.bind("<Escape>", lambda _: self.destroy())
        self.status = tk.Label(self, text="Load two photos to begin.",
                               bg=self.t["bg"], fg=self.t["subtext"], font=("",10))
        self.status.pack(pady=(0,10))

    def _load(self, idx):
        exts = " ".join(f"*{e}" for e in IMAGE_EXTS)
        p = filedialog.askopenfilename(
            title=f"Select Photo {'A' if idx==0 else 'B'}",
            filetypes=[("Images", exts), ("All files","*.*")])
        if not p: return
        self.paths[idx] = Path(p)
        self.name_labels[idx].config(text=Path(p).name)
        self._refresh(idx)

    def _refresh(self, idx):
        tree = self.panels[idx]["tree"]
        tree.delete(*tree.get_children())
        rows = exif_to_rows(load_exif(self.paths[idx]))
        if not rows:
            tree.insert("","end",values=("(no EXIF)",""))
        for label, value in rows:
            tree.insert("","end",values=(label,value))

    def _highlight(self):
        if not all(self.paths):
            self.status.config(text="Load both photos first.",
                               fg=self.t["risk_med"]); return
        ra = dict(exif_to_rows(load_exif(self.paths[0])))
        rb = dict(exif_to_rows(load_exif(self.paths[1])))
        all_keys = set(ra)|set(rb)
        diffs = {k for k in all_keys if ra.get(k) != rb.get(k)}
        for idx, rd in enumerate([ra, rb]):
            tree = self.panels[idx]["tree"]
            tree.tag_configure("diff",  background="#fff3cd", foreground="#856404")
            tree.tag_configure("match", background="#d4edda", foreground="#155724")
            for item in tree.get_children():
                f = tree.item(item)["values"][0]
                tree.item(item, tags=("diff" if f in diffs else "match",))
        self.status.config(
            text=f"{len(diffs)} field(s) differ between the two photos.",
            fg=self.t["risk_med"])

    def _clear(self):
        for p in self.panels:
            for item in p["tree"].get_children():
                p["tree"].item(item, tags=())
        self.status.config(text="Highlights cleared.", fg=self.t["subtext"])

# ── Batch Window ──────────────────────────────────────────────────────────────


# ── Presets Dialog ────────────────────────────────────────────────────────────

class PresetsDialog(tk.Toplevel):
    """Save, load, and delete named spoof profiles."""
    def __init__(self, parent, theme, current_params=None):
        super().__init__(parent)
        self.t = theme
        self.title("Spoof Presets")
        self.geometry("420x380")
        self.configure(bg=self.t["bg"])
        self.result   = None        # set to params dict when user loads a preset
        self._current = current_params
        self.resizable(False, False)
        self._build()
        self.grab_set(); self.transient(parent); self.wait_window()

    def _build(self):
        t = self.t
        tk.Label(self, text="Saved Presets",
                 font=FF("body", 13, "bold"),
                 bg=t["card"], fg=t["text"]).pack(fill="x", padx=16, pady=(14,6))

        # List
        list_frm = tk.Frame(self, bg=t["card"])
        list_frm.pack(fill="both", expand=True, padx=16, pady=(0,8))
        sb = tk.Scrollbar(list_frm)
        sb.pack(side="right", fill="y")
        self.lb = tk.Listbox(list_frm, yscrollcommand=sb.set,
                             selectmode="single", height=10,
                             font=FF("body", 11),
                             bg=t["bg"], fg=t["text"],
                             selectbackground=t["btn_primary_bg"],
                             selectforeground="#000000",
                             relief="flat", bd=0)
        self.lb.pack(side="left", fill="both", expand=True)
        sb.config(command=self.lb.yview)
        self._refresh_list()

        # Save current params as new preset
        save_frm = tk.Frame(self, bg=t["card"])
        save_frm.pack(fill="x", padx=16, pady=(0,6))
        tk.Label(save_frm, text="Save current settings as:",
                 font=FF("small", 9), bg=t["card"],
                 fg=t["subtext"]).pack(anchor="w")
        entry_row = tk.Frame(save_frm, bg=t["card"])
        entry_row.pack(fill="x", pady=4)
        self.name_var = tk.StringVar(value="My Profile")
        tk.Entry(entry_row, textvariable=self.name_var,
                 bg=t["bg"], fg=t["text"],
                 insertbackground=t["text"],
                 relief="flat", bd=4, font=FF("body", 11)).pack(side="left", fill="x", expand=True)
        tk.Button(entry_row, text="Save",
                  command=self._save,
                  bg=t["btn_primary_bg"], fg="#000000",
                  relief="flat", padx=12, pady=4,
                  cursor="hand2", font=FF("body", 10)).pack(side="left", padx=(6,0))

        # Action buttons
        btn_frm = tk.Frame(self, bg=t["card"])
        btn_frm.pack(fill="x", padx=16, pady=(0,14))
        hover_map = {
            t["btn_green_bg"]: t["green_hover"],
            t["btn_muted_bg"]: t["btn_muted_hov"],
        }
        for label, cmd, color in [
            ("Load Selected", self._load,    t["btn_green_bg"]),
            ("Delete",        self._delete,  t["btn_muted_bg"]),
            ("Close",         self.destroy,  t["btn_muted_bg"]),
        ]:
            btn = tk.Button(btn_frm, text=label, command=cmd,
                      bg=color, fg="#000000", relief="flat",
                      padx=12, pady=6, cursor="hand2",
                      font=FF("body", 10))
            btn.pack(side="left", padx=(0,6))
            hov = hover_map.get(color, color)
            btn.bind("<Enter>", lambda e, b=btn, h=hov: b.configure(bg=h))
            btn.bind("<Leave>", lambda e, b=btn, c=color: b.configure(bg=c))
        self.bind("<Return>", lambda _: self._load())
        self.bind("<Escape>", lambda _: self.destroy())

    def _refresh_list(self):
        self.lb.delete(0, "end")
        self._preset_names = list(load_presets().keys())
        for name in self._preset_names:
            self.lb.insert("end", f"  {name}")

    def _save(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showwarning("Name required", "Enter a name for this preset.")
            return
        if not self._current:
            messagebox.showwarning("No settings", "Configure a spoof first.")
            return
        save_preset(name, self._current)
        self._refresh_list()

    def _load(self):
        sel = self.lb.curselection()
        if not sel:
            messagebox.showwarning("Nothing selected", "Select a preset to load.")
            return
        name    = self._preset_names[sel[0]]
        presets = load_presets()
        self.result = params_from_preset(presets[name])
        self.destroy()

    def _delete(self):
        sel = self.lb.curselection()
        if not sel: return
        name = self._preset_names[sel[0]]
        if messagebox.askyesno("Delete", f"Delete preset '{name}'?"):
            delete_preset(name)
            self._refresh_list()

class BatchWindow(tk.Toplevel):
    """Batch process a folder of images/PDFs/videos with a real progress bar."""
    def __init__(self, parent, theme):
        super().__init__(parent)
        self.t = theme
        self.title("Batch Process")
        self.geometry("660x560")
        self.configure(bg=self.t["bg"])
        self.resizable(False, False)
        self.transient(parent)
        self._run_btn = None
        self._build()

    def _build(self):
        t = self.t
        # Header
        hdr = tk.Frame(self, bg=t["nav_bg"],
                       highlightbackground=t["header_sep"],
                       highlightthickness=1)
        hdr.pack(fill="x")
        tk.Label(hdr, text="Batch Process",
                 font=FF("body", 13, "bold"),
                 bg=t["nav_bg"], fg=t["header_fg"],
                 pady=12).pack()

        body = tk.Frame(self, bg=t["card"], padx=20, pady=16)
        body.pack(fill="both", expand=True, padx=14, pady=14)
        body.columnconfigure(1, weight=1)

        def lbl(text, r):
            tk.Label(body, text=text, bg=t["card"],
                     fg=t["text"], font=FF("body", 11),
                     anchor="w").grid(row=r, column=0, sticky="w", pady=6, padx=(0,12))

        def browse_row(var, r, cmd):
            tk.Entry(body, textvariable=var,
                     bg=t["bg"], fg=t["text"],
                     insertbackground=t["text"],
                     relief="flat", bd=4,
                     font=FF("body", 10), width=34).grid(
                row=r, column=1, sticky="ew", padx=(0,6))
            tk.Button(body, text="Browse", command=cmd,
                      bg=t["btn_muted_bg"], fg="#000000",
                      relief="flat", padx=10, pady=4,
                      cursor="hand2", font=FF("body", 10)).grid(
                row=r, column=2)

        # Input folder
        lbl("Input Folder", 0)
        self.folder_var = tk.StringVar()
        browse_row(self.folder_var, 0, self._pick_folder)

        # Output folder
        lbl("Output Folder", 1)
        self.out_var = tk.StringVar()
        browse_row(self.out_var, 1, self._pick_out)

        # File types
        lbl("File Types", 2)
        type_frm = tk.Frame(body, bg=t["card"])
        type_frm.grid(row=2, column=1, columnspan=2, sticky="w")
        self.inc_images = tk.BooleanVar(value=True)
        self.inc_pdfs   = tk.BooleanVar(value=True)
        self.inc_videos = tk.BooleanVar(value=False)
        for var, label in [(self.inc_images, "Images"),
                           (self.inc_pdfs,   "PDFs"),
                           (self.inc_videos, "Videos")]:
            tk.Checkbutton(type_frm, text=label, variable=var,
                           bg=t["card"], fg=t["text"],
                           selectcolor=t["bg"],
                           activebackground=t["card"],
                           font=FF("body", 10)).pack(side="left", padx=(0,12))

        # Operation
        lbl("Operation", 3)
        op_frm = tk.Frame(body, bg=t["card"])
        op_frm.grid(row=3, column=1, columnspan=2, sticky="w")
        self.op_var = tk.StringVar(value="scrub")
        for val, label in [("scrub", "Scrub All"), ("scramble", "Scramble")]:
            tk.Radiobutton(op_frm, text=label, variable=self.op_var, value=val,
                           bg=t["card"], fg=t["text"],
                           selectcolor=t["bg"],
                           activebackground=t["card"],
                           font=FF("body", 10)).pack(side="left", padx=(0,14))

        # Progress bar
        lbl("Progress", 4)
        prog_frm = tk.Frame(body, bg=t["card"])
        prog_frm.grid(row=4, column=1, columnspan=2, sticky="ew", pady=(4,0))
        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(
            prog_frm, variable=self.progress_var,
            maximum=100, length=340, mode="determinate")
        self.progress_bar.pack(side="left", fill="x", expand=True)
        self.progress_lbl = tk.Label(prog_frm, text="",
                                     bg=t["card"], fg=t["subtext"],
                                     font=FF("small", 9), padx=8)
        self.progress_lbl.pack(side="left")

        # Log
        log_frm = tk.Frame(body, bg=t["bg"])
        log_frm.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=(10,0))
        body.rowconfigure(5, weight=1)
        sb = tk.Scrollbar(log_frm)
        sb.pack(side="right", fill="y")
        self.log_box = tk.Text(log_frm, height=8,
                               bg=t["bg"], fg=t["text"],
                               relief="flat", yscrollcommand=sb.set,
                               font=FF("mono", 9), state="disabled")
        self.log_box.pack(side="left", fill="both", expand=True)
        sb.config(command=self.log_box.yview)

        # Run button
        btn_frm = tk.Frame(self, bg=t["bg"])
        btn_frm.pack(fill="x", padx=14, pady=(0,14))
        self._run_btn = tk.Button(
            btn_frm, text="Run Batch",
            command=self._run,
            bg=t["btn_primary_bg"], fg="#000000",
            relief="flat", padx=24, pady=9,
            font=FF("body", 11), cursor="hand2")
        self._run_btn.pack(side="left")
        self._hover(self._run_btn,
                    t["btn_primary_bg"], t["accent_hover"],
                    "#000000", "#000000")
        self._reveal_btn = tk.Button(
            btn_frm, text="Reveal in Finder",
            command=self._reveal,
            bg=t["btn_muted_bg"], fg="#000000",
            relief="flat", padx=14, pady=9,
            font=FF("body", 11), cursor="hand2",
            state="disabled")
        self._reveal_btn.pack(side="left", padx=(8,0))
        self._hover(self._reveal_btn,
                    t["btn_muted_bg"], t["btn_muted_hov"],
                    "#000000", "#000000")
        self.bind("<Escape>", lambda _: self.destroy())
        self.bind("<Return>", lambda _: self._run() if str(self._run_btn["state"]) == "normal" else None)
        self._out_dir = None

    def _pick_folder(self):
        p = filedialog.askdirectory(title="Select Input Folder")
        if p:
            self.folder_var.set(p)
            # Auto-suggest output folder alongside input
            if not self.out_var.get():
                self.out_var.set(str(Path(p).parent / (Path(p).name + "_processed")))

    def _pick_out(self):
        p = filedialog.askdirectory(title="Select Output Folder")
        if p: self.out_var.set(p)

    def _reveal(self):
        if self._out_dir:
            subprocess.run(["open", str(self._out_dir)])

    def _log(self, msg):
        self.log_box.config(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.config(state="disabled")
        self.update_idletasks()

    def _run(self):
        folder = Path(self.folder_var.get().strip())
        out_dir = Path(self.out_var.get().strip())
        if not folder.exists():
            messagebox.showerror("Error", "Input folder not found."); return
        if not self.out_var.get().strip():
            messagebox.showerror("Error", "Choose an output folder."); return

        # Guard: input and output must not be the same directory.
        # Processing would overwrite source files mid-iteration.
        try:
            if folder.resolve() == out_dir.resolve():
                messagebox.showerror(
                    "Same Folder",
                    "Input and output folders cannot be the same.\n\n"
                    "Choose a different output folder to avoid "
                    "overwriting your original files while processing.")
                return
        except Exception:
            pass  # resolve() failure shouldn't block — fall through

        # Collect files by selected types
        exts = set()
        if self.inc_images.get(): exts |= IMAGE_EXTS
        if self.inc_pdfs.get():   exts |= PDF_EXTS
        if self.inc_videos.get(): exts |= VIDEO_EXTS
        files = sorted([f for f in folder.iterdir()
                        if f.suffix.lower() in exts])
        if not files:
            self._log("No matching files found in that folder."); return

        out_dir.mkdir(parents=True, exist_ok=True)
        self._out_dir = out_dir
        op = self.op_var.get()
        total = len(files)

        self._log(f"Found {total} file(s) — operation: {op}\n")
        self._run_btn.configure(state="disabled")
        self._reveal_btn.configure(state="disabled")
        self.progress_var.set(0)

        def worker():
            ok = fail = 0
            for i, f in enumerate(files, 1):
                out = out_dir / f.name
                ext = f.suffix.lower()
                try:
                    if ext in IMAGE_EXTS:
                        img = Image.open(f)
                        if op == "scrub":
                            img.copy().save(str(out), exif=b"", quality=95)
                            try: piexif.remove(str(out))
                            except: pass
                        else:
                            eb = build_exif(**random_params())
                            img.save(str(out), exif=eb, quality=95)
                    elif ext in PDF_EXTS:
                        if op == "scrub":
                            scrub_pdf(f, out)
                        else:
                            # PDFs: scrub only (no spoof metadata standard)
                            scrub_pdf(f, out)
                    elif ext in VIDEO_EXTS:
                        if op == "scrub":
                            scrub_video(f, out)
                        else:
                            scrub_video(f, out)
                    self.after(0, self._log, f"  OK   {f.name}")
                    ok += 1
                except Exception as e:
                    self.after(0, self._log, f"  FAIL {f.name}  —  {e}")
                    fail += 1
                pct = int(i / total * 100)
                self.after(0, self._update_progress, pct, i, total)
            self.after(0, self._on_done, ok, fail)

        threading.Thread(target=worker, daemon=True).start()

    def _update_progress(self, pct, done, total):
        self.progress_var.set(pct)
        self.progress_lbl.configure(text=f"{done}/{total}")

    def _on_done(self, ok, fail):
        self.progress_var.set(100)
        self._log(f"\nComplete — {ok} succeeded, {fail} failed.")
        self._run_btn.configure(state="normal")
        if ok:
            self._reveal_btn.configure(state="normal")

# ── Main App ──────────────────────────────────────────────────────────────────

class App:
    def __init__(self):
        Root = TkinterDnD.Tk if USE_DND else tk.Tk
        self.root = Root()
        self.root.title("Photo Metadata Tool")
        self.root.geometry("1100x740")
        self.root.minsize(860, 600)

        self.t = T

        self.current_path: Path = None
        self._exif_rows   = []
        self._risks       = []
        self._thumb_ref   = None
        self._toast_job   = None

        self._build_ui()
        self._bind_keys()
        self._apply_theme()
        self.root.mainloop()

    # ── Theme ─────────────────────────────────────────────────────────────────

    def _apply_theme(self):
        t = self.t
        self.root.configure(bg=t["bg"])
        # Treeview style
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview",
                        background=t["card"],
                        foreground=t["text"],
                        fieldbackground=t["card"],
                        rowheight=30,
                        font=FF("body", 11),
                        borderwidth=0,
                        relief="flat")
        style.configure("Treeview.Heading",
                        background=t["bg"],
                        foreground=t["subtext"],
                        font=FF("small", 9, "bold"),
                        relief="flat",
                        padding=(10, 6))
        style.map("Treeview",
                  background=[("selected", t["tree_sel"])],
                  foreground=[("selected", t["accent"])])
        style.configure("Vertical.TScrollbar",
                        background=t["card"],
                        troughcolor=t["card"],
                        arrowcolor=t["subtext"],
                        borderwidth=0)
        # Re-colour named widgets
        self._colour_widgets()
        # Refresh metadata display if photo loaded
        if self.current_path:
            self._update_risks()
            self._repopulate_tree()

    def _colour_widgets(self):
        t = self.t
        pairs = [
            (self.root,         t["bg"],       t["text"]),
            (self.hdr,          t["nav_bg"],   t["header_fg"]),
            (self.hdr_inner,    t["nav_bg"],   t["header_fg"]),
            (self.left_card,    t["card"],     t["text"]),
            (self.right_card,   t["card"],     t["text"]),
            (self.stats_card,   t["stats_bg"], t["text"]),
            (self.drop_frame,   t["drop_bg"],  t["drop_fg"]),
            (self.drop_label,   t["drop_bg"],  t["drop_fg"]),
            (self.drop_sub,     t["drop_bg"],  t["drop_fg"]),
            (self.drop_ext,     t["drop_bg"],  t["subtext"]),
            (self.file_lbl,     t["card"],     t["text"]),
            (self.bot_bar,      t["nav_bg"],   t["subtext"]),
            (self.status_lbl,   t["nav_bg"],   t["subtext"]),
            (self.risk_frame,   t["card"],     t["text"]),
            (self.risk_title,   t["card"],     t["text"]),
            (self.action_frm,   t["card"],     t["text"]),
            (self.action_lbl,   t["card"],     t["subtext"]),
            (self.thumb_lbl,    t["card"],     t["text"]),
            (self.shortcut_lbl, t["card"],     t["shortcut_fg"]),
        ]
        for widget, bg, fg in pairs:
            try: widget.configure(bg=bg, fg=fg)
            except: pass

        # Recolour action buttons
        # Primary buttons always black text (vivid bg colour, readable)
        muted_fg = "#000000"
        primary_colors = [
            (t["btn_primary_bg"], "#000000"),
            (t["btn_green_bg"],   "#000000"),
            (t["btn_amber_bg"],   "#000000"),
        ]
        util_color = (t["btn_muted_bg"], muted_fg)
        all_colors = primary_colors + [util_color] * 4
        for (btn, _), (bg, fg) in zip(self.action_btns, all_colors):
            try: btn.configure(bg=bg, fg=fg)
            except: pass

        # Stats pill badges
        for lbl in getattr(self, "_stat_pill_labels", []):
            try: lbl.configure(bg=t["stats_pill"], fg=t["text"])
            except: pass
        for lbl in getattr(self, "_stat_key_labels", []):
            try: lbl.configure(bg=t["stats_bg"], fg=t["subtext"])
            except: pass

        # Nav bar buttons
        self.recent_btn.configure(bg=t["nav_bg"], fg="#000000")

        # Drop zone border colour
        try:
            self.drop_frame.configure(
                highlightbackground=t["drop_border"])
        except: pass

    # ── UI build ──────────────────────────────────────────────────────────────

    def _build_ui(self):
        t = self.t
        # ── Header ─────────────────────────────────────────────────────────
        # iOS-style navigation bar
        self.hdr = tk.Frame(self.root, bg=t["nav_bg"])
        self.hdr.pack(fill="x")

        self.hdr_inner = tk.Frame(self.hdr, bg=t["nav_bg"], pady=12)
        self.hdr_inner.pack(fill="x", padx=16)

        # Left: recent menu styled as iOS bar button
        self.recent_btn = tk.Menubutton(
            self.hdr_inner, text="Recent",
            bg=t["nav_bg"], fg="#000000",
            relief="flat", cursor="hand2",
            font=FF("body", 11), padx=8)
        self.recent_btn.pack(side="left")
        self._build_recent_menu()

        # Centre: title
        tk.Label(self.hdr_inner,
                 text="Photo Metadata Tool",
                 font=FF("title", 14, "bold"),
                 bg=t["nav_bg"], fg=t["header_fg"]).pack(side="left", padx=16)

        badges = []
        if HEIC_OK: badges.append("HEIC")
        if USE_DND: badges.append("DnD")
        badges.append("v7")
        tk.Label(self.hdr_inner,
                 text=" · ".join(badges),
                 font=FF("small", 9),
                 bg=t["nav_bg"], fg=t["header_sub"]).pack(side="left")

        # Right: theme toggle as iOS bar button


        # Hair-line separator (iOS nav bar bottom)
        self.sep_line = tk.Frame(self.root, bg=t["header_sep"], height=1)
        self.sep_line.pack(fill="x")

        # ── Drop zone — iOS card style ─────────────────────────────────────
        outer = tk.Frame(self.root, bg=t["bg"])
        outer.pack(fill="x", padx=16, pady=(14, 0))
        self.drop_frame = tk.Frame(outer, bg=t["drop_bg"],
                                   cursor="hand2", pady=20,
                                   highlightbackground=t["drop_border"],
                                   highlightthickness=2)
        self.drop_frame.pack(fill="x")
        hint = "Drop a photo here" if USE_DND else "Tap to choose a photo"
        self.drop_label = tk.Label(
            self.drop_frame,
            text=hint,
            font=FF("body", 13, "bold"), bg=t["drop_bg"],
            fg=t["drop_fg"], cursor="hand2")
        self.drop_label.pack()
        self.drop_sub = tk.Label(
            self.drop_frame,
            text="Supports .jpg  .png  .heic  .tiff  .webp",
            font=FF("small", 9), bg=t["drop_bg"],
            fg=t["subtext"], cursor="hand2", pady=2)
        self.drop_sub.pack()
        exts_str = "  ·  ".join(sorted(IMAGE_EXTS))
        self.drop_ext = tk.Label(
            self.drop_frame, text=exts_str,
            font=FF("small", 9), bg=t["drop_bg"],
            fg=t["subtext"], cursor="hand2", pady=2)
        self.drop_ext.pack()
        for w in (self.drop_frame, self.drop_label, self.drop_sub, self.drop_ext):
            w.bind("<Button-1>", lambda _: self._browse())
            w.bind("<Enter>", lambda e: self.drop_frame.configure(bg=t["drop_hover_bg"]))
            w.bind("<Leave>", lambda e: self.drop_frame.configure(bg=t["drop_bg"]))
            if USE_DND:
                try:
                    w.drop_target_register(DND_FILES)
                    w.dnd_bind("<<Drop>>", self._on_drop)
                except Exception:
                    pass

        # ── Content — iOS grouped layout ───────────────────────────────────
        content = tk.Frame(self.root, bg=t["bg"])
        content.pack(fill="both", expand=True, padx=16, pady=14)
        content.columnconfigure(0, weight=5)
        content.columnconfigure(1, weight=2)
        content.rowconfigure(0, weight=1)

        # Left card — white on grouped bg (iOS pattern)
        self.left_card = tk.Frame(content, bg=t["card"],
                                  highlightbackground=t["separator"],
                                  highlightthickness=1)
        self.left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.left_card.rowconfigure(2, weight=1)
        self.left_card.columnconfigure(0, weight=1)

        # File name header — iOS large title style
        file_hdr = tk.Frame(self.left_card, bg=t["card"])
        file_hdr.grid(row=0, column=0, columnspan=2, sticky="ew",
                      padx=16, pady=(14, 6))
        self.file_lbl = tk.Label(file_hdr, text="No photo loaded",
                                 font=FF("heading", 13, "bold"),
                                 bg=t["card"], fg=t["text"], anchor="w")
        self.file_lbl.pack(anchor="w")

        # Thumbnail — centred, with soft padding
        self.thumb_lbl = tk.Label(self.left_card, bg=t["card"], pady=6)
        self.thumb_lbl.grid(row=1, column=0, columnspan=2)
        self.thumb_lbl.grid_remove()

        # Stats bar — pill badges
        self.stats_card = tk.Frame(self.left_card, bg=t["stats_bg"], pady=6)
        self.stats_card.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.stats_card.grid_remove()
        self.stats_vars = {}
        self._stat_pill_labels = []
        self._stat_key_labels  = []
        stats_inner = tk.Frame(self.stats_card, bg=t["stats_bg"])
        stats_inner.pack(anchor="w", padx=16)
        for key in ["Fields", "Risks", "Size", "Format"]:
            cell = tk.Frame(stats_inner, bg=t["stats_bg"])
            cell.pack(side="left", padx=(0, 20))
            kl = tk.Label(cell, text=key,
                          font=FF("small", 9), bg=t["stats_bg"],
                          fg=t["subtext"])
            kl.pack(anchor="w")
            self._stat_key_labels.append(kl)
            var = tk.StringVar(value="—")
            self.stats_vars[key] = var
            pill = tk.Label(cell, textvariable=var,
                            font=FF("body", 11, "bold"),
                            bg=t["stats_pill"], fg=t["text"],
                            padx=8, pady=2, relief="flat")
            pill.pack(anchor="w", pady=(2, 0))
            self._stat_pill_labels.append(pill)

        # Treeview
        self.tree = ttk.Treeview(self.left_card, columns=("field","value"),
                                 show="headings", height=18)
        self.tree.heading("field", text="Field", anchor="w")
        self.tree.heading("value", text="Value", anchor="w")
        self.tree.column("field", width=170, stretch=False, anchor="w")
        self.tree.column("value", width=400, anchor="w")
        tsb = ttk.Scrollbar(self.left_card, command=self.tree.yview)
        self.tree.configure(yscrollcommand=tsb.set)
        self.tree.grid(row=3, column=0, sticky="nsew", padx=(16,0), pady=(6,0))
        tsb.grid(row=3, column=1, sticky="ns", pady=(6,0), padx=(0,4))
        self.left_card.rowconfigure(3, weight=1)
        self.tree.bind("<Button-1>", self._on_tree_click)
        # Copy hint row
        hint_row = tk.Frame(self.left_card, bg=t["card"])
        hint_row.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4,8))
        tk.Label(hint_row, text="Click any row to copy its value to clipboard",
                 font=FF("small", 9), bg=t["card"],
                 fg=t["subtext"]).pack(side="left", padx=16)

        # Right card
        self.right_card = tk.Frame(content, bg=t["card"],
                                  highlightbackground=t["separator"],
                                  highlightthickness=1)
        self.right_card.grid(row=0, column=1, sticky="nsew")
        self._build_action_panel()
        self._build_risk_panel()

        # ── Bottom bar — iOS tab-bar feel ──────────────────────────────────
        self.bot_bar = tk.Frame(self.root, bg=t["nav_bg"],
                                highlightbackground=t["header_sep"],
                                highlightthickness=1)
        self.bot_bar.pack(fill="x", pady=(4, 0))

        btn_row = tk.Frame(self.bot_bar, bg=t["nav_bg"], pady=8)
        btn_row.pack(fill="x", padx=16)

        for label, cmd, tip in [
            ("Compare",       self._open_compare, "Compare metadata from two files side by side"),
            ("Batch Process", self._open_batch,   "Process an entire folder of files at once"),
        ]:
            btn = tk.Button(btn_row, text=label, command=cmd,
                            bg=t["btn_muted_bg"], fg="#000000",
                            relief="flat", padx=16, pady=6,
                            cursor="hand2", font=FF("body", 11))
            btn.pack(side="left", padx=(0, 8))
            self._hover(btn, t["btn_muted_bg"], t["btn_muted_hov"],
                        "#000000", "#000000")
            Tooltip(btn, tip, t)

        self.status_var = tk.StringVar(value="Ready")
        self.status_lbl = tk.Label(btn_row, textvariable=self.status_var,
                                   bg=t["nav_bg"], fg=t["subtext"],
                                   font=FF("small", 10))
        self.status_lbl.pack(side="left", padx=8)

        # Toast overlay (hidden, slides up from bottom)
        self.toast = tk.Label(self.root, font=FF("body", 11, "bold"),
                              padx=22, pady=10, relief="flat", bd=0)
        self._toast_alpha = 0

    def _build_action_panel(self):
        t = self.t
        self.action_frm = tk.Frame(self.right_card, bg=t["card"],
                                   padx=16, pady=16)
        self.action_frm.pack(fill="x")
        self.action_lbl = tk.Label(self.action_frm,
                                   text="Actions",
                                   font=FF("body", 12, "bold"),
                                   bg=t["card"], fg=t["text"])
        self.action_lbl.pack(anchor="w", pady=(0, 10))

        self.action_btns = []

        # Primary actions — full-width pill buttons, solid iOS colours
        primary = [
            ("Quick Scramble",  self._quick_scramble,
             t["btn_primary_bg"], t["accent_hover"],  "#000000"),
            ("Scrub All",       self._scrub,
             t["btn_green_bg"],   t["green_hover"],   "#000000"),
            ("Custom Spoof",   self._custom_spoof,
             t["btn_amber_bg"],   t["amber_hover"],   "#000000"),
        ]
        primary_tips = [
            "Instantly randomise all metadata — one click, no config",
            "Permanently strip all metadata from this file",
            "Replace metadata with custom fake values of your choice",
        ]
        for (label, cmd, bg, hov, fg), tip in zip(primary, primary_tips):
            fg = "#000000"
            btn = tk.Button(self.action_frm, text=label, command=cmd,
                            bg=bg, fg=fg, relief="flat",
                            pady=10, cursor="hand2",
                            font=FF("body", 11),
                            anchor="center")
            btn.pack(pady=(0, 8), fill="x")
            self._hover(btn, bg, hov, fg, fg)
            Tooltip(btn, tip, t)
            self.action_btns.append((btn, bg))

        # Section label for utility actions
        tk.Frame(self.action_frm, bg=t["border"], height=1).pack(
            fill="x", pady=(8, 10))
        tk.Label(self.action_frm, text="More",
                 font=FF("body", 11, "bold"),
                 bg=t["card"], fg=t["text"]).pack(
            anchor="w", pady=(0, 6))

        # Utility actions — muted grouped card (iOS inset grouped style)
        util_card = tk.Frame(self.action_frm, bg=t["btn_muted_bg"])
        util_card.pack(fill="x")

        utils = [
            ("Export Report",    self._export_report),
            ("Show in Finder",   self._reveal_finder),
            ("Restore Backup",   self._restore),
            ("Manage Presets",   self._manage_presets),
            ("Browse Photo",     self._browse),
        ]
        util_tips = [
            "Save metadata report as a .txt file and open it",
            "Reveal the current file in Finder",
            "Restore this file from a saved backup",
            "Save and reuse named spoof configurations",
            "Open a new photo, PDF, or video",
        ]
        for i, ((label, cmd), tip) in enumerate(zip(utils, util_tips)):
            btn = tk.Button(util_card, text=label, command=cmd,
                            bg=t["btn_muted_bg"], fg="#000000",
                            relief="flat", pady=10, cursor="hand2",
                            font=FF("body", 11), anchor="w", padx=14)
            btn.pack(fill="x")
            self._hover(btn, t["btn_muted_bg"], t["btn_muted_hov"],
                        t["btn_muted_fg"], t["btn_muted_fg"])
            Tooltip(btn, tip, t)
            self.action_btns.append((btn, t["btn_muted_bg"]))
            if i < len(utils) - 1:
                sep = tk.Frame(util_card, bg=t["inset_sep"], height=1)
                sep.pack(fill="x", padx=12)

        # Keyboard shortcuts
        tk.Frame(self.action_frm, bg=t["border"], height=1).pack(
            fill="x", pady=(12, 8))
        self.shortcut_lbl = tk.Label(
            self.action_frm,
            text="Cmd+O  Open       Cmd+S  Scramble\n"
                 "Cmd+E  Scrub       Cmd+Z  Restore\n"
                 "Cmd+B  Batch       Cmd+P  Presets\n"
                 "Cmd+D  Compare    Cmd+R  Export",
            font=FF("small", 9), bg=t["card"],
            fg=t["shortcut_fg"], justify="left")
        self.shortcut_lbl.pack(anchor="w")

    def _build_risk_panel(self):
        t = self.t
        # Divider
        tk.Frame(self.right_card, bg=t["border"], height=1).pack(fill="x", padx=14)
        self.risk_title = tk.Label(self.right_card, text="Privacy Risks",
                                   font=FF("body", 12, "bold"),
                                   bg=t["card"], fg=t["text"],
                                   anchor="w", padx=16, pady=10)
        self.risk_title.pack(fill="x")
        self.risk_frame = tk.Frame(self.right_card, bg=t["card"], padx=16, pady=8)
        self.risk_frame.pack(fill="both", expand=True)
        tk.Label(self.risk_frame, text="Load a photo to scan for risks.",
                 bg=t["card"], fg=t["subtext"],
                 font=FF("body", 11)).pack(anchor="w", pady=4)

    # ── Hover animation helper ───────────────────────────────────────────────

    def _hover(self, widget, bg, bg_hover, fg, fg_hover):
        """Bind smooth enter/leave colour transitions to a button."""
        widget.bind("<Enter>",  lambda e: widget.configure(bg=bg_hover, fg=fg_hover))
        widget.bind("<Leave>",  lambda e: widget.configure(bg=bg,       fg=fg))

    # ── Keyboard shortcuts ────────────────────────────────────────────────────

    def _bind_keys(self):
        bindings = {
            "<Command-o>": self._browse,
            "<Command-s>": self._quick_scramble,
            "<Command-e>": self._scrub,
            "<Command-z>": self._restore,
            "<Command-b>": self._open_batch,
            "<Command-p>": self._manage_presets,
            "<Command-d>": self._open_compare,
            "<Command-r>": self._export_report,
            "<Escape>":    lambda: None,   # placeholder — dialogs bind own Escape
        }
        for key, cmd in bindings.items():
            self.root.bind(key, lambda _, c=cmd: c())

    # ── Recent files ──────────────────────────────────────────────────────────

    def _show_queue_controls(self, total: int):
        """Show Next / Skip All buttons when multiple files are queued."""
        # Remove old controls if present
        for w in getattr(self, "_queue_widgets", []):
            try: w.destroy()
            except: pass
        self._queue_widgets = []
        t = self.t
        qf = tk.Frame(self.bot_bar, bg=t["nav_bg"])
        qf.pack(side="left", padx=(12, 0))
        self._queue_idx = 1

        def next_file():
            if self._queue_idx < len(self._file_queue):
                self._load_file(self._file_queue[self._queue_idx])
                self._queue_idx += 1
                lbl.config(text=f"File {self._queue_idx} of {total}")
                if self._queue_idx >= total:
                    for w in self._queue_widgets:
                        try: w.destroy()
                        except: pass

        lbl = tk.Label(qf, text=f"File 1 of {total}",
                       bg=t["nav_bg"], fg=t["subtext"],
                       font=FF("small", 9))
        lbl.pack(side="left", padx=(0, 6))
        nb = tk.Button(qf, text="Next", command=next_file,
                       bg=t["btn_muted_bg"], fg="#000000",
                       relief="flat", padx=10, pady=4,
                       cursor="hand2", font=FF("body", 10))
        nb.pack(side="left", padx=(0, 4))
        self._queue_widgets = [qf, lbl, nb]

    def _build_recent_menu(self):
        menu = tk.Menu(self.recent_btn, tearoff=0,
                       bg=self.t["card"], fg=self.t["text"])
        recent = load_recent()
        if recent:
            for p in recent:
                menu.add_command(label=Path(p).name,
                                 command=lambda x=p: self._load_photo(Path(x)))
            menu.add_separator()
            menu.add_command(label="Clear Recent",
                             command=lambda: RECENT_FILE.write_text("[]"))
        else:
            menu.add_command(label="No recent files", state="disabled")
        self.recent_btn.configure(menu=menu)

    # ── File loading ──────────────────────────────────────────────────────────

    def _browse(self):
        img_exts = " ".join(f"*{e}" for e in sorted(IMAGE_EXTS))
        pdf_exts = " ".join(f"*{e}" for e in sorted(PDF_EXTS))
        vid_exts = " ".join(f"*{e}" for e in sorted(VIDEO_EXTS))
        all_exts = " ".join(f"*{e}" for e in sorted(ALL_EXTS))
        paths = filedialog.askopenfilenames(
            title="Open File(s)",
            filetypes=[
                ("All supported", all_exts),
                ("Images",        img_exts),
                ("PDF",           pdf_exts),
                ("Video",         vid_exts),
                ("All files",     "*.*"),
            ])
        if not paths: return
        if len(paths) == 1:
            self._load_file(Path(paths[0]))
        else:
            # Queue multiple files — load first, show count
            self._file_queue = [Path(p) for p in paths]
            self._load_file(self._file_queue[0])
            self._toast(f"Loaded 1 of {len(paths)} — use Next to continue")
            self._show_queue_controls(len(paths))

    def _on_drop(self, event):
        # tkinterdnd2 returns space-separated paths, braces around paths with spaces
        raw = event.data.strip()
        # Split on spaces but respect {braced paths} from tkinterdnd2
        import re
        parts = re.findall(r"[{][^}]+[}]|[^\s]+", raw)
        paths = [Path(p.strip("{}")) for p in parts if p.strip("{}")]
        valid = [p for p in paths if p.exists()]
        if not valid: return
        if len(valid) == 1:
            self._load_file(valid[0])
        else:
            self._file_queue = valid
            self._load_file(valid[0])
            self._toast(f"Dropped {len(valid)} files — use Next to step through")
            self._show_queue_controls(len(valid))

    def _load_file(self, path: Path):
        """Universal loader — images, PDFs, and videos."""
        if not path.exists():
            self._toast(f"File not found: {path.name}", error=True); return

        ext = path.suffix.lower()
        self.current_path = path
        self.current_ext  = ext
        save_recent(path)
        self._build_recent_menu()

        if ext in PDF_EXTS:
            self._load_pdf(path)
        elif ext in VIDEO_EXTS:
            self._load_video(path)
        else:
            self._load_image(path)

        self.file_lbl.config(text=path.name)
        self.stats_card.grid()

    def _load_image(self, path: Path):
        try:
            img = Image.open(path)
        except Exception as e:
            self._toast(f"Cannot open image: {e}", error=True); return
        self._exif_rows = exif_to_rows(load_exif(path))
        self._risks     = get_risks(load_exif(path))
        self._update_thumbnail(img)
        self._repopulate_tree()
        self._update_risks()
        self._update_stats_generic(
            fields=len(self._exif_rows),
            risks=len(self._risks),
            size=path.stat().st_size,
            fmt=img.format or path.suffix.upper().lstrip("."))
        self._status(f"Loaded image: {path.name}")

    def _load_pdf(self, path: Path):
        rows = read_pdf_metadata(path)
        self._exif_rows = rows
        self._risks = [
            (f"Author: {v}", "medium", None, None)
            for k, v in rows if k == "Author" and v
        ] + [
            (f"Creator app: {v}", "medium", None, None)
            for k, v in rows if k == "Creator / App" and v
        ]
        self.thumb_lbl.grid_remove()
        self._repopulate_tree()
        self._update_risks()
        self._update_stats_generic(
            fields=len(rows),
            risks=len(self._risks),
            size=path.stat().st_size,
            fmt="PDF")
        self._status(f"Loaded PDF: {path.name}")

    def _load_video(self, path: Path):
        rows = read_video_metadata(path)
        self._exif_rows = rows
        self._risks = [
            (f"GPS in video: {v}", "high", None, None)
            for k, v in rows if k == "GPS Location"
        ] + [
            (f"Device: {v}", "medium", None, None)
            for k, v in rows if "Device" in k
        ]
        self.thumb_lbl.grid_remove()
        self._repopulate_tree()
        self._update_risks()
        self._update_stats_generic(
            fields=len(rows),
            risks=len(self._risks),
            size=path.stat().st_size,
            fmt=path.suffix.upper().lstrip("."))
        self._status(f"Loaded video: {path.name}")

    # Keep old name as alias so any existing callers still work
    def _load_photo(self, path: Path):
        self._load_file(path)

    def _update_thumbnail(self, img):
        thumb = img.copy()
        thumb.thumbnail((180,180))
        try:
            self._thumb_ref = ImageTk.PhotoImage(thumb)
            self.thumb_lbl.config(image=self._thumb_ref)
            self.thumb_lbl.grid()
        except Exception:
            self.thumb_lbl.grid_remove()

    def _update_stats(self, img, path: Path):
        self._update_stats_generic(
            fields=len(self._exif_rows),
            risks=len(self._risks),
            size=path.stat().st_size,
            fmt=img.format or path.suffix.upper().lstrip("."))

    def _update_stats_generic(self, fields, risks, size, fmt):
        self.stats_vars["Fields"].set(str(fields))
        self.stats_vars["Risks"].set(str(risks))
        self.stats_vars["Size"].set(f"{size/1024:.1f} KB")
        self.stats_vars["Format"].set(fmt or "—")

    def _repopulate_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.tree.tag_configure("high",   background=self.t["risk_bg_hi"],
                                foreground=self.t["risk_high"])
        self.tree.tag_configure("medium", background=self.t["risk_bg_med"],
                                foreground=self.t["risk_med"])
        self.tree.tag_configure("normal", background=self.t["card"],
                                foreground=self.t["text"])
        self.tree.tag_configure("alt",    background=self.t["row_alt"],
                                foreground=self.t["text"])
        if not self._exif_rows:
            self.tree.insert("","end",values=("(no EXIF data)",""),tags=("normal",))
            return
        for i, (label, value) in enumerate(self._exif_rows):
            if label in HIGH_RISK_FIELDS:   tag = "high"
            elif label in MEDIUM_RISK_FIELDS: tag = "medium"
            elif i % 2 == 0:                  tag = "alt"
            else:                             tag = "normal"
            self.tree.insert("","end", values=(label, value), tags=(tag,))

    def _update_risks(self):
        for w in self.risk_frame.winfo_children():
            w.destroy()
        t = self.t
        if not self._risks:
            ok_frm = tk.Frame(self.risk_frame, bg=t["card"], pady=8)
            ok_frm.pack(fill="x")
            tk.Label(ok_frm, text="No identifying data found",
                     font=FF("body", 10, "bold"),
                     bg=t["card"], fg=t["risk_low"]).pack()
            return

        has_high    = any(r[1] == "high" for r in self._risks)
        badge_color = t["risk_high"] if has_high else t["risk_med"]
        icon        = "HIGH" if has_high else "MED"

        # Summary badge
        summary = tk.Frame(self.risk_frame, bg=t["card"], pady=2)
        summary.pack(fill="x", pady=(0, 8))
        tk.Label(summary, text=f"{icon}  {len(self._risks)} risk(s) found",
                 font=FF("body", 10, "bold"),
                 bg=t["card"], fg=badge_color).pack(anchor="w")

        # Risk rows — iOS inset grouped style
        risk_card = tk.Frame(self.risk_frame, bg=t["btn_muted_bg"])
        risk_card.pack(fill="x")

        gps_lat = gps_lon = None
        for i, (risk_text, sev, lat, lon) in enumerate(self._risks):
            accent_c = t["risk_high"] if sev == "high" else t["risk_med"]
            row = tk.Frame(risk_card, bg=t["btn_muted_bg"], pady=6, padx=10)
            row.pack(fill="x")
            # Dot indicator
            tk.Label(row, text="-", font=FF("small", 9),
                     bg=t["btn_muted_bg"], fg=accent_c).pack(side="left", padx=(0, 6))
            tk.Label(row, text=risk_text,
                     font=FF("small", 9),
                     bg=t["btn_muted_bg"], fg=t["text"],
                     wraplength=155, justify="left").pack(side="left", anchor="w")
            if lat is not None:
                gps_lat, gps_lon = lat, lon
            # Inset separator
            if i < len(self._risks) - 1:
                tk.Frame(risk_card, bg=t["inset_sep"], height=1).pack(
                    fill="x", padx=10)

        # GPS → Maps — iOS blue link style
        if gps_lat is not None:
            maps_btn = tk.Button(
                self.risk_frame,
                text="Open in Apple Maps",
                command=lambda la=gps_lat, lo=gps_lon: webbrowser.open(
                    f"https://maps.apple.com/?ll={la},{lo}&q=Photo+Location"),
                bg=t["btn_muted_bg"], fg="#000000",
                relief="flat", padx=10, pady=6,
                cursor="hand2", font=FF("body", 10),
                anchor="w")
            maps_btn.pack(fill="x", pady=(8, 0))
            self._hover(maps_btn, t["btn_muted_bg"], t["btn_muted_hov"],
                        "#000000", "#000000")

    # ── Tree click-to-copy ────────────────────────────────────────────────────

    def _on_tree_click(self, event):
        item = self.tree.identify_row(event.y)
        if not item: return
        vals = self.tree.item(item)["values"]
        if len(vals) >= 2:
            self.root.clipboard_clear()
            self.root.clipboard_append(str(vals[1]))
            self._toast(f"Copied: {vals[1][:40]}")

    # ── Actions ───────────────────────────────────────────────────────────────

    def _require(self) -> bool:
        if not self.current_path:
            self._toast("Load a photo first.", error=True); return False
        return True

    def _save_as(self, suffix) -> Path | None:
        src = self.current_path
        default = src.with_name(f"{src.stem}_{suffix}{src.suffix}")
        out = filedialog.asksaveasfilename(
            title="Save as…", initialfile=default.name,
            initialdir=str(src.parent), defaultextension=src.suffix,
            filetypes=[("Image", f"*{src.suffix}"),("All files","*.*")])
        return Path(out) if out else None

    def _quick_scramble(self):
        if not self._require(): return
        self.root.config(cursor="watch"); self.root.update_idletasks()
        out = self._save_as("scrambled")
        if not out: return
        backup_file(self.current_path)
        p = random_params()
        try:
            eb = build_exif(**p)
            Image.open(self.current_path).save(str(out), exif=eb, quality=95)
        except Exception as e:
            self._toast(f"Error: {e}", error=True); return
        self._load_photo(out)
        self._toast(f"⚡ Scrambled → {out.name}")

    def _scrub(self):
        if not self._require(): return
        self.root.config(cursor="watch"); self.root.update_idletasks()
        ext = getattr(self, "current_ext", self.current_path.suffix.lower())
        out = self._save_as("scrubbed")
        if not out: return
        backup_file(self.current_path)

        # Capture before rows for diff
        before_rows = list(self._exif_rows)

        try:
            if ext in PDF_EXTS:
                scrub_pdf(self.current_path, out)
            elif ext in VIDEO_EXTS:
                scrub_video(self.current_path, out)
            else:
                img = Image.open(self.current_path)
                img.copy().save(str(out), exif=b"", quality=95)
                try: piexif.remove(str(out))
                except: pass
        except Exception as e:
            self._toast(f"Error: {e}", error=True); return

        self.root.config(cursor="arrow")
        self._load_file(out)

        # Show diff window after scrub
        after_rows = list(self._exif_rows)
        if before_rows:
            self._show_diff(before_rows, after_rows,
                            title=f"Scrub Result — {out.name}")
        self._toast(f"Scrubbed → {out.name}")

    def _custom_spoof(self):
        if not self._require(): return
        self.root.config(cursor="watch"); self.root.update_idletasks()
        dlg = SpoofDialog(self.root, self.t)
        if not dlg.result: return
        out = self._save_as("spoofed")
        if not out: return
        backup_file(self.current_path)
        before_rows = list(self._exif_rows)
        try:
            eb = build_exif(**dlg.result)
            Image.open(self.current_path).save(str(out), exif=eb, quality=95)
        except Exception as e:
            self._toast(f"Error: {e}", error=True); return
        self.root.config(cursor="arrow")
        self._last_spoof_params = dlg.result
        self._load_file(out)
        after_rows = list(self._exif_rows)
        self._show_diff(before_rows, after_rows, title=f"Spoof Result — {out.name}")
        self._toast(f"Spoofed → {out.name}")

    def _manage_presets(self):
        """Open presets manager; optionally load a profile into spoof dialog."""
        result = self._open_presets(current_params=getattr(self, "_last_spoof_params", None))
        if result:
            # User loaded a preset — apply it immediately as a spoof
            if not self._require(): return
            out = self._save_as("spoofed")
            if not out: return
            backup_file(self.current_path)
            before_rows = list(self._exif_rows)
            try:
                eb = build_exif(**result)
                Image.open(self.current_path).save(str(out), exif=eb, quality=95)
            except Exception as e:
                self._toast(f"Error: {e}", error=True); return
            self._load_file(out)
            after_rows = list(self._exif_rows)
            self._show_diff(before_rows, after_rows, title=f"Preset Applied — {out.name}")
            self._toast(f"Preset applied → {out.name}")

    def _export_report(self):
        if not self._require(): return
        out = export_report(self.current_path, self._exif_rows, self._risks)
        subprocess.run(["open", str(out)])
        self._toast(f"Report saved: {out.name}")

    def _reveal_finder(self):
        if not self._require(): return
        subprocess.run(["open", "-R", str(self.current_path)])

    def _restore(self):
        if not self._require(): return
        RestoreDialog(self.root, self.current_path, self.t)
        exif = load_exif(self.current_path)
        self._exif_rows = exif_to_rows(exif)
        self._risks     = get_risks(exif)
        self._repopulate_tree()
        self._update_risks()
        self._toast("↩ Backup restored")

    def _open_compare(self):
        CompareWindow(self.root, self.t)

    def _open_batch(self):
        BatchWindow(self.root, self.t)

    def _open_presets(self, current_params=None):
        dlg = PresetsDialog(self.root, self.t, current_params)
        return dlg.result  # returns loaded params or None

    def _show_diff(self, before_rows, after_rows, title="Before / After"):
        """Pop a compact diff window showing what changed."""
        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry("700x440")
        win.configure(bg=self.t["bg"])
        win.transient(self.root)
        t = self.t

        tk.Label(win, text=title,
                 font=FF("body", 12, "bold"),
                 bg=t["nav_bg"], fg=t["header_fg"],
                 pady=10).pack(fill="x")

        cols = tk.Frame(win, bg=t["bg"])
        cols.pack(fill="both", expand=True, padx=14, pady=10)
        cols.columnconfigure(0, weight=1)
        cols.columnconfigure(1, weight=1)

        before_map = dict(before_rows)
        after_map  = dict(after_rows)
        all_labels = list(dict.fromkeys(
            [r[0] for r in before_rows] + [r[0] for r in after_rows]))

        for col_idx, (heading, data_map, color) in enumerate([
            ("Before", before_map, t["risk_bg_hi"]),
            ("After",  after_map,  t["risk_bg_low"]),
        ]):
            frm = tk.Frame(cols, bg=t["card"],
                           highlightbackground=t["separator"],
                           highlightthickness=1)
            frm.grid(row=0, column=col_idx, sticky="nsew",
                     padx=(0 if col_idx else 0, 6 if col_idx == 0 else 0))
            tk.Label(frm, text=heading,
                     font=FF("body", 11, "bold"),
                     bg=t["card"], fg=t["text"],
                     pady=8).pack(fill="x", padx=10)
            tk.Frame(frm, bg=t["separator"], height=1).pack(fill="x")

            tree = ttk.Treeview(frm, columns=("field","value"),
                                show="headings", height=14)
            tree.heading("field", text="Field",  anchor="w")
            tree.heading("value", text="Value",  anchor="w")
            tree.column("field", width=140, stretch=False)
            tree.column("value", width=180)
            tree.tag_configure("changed", background=color)
            tree.tag_configure("gone",    background=t["risk_bg_hi"],
                               foreground=t["risk_high"])
            tree.tag_configure("added",   background=t["risk_bg_low"],
                               foreground=t["risk_low"])

            sb = ttk.Scrollbar(frm, command=tree.yview)
            tree.configure(yscrollcommand=sb.set)
            tree.pack(side="left", fill="both", expand=True, padx=(6,0), pady=6)
            sb.pack(side="right", fill="y", pady=6)

            for label in all_labels:
                bv = before_map.get(label, "")
                av = after_map.get(label, "")
                val = data_map.get(label, "")
                if bv and not av:
                    tag = ("gone",)
                elif av and not bv:
                    tag = ("added",)
                elif bv != av:
                    tag = ("changed",)
                else:
                    tag = ()
                tree.insert("", "end", values=(label, val or "—"), tags=tag)

        changed = sum(1 for l in all_labels
                      if before_map.get(l,"") != after_map.get(l,""))
        tk.Label(win,
                 text=f"{changed} field(s) changed   "
                      f"{len(before_rows)} before   {len(after_rows)} after",
                 font=FF("small", 9),
                 bg=t["bg"], fg=t["subtext"]).pack(pady=(0,6))
        tk.Button(win, text="Close", command=win.destroy,
                  bg=t["btn_muted_bg"], fg="#000000",
                  relief="flat", padx=16, pady=6,
                  cursor="hand2", font=FF("body", 10)).pack(pady=(0,10))

    # ── Toast notification ────────────────────────────────────────────────────

    def _toast(self, msg, error=False):
        t = self.t
        bg = t["risk_high"] if error else t["toast_bg"]
        self.toast.configure(text=msg, bg=bg, fg=t["toast_fg"])
        # Cancel any running dismissal
        if self._toast_job:
            self.root.after_cancel(self._toast_job)
        # Slide in from bottom
        self.toast.place(relx=0.5, rely=1.0, anchor="s")
        self.toast.lift()
        self._toast_slide(0)

    def _toast_slide(self, step):
        """Animate the toast sliding up into view."""
        target = 0.965
        start  = 1.02
        steps  = 8
        rely   = start + (target - start) * (step / steps)
        self.toast.place_configure(rely=rely)
        if step < steps:
            self.root.after(18, lambda: self._toast_slide(step + 1))
        else:
            self._toast_job = self.root.after(2600, self._toast_dismiss)

    def _toast_dismiss(self):
        """Slide the toast back down out of view."""
        self._toast_slide_out(0)

    def _toast_slide_out(self, step):
        steps = 6
        start = 0.965; end = 1.05
        rely  = start + (end - start) * (step / steps)
        self.toast.place_configure(rely=rely)
        if step < steps:
            self.root.after(18, lambda: self._toast_slide_out(step + 1))
        else:
            self.toast.place_forget()

    def _status(self, msg):
        self.status_var.set(msg)

# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    App()
