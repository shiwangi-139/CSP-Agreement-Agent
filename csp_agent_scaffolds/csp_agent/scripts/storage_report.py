"""
scripts/storage_report.py
Read-only report of what the document vault holds and where the space goes, so
we can decide whether to zip, shrink, or clean up. Changes nothing, writes
nothing, prints no CSP personal data beyond the folder names already on disk.

    python -m scripts.storage_report
    python -m scripts.storage_report --top 40      # show more CSP folders

Space it reports:
  - total size + file count
  - by extension (PDF/JPG/PNG are already compressed; TXT/XML/TIFF are not)
  - by vault area: current docs vs archive subfolders (expired / unreadable /
    rejected / _originals / _staging / _portal_rejected)
  - the biggest CSP folders

A rough zip estimate: already-compressed bytes save ~3%, the rest ~55%. This is
an estimate, not a promise - it tells us whether zipping is worth it at all.
"""
import argparse
from collections import defaultdict
from pathlib import Path

from app.vault import ROOT

ALREADY_COMPRESSED = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".gif", ".zip", ".mp4", ".heic"}
ARCHIVE_DIRS = {"expired", "unreadable", "rejected", "_originals", "_staging", "_portal_rejected"}


def human(n: int) -> str:
    x = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if x < 1024 or unit == "TB":
            return f"{x:.1f} {unit}"
        x /= 1024


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=20, help="how many biggest CSP folders to list")
    args = ap.parse_args()

    if not ROOT.exists():
        raise SystemExit(f"storage root not found: {ROOT}")

    total_bytes = total_files = 0
    by_ext = defaultdict(lambda: [0, 0])          # ext -> [bytes, count]
    by_area = defaultdict(lambda: [0, 0])         # "current" | archive dir name -> [bytes, count]
    per_csp = defaultdict(int)                     # top-level folder -> bytes
    compressed_bytes = loose_bytes = 0

    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        total_bytes += size
        total_files += 1
        ext = path.suffix.lower() or "(none)"
        by_ext[ext][0] += size
        by_ext[ext][1] += 1

        rel = path.relative_to(ROOT)
        parts = rel.parts
        top = parts[0] if len(parts) > 1 else "(root files)"
        per_csp[top] += size
        area = next((p for p in parts if p in ARCHIVE_DIRS), "current")
        by_area[area][0] += size
        by_area[area][1] += 1

        if ext in ALREADY_COMPRESSED:
            compressed_bytes += size
        else:
            loose_bytes += size

    est_zip = int(compressed_bytes * 0.97 + loose_bytes * 0.45)   # bytes AFTER zipping
    est_saved = total_bytes - est_zip

    print(f"\nVault: {ROOT}")
    print(f"Total: {human(total_bytes)} in {total_files:,} files\n")

    print("By file type:")
    for ext, (b, c) in sorted(by_ext.items(), key=lambda kv: -kv[1][0])[:12]:
        tag = "already compressed" if ext in ALREADY_COMPRESSED else "compressible"
        print(f"  {ext:8} {human(b):>10}  {c:>7,} files   ({tag})")

    print("\nBy vault area:")
    for area, (b, c) in sorted(by_area.items(), key=lambda kv: -kv[1][0]):
        label = "current (live, keep loose)" if area == "current" else f"archive: {area}"
        print(f"  {label:34} {human(b):>10}  {c:>7,} files")

    print(f"\nBiggest {args.top} CSP folders:")
    for name, b in sorted(per_csp.items(), key=lambda kv: -kv[1])[:args.top]:
        print(f"  {human(b):>10}   {name}")

    archive_total = sum(b for a, (b, c) in by_area.items() if a != "current")
    print("\n--- what this means ---")
    print(f"Already-compressed (PDF/JPG/PNG...): {human(compressed_bytes)} "
          f"({compressed_bytes*100//max(total_bytes,1)}% of all) - zipping barely helps these")
    print(f"Compressible (TXT/XML/TIFF...):      {human(loose_bytes)}")
    print(f"Rough size if everything were zipped: {human(est_zip)}  "
          f"(saves ~{human(est_saved)}, {est_saved*100//max(total_bytes,1)}%)")
    print(f"Archive subfolders (expired/rejected/_originals...): {human(archive_total)} "
          f"- safe to zip or clean up without touching live docs")
    print("\nNothing was changed. This is a report only.\n")


if __name__ == "__main__":
    main()
