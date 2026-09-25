from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from .download import download_file, extract_zip, safe_filename, validate_zip
from .rededor import PacsError, archive_status_url, get_studies, parse_viewer_url, wait_for_archive
from .dicom import MODALITIES, print_inspection, write_inventory, export_images


def _study_label(study: dict) -> str:
    return str(study.get("description") or study.get("studyDescription") or study.get("studyId") or "PACS study")


def _select(studies: list[dict], index: int | None) -> dict:
    if index is not None:
        if index < 1 or index > len(studies):
            raise PacsError(f"--study must be between 1 and {len(studies)}.")
        return studies[index - 1]
    if len(studies) == 1:
        return studies[0]
    if not sys.stdin.isatty():
        raise PacsError(f"The URL returned {len(studies)} studies; specify --study N.")
    print(f"Found {len(studies)} studies:")
    for i, study in enumerate(studies, 1):
        print(f"  {i}. {_study_label(study)}")
    while True:
        try:
            n = int(input("Select study: "))
            if 1 <= n <= len(studies):
                return studies[n - 1]
        except ValueError:
            pass
        print("Invalid selection.")


def _bar(done: int, total: int) -> None:
    if total:
        pct = min(100, int(done * 100 / total))
        width = 30
        filled = int(width * pct / 100)
        print(f"\rDownloading [{'#' * filled}{'.' * (width-filled)}] {pct:3d}%", end="", flush=True)
    else:
        print(f"\rDownloading {done / (1024*1024):.1f} MiB", end="", flush=True)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "inspect":
        ip = argparse.ArgumentParser(prog="pacs-download inspect", description="Inspect DICOM objects without reading pixel data.")
        ip.add_argument("path", type=Path)
        ip.add_argument("--csv", type=Path, help="Write a per-instance CSV inventory.")
        a = ip.parse_args(argv[1:])
        try:
            print_inspection(a.path)
            if a.csv:
                write_inventory(a.path, a.csv.expanduser())
                print(f"Inventory: {a.csv.expanduser().resolve()}")
            return 0
        except (RuntimeError, FileNotFoundError) as exc:
            print(f"Error: {exc}", file=sys.stderr); return 1
    if argv and argv[0] == "export":
        ep = argparse.ArgumentParser(prog="pacs-download export", description="Export DICOM pixel data to ordinary images.")
        ep.add_argument("path", type=Path)
        ep.add_argument("-o", "--output", type=Path, help="Output directory (default: <input>_export).")
        ep.add_argument("--format", choices=["jpg", "png"], default="jpg")
        ep.add_argument("--quality", type=int, default=95, help="JPEG quality, 1-100 (default: 95).")
        a = ep.parse_args(argv[1:])
        if not 1 <= a.quality <= 100:
            ep.error("--quality must be between 1 and 100")
        try:
            result = export_images(a.path, a.output, a.format, a.quality)
            print(f"Exported images: {result['images']}")
            print(f"Skipped/unexportable DICOMs: {len(result['skipped'])}")
            print(f"Output: {result['output'].resolve()}")
            print(f"Manifest: {result['manifest'].resolve()}")
            if result['skipped']:
                print("\nSkipped:")
                for f, reason in result['skipped'][:20]: print(f"  {f}: {reason}")
                if len(result['skipped']) > 20: print(f"  ... and {len(result['skipped']) - 20} more")
            return 0 if result['images'] else 2
        except (RuntimeError, FileNotFoundError) as exc:
            print(f"Error: {exc}", file=sys.stderr); return 1
    if argv and argv[0] == "modalities":
        print("DICOM modality abbreviations (common subset):")
        for code, name in MODALITIES.items(): print(f"  {code:4} {name}")
        return 0
    p = argparse.ArgumentParser(description="Download an authorized Rede D'Or PACS study archive.")
    p.add_argument("url", nargs="?", help="Viewer URL. Omit to enter it without terminal echo.")
    p.add_argument("-o", "--output", type=Path, help="Output ZIP path or directory.")
    p.add_argument("--study", type=int, help="1-based study number if the URL returns multiple studies.")
    p.add_argument("--extract", action="store_true", help="Extract the ZIP after validation.")
    p.add_argument("--keep-zip", action="store_true", help="With --extract, keep the ZIP as well.")
    args = p.parse_args(argv)

    try:
        viewer_url = args.url or getpass.getpass("Paste PACS viewer URL: ")
        ctx = parse_viewer_url(viewer_url)
        studies = get_studies(ctx)
        study = _select(studies, args.study)
        label = _study_label(study)
        print(f"Study: {label}")

        status_url = archive_status_url(ctx, study)
        last = {"value": None}
        def archive_progress(status, pct):
            state = (status, pct)
            if state != last["value"]:
                suffix = f" ({pct}%)" if pct is not None else ""
                print(f"Archive: {status or 'processing'}{suffix}")
                last["value"] = state
        signed_url = wait_for_archive(status_url, progress=archive_progress)

        default_name = safe_filename(label) + ".zip"
        if args.output and args.output.suffix.lower() == ".zip":
            output = args.output.expanduser()
        else:
            directory = (args.output or Path.cwd()).expanduser()
            directory.mkdir(parents=True, exist_ok=True)
            output = directory / default_name
        output.parent.mkdir(parents=True, exist_ok=True)

        download_file(signed_url, output, _bar)
        print()
        validate_zip(output)
        print(f"Saved: {output.resolve()}")

        if args.extract:
            extract_dir = output.with_suffix("")
            extract_zip(output, extract_dir)
            print(f"Extracted: {extract_dir.resolve()}")
            if not args.keep_zip:
                output.unlink()
                print("ZIP removed after extraction.")
        return 0
    except PacsError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
