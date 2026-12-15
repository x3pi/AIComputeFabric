"""Download authoritative open-source residential BIM/CAD benchmark dossiers locally.

Downloads open-licensed international benchmark files into `reference_dossiers/raw/`
(git-ignored binary storage) and verifies magic bytes / non-empty headers.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(HERE, "raw")
USER_AGENT = "AI-Architect-Benchmark-Fetcher/1.0"


BENCHMARKS: list[dict[str, Any]] = [
    # 1. KIT AC20-FZK-Haus (IFC4 2-storey residential pitched-roof house)
    {
        "group": "kit_fzk_haus",
        "filename": "AC20-FZK-Haus.ifc",
        "kind": "ifc",
        "urls": [
            "https://raw.githubusercontent.com/ibpsa/project1-wp-2-2-bim/master/IFC_Files/MISC/AC20-FZK-Haus.ifc",
        ],
        "source_note": "KIT/IAI AC20-FZK-Haus IFC4 reference house via IBPSA Project 1",
    },
    # 2. buildingSMART Duplex Apartment (Multi-discipline Residential BIM + COBie + Product Submittals)
    {
        "group": "buildingsmart_duplex",
        "filename": "Duplex_A_20110907.ifc",
        "kind": "ifc",
        "urls": [
            "https://media.githubusercontent.com/media/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/Duplex_A_20110907.ifc",
        ],
        "source_note": "buildingSMART Community Sample Test Files — Duplex Architectural",
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "Duplex_Electrical_20121207.ifc",
        "kind": "ifc",
        "urls": [
            "https://media.githubusercontent.com/media/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/Duplex_Electrical_20121207.ifc",
        ],
        "source_note": "buildingSMART Duplex Electrical IFC",
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "Duplex_M_20111024_ROOMS_AND_SPACES.ifc",
        "kind": "ifc",
        "urls": [
            "https://media.githubusercontent.com/media/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/Duplex_M_20111024_ROOMS_AND_SPACES.ifc",
        ],
        "source_note": "buildingSMART Duplex Rooms & Spaces IFC",
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "2012-03-23-Duplex-Design.xlsx",
        "kind": "zip",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/2012-03-23-Duplex-Design.xlsx",
        ],
        "source_note": "COBie Design Spreadsheet",
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "2012-03-23-Duplex-Handover.xlsx",
        "kind": "zip",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/2012-03-23-Duplex-Handover.xlsx",
        ],
        "source_note": "COBie Handover Spreadsheet",
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "README.md",
        "kind": "text",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/README.md",
        ],
        "source_note": "buildingSMART Duplex README",
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "2020-11-11-DuplexArc.jpg",
        "kind": "jpg",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/2020-11-11-DuplexArc.jpg",
        ],
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "2020-11-11-DuplexEle.jpg",
        "kind": "jpg",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/2020-11-11-DuplexEle.jpg",
        ],
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "2020-11-11-DuplexMec.jpg",
        "kind": "jpg",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/2020-11-11-DuplexMec.jpg",
        ],
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "2020-11-11-DuplexPlu.jpg",
        "kind": "jpg",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/2020-11-11-DuplexPlu.jpg",
        ],
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "0762x2032Door_ProductData.pdf",
        "kind": "pdf",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/document/0762x2032Door_ProductData.pdf",
        ],
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "Window819x759_ProductData.pdf",
        "kind": "pdf",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/document/Window819x759_ProductData.pdf",
        ],
    },
    {
        "group": "buildingsmart_duplex",
        "filename": "PanelBoard.pdf",
        "kind": "pdf",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Duplex%20Apartment/document/PanelBoard.pdf",
        ],
    },
    # 3. IfcOpenShell OpenHouse (programmatic OpenBIM house reference)
    {
        "group": "ifcopenshell_openhouse",
        "filename": "IfcOpenHouse.ifc",
        "kind": "ifc",
        "urls": [
            "https://raw.githubusercontent.com/cvillagrasa/IfcOpenHouse/main/ifc/IfcOpenHouse.ifc",
            "https://raw.githubusercontent.com/cvillagrasa/IfcOpenHouse/master/ifc/IfcOpenHouse.ifc",
        ],
        "source_note": "IfcOpenShell programmatic IfcOpenHouse.ifc",
    },
    # 4. buildingSMART Schependomlaan (Residential apartment QA BCF + overview)
    {
        "group": "buildingsmart_schependomlaan",
        "filename": "README.md",
        "kind": "text",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Schependomlaan/README.md",
        ],
    },
    {
        "group": "buildingsmart_schependomlaan",
        "filename": "schependomlaan.jpg",
        "kind": "jpg",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Schependomlaan/schependomlaan.jpg",
        ],
    },
    {
        "group": "buildingsmart_schependomlaan",
        "filename": "ROOT-Compleet_interne_modelkwaliteit.bcfzip",
        "kind": "zip",
        "urls": [
            "https://raw.githubusercontent.com/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Schependomlaan/Design%20model%20IFC/ROOT-Compleet%20interne%20modelkwaliteit.bcfzip",
            "https://media.githubusercontent.com/media/buildingsmart-community/Community-Sample-Test-Files/main/IFC%202.3.0.1%20(IFC%202x3)/Schependomlaan/Design%20model%20IFC/ROOT-Compleet%20interne%20modelkwaliteit.bcfzip",
        ],
        "source_note": "buildingSMART Schependomlaan internal BIM quality BCF issues archive",
    },
    # 5. Open-Source Architectural Drawing Set Standards
    {
        "group": "cad_drawing_standards",
        "filename": "standards.md",
        "kind": "text",
        "urls": [
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/main/docs/standards.md",
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/master/docs/standards.md",
        ],
    },
    {
        "group": "cad_drawing_standards",
        "filename": "architecture.md",
        "kind": "text",
        "urls": [
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/main/docs/architecture.md",
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/master/docs/architecture.md",
        ],
    },
    {
        "group": "cad_drawing_standards",
        "filename": "drawing-set.png",
        "kind": "png",
        "urls": [
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/main/docs/figures/drawing-set.png",
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/master/docs/figures/drawing-set.png",
        ],
    },
    {
        "group": "cad_drawing_standards",
        "filename": "floors.png",
        "kind": "png",
        "urls": [
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/main/docs/figures/floors.png",
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/master/docs/figures/floors.png",
        ],
    },
    {
        "group": "cad_drawing_standards",
        "filename": "plan-to-model.png",
        "kind": "png",
        "urls": [
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/main/docs/figures/plan-to-model.png",
            "https://raw.githubusercontent.com/Mhrnqaruni/architectural-design-pipeline/master/docs/figures/plan-to-model.png",
        ],
    },
]


def _validate_header(head: bytes, kind: str) -> bool:
    if len(head) < 16:
        return False
    if kind == "ifc":
        return b"ISO-10303-21;" in head[:512]
    if kind == "zip":
        return head.startswith(b"PK")
    if kind == "pdf":
        return head.startswith(b"%PDF")
    if kind == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "jpg":
        return head.startswith(b"\xff\xd8\xff")
    return True


def _download_one(entry: dict[str, Any]) -> dict[str, Any]:
    dest_dir = os.path.join(RAW_DIR, entry["group"])
    os.makedirs(dest_dir, exist_ok=True)
    dest_path = os.path.join(dest_dir, entry["filename"])
    kind = entry["kind"]

    if os.path.isfile(dest_path) and os.path.getsize(dest_path) > 64:
        with open(dest_path, "rb") as rf:
            head = rf.read(512)
        if _validate_header(head, kind):
            return {
                "group": entry["group"],
                "filename": entry["filename"],
                "path": os.path.relpath(dest_path, HERE),
                "bytes": os.path.getsize(dest_path),
                "status": "cached",
                "url": entry["urls"][0],
            }

    last_err = ""
    for url in entry["urls"]:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
                if not _validate_header(data[:512], kind):
                    last_err = f"Invalid {kind} header from {url} (size={len(data)})"
                    continue
                with open(dest_path, "wb") as wf:
                    wf.write(data)
                return {
                    "group": entry["group"],
                    "filename": entry["filename"],
                    "path": os.path.relpath(dest_path, HERE),
                    "bytes": len(data),
                    "status": "downloaded",
                    "url": url,
                }
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = f"{url}: {exc}"

    return {
        "group": entry["group"],
        "filename": entry["filename"],
        "path": os.path.relpath(dest_path, HERE),
        "bytes": 0,
        "status": "failed",
        "error": last_err,
    }


def main() -> int:
    os.makedirs(RAW_DIR, exist_ok=True)
    results = []
    for item in BENCHMARKS:
        res = _download_one(item)
        results.append(res)
        tag = "OK" if res["status"] in ("downloaded", "cached") else "FAIL"
        print(f"[{tag}] {res['group']}/{res['filename']} ({res['bytes']} B) - {res['status']}")
        if tag == "FAIL":
            print("  err:", res.get("error"))

    summary_path = os.path.join(RAW_DIR, "DOWNLOAD_SUMMARY.json")
    with open(summary_path, "w", encoding="utf-8") as sf:
        json.dump(results, sf, ensure_ascii=False, indent=2)

    failed = [r for r in results if r["status"] == "failed"]
    print(f"Summary: {len(results) - len(failed)}/{len(results)} valid benchmarks ready -> {summary_path}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
