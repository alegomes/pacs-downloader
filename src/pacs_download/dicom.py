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
