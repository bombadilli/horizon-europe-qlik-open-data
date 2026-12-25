#!/usr/bin/env python3
"""
Check whether the official Horizon Europe CORDIS ZIP archive has changed via
HTTP HEAD metadata and, when updated (or forced), consolidate its 4 core JSON
files into `cordis-horizon-europe-consolidated.zip` alongside `cordis-latest.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

CORDIS_URL = "https://cordis.europa.eu/data/cordis-HORIZONprojects-json.zip"
TMP_ZIP_PATH = Path("/tmp/cordis-HORIZONprojects-json.zip")
REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_ZIP_NAME = "cordis-horizon-europe-consolidated.zip"
OUTPUT_ZIP_PATH = REPO_ROOT / OUTPUT_ZIP_NAME
METADATA_PATH = REPO_ROOT / "cordis-latest.json"
MAX_SIZE_MB = 95.0
USER_AGENT = "HorizonDashboardMirror/1.0"


def safe_int(value, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(str(value).strip())
    except (ValueError, TypeError):
        return default


def set_github_output(key: str, value: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as fh:
        fh.write(f"{key}={value}\n")


def compute_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def fetch_source_headers(url: str) -> dict[str, str | int | None]:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        last_modified = resp.headers.get("Last-Modified")
        etag = resp.headers.get("ETag")
        content_length_raw = resp.headers.get("Content-Length")
        content_length = int(content_length_raw) if content_length_raw and content_length_raw.isdigit() else None
        return {
            "lastModified": last_modified,
            "etag": etag,
            "contentLength": content_length,
        }


def load_existing_metadata(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def inspect_consolidated_zip(zip_path: Path) -> dict[str, int]:
    mapping = {
        "project.json": "projects",
        "organization.json": "organizations",
        "euroSciVoc.json": "keywords",
        "legalBasis.json": "legalBases",
    }
    counts: dict[str, int] = {}
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member, key in mapping.items():
            payload = json.loads(zf.read(member))
            counts[key] = len(payload)
    return counts


def write_metadata(headers: dict[str, str | int | None], counts: dict[str, int], generated_at: str | None = None) -> dict:
    file_bytes = OUTPUT_ZIP_PATH.stat().st_size
    sha256 = compute_sha256(OUTPUT_ZIP_PATH)
    metadata = {
        "schemaVersion": 1,
        "programme": "HORIZON EUROPE",
        "sourceUrl": CORDIS_URL,
        "sourceLastModified": headers.get("lastModified"),
        "sourceEtag": headers.get("etag"),
        "sourceContentLength": headers.get("contentLength"),
        "generatedAt": generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "file": OUTPUT_ZIP_NAME,
        "bytes": file_bytes,
        "sha256": sha256,
        "counts": counts,
    }
    METADATA_PATH.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote metadata -> {METADATA_PATH}")
    return metadata


def download_cordis_zip(url: str, destination: Path) -> None:
    print(f"Downloading {url} -> {destination} ...")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, open(destination, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        received = 0
        last_pct = -1
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            received += len(chunk)
            if total > 0:
                pct = int(received * 100 / total)
                if pct >= last_pct + 10:
                    last_pct = pct
                    print(f"  {pct}% ({received / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB)")
    print(f"Downloaded {destination.stat().st_size / (1024 * 1024):.2f} MB")


def parse_cordis_zip(src_zip: Path):
    projects = []
    orgs = []
    keywords = []
    legal_bases = []

    with zipfile.ZipFile(src_zip, "r") as zf:
        project_files = [
            info
            for info in zf.infolist()
            if not info.is_dir()
            and info.filename.lower().startswith("project")
            and info.filename.endswith(".json")
        ]
        print(f"Found {len(project_files)} project JSON files in archive.")

        skipped = 0
        for idx, info in enumerate(project_files, start=1):
            try:
                raw = zf.read(info.filename)
                data = json.loads(raw)
                if not data or not isinstance(data, dict):
                    continue

                project_id = safe_int(data.get("id"))
                acronym = data.get("acronym")
                prj = {
                    "id": project_id,
                    "acronym": acronym,
                    "title": data.get("title"),
                    "startDate": data.get("startDate") or "",
                    "endDate": data.get("endDate") or "",
                    "totalCost": data.get("totalCost") or 0,
                    "ecMaxContribution": data.get("ecMaxContribution") or 0,
                    "topics": "",
                    "status": data.get("status") or "",
                    "fundingScheme": "",
                    "objective": data.get("objective") or "",
                    "legalBasis": "",
                    "frameworkProgramme": data.get("frameworkProgramme") or "HORIZON",
                }

                rels = data.get("relations") or {}
                associations = rels.get("associations") or []
                for assoc in associations:
                    if not isinstance(assoc, dict):
                        continue
                    attr = assoc.get("attributes") or {}
                    attr_type = attr.get("type")

                    if attr_type == "relatedLegalBasis":
                        code = assoc.get("code") or ""
                        title = assoc.get("title") or ""
                        prj["legalBasis"] = code
                        if code and title:
                            legal_bases.append(
                                {
                                    "legalBasis": code,
                                    "title": title,
                                    "projectID": project_id,
                                    "uniqueProgrammePart": False,
                                }
                            )
                    elif attr_type == "relatedTopic":
                        code = assoc.get("code") or ""
                        prj["topics"] = f"{prj['topics']};{code}" if prj["topics"] else code
                    elif attr_type == "relatedMasterCall":
                        prj["masterCall"] = assoc.get("identifier") or assoc.get("title") or assoc.get("code") or ""
                    elif attr_type == "relatedSubCall":
                        prj["subCall"] = assoc.get("identifier") or assoc.get("title") or assoc.get("code") or ""
                    elif assoc.get("contenttype") == "organization":
                        org = {
                            "organisationID": safe_int(assoc.get("id")),
                            "name": assoc.get("legalName") or "",
                            "shortName": assoc.get("shortName") or "",
                            "country": "",
                            "city": "",
                            "ecContribution": attr.get("ecContribution") or "0",
                            "role": attr_type or "",
                            "projectID": project_id,
                            "SME": attr.get("sme") or "false",
                            "active": "",
                            "activityType": "",
                            "contactForm": "",
                            "contentUpdateDate": "",
                            "endOfParticipation": "",
                            "geolocation": "",
                            "netEcContribution": attr.get("netEcContribution") or "0",
                            "nutsCode": "",
                            "order": safe_int(attr.get("order")),
                            "organizationURL": "",
                            "postCode": "",
                            "projectAcronym": acronym,
                            "rcn": 0,
                            "street": "",
                            "totalCost": attr.get("totalCost") or "0",
                            "vatNumber": assoc.get("vatNumber") or "",
                        }

                        address = assoc.get("address")
                        if isinstance(address, dict):
                            if address.get("city"):
                                org["city"] = address["city"]
                            if address.get("isoCode"):
                                org["country"] = address["isoCode"]
                            elif address.get("euCode"):
                                org["country"] = address["euCode"]
                            elif address.get("country"):
                                org["country"] = address["country"]
                            if address.get("postalCode"):
                                org["postCode"] = address["postalCode"]

                        org_rels = assoc.get("relations")
                        if isinstance(org_rels, dict):
                            org_assocs = org_rels.get("associations") or []
                            address_rels = [
                                a for a in org_assocs if isinstance(a, dict) and a.get("contenttype") == "address"
                            ]
                            if address_rels:
                                addr = address_rels[0]
                                if addr.get("isoCode"):
                                    org["country"] = addr["isoCode"]
                                elif addr.get("euCode"):
                                    org["country"] = addr["euCode"]
                                elif addr.get("country"):
                                    org["country"] = addr["country"]
                                if addr.get("city"):
                                    org["city"] = addr["city"]

                            org_cats = org_rels.get("categories") or []
                            for cat in org_cats:
                                if (
                                    isinstance(cat, dict)
                                    and (cat.get("attributes") or {}).get("classification") == "organizationActivityType"
                                ):
                                    org["activityType"] = (cat.get("code") or "").replace("/", "")
                                    break

                        orgs.append(org)

                categories = rels.get("categories") or []
                schemes = [
                    c
                    for c in categories
                    if isinstance(c, dict)
                    and (c.get("attributes") or {}).get("classification") == "projectFundingSchemeCategory"
                ]
                if schemes:
                    prj["fundingScheme"] = (schemes[0].get("code") or "").replace("/", "")

                for cat in categories:
                    if (
                        isinstance(cat, dict)
                        and (cat.get("attributes") or {}).get("classification") == "euroSciVoc"
                    ):
                        keywords.append(
                            {
                                "projectID": project_id,
                                "euroSciVocCode": cat.get("code"),
                                "euroSciVocPath": cat.get("displayCode"),
                                "euroSciVocTitle": cat.get("title"),
                                "euroSciVocDescription": "",
                            }
                        )

                projects.append(prj)
            except Exception:
                skipped += 1

            if idx % 5000 == 0:
                print(f"  Parsed {idx} / {len(project_files)} projects...")

        print(f"Finished parsing. Skipped {skipped} unreadable/invalid files.")

    return projects, orgs, keywords, legal_bases


def write_consolidated_zip(out_zip: Path, projects, orgs, keywords, legal_bases) -> float:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    print(f"Writing consolidated ZIP -> {out_zip} ...")
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name, payload in (
            ("project.json", projects),
            ("organization.json", orgs),
            ("euroSciVoc.json", keywords),
            ("legalBasis.json", legal_bases),
        ):
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            zf.writestr(name, encoded)
            print(f"  Added {name}: {len(payload):,} rows, {len(encoded) / (1024 * 1024):.2f} MB raw")

    size_mb = out_zip.stat().st_size / (1024 * 1024)
    print(f"Final consolidated ZIP size: {size_mb:.2f} MB")
    return size_mb


def is_unchanged(existing: dict | None, headers: dict[str, str | int | None]) -> bool:
    if not existing or not OUTPUT_ZIP_PATH.exists():
        return False
    return (
        existing.get("sourceLastModified") == headers.get("lastModified")
        and existing.get("sourceEtag") == headers.get("etag")
        and existing.get("sourceContentLength") == headers.get("contentLength")
        and headers.get("lastModified") is not None
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Check and mirror Horizon Europe CORDIS ZIP.")
    parser.add_argument("--force", action="store_true", help="Force rebuild even if CORDIS headers are unchanged.")
    parser.add_argument(
        "--init-metadata",
        action="store_true",
        help="Initialize cordis-latest.json from live HEAD headers and the existing local ZIP.",
    )
    args = parser.parse_args()

    print(f"Checking upstream CORDIS headers: {CORDIS_URL}")
    headers = fetch_source_headers(CORDIS_URL)
    print(
        f"Upstream -> Last-Modified: {headers.get('lastModified')} | "
        f"ETag: {headers.get('etag')} | Content-Length: {headers.get('contentLength')}"
    )

    if args.init_metadata:
        if not OUTPUT_ZIP_PATH.exists():
            print(f"ERROR: {OUTPUT_ZIP_PATH} does not exist.", file=sys.stderr)
            return 1
        counts = inspect_consolidated_zip(OUTPUT_ZIP_PATH)
        print(f"Existing ZIP counts -> {counts}")
        write_metadata(headers, counts)
        return 0

    existing = load_existing_metadata(METADATA_PATH)
    if not args.force and is_unchanged(existing, headers):
        print(
            f"CORDIS dataset is already up to date (Last-Modified: {headers.get('lastModified')}). "
            "Skipping download."
        )
        set_github_output("changed", "false")
        return 0

    try:
        download_cordis_zip(CORDIS_URL, TMP_ZIP_PATH)
        projects, orgs, keywords, legal_bases = parse_cordis_zip(TMP_ZIP_PATH)
        counts = {
            "projects": len(projects),
            "organizations": len(orgs),
            "keywords": len(keywords),
            "legalBases": len(legal_bases),
        }
        print(f"Counts -> {counts}")
        size_mb = write_consolidated_zip(OUTPUT_ZIP_PATH, projects, orgs, keywords, legal_bases)
        if size_mb >= MAX_SIZE_MB:
            print(
                f"ERROR: Output ZIP ({size_mb:.2f} MB) is >= {MAX_SIZE_MB:.0f} MB GitHub safety threshold!",
                file=sys.stderr,
            )
            return 2
        write_metadata(headers, counts)
        set_github_output("changed", "true")
        set_github_output("last_modified", str(headers.get("lastModified") or "unknown"))
        return 0
    finally:
        if TMP_ZIP_PATH.exists():
            try:
                os.remove(TMP_ZIP_PATH)
                print(f"Cleaned up {TMP_ZIP_PATH}")
            except OSError as exc:
                print(f"Warning: could not remove {TMP_ZIP_PATH}: {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
