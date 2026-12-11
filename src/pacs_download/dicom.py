from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

try:
    import pydicom
except ImportError:  # pragma: no cover
    pydicom = None

MODALITIES = {
    "CT": "Computed Tomography (Tomografia Computadorizada)",
    "MR": "Magnetic Resonance (Ressonância Magnética)",
    "US": "Ultrasound (Ultrassonografia)",
    "CR": "Computed Radiography (Radiografia Computadorizada)",
    "DX": "Digital Radiography (Radiografia Digital)",
    "MG": "Mammography (Mamografia)",
    "XA": "X-Ray Angiography (Angiografia por raios X)",
    "RF": "Radio Fluoroscopy (Fluoroscopia)",
    "NM": "Nuclear Medicine (Medicina Nuclear)",
    "PT": "Positron Emission Tomography (PET)",
    "ES": "Endoscopy (Endoscopia)",
    "XC": "External-camera Photography (Fotografia por câmera externa)",
    "OP": "Ophthalmic Photography (Fotografia Oftálmica)",
    "ECG": "Electrocardiography (Eletrocardiografia)",
    "SR": "Structured Report (Relatório Estruturado DICOM)",
    "PR": "Presentation State (Estado de Apresentação)",
    "SEG": "Segmentation (Segmentação)",
    "DOC": "Document (Documento encapsulado)",
    "OT": "Other (Outro)",
}


def modality_name(code: str | None) -> str:
    code = (code or "?").upper()
    return MODALITIES.get(code, "Unknown / modality not in local dictionary")


def _require_pydicom() -> None:
    if pydicom is None:
        raise RuntimeError("DICOM inspection requires pydicom. Reinstall pacs-download with its current dependencies.")


def _files(path: Path):
    if path.is_file():
        yield path
    else:
        yield from sorted(p for p in path.rglob("*") if p.is_file())


def inspect_path(path: Path) -> dict:
    _require_pydicom()
    path = path.expanduser()
    if not path.exists():
        raise FileNotFoundError(path)
    groups = defaultdict(lambda: {"files": 0, "sop": Counter(), "descriptions": Counter()})
    invalid = []
    total = 0
    for f in _files(path):
        try:
            ds = pydicom.dcmread(str(f), stop_before_pixels=True, force=False)
        except Exception:
            invalid.append(f)
            continue
        total += 1
        modality = str(getattr(ds, "Modality", "?") or "?")
        series_uid = str(getattr(ds, "SeriesInstanceUID", "") or f.parent)
        key = (modality, series_uid)
        g = groups[key]
        g["files"] += 1
        g["sop"][str(getattr(ds, "SOPClassUID", "Unknown"))] += 1
        desc = str(getattr(ds, "SeriesDescription", "") or "")
        if desc:
            g["descriptions"][desc] += 1
    return {"dicom_files": total, "non_dicom_files": invalid, "groups": groups}


def print_inspection(path: Path) -> None:
    result = inspect_path(path)
    print(f"DICOM files: {result['dicom_files']}")
    print(f"Non-DICOM/unreadable files: {len(result['non_dicom_files'])}")
    for (modality, _uid), g in sorted(result["groups"].items(), key=lambda x: (x[0][0], str(x[0][1]))):
        desc = g["descriptions"].most_common(1)[0][0] if g["descriptions"] else "(no SeriesDescription)"
        print(f"\n{modality} — {modality_name(modality)}")
        print(f"  Series: {desc}")
        print(f"  Instances: {g['files']}")
        for sop, n in g["sop"].most_common():
            try:
                name = pydicom.uid.UID(sop).name
            except Exception:
                name = sop
            print(f"  SOP Class: {name} ({n})")
    if result["non_dicom_files"]:
        print("\nNon-DICOM/unreadable:")
        for f in result["non_dicom_files"][:20]:
            print(f"  {f}")
        if len(result["non_dicom_files"]) > 20:
            print(f"  ... and {len(result['non_dicom_files']) - 20} more")


def write_inventory(path: Path, output: Path) -> None:
    _require_pydicom()
    rows = []
    for f in _files(path.expanduser()):
        try:
            ds = pydicom.dcmread(str(f), stop_before_pixels=True, force=False)
        except Exception:
            continue
        sop = str(getattr(ds, "SOPClassUID", "") or "")
        try:
            sop_name = pydicom.uid.UID(sop).name
        except Exception:
            sop_name = sop
        rows.append({
            "file": str(f), "modality": str(getattr(ds, "Modality", "") or ""),
            "series_description": str(getattr(ds, "SeriesDescription", "") or ""),
            "series_number": str(getattr(ds, "SeriesNumber", "") or ""),
            "instance_number": str(getattr(ds, "InstanceNumber", "") or ""),
            "sop_class": sop_name, "series_instance_uid": str(getattr(ds, "SeriesInstanceUID", "") or ""),
        })
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else ["file","modality","series_description","series_number","instance_number","sop_class","series_instance_uid"])
        w.writeheader(); w.writerows(rows)


