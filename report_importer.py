"""
Idempotent ZIP archive importer for Acessa crawl and dual-engine WCAG audit reports.

Supports:
- Full multi-university batch ZIPs (e.g. batch_<id>_all_reports.zip containing
  batch_summary*.csv and multiple <domain>__<run_id>/ subdirectories)
- Flat multi-run ZIPs (multiple <domain>__<run_id>/ folders)
- Single-run report ZIPs (wcag_results.json / site_map.json at root or one subfolder)
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import uuid
import zipfile
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlparse

from crawl_site import extract_base_domain
from database import (
    DEFAULT_DB_PATH,
    create_batch,
    get_connection,
    init_db,
    update_batch_progress,
)


RUN_ID_RE = re.compile(r"(run_\d{8}_\d{6}_[a-fA-F0-9]+)")
BATCH_ID_RE = re.compile(r"(batch_\d{8}_\d{6}_[a-fA-F0-9]+)")
RUN_TS_RE = re.compile(r"run_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})_")


def _parse_csv_bytes(raw: bytes | None) -> list[dict]:
    """Decodes UTF-8/BOM CSV bytes into a list of row dicts."""
    if not raw:
        return []
    text = raw.decode("utf-8-sig", errors="replace").strip()
    if not text:
        return []
    try:
        csv.field_size_limit(min(sys.maxsize, 10_000_000))
    except OverflowError:
        csv.field_size_limit(1_000_000)
    return list(csv.DictReader(io.StringIO(text)))


def _parse_json_bytes(raw: bytes | None):
    """Decodes UTF-8 JSON bytes cleanly, returning None on empty/invalid payload."""
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8-sig", errors="replace"))
    except Exception:
        return None


def _safe_int(val, default: int = 0) -> int:
    """Coerces string/numeric CSV values safely to int."""
    if val is None or val == "":
        return default
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _safe_float(val, default: float = 0.0) -> float:
    """Coerces string/numeric values safely to float."""
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _parse_timestamp_from_run_id(run_id: str) -> str | None:
    """Extracts ISO timestamp from standard run_YYYYMMDD_HHMMSS_xxxxxx identifiers."""
    m = RUN_TS_RE.search(run_id or "")
    if not m:
        return None
    y, mo, d, hh, mm, ss = m.groups()
    return f"{y}-{mo}-{d}T{hh}:{mm}:{ss}"


def _derive_base_domain(start_url: str, fallback: str = "") -> str:
    """Computes effective registrable domain, correcting multi-part ccSLDs like .ac.in."""
    if start_url:
        try:
            netloc = urlparse(start_url).netloc
            if netloc:
                computed = extract_base_domain(netloc)
                if computed:
                    return computed
        except Exception:
            pass
    return (fallback or "").strip()


def _detect_batch_id(entries: list[str], archive_name: str = "") -> str | None:
    """Extracts an existing batch_id from ZIP paths or filename if present."""
    for name in entries:
        m = BATCH_ID_RE.search(name)
        if m:
            return m.group(1)
    if archive_name:
        m = BATCH_ID_RE.search(archive_name)
        if m:
            return m.group(1)
    return None


def _compute_compliance_grade(page_rows: list[dict]) -> str:
    """Mirrors database.finish_run compliance grade classification when CSV omits it."""
    scanned = [p for p in page_rows if p.get("scanned_for_wcag")]
    if not scanned:
        return "Crawl Only (WCAG Not Scanned)"

    failed_a = sum(1 for p in scanned if str(p.get("wcag_a_status", "")).startswith("FAIL"))
    failed_aa = sum(1 for p in scanned if str(p.get("wcag_aa_status", "")).startswith("FAIL"))
    failed_aaa = sum(1 for p in scanned if str(p.get("wcag_aaa_status", "")).startswith("FAIL"))

    if failed_a > 0:
        return f"Non-Compliant ({failed_a} Level A issues)"
    if failed_aa > 0:
        return f"WCAG A Compliant (Failed AA: {failed_aa})"
    if failed_aaa > 0:
        return "WCAG AA Compliant (Failed AAA)"
    return "WCAG AAA Compliant (Full Pass)"


def _collect_run_folders(zf: zipfile.ZipFile) -> tuple[dict[str, dict[str, bytes]], dict[str, dict], str | None]:
    """
    Groups ZIP entries by run directory and extracts batch_summary metadata if present.
    Returns (folders_map, summary_by_run_or_folder, detected_batch_id).
    """
    raw_names = [n for n in zf.namelist() if not n.endswith("/") and "__MACOSX" not in n]
    folders: dict[str, dict[str, bytes]] = defaultdict(dict)
    summary_rows: list[dict] = []

    for name in raw_names:
        norm = name.replace("\\", "/").lstrip("./")
        base = norm.rsplit("/", 1)[-1]
        if not base:
            continue
        if base.lower().startswith("batch_summary") and base.lower().endswith(".csv"):
            summary_rows.extend(_parse_csv_bytes(zf.read(name)))
            continue
        parent = norm.rsplit("/", 1)[0] if "/" in norm else ""
        folders[parent][base] = zf.read(name)

    # Filter to folders that actually look like a scan run report bundle
    markers = {
        "wcag_results.json",
        "site_map.json",
        "wcag_summary.csv",
        "wcag_compliance_report.csv",
        "wcag_axe_compliance_report.csv",
        "pages.csv",
        "audit_report.html",
    }
    run_folders = {k: v for k, v in folders.items() if markers & set(v.keys())}

    summary_map: dict[str, dict] = {}
    for row in summary_rows:
        rid = (row.get("run_id") or "").strip()
        rfolder = (row.get("report_folder") or "").strip().strip("/")
        if rid:
            summary_map[rid] = row
        if rfolder:
            summary_map[rfolder] = row

    detected_batch = _detect_batch_id(raw_names)
    return run_folders, summary_map, detected_batch


def _extract_run_artifacts(run_dir: str, files_map: dict[str, bytes]) -> None:
    """Writes all files from one ZIP run folder safely into reports/<run_id>/."""
    os.makedirs(run_dir, exist_ok=True)
    for fname, raw in files_map.items():
        safe_name = os.path.basename(fname)
        if not safe_name:
            continue
        target = os.path.join(run_dir, safe_name)
        with open(target, "wb") as f:
            f.write(raw)


def _extract_single_run_payload(folder_key: str, files_map: dict[str, bytes], summary_map: dict[str, dict]) -> dict:
    """Parses JSON + CSV files for a single university scan folder into DB-ready structures."""
    folder_base = folder_key.rsplit("/", 1)[-1] if folder_key else ""
    wr = _parse_json_bytes(files_map.get("wcag_results.json")) or {}
    wr_meta = wr.get("metadata") if isinstance(wr, dict) else {}
    if not isinstance(wr_meta, dict):
        wr_meta = {}
    wr_pages = wr.get("pages") if isinstance(wr, dict) and isinstance(wr.get("pages"), dict) else {}

    sm_raw = _parse_json_bytes(files_map.get("site_map.json"))
    sm_by_url: dict[str, dict] = {}
    if isinstance(sm_raw, dict):
        sm_by_url = {k: v for k, v in sm_raw.items() if isinstance(v, dict)}
    elif isinstance(sm_raw, list):
        for item in sm_raw:
            if isinstance(item, dict) and item.get("url"):
                sm_by_url[item["url"]] = item

    # Determine run_id cleanly from summary, metadata, folder name, or fallback
    s_row = summary_map.get(folder_base) or {}
    run_id = (
        (s_row.get("run_id") or "").strip()
        or (wr_meta.get("run_id") or "").strip()
    )
    if not run_id:
        m = RUN_ID_RE.search(folder_base)
        run_id = m.group(1) if m else f"run_imp_{uuid.uuid4().hex[:10]}"
    if not s_row and run_id in summary_map:
        s_row = summary_map[run_id]

    pages_csv = {r["url"]: r for r in _parse_csv_bytes(files_map.get("pages.csv")) if r.get("url")}
    axe_page_csv = {r["page_url"]: r for r in _parse_csv_bytes(files_map.get("wcag_axe_page_compliance.csv")) if r.get("page_url")}
    ibm_page_csv = {r["page_url"]: r for r in _parse_csv_bytes(files_map.get("wcag_ibm_page_compliance.csv")) if r.get("page_url")}
    unified_page_csv = {r["page_url"]: r for r in _parse_csv_bytes(files_map.get("wcag_page_compliance.csv")) if r.get("page_url")}
    comp_page_csv = {r["page_url"]: r for r in _parse_csv_bytes(files_map.get("wcag_page_comparison.csv")) if r.get("page_url")}

    elements_by_key: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for erow in _parse_csv_bytes(files_map.get("wcag_failing_elements.csv")):
        pu = erow.get("page_url") or ""
        rid = erow.get("rule_id") or ""
        if pu and rid:
            elements_by_key[(pu, rid)].append(erow)

    # Ordered union of all known URLs across site_map, pages.csv, compliance CSVs, wcag_results.json
    ordered_urls: list[str] = []
    seen_urls: set[str] = set()
    for src in (sm_by_url, pages_csv, wr_pages, unified_page_csv, axe_page_csv, ibm_page_csv):
        for u in src.keys():
            if u and u not in seen_urls:
                seen_urls.add(u)
                ordered_urls.append(u)

    start_url = (s_row.get("start_url") or "").strip()
    if not start_url:
        for u in ordered_urls:
            info = sm_by_url.get(u) or pages_csv.get(u) or {}
            if _safe_int(info.get("depth"), 1) == 0:
                start_url = u
                break
        if not start_url and ordered_urls:
            start_url = ordered_urls[0]

    base_domain = _derive_base_domain(start_url, s_row.get("base_domain", ""))
    finished_at = (wr_meta.get("scan_timestamp") or "").strip() or datetime.now().isoformat()
    started_at = _parse_timestamp_from_run_id(run_id) or finished_at

    # Build page rows & extract violations from wcag_results.json (or CSV fallback)
    page_records: list[dict] = []
    violation_records: list[dict] = []
    comparison_records: list[dict] = []

    for u in ordered_urls:
        sm_info = sm_by_url.get(u, {})
        p_info = pages_csv.get(u, {})
        wr_info = wr_pages.get(u, {}) if isinstance(wr_pages.get(u), dict) else {}
        ax_csv = axe_page_csv.get(u, {})
        ibm_csv = ibm_page_csv.get(u, {})
        uni_csv = unified_page_csv.get(u, {})
        cp_csv = comp_page_csv.get(u, {})

        ax_json = wr_info.get("axe_core") if isinstance(wr_info.get("axe_core"), dict) else {}
        ibm_json = wr_info.get("ibm_equal_access") if isinstance(wr_info.get("ibm_equal_access"), dict) else {}
        sbs_json = wr_info.get("side_by_side") if isinstance(wr_info.get("side_by_side"), dict) else {}

        ax_v_list = ax_json.get("violations") or []
        ibm_v_list = ibm_json.get("violations") or []

        for eng_default, vlist in (("axe-core", ax_v_list), ("ibm-equal-access", ibm_v_list)):
            for v in vlist:
                if not isinstance(v, dict):
                    continue
                violation_records.append({
                    "page_url": v.get("page_url") or u,
                    "page_title": v.get("page_title") or wr_info.get("title") or sm_info.get("title") or "",
                    "depth": _safe_int(v.get("depth"), _safe_int(wr_info.get("depth"), _safe_int(sm_info.get("depth"), 0))),
                    "wcag_level": v.get("wcag_level") or "Best Practice",
                    "wcag_criteria": v.get("wcag_criteria") or "Best Practice",
                    "impact": (v.get("impact") or "moderate").lower(),
                    "rule_id": v.get("rule_id") or "unknown-rule",
                    "instances_count": max(1, _safe_int(v.get("instances"), 1)),
                    "description": v.get("description") or "",
                    "failing_selector_sample": v.get("failing_selector_sample") or "",
                    "failing_html_sample": v.get("failing_html_sample") or "",
                    "help_url": v.get("help_url") or "",
                    "engine": v.get("engine") or eng_default,
                })

        has_scan = bool(ax_json or ibm_json or sbs_json) or (
            uni_csv.get("overall_compliance", "Untested") not in ("", "Untested")
        ) or (
            ax_csv.get("overall_compliance", "Untested") not in ("", "Untested")
        )

        # Page compliance statuses matching live scan semantics
        wcag_a = ax_csv.get("wcag_a_status") or uni_csv.get("wcag_a_status") or "Untested"
        wcag_aa = ax_csv.get("wcag_aa_status") or uni_csv.get("wcag_aa_status") or "Untested"
        wcag_aaa = ax_csv.get("wcag_aaa_status") or uni_csv.get("wcag_aaa_status") or "Untested"
        overall_ax = (
            sbs_json.get("axe_overall_compliance")
            or ax_json.get("overall_compliance")
            or uni_csv.get("overall_compliance")
            or ax_csv.get("overall_compliance")
            or "Untested"
        )
        ibm_a = ibm_csv.get("wcag_a_status") or sbs_json.get("ibm_a_status") or "Untested"
        ibm_aa = ibm_csv.get("wcag_aa_status") or sbs_json.get("ibm_aa_status") or "Untested"
        ibm_aaa = ibm_csv.get("wcag_aaa_status") or sbs_json.get("ibm_aaa_status") or "Untested"
        overall_ibm = (
            sbs_json.get("ibm_overall_compliance")
            or ibm_json.get("overall_compliance")
            or ibm_csv.get("overall_compliance")
            or "Untested"
        )
        # If axe failed with FAIL count formatted in side_by_side ("FAIL (5)") and CSV only says "FAIL"
        if wcag_a == "FAIL" and sbs_json.get("axe_a_status", "").startswith("FAIL"):
            wcag_a = sbs_json["axe_a_status"]
        if wcag_aa == "FAIL" and sbs_json.get("axe_aa_status", "").startswith("FAIL"):
            wcag_aa = sbs_json["axe_aa_status"]
        if wcag_aaa == "FAIL" and sbs_json.get("axe_aaa_status", "").startswith("FAIL"):
            wcag_aaa = sbs_json["axe_aaa_status"]

        axe_total = _safe_int(
            sbs_json.get("axe_total_violations", ax_json.get("violations_count", ax_csv.get("total_violations", len(ax_v_list)))),
            len(ax_v_list),
        )
        ibm_total = _safe_int(
            sbs_json.get("ibm_total_violations", ibm_json.get("violations_count", ibm_csv.get("total_violations", len(ibm_v_list)))),
            len(ibm_v_list),
        )
        agreement = sbs_json.get("overall_agreement") or cp_csv.get("overall_agreement") or ("Untested" if not has_scan else "N/A")

        int_links = sm_info.get("internal_links")
        ext_links = sm_info.get("external_links")
        int_cnt = len(int_links) if isinstance(int_links, list) else _safe_int(p_info.get("internal_link_count"), 0)
        ext_cnt = len(ext_links) if isinstance(ext_links, list) else _safe_int(p_info.get("external_link_count"), 0)

        page_records.append({
            "url": u,
            "final_url": sm_info.get("final_url") or u,
            "depth": _safe_int(sm_info.get("depth"), _safe_int(p_info.get("depth"), _safe_int(wr_info.get("depth"), 0))),
            "http_status": str(sm_info.get("status") or p_info.get("status") or ""),
            "title": (sm_info.get("title") or wr_info.get("title") or p_info.get("title") or "").strip(),
            "content_type": sm_info.get("content_type") or "",
            "response_time_ms": _safe_float(sm_info.get("response_time_ms"), 0.0),
            "found_on": sm_info.get("found_on") or p_info.get("found_on") or "",
            "internal_link_count": int_cnt,
            "external_link_count": ext_cnt,
            "scanned_for_wcag": 1 if has_scan else 0,
            "wcag_a_status": wcag_a,
            "wcag_aa_status": wcag_aa,
            "wcag_aaa_status": wcag_aaa,
            "overall_wcag_status": overall_ax,
            "total_violations": axe_total,
            "ibm_wcag_a_status": ibm_a,
            "ibm_wcag_aa_status": ibm_aa,
            "ibm_wcag_aaa_status": ibm_aaa,
            "ibm_overall_wcag_status": overall_ibm,
            "ibm_total_violations": ibm_total,
            "comparison_agreement": agreement,
        })

        if sbs_json or cp_csv:
            comparison_records.append({
                "page_url": u,
                "axe_total_violations": _safe_int(sbs_json.get("axe_total_violations", cp_csv.get("axe_total_violations")), axe_total),
                "ibm_total_violations": _safe_int(sbs_json.get("ibm_total_violations", cp_csv.get("ibm_total_violations")), ibm_total),
                "violations_diff": _safe_int(sbs_json.get("violations_diff", cp_csv.get("violations_diff")), axe_total - ibm_total),
                "axe_overall_status": overall_ax,
                "ibm_overall_status": overall_ibm,
                "overall_agreement": agreement,
                "axe_a_status": sbs_json.get("axe_a_status") or cp_csv.get("axe_a_status") or wcag_a,
                "ibm_a_status": sbs_json.get("ibm_a_status") or cp_csv.get("ibm_a_status") or ibm_a,
                "axe_aa_status": sbs_json.get("axe_aa_status") or cp_csv.get("axe_aa_status") or wcag_aa,
                "ibm_aa_status": sbs_json.get("ibm_aa_status") or cp_csv.get("ibm_aa_status") or ibm_aa,
                "axe_aaa_status": sbs_json.get("axe_aaa_status") or cp_csv.get("axe_aaa_status") or wcag_aaa,
                "ibm_aaa_status": sbs_json.get("ibm_aaa_status") or cp_csv.get("ibm_aaa_status") or ibm_aaa,
                "common_criteria": sbs_json.get("common_criteria") or cp_csv.get("common_criteria") or "",
                "axe_only_criteria": sbs_json.get("axe_only_criteria") or cp_csv.get("axe_only_criteria") or "",
                "ibm_only_criteria": sbs_json.get("ibm_only_criteria") or cp_csv.get("ibm_only_criteria") or "",
            })

    # Fallback: if wcag_results.json was absent or empty, recover violations from CSV reports
    if not violation_records:
        for eng_name, fname in (
            ("axe-core", "wcag_axe_compliance_report.csv"),
            ("axe-core", "wcag_compliance_report.csv"),
            ("ibm-equal-access", "wcag_ibm_compliance_report.csv"),
        ):
            if eng_name == "axe-core" and any(v["engine"] == "axe-core" for v in violation_records):
                continue
            for r in _parse_csv_bytes(files_map.get(fname)):
                if not r.get("rule_id") or not r.get("page_url"):
                    continue
                violation_records.append({
                    "page_url": r["page_url"],
                    "page_title": r.get("page_title") or "",
                    "depth": _safe_int(r.get("depth"), 0),
                    "wcag_level": r.get("wcag_level") or "Best Practice",
                    "wcag_criteria": r.get("wcag_criteria") or "Best Practice",
                    "impact": (r.get("impact") or "moderate").lower(),
                    "rule_id": r["rule_id"],
                    "instances_count": max(1, _safe_int(r.get("instances"), 1)),
                    "description": r.get("description") or r.get("message") or "",
                    "failing_selector_sample": r.get("failing_selector_sample") or "",
                    "failing_html_sample": r.get("failing_html_sample") or "",
                    "help_url": r.get("help_url") or "",
                    "engine": r.get("engine") or eng_name,
                })

    compliance_grade = (s_row.get("compliance_grade") or "").strip() or _compute_compliance_grade(page_records)
    total_pages = _safe_int(s_row.get("total_pages_crawled"), len(page_records)) or len(page_records)
    total_violations = _safe_int(s_row.get("total_violations_found"), len(violation_records)) or len(violation_records)
    status = (s_row.get("status") or "completed").strip() or "completed"

    return {
        "run_id": run_id,
        "start_url": start_url or f"https://{folder_base.split('__')[0]}/",
        "base_domain": base_domain or folder_base.split("__")[0],
        "started_at": started_at,
        "finished_at": finished_at,
        "status": status,
        "total_pages_crawled": total_pages,
        "total_violations_found": total_violations,
        "compliance_grade": compliance_grade,
        "pages": page_records,
        "violations": violation_records,
        "comparisons": comparison_records,
        "elements_by_key": elements_by_key,
    }


def import_scan_archive_zip(
    zip_source: str | os.PathLike | bytes | io.BytesIO,
    db_path: str = DEFAULT_DB_PATH,
    reports_root: str | None = None,
    archive_name: str = "",
) -> dict:
    """
    Imports one or more complete university scan datasets from a batch or run ZIP archive
    into SQLite (`audit_database.db`) and extracts their report bundles into `reports/<run_id>/`.

    Idempotent: existing `run_id` entries are skipped cleanly (their on-disk report files are
    restored only if missing).
    """
    init_db(db_path)
    base_dir = os.path.dirname(os.path.abspath(db_path))
    target_reports_root = reports_root or os.path.join(base_dir, "reports")
    os.makedirs(target_reports_root, exist_ok=True)

    zf_arg = io.BytesIO(zip_source) if isinstance(zip_source, (bytes, bytearray)) else zip_source
    with zipfile.ZipFile(zf_arg, "r") as zf:
        run_folders, summary_map, detected_batch = _collect_run_folders(zf)

    if not run_folders:
        raise ValueError("ZIP archive contains no valid university scan folders (missing wcag_results.json / compliance CSVs).")

    batch_id = detected_batch or _detect_batch_id([], archive_name) or (
        f"batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    )

    with get_connection(db_path) as conn:
        existing_runs = {
            r["run_id"]: r["batch_id"]
            for r in conn.execute("SELECT run_id, batch_id FROM crawl_runs").fetchall()
        }
        batch_exists = conn.execute(
            "SELECT 1 FROM scan_batches WHERE batch_id = ?", (batch_id,)
        ).fetchone() is not None

    if not batch_exists:
        label = os.path.basename(str(archive_name or (zip_source if isinstance(zip_source, (str, os.PathLike)) else batch_id)))
        label = re.sub(r"_all_reports\.zip$|\.zip$", "", label, flags=re.IGNORECASE)
        create_batch(
            mode="multi" if len(run_folders) > 1 else "single",
            name=label or batch_id,
            total_sites=len(run_folders),
            db_path=db_path,
            batch_id=batch_id,
        )

    imported: list[dict] = []
    skipped_duplicates: list[dict] = []
    errors: list[dict] = []
    touched_old_batches: set[str] = set()

    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        for folder_key, files_map in sorted(run_folders.items()):
            try:
                payload = _extract_single_run_payload(folder_key, files_map, summary_map)
                rid = payload["run_id"]
                run_dir = os.path.abspath(os.path.join(target_reports_root, rid))

                if rid in existing_runs:
                    if not os.path.exists(os.path.join(run_dir, "wcag_results.json")):
                        _extract_run_artifacts(run_dir, files_map)
                    prev_batch = existing_runs[rid]
                    if summary_map and prev_batch != batch_id:
                        cursor.execute(
                            "UPDATE crawl_runs SET batch_id = ? WHERE run_id = ?",
                            (batch_id, rid),
                        )
                        existing_runs[rid] = batch_id
                        if prev_batch:
                            touched_old_batches.add(prev_batch)
                    skipped_duplicates.append({
                        "run_id": rid,
                        "start_url": payload["start_url"],
                        "base_domain": payload["base_domain"],
                    })
                    continue

                _extract_run_artifacts(run_dir, files_map)

                cursor.execute("""
                    INSERT INTO crawl_runs (
                        run_id, start_url, base_domain, started_at, finished_at,
                        total_pages_crawled, total_violations_found, compliance_grade,
                        batch_id, status, report_dir
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    rid,
                    payload["start_url"],
                    payload["base_domain"],
                    payload["started_at"],
                    payload["finished_at"],
                    payload["total_pages_crawled"],
                    payload["total_violations_found"],
                    payload["compliance_grade"],
                    batch_id,
                    payload["status"],
                    run_dir,
                ))

                for p in payload["pages"]:
                    cursor.execute("""
                        INSERT OR IGNORE INTO crawled_pages (
                            run_id, url, final_url, depth, http_status, title, content_type,
                            response_time_ms, found_on, internal_link_count, external_link_count,
                            scanned_for_wcag, wcag_a_status, wcag_aa_status, wcag_aaa_status,
                            overall_wcag_status, total_violations,
                            ibm_wcag_a_status, ibm_wcag_aa_status, ibm_wcag_aaa_status,
                            ibm_overall_wcag_status, ibm_total_violations, comparison_agreement
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        rid,
                        p["url"],
                        p["final_url"],
                        p["depth"],
                        p["http_status"],
                        p["title"],
                        p["content_type"],
                        p["response_time_ms"],
                        p["found_on"],
                        p["internal_link_count"],
                        p["external_link_count"],
                        p["scanned_for_wcag"],
                        p["wcag_a_status"],
                        p["wcag_aa_status"],
                        p["wcag_aaa_status"],
                        p["overall_wcag_status"],
                        p["total_violations"],
                        p["ibm_wcag_a_status"],
                        p["ibm_wcag_aa_status"],
                        p["ibm_wcag_aaa_status"],
                        p["ibm_overall_wcag_status"],
                        p["ibm_total_violations"],
                        p["comparison_agreement"],
                    ))

                elements_by_key = payload["elements_by_key"]
                nodes_inserted = 0
                for v in payload["violations"]:
                    cursor.execute("""
                        INSERT INTO wcag_violations (
                            run_id, page_url, page_title, depth, wcag_level, wcag_criteria,
                            impact, rule_id, instances_count, description,
                            failing_selector_sample, failing_html_sample, help_url, engine
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        rid,
                        v["page_url"],
                        v["page_title"],
                        v["depth"],
                        v["wcag_level"],
                        v["wcag_criteria"],
                        v["impact"],
                        v["rule_id"],
                        v["instances_count"],
                        v["description"],
                        v["failing_selector_sample"],
                        v["failing_html_sample"],
                        v["help_url"],
                        v["engine"],
                    ))
                    violation_id = cursor.lastrowid
                    matched_nodes = elements_by_key.get((v["page_url"], v["rule_id"]), [])
                    if matched_nodes:
                        for node in matched_nodes:
                            cursor.execute("""
                                INSERT INTO wcag_element_nodes (
                                    violation_id, run_id, page_url, target_selector, html_snippet, failure_summary
                                ) VALUES (?, ?, ?, ?, ?, ?)
                            """, (
                                violation_id,
                                rid,
                                v["page_url"],
                                node.get("target_selector") or "",
                                node.get("html_snippet") or "",
                                node.get("failure_summary") or "",
                            ))
                            nodes_inserted += 1
                    elif v["failing_selector_sample"] or v["failing_html_sample"]:
                        cursor.execute("""
                            INSERT INTO wcag_element_nodes (
                                violation_id, run_id, page_url, target_selector, html_snippet, failure_summary
                            ) VALUES (?, ?, ?, ?, ?, ?)
                        """, (
                            violation_id,
                            rid,
                            v["page_url"],
                            v["failing_selector_sample"],
                            v["failing_html_sample"],
                            "",
                        ))
                        nodes_inserted += 1

                for cmp_row in payload["comparisons"]:
                    cursor.execute("""
                        INSERT OR IGNORE INTO wcag_comparisons (
                            run_id, page_url, axe_total_violations, ibm_total_violations, violations_diff,
                            axe_overall_status, ibm_overall_status, overall_agreement,
                            axe_a_status, ibm_a_status, axe_aa_status, ibm_aa_status,
                            axe_aaa_status, ibm_aaa_status, common_criteria, axe_only_criteria, ibm_only_criteria
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        rid,
                        cmp_row["page_url"],
                        cmp_row["axe_total_violations"],
                        cmp_row["ibm_total_violations"],
                        cmp_row["violations_diff"],
                        cmp_row["axe_overall_status"],
                        cmp_row["ibm_overall_status"],
                        cmp_row["overall_agreement"],
                        cmp_row["axe_a_status"],
                        cmp_row["ibm_a_status"],
                        cmp_row["axe_aa_status"],
                        cmp_row["ibm_aa_status"],
                        cmp_row["axe_aaa_status"],
                        cmp_row["ibm_aaa_status"],
                        cmp_row["common_criteria"],
                        cmp_row["axe_only_criteria"],
                        cmp_row["ibm_only_criteria"],
                    ))

                existing_runs[rid] = batch_id
                imported.append({
                    "run_id": rid,
                    "start_url": payload["start_url"],
                    "base_domain": payload["base_domain"],
                    "pages": len(payload["pages"]),
                    "violations": len(payload["violations"]),
                    "element_nodes": nodes_inserted,
                    "comparisons": len(payload["comparisons"]),
                })
            except Exception as exc:
                errors.append({"folder": folder_key, "error": str(exc)})

        cursor.execute(
            "UPDATE scan_batches SET total_sites = (SELECT COUNT(*) FROM crawl_runs WHERE batch_id = ?) WHERE batch_id = ?",
            (batch_id, batch_id),
        )
        for old_bid in touched_old_batches:
            remaining = cursor.execute(
                "SELECT COUNT(*) FROM crawl_runs WHERE batch_id = ?", (old_bid,)
            ).fetchone()[0]
            if remaining == 0:
                cursor.execute("DELETE FROM scan_batches WHERE batch_id = ?", (old_bid,))
            else:
                cursor.execute(
                    "UPDATE scan_batches SET total_sites = ? WHERE batch_id = ?",
                    (remaining, old_bid),
                )
        conn.commit()

    update_batch_progress(batch_id, db_path=db_path)
    for old_bid in touched_old_batches:
        update_batch_progress(old_bid, db_path=db_path)

    return {
        "batch_id": batch_id,
        "imported_count": len(imported),
        "skipped_count": len(skipped_duplicates),
        "error_count": len(errors),
        "imported": imported,
        "skipped": skipped_duplicates,
        "errors": errors,
    }