def _series_number(ds) -> int:
    try:
        return int(getattr(ds, "SeriesNumber", 10**9))
    except (TypeError, ValueError):
        return 10**9


def _series_folder_name(ds) -> str:
    """Readable, filesystem-safe folder name for a series, e.g. '0003_Sag T2 LOMB'."""
    import re
    desc = str(getattr(ds, "SeriesDescription", "") or "").strip()
    desc = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", desc).strip(" ._") or "series"
    num = _series_number(ds)
    return f"{num:04d}_{desc}" if num != 10**9 else desc


def export_images(path: Path, output: Path | None = None, image_format: str = "jpg", quality: int = 95) -> dict:
    """Export renderable DICOM pixel data to ordinary image files plus manifest.csv."""
    _require_pydicom()
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("DICOM export requires Pillow. Reinstall pacs-download with current dependencies.") from exc

    path = path.expanduser()
    if not path.exists():
        raise FileNotFoundError(path)
    output = (output or (path.parent / f"{path.name}_export")).expanduser()
    images_dir = output / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    candidates = []
    skipped = []
    for f in _files(path):
        try:
            ds = pydicom.dcmread(str(f), force=False)
        except Exception as exc:
            skipped.append((f, f"unreadable DICOM: {exc}"))
            continue
        if "PixelData" not in ds:
            skipped.append((f, "no PixelData"))
            continue
        candidates.append((f, ds))

    def sort_key(item):
        f, ds = item
        try:
            inst = int(getattr(ds, "InstanceNumber", 10**9))
        except (TypeError, ValueError):
            inst = 10**9
        return (_series_number(ds), str(getattr(ds, "SeriesInstanceUID", "")), inst, f.name)

    rows = []
    exported = 0
    series_dirs: dict[str, Path] = {}
    series_counts: dict[str, int] = {}
    ext = "jpg" if image_format.lower() in {"jpg", "jpeg"} else "png"
    for f, ds in sorted(candidates, key=sort_key):
        uid = str(getattr(ds, "SeriesInstanceUID", "") or "")
        if uid not in series_dirs:
            base = _series_folder_name(ds)
            name, n = base, 2
            while name in {d.name for d in series_dirs.values()}:
                name, n = f"{base}_{n}", n + 1
            series_dirs[uid] = images_dir / name
            series_counts[uid] = 0
        series_dir = series_dirs[uid]
        try:
            arr = ds.pixel_array
            frames = arr if int(getattr(ds, "NumberOfFrames", 1) or 1) > 1 else [arr]
            for frame_no, frame in enumerate(frames, 1):
                # Secondary Capture / VL images are commonly MONOCHROME or RGB/YBR.
                if frame.ndim == 2:
                    import numpy as np
                    a = frame.astype(np.float32)
                    lo, hi = float(a.min()), float(a.max())
                    if hi > lo:
                        a = (a - lo) * (255.0 / (hi - lo))
                    else:
                        a = np.zeros_like(a)
                    a = a.astype(np.uint8)
                    if str(getattr(ds, "PhotometricInterpretation", "")).upper() == "MONOCHROME1":
                        a = 255 - a
                    image = Image.fromarray(a, mode="L")
                else:
                    # pydicom pixel_array converts supported YBR data to RGB.
                    image = Image.fromarray(frame.astype("uint8"))
                    if image.mode not in ("RGB", "L"):
                        image = image.convert("RGB")

                exported += 1
                series_counts[uid] += 1
                suffix = f"_f{frame_no:04d}" if len(frames) > 1 else ""
                name = f"{series_counts[uid]:04d}{suffix}.{ext}"
                series_dir.mkdir(parents=True, exist_ok=True)
                dest = series_dir / name
                if ext == "jpg":
                    image.save(dest, format="JPEG", quality=quality)
                else:
                    image.save(dest, format="PNG")
                sop = str(getattr(ds, "SOPClassUID", "") or "")
                try:
                    sop_name = pydicom.uid.UID(sop).name
                except Exception:
                    sop_name = sop
                rows.append({
                    "exported_file": str(dest.relative_to(output)),
                    "dicom_file": str(f),
                    "modality": str(getattr(ds, "Modality", "") or ""),
                    "sop_class": sop_name,
                    "series_description": str(getattr(ds, "SeriesDescription", "") or ""),
                    "series_instance_uid": uid,
                    "instance_number": str(getattr(ds, "InstanceNumber", "") or ""),
                    "frame_number": frame_no,
                    "study_date": str(getattr(ds, "StudyDate", "") or ""),
                })
        except Exception as exc:
            skipped.append((f, f"pixel export failed: {exc}"))

    fields = ["exported_file", "dicom_file", "modality", "sop_class", "series_description", "series_instance_uid", "instance_number", "frame_number", "study_date"]
    manifest = output / "manifest.csv"
    with manifest.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields); w.writeheader(); w.writerows(rows)

    return {"output": output, "images": exported, "skipped": skipped, "manifest": manifest}
