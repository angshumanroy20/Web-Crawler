"""
Phase 2: Multi-University Report Importing, Grouping, Validation & Duplicate Prevention.
Supports:
  - Importing existing workspace scans from reports/ and audit_database.db
  - Uploading multi-file selections, folders (webkitRelativePath), or ZIP archives containing
    2, 5, 8, or more university scan bundles
  - Recognizing all 12 report file types by filename AND header fingerprinting
  - Grouping files belonging to the same university scan without treating 12 files as 12 universities
  - Preferring wcag_comparison_results.json (or wcag_results.json) as primary source and using
    CSVs for supplementary failing elements, validation, and fallback recovery
"""
import csv
import hashlib
import io
import json
import os
import re
import zipfile
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from crawl_site import extract_base_domain
from .models import EXPECTED_REPORT_TYPES, NormalizedViolationRecord, UniversityDataset
from .wcag_taxonomy import classify_finding_principles, infer_wcag_version, parse_criteria_tokens


def _classify_report_file(filename: str, raw_bytes: bytes) -> Optional[str]:
    """Identifies which of the 12 report types (plus pages.csv / site_map.json / wcag_results.json) a file is."""
    base = os.path.basename(filename).lower()
    for known in EXPECTED_REPORT_TYPES + ("wcag_results.json", "pages.csv", "site_map.json"):
        if base == known or base.endswith("_" + known):
            return known

    if base.endswith(".json"):
        try:
            obj = json.loads(raw_bytes.decode("utf-8", errors="replace"))
            if isinstance(obj, dict) and "metadata" in obj and "pages" in obj:
                return "wcag_comparison_results.json"
            if isinstance(obj, dict) and "run" in obj and "violations" in obj:
                return "wcag_results.json"
            if isinstance(obj, dict) and any(k.startswith("http") for k in obj.keys()):
                return "site_map.json"
        except Exception:
            return None

    if base.endswith(".csv"):
        try:
            text = raw_bytes.decode("utf-8", errors="replace").lstrip("\ufeff")
            first_row = next(csv.reader(io.StringIO(text)), [])
            cols = [c.strip().lower() for c in first_row]
            col_set = set(cols)
            if {"metric", "axe_core", "ibm_equal_access", "comparison_agreement"} <= col_set:
                return "wcag_comparison_summary.csv"
            if {"page_url", "detection_status", "axe_rule_id", "ibm_rule_id"} <= col_set:
                return "wcag_comparison_report.csv"
            if {"page_url", "axe_total_violations", "ibm_total_violations", "overall_agreement"} <= col_set:
                return "wcag_page_comparison.csv"
            if {"page_url", "target_selector", "html_snippet", "failure_summary"} <= col_set:
                return "wcag_failing_elements.csv"
            if {"page", "wcag_level", "rule", "impact"} <= col_set:
                return "wcag_summary.csv"
            if {"page_url", "violation_count", "potential_count", "recommendation_count"} <= col_set:
                return "wcag_ibm_page_compliance.csv"
            if {"page_url", "wcag_a_status", "critical_count", "serious_count"} <= col_set:
                if "ibm" in base:
                    return "wcag_ibm_page_compliance.csv"
                if "axe" in base:
                    return "wcag_axe_page_compliance.csv"
                return "wcag_page_compliance.csv"
            if {"page_url", "rule_id", "instances", "wcag_level"} <= col_set:
                if "ibm" in base:
                    return "wcag_ibm_compliance_report.csv"
                if "axe" in base:
                    return "wcag_axe_compliance_report.csv"
                return "wcag_compliance_report.csv"
            if {"url", "depth", "status", "internal_link_count"} <= col_set:
                return "pages.csv"
        except Exception:
            return None
    return None


def _parse_csv_rows(raw_bytes: bytes) -> List[Dict[str, str]]:
    text = raw_bytes.decode("utf-8", errors="replace").lstrip("\ufeff")
    return list(csv.DictReader(io.StringIO(text)))


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(float(str(val).strip()))
    except Exception:
        return default


def _extract_host_from_url(url: str) -> str:
    p = urlparse(url or "")
    return p.netloc.lower().split(":")[0]


def _root_site_url(urls: List[str]) -> Tuple[str, str]:
    """Determines canonical website root URL and base domain from a list of URLs."""
    valid = [u for u in urls if u.startswith(("http://", "https://"))]
    if not valid:
        return "", ""
    # Pick shortest path URL (typically homepage)
    valid.sort(key=lambda u: (len(urlparse(u).path or "/"), len(u)))
    first = valid[0]
    p = urlparse(first)
    root = f"{p.scheme}://{p.netloc.lower()}/"
    base_dom = extract_base_domain(p.netloc.lower())
    return root, base_dom


def infer_university_name(titles: List[str], base_domain: str, website_url: str, override_name: Optional[str] = None) -> str:
    """
    Infers a clean university display name from page titles or domain without hardcoding any university names.
    Example:
      'Home - Delhi University', 'DU - NAAC - Delhi University' -> 'Delhi University'
      'Campus Placement | Chandigarh University' -> 'Chandigarh University'
      'Tezpur University,Tezpur,Assam...' -> 'Tezpur University'
    """
    if override_name and override_name.strip():
        return override_name.strip()

    org_keywords = ("university", "institute", "college", "academy", "polytechnic", "school", "vidyalaya", "vishwavidyalaya")
    segment_counts: Counter = Counter()

    for t in titles:
        if not t or not isinstance(t, str):
            continue
        # Split on common title delimiters
        parts = [seg.strip() for seg in re.split(r"\s[-|–—:]\s|,", t) if seg.strip()]
        for seg in parts:
            if len(seg) < 4 or len(seg) > 75:
                continue
            low = seg.lower()
            if low in ("home", "welcome", "index", "india", "assam", "punjab"):
                continue
            bonus = 3 if any(k in low for k in org_keywords) else 1
            segment_counts[seg] += bonus

    if segment_counts:
        # Prefer recurring institutional names
        candidates = [
            (cnt, -len(seg), seg)
            for seg, cnt in segment_counts.items()
            if cnt >= 2 or any(k in seg.lower() for k in org_keywords)
        ]
        if candidates:
            candidates.sort(reverse=True)
            best = candidates[0][2]
            # Strip noisy prefix like 'Best Private University ... - ' if leftover
            if len(best) <= 60:
                return best

    host = urlparse(website_url).netloc.lower() or base_domain or "Unknown University"
    if host.startswith("www."):
        host = host[4:]
    return host


def _map_ibm_severity_from_level(wcag_level: str, existing_impact: str = "") -> Tuple[str, str]:
    """
    IBM Equal Access natively classifies rules as VIOLATION/POTENTIAL/RECOMMENDATION/MANUAL.
    wcag_scan.py maps WCAG A -> critical, AA -> serious, AAA -> moderate in JSON,
    while older DB CSV exports defaulted all rows to 'moderate'.
    """
    imp = (existing_impact or "").strip().lower()
    if imp in ("critical", "serious", "moderate", "minor") and imp != "moderate":
        return imp, "ibm-wcag-tier-mapped"
    lvl = (wcag_level or "").upper()
    if lvl == "WCAG A":
        return "critical", ("ibm-wcag-tier-mapped" if imp else "csv-repaired")
    if lvl == "WCAG AA":
        return "serious", ("ibm-wcag-tier-mapped" if imp else "csv-repaired")
    if lvl == "WCAG AAA":
        return "moderate", "ibm-wcag-tier-mapped"
    return "minor", "ibm-wcag-tier-mapped"


def _make_dataset_from_files(
    file_map: Dict[str, bytes],
    source_label: str,
    university_name_override: Optional[str] = None,
) -> UniversityDataset:
    """Builds a complete standardized UniversityDataset from a grouped dict of report_type -> bytes."""
    present_files = sorted(file_map.keys())
    missing_expected = [f for f in EXPECTED_REPORT_TYPES if f not in file_map]
    warnings: List[str] = []

    # 1. Parse JSON primary source if present
    json_data = None
    json_source_name = None
    for candidate in ("wcag_comparison_results.json", "wcag_results.json"):
        if candidate in file_map:
            try:
                parsed = json.loads(file_map[candidate].decode("utf-8", errors="replace"))
                if isinstance(parsed, dict) and "pages" in parsed:
                    json_data = parsed
                    json_source_name = candidate
                    break
            except Exception as e:
                warnings.append(f"Failed to parse {candidate}: {e}")

    # Parse supplementary CSVs
    csv_tables: Dict[str, List[Dict[str, str]]] = {}
    for fname, raw in file_map.items():
        if fname.endswith(".csv"):
            try:
                csv_tables[fname] = _parse_csv_rows(raw)
            except Exception as e:
                warnings.append(f"Failed to parse {fname}: {e}")

    # Build failing elements index keyed by (page_url, rule_id)
    elements_by_page_rule: Dict[Tuple[str, str], List[Dict[str, str]]] = defaultdict(list)
    for row in csv_tables.get("wcag_failing_elements.csv", []):
        p_url = row.get("page_url", "").strip()
        r_id = row.get("rule_id", "").strip()
        if p_url and r_id:
            elements_by_page_rule[(p_url, r_id)].append({
                "target_selector": row.get("target_selector", ""),
                "html_snippet": row.get("html_snippet", ""),
                "failure_summary": row.get("failure_summary", ""),
            })

    # Collect all URLs & titles to identify university
    all_urls: List[str] = []
    all_titles: List[str] = []
    scan_run_id = ""
    scan_timestamp = ""
    standards_checked: List[str] = []
    pages_meta: Dict[str, Dict[str, Any]] = {}
    axe_records: List[NormalizedViolationRecord] = []
    ibm_records: List[NormalizedViolationRecord] = []
    ibm_potential_total = 0
    ibm_rec_total = 0
    ibm_manual_total = 0
    engines_present: List[str] = []

    # Distinguish standard wcag_scan.py JSON (pages is dict) vs legacy report_generator JSON (pages is list)
    if json_data and isinstance(json_data.get("pages"), dict):
        meta = json_data.get("metadata", {})
        scan_run_id = str(meta.get("run_id") or "")
        scan_timestamp = str(meta.get("scan_timestamp") or "")
        standards_checked = list(meta.get("standards_checked") or [])
        pages_dict = json_data.get("pages") or {}
        mode = str(meta.get("mode") or "both").lower()

        for u, pdata in pages_dict.items():
            all_urls.append(u)
            if pdata.get("title"):
                all_titles.append(pdata["title"])
            scan_error = pdata.get("scan_error")
            has_axe = isinstance(pdata.get("axe_core"), dict)
            has_ibm = isinstance(pdata.get("ibm_equal_access"), dict)
            if has_axe and "axe-core" not in engines_present:
                engines_present.append("axe-core")
            if has_ibm and "ibm-equal-access" not in engines_present:
                engines_present.append("ibm-equal-access")

            sbs = pdata.get("side_by_side") or {}
            ibm_info = pdata.get("ibm_equal_access") or {}
            pot_cnt = _safe_int(sbs.get("ibm_potential_count", ibm_info.get("potential_issues", 0)))
            rec_cnt = _safe_int(sbs.get("ibm_recommendation_count", 0))
            man_cnt = _safe_int(sbs.get("ibm_manual_count", 0))
            ibm_potential_total += pot_cnt
            ibm_rec_total += rec_cnt
            ibm_manual_total += man_cnt

            pages_meta[u] = {
                "url": u,
                "title": pdata.get("title") or "",
                "depth": _safe_int(pdata.get("depth", 0)),
                "scan_error": scan_error,
                "axe_overall_compliance": (pdata.get("axe_core") or {}).get("overall_compliance") if has_axe else None,
                "ibm_overall_compliance": (pdata.get("ibm_equal_access") or {}).get("overall_compliance") if has_ibm else None,
                "ibm_potential_count": pot_cnt,
                "ibm_recommendation_count": rec_cnt,
                "ibm_manual_count": man_cnt,
            }

        if not engines_present:
            if mode in ("both", "axe"):
                engines_present.append("axe-core")
            if mode in ("both", "ibm"):
                engines_present.append("ibm-equal-access")

    elif json_data and isinstance(json_data.get("pages"), list):
        # Legacy DB JSON format (e.g., reports/run_20261104_110051/wcag_results.json)
        run_info = json_data.get("run") or {}
        scan_run_id = str(run_info.get("run_id") or "")
        scan_timestamp = str(run_info.get("finished_at") or run_info.get("started_at") or "")
        if run_info.get("start_url"):
            all_urls.append(run_info["start_url"])
        for prow in json_data.get("pages", []):
            u = prow.get("url", "")
            if u:
                all_urls.append(u)
                if prow.get("title"):
                    all_titles.append(prow["title"])
                pages_meta[u] = {
                    "url": u,
                    "title": prow.get("title") or "",
                    "depth": _safe_int(prow.get("depth", 0)),
                    "scan_error": None if prow.get("scanned_for_wcag") else "Not scanned for WCAG",
                    "axe_overall_compliance": prow.get("overall_wcag_status"),
                    "ibm_overall_compliance": prow.get("ibm_overall_wcag_status"),
                    "ibm_potential_count": 0,
                    "ibm_recommendation_count": 0,
                    "ibm_manual_count": 0,
                }
        engines_present.append("axe-core")
        warnings.append("Legacy JSON format detected (single-engine axe-core only; IBM Equal Access data not present).")
    else:
        # CSV-only fallback when JSON is absent
        warnings.append("Primary JSON report (wcag_comparison_results.json / wcag_results.json) missing; reconstructed from CSV files.")
        for tbl_name in ("wcag_axe_page_compliance.csv", "wcag_ibm_page_compliance.csv", "wcag_page_compliance.csv", "wcag_axe_compliance_report.csv", "wcag_compliance_report.csv", "wcag_ibm_compliance_report.csv", "pages.csv"):
            for row in csv_tables.get(tbl_name, []):
                u = (row.get("page_url") or row.get("url") or "").strip()
                if u:
                    all_urls.append(u)
                t = (row.get("page_title") or row.get("title") or "").strip()
                if t:
                    all_titles.append(t)

        # Populate pages_meta from page compliance CSVs
        for row in csv_tables.get("wcag_axe_page_compliance.csv", []) or csv_tables.get("wcag_page_compliance.csv", []):
            u = row.get("page_url", "").strip()
            if not u:
                continue
            ov = row.get("overall_compliance", "")
            is_err = ov.startswith("Scan Error") or row.get("wcag_a_status") == "ERROR" or ov == "Untested"
            pages_meta[u] = {
                "url": u,
                "title": row.get("page_title", ""),
                "depth": _safe_int(row.get("depth", 0)),
                "scan_error": ov if is_err else None,
                "axe_overall_compliance": ov if not is_err else None,
                "ibm_overall_compliance": None,
                "ibm_potential_count": 0,
                "ibm_recommendation_count": 0,
                "ibm_manual_count": 0,
            }
        for row in csv_tables.get("wcag_ibm_page_compliance.csv", []):
            u = row.get("page_url", "").strip()
            if not u:
                continue
            ov = row.get("overall_compliance", "")
            is_err = ov.startswith("Scan Error") or row.get("wcag_a_status") == "ERROR"
            pot = _safe_int(row.get("potential_count", 0))
            rec = _safe_int(row.get("recommendation_count", 0))
            man = _safe_int(row.get("manual_count", 0))
            ibm_potential_total += pot
            ibm_rec_total += rec
            ibm_manual_total += man
            if u not in pages_meta:
                pages_meta[u] = {
                    "url": u,
                    "title": row.get("page_title", ""),
                    "depth": _safe_int(row.get("depth", 0)),
                    "scan_error": ov if is_err else None,
                    "axe_overall_compliance": None,
                    "ibm_overall_compliance": ov if not is_err else None,
                    "ibm_potential_count": pot,
                    "ibm_recommendation_count": rec,
                    "ibm_manual_count": man,
                }
            else:
                pages_meta[u]["ibm_overall_compliance"] = ov if not is_err else None
                pages_meta[u]["ibm_potential_count"] = pot
                pages_meta[u]["ibm_recommendation_count"] = rec
                pages_meta[u]["ibm_manual_count"] = man

        if "wcag_axe_compliance_report.csv" in csv_tables or "wcag_compliance_report.csv" in csv_tables or "wcag_axe_page_compliance.csv" in csv_tables:
            engines_present.append("axe-core")
        if "wcag_ibm_compliance_report.csv" in csv_tables or "wcag_ibm_page_compliance.csv" in csv_tables:
            engines_present.append("ibm-equal-access")

    # Supplement IBM potential/rec/manual from wcag_ibm_page_compliance.csv if JSON lacked recommendation/manual
    if json_data and "wcag_ibm_page_compliance.csv" in csv_tables and ibm_rec_total == 0 and ibm_manual_total == 0:
        for row in csv_tables["wcag_ibm_page_compliance.csv"]:
            u = row.get("page_url", "").strip()
            pot = _safe_int(row.get("potential_count", 0))
            rec = _safe_int(row.get("recommendation_count", 0))
            man = _safe_int(row.get("manual_count", 0))
            if u in pages_meta:
                pages_meta[u]["ibm_potential_count"] = max(pages_meta[u]["ibm_potential_count"], pot)
                pages_meta[u]["ibm_recommendation_count"] = max(pages_meta[u]["ibm_recommendation_count"], rec)
                pages_meta[u]["ibm_manual_count"] = max(pages_meta[u]["ibm_manual_count"], man)
        ibm_potential_total = sum(pm["ibm_potential_count"] for pm in pages_meta.values())
        ibm_rec_total = sum(pm["ibm_recommendation_count"] for pm in pages_meta.values())
        ibm_manual_total = sum(pm["ibm_manual_count"] for pm in pages_meta.values())

    website_url, base_domain = _root_site_url(all_urls)
    if not scan_run_id:
        # Derive deterministic run id from folder name or content hash
        m_run = re.search(r"(run_\d{8}_\d{6}(?:_[a-f0-9]+)?)", source_label)
        if m_run:
            scan_run_id = m_run.group(1)
        else:
            digest = hashlib.sha1((website_url + "|" + "|".join(sorted(all_urls)[:10])).encode("utf-8")).hexdigest()[:8]
            scan_run_id = f"imported_{digest}"

    university_name = infer_university_name(all_titles, base_domain, website_url, university_name_override)
    scan_fingerprint = hashlib.sha256(f"{base_domain or website_url}::{scan_run_id}".encode("utf-8")).hexdigest()[:16]
    dataset_id = f"univ_{scan_fingerprint}"

    # Determine WCAG version
    all_raw_criteria: List[str] = []

    def make_norm_record(
        engine: str,
        page_url: str,
        page_title: str,
        depth: int,
        wcag_level: str,
        raw_crit: str,
        rule_id: str,
        impact: str,
        instances: int,
        desc: str,
        sel: str,
        html_snip: str,
        fail_sum: str,
        help_url: str,
        wcag_ver: str,
    ) -> NormalizedViolationRecord:
        val_c, non_std_c = parse_criteria_tokens(raw_crit)
        all_raw_criteria.extend(val_c)
        if engine == "ibm-equal-access":
            norm_imp, imp_src = _map_ibm_severity_from_level(wcag_level, impact)
        else:
            norm_imp = impact if impact in ("critical", "serious", "moderate", "minor") else "moderate"
            imp_src = "native-axe"

        return NormalizedViolationRecord(
            university_id=dataset_id,
            university_name=university_name,
            website_url=website_url,
            scan_run_id=scan_run_id,
            scan_timestamp=scan_timestamp,
            engine=engine,
            page_url=page_url,
            page_title=page_title,
            depth=depth,
            wcag_version=wcag_ver,
            wcag_level=wcag_level or "WCAG A",
            raw_criteria=raw_crit or "N/A",
            validated_criteria=val_c,
            non_standard_criteria=non_std_c,
            principles=classify_finding_principles(val_c),
            rule_id=rule_id,
            impact=norm_imp,
            impact_source=imp_src,
            instances_count=max(1, instances),
            description=desc,
            failing_selector_sample=sel,
            failing_html_sample=html_snip,
            failure_summary=fail_sum,
            help_url=help_url,
            failing_elements=elements_by_page_rule.get((page_url, rule_id), []),
        )

    # Extract violation records from primary JSON or CSV fallback
    prelim_ver = infer_wcag_version(standards_checked)
    if json_data and isinstance(json_data.get("pages"), dict):
        for u, pdata in json_data["pages"].items():
            if pdata.get("scan_error"):
                continue
            for v in (pdata.get("axe_core") or {}).get("violations", []):
                axe_records.append(
                    make_norm_record(
                        "axe-core",
                        v.get("page_url") or u,
                        v.get("page_title") or pdata.get("title") or "",
                        _safe_int(v.get("depth", pdata.get("depth", 0))),
                        v.get("wcag_level", "WCAG A"),
                        v.get("wcag_criteria", "N/A"),
                        v.get("rule_id", ""),
                        v.get("impact", "moderate"),
                        _safe_int(v.get("instances", 1), 1),
                        v.get("description", ""),
                        v.get("failing_selector_sample", ""),
                        v.get("failing_html_sample", ""),
                        v.get("failure_summary", ""),
                        v.get("help_url", ""),
                        prelim_ver,
                    )
                )
            for v in (pdata.get("ibm_equal_access") or {}).get("violations", []):
                ibm_records.append(
                    make_norm_record(
                        "ibm-equal-access",
                        v.get("page_url") or u,
                        v.get("page_title") or pdata.get("title") or "",
                        _safe_int(v.get("depth", pdata.get("depth", 0))),
                        v.get("wcag_level", "WCAG A"),
                        v.get("wcag_criteria", "N/A"),
                        v.get("rule_id", ""),
                        v.get("impact", ""),
                        _safe_int(v.get("instances", 1), 1),
                        v.get("description", ""),
                        v.get("failing_selector_sample", ""),
                        v.get("failing_html_sample", ""),
                        v.get("failure_summary", ""),
                        v.get("help_url", ""),
                        prelim_ver,
                    )
                )
    elif json_data and isinstance(json_data.get("violations"), list):
        # Legacy DB JSON
        for v in json_data["violations"]:
            eng = v.get("engine") or "axe-core"
            rec = make_norm_record(
                eng,
                v.get("page_url", ""),
                v.get("page_title", ""),
                _safe_int(v.get("depth", 0)),
                v.get("wcag_level", "WCAG A"),
                v.get("wcag_criteria", "N/A"),
                v.get("rule_id", ""),
                v.get("impact", "moderate"),
                _safe_int(v.get("instances_count", 1), 1),
                v.get("description", ""),
                v.get("failing_selector_sample", ""),
                v.get("failing_html_sample", ""),
                "",
                v.get("help_url", ""),
                prelim_ver,
            )
            if eng == "ibm-equal-access":
                ibm_records.append(rec)
            else:
                axe_records.append(rec)
    else:
        # CSV fallback
        axe_rows = csv_tables.get("wcag_axe_compliance_report.csv") or csv_tables.get("wcag_compliance_report.csv") or []
        if not axe_rows and "wcag_summary.csv" in csv_tables:
            axe_rows = [
                {
                    "page_url": r.get("page", ""),
                    "page_title": "",
                    "depth": "0",
                    "wcag_level": r.get("wcag_level", "WCAG A"),
                    "wcag_criteria": r.get("wcag_criteria", "N/A"),
                    "impact": r.get("impact", "moderate"),
                    "rule_id": r.get("rule", ""),
                    "instances": r.get("instances", "1"),
                    "description": r.get("description", ""),
                    "help_url": r.get("help_url", ""),
                }
                for r in csv_tables["wcag_summary.csv"]
            ]
        for v in axe_rows:
            axe_records.append(
                make_norm_record(
                    "axe-core",
                    v.get("page_url", ""),
                    v.get("page_title", ""),
                    _safe_int(v.get("depth", 0)),
                    v.get("wcag_level", "WCAG A"),
                    v.get("wcag_criteria", "N/A"),
                    v.get("rule_id", ""),
                    v.get("impact", "moderate"),
                    _safe_int(v.get("instances", 1), 1),
                    v.get("description", ""),
                    v.get("failing_selector_sample", ""),
                    v.get("failing_html_sample", ""),
                    v.get("failure_summary", ""),
                    v.get("help_url", ""),
                    prelim_ver,
                )
            )
        for v in csv_tables.get("wcag_ibm_compliance_report.csv", []):
            ibm_records.append(
                make_norm_record(
                    "ibm-equal-access",
                    v.get("page_url", ""),
                    v.get("page_title", ""),
                    _safe_int(v.get("depth", 0)),
                    v.get("wcag_level", "WCAG A"),
                    v.get("wcag_criteria", "N/A"),
                    v.get("rule_id", ""),
                    v.get("impact", ""),
                    _safe_int(v.get("instances", 1), 1),
                    v.get("description", ""),
                    v.get("failing_selector_sample", ""),
                    v.get("failing_html_sample", ""),
                    v.get("failure_summary", ""),
                    v.get("help_url", ""),
                    prelim_ver,
                )
            )

    wcag_version = infer_wcag_version(standards_checked, all_raw_criteria)
    for rec in axe_records + ibm_records:
        rec.wcag_version = wcag_version

    if not (json_data and isinstance(json_data.get("pages"), dict)):
        # Reconcile page scan status when generic page compliance CSV marked Untested despite engine records existing
        for r in axe_records + ibm_records:
            u = r.page_url
            if not u:
                continue
            if u in pages_meta and pages_meta[u].get("scan_error") == "Untested":
                pages_meta[u]["scan_error"] = None
            elif u not in pages_meta:
                pages_meta[u] = {
                    "url": u,
                    "title": r.page_title or "",
                    "depth": r.depth,
                    "scan_error": None,
                    "axe_overall_compliance": None,
                    "ibm_overall_compliance": None,
                    "ibm_potential_count": 0,
                    "ibm_recommendation_count": 0,
                    "ibm_manual_count": 0,
                }

    # Page counts & completeness
    pages_crawled = len(csv_tables["pages.csv"]) if "pages.csv" in csv_tables else len(pages_meta)
    total_attempted = len(pages_meta)
    err_pages = sum(1 for pm in pages_meta.values() if pm.get("scan_error"))
    ok_pages = total_attempted - err_pages

    # Cross-validate CSV vs JSON consistency
    csv_summary = csv_tables.get("wcag_comparison_summary.csv", [])
    if csv_summary and json_data and isinstance(json_data.get("pages"), dict):
        for row in csv_summary:
            if row.get("metric") == "Total Violations Found":
                csv_axe = _safe_int(row.get("axe_core", -1), -1)
                csv_ibm = _safe_int(row.get("ibm_equal_access", -1), -1)
                if csv_axe >= 0 and csv_axe != len(axe_records):
                    warnings.append(f"Summary CSV axe count ({csv_axe}) differs from JSON ({len(axe_records)}).")
                if csv_ibm >= 0 and csv_ibm != len(ibm_records):
                    warnings.append(f"Summary CSV IBM count ({csv_ibm}) differs from JSON ({len(ibm_records)}).")

    if err_pages > 0:
        warnings.append(f"{err_pages} of {total_attempted} attempted pages timed out / errored during scan and are excluded from per-page violation denominators.")

    # Track elements index by page
    elements_index: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for row in csv_tables.get("wcag_failing_elements.csv", []):
        u = row.get("page_url", "").strip()
        if u:
            elements_index[u].append(row)

    return UniversityDataset(
        dataset_id=dataset_id,
        scan_fingerprint=scan_fingerprint,
        university_name=university_name,
        website_url=website_url,
        base_domain=base_domain,
        scan_run_id=scan_run_id,
        scan_timestamp=scan_timestamp,
        source_label=source_label,
        engines_present=engines_present or ["axe-core"],
        standards_checked=standards_checked,
        wcag_version=wcag_version,
        total_pages_crawled=pages_crawled,
        total_pages_attempted=total_attempted,
        successfully_scanned_pages=ok_pages,
        scan_error_pages=err_pages,
        pages_meta=pages_meta,
        axe_records=axe_records,
        ibm_records=ibm_records,
        ibm_potential_count=ibm_potential_total,
        ibm_recommendation_count=ibm_rec_total,
        ibm_manual_count=ibm_manual_total,
        failing_elements_index=dict(elements_index),
        comparison_rows=csv_tables.get("wcag_comparison_report.csv", []),
        page_comparison_rows=csv_tables.get("wcag_page_comparison.csv", []),
        bundle_validation={
            "primary_source": json_source_name or "CSV fallback",
            "present_files": present_files,
            "present_count": len([f for f in present_files if f in EXPECTED_REPORT_TYPES]),
            "expected_count": len(EXPECTED_REPORT_TYPES),
            "missing_files": missing_expected,
            "warnings": warnings,
            "is_valid": len(pages_meta) > 0,
        },
    )


def load_bundle_from_directory(directory_path: str, university_name_override: Optional[str] = None) -> Optional[UniversityDataset]:
    """Loads a complete university scan bundle from a local report directory."""
    if not os.path.isdir(directory_path):
        return None
    file_map: Dict[str, bytes] = {}
    for fname in os.listdir(directory_path):
        fpath = os.path.join(directory_path, fname)
        if not os.path.isfile(fpath):
            continue
        if not (fname.lower().endswith(".json") or fname.lower().endswith(".csv")):
            continue
        with open(fpath, "rb") as f:
            raw = f.read()
        rtype = _classify_report_file(fname, raw)
        if rtype:
            file_map[rtype] = raw
    if not file_map:
        return None
    ds = _make_dataset_from_files(file_map, source_label=directory_path, university_name_override=university_name_override)
    return ds if ds.bundle_validation["is_valid"] else None


def discover_workspace_bundles(reports_root: str = "reports", db_path: str = "audit_database.db") -> List[Dict[str, Any]]:
    """Discovers available university scan bundles in reports/ and audit_database.db."""
    found: List[Dict[str, Any]] = []
    seen_runs = set()

    if os.path.isdir(reports_root):
        for entry in sorted(os.listdir(reports_root), reverse=True):
            sub = os.path.join(reports_root, entry)
            if not os.path.isdir(sub):
                continue
            ds = load_bundle_from_directory(sub)
            if ds:
                seen_runs.add(ds.scan_run_id)
                found.append({
                    "run_id": ds.scan_run_id,
                    "dataset_id": ds.dataset_id,
                    "university_name": ds.university_name,
                    "website_url": ds.website_url,
                    "base_domain": ds.base_domain,
                    "scan_timestamp": ds.scan_timestamp,
                    "pages_attempted": ds.total_pages_attempted,
                    "pages_scanned": ds.successfully_scanned_pages,
                    "engines": ds.engines_present,
                    "report_files_count": ds.bundle_validation["present_count"],
                    "source_dir": sub,
                })

    # Also check database runs not yet materialized in reports/
    if os.path.exists(db_path):
        try:
            from database import list_runs
            for r in list_runs(db_path=db_path):
                rid = r["run_id"]
                if rid in seen_runs or r.get("status") not in ("completed", None, ""):
                    continue
                found.append({
                    "run_id": rid,
                    "dataset_id": f"db_{rid}",
                    "university_name": infer_university_name([], r["base_domain"], r["start_url"]),
                    "website_url": r["start_url"],
                    "base_domain": r["base_domain"],
                    "scan_timestamp": r.get("finished_at") or r.get("started_at"),
                    "pages_attempted": r.get("total_pages_crawled", 0),
                    "pages_scanned": r.get("total_pages_crawled", 0),
                    "engines": ["axe-core"],
                    "report_files_count": 0,
                    "source_dir": r.get("report_dir") or "",
                })
        except Exception:
            pass

    return found


def import_uploaded_files(
    uploaded_items: List[Tuple[str, bytes]],
    existing_fingerprints: Optional[set] = None,
    university_name_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Accepts arbitrary uploaded files (JSONs, CSVs, folders with relative paths, and/or ZIP archives),
    automatically separates and groups files belonging to each university scan, validates scan
    coherence, prevents duplicates, and returns imported UniversityDataset objects + diagnostics.
    """
    existing_fps = set(existing_fingerprints or set())
    expanded: List[Tuple[str, bytes]] = []

    # Expand ZIP archives if provided
    for orig_name, raw in uploaded_items:
        if orig_name.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                    for zname in zf.namelist():
                        if zname.endswith("/") or zname.startswith("__MACOSX"):
                            continue
                        if zname.lower().endswith((".json", ".csv")):
                            expanded.append((f"{orig_name}/{zname}", zf.read(zname)))
            except Exception:
                continue
        else:
            expanded.append((orig_name, raw))

    # Classify each file and detect its folder / domain / run_id signature
    classified: List[Dict[str, Any]] = []
    rejected_files: List[Dict[str, str]] = []

    for rel_path, raw in expanded:
        rtype = _classify_report_file(rel_path, raw)
        if not rtype:
            rejected_files.append({"filename": rel_path, "reason": "Unrecognized or non-WCAG report file"})
            continue

        norm_rel = rel_path.replace("\\", "/")
        folder_key = norm_rel.rsplit("/", 1)[0] if "/" in norm_rel else ""

        domain = ""
        run_id = ""
        summary_sig = None

        if rtype.endswith(".json"):
            try:
                jobj = json.loads(raw.decode("utf-8", errors="replace"))
                if isinstance(jobj.get("pages"), dict) and jobj["pages"]:
                    _, domain = _root_site_url(list(jobj["pages"].keys()))
                    run_id = str((jobj.get("metadata") or {}).get("run_id") or "")
                elif isinstance(jobj.get("run"), dict):
                    _, domain = _root_site_url([jobj["run"].get("start_url", "")])
                    run_id = str(jobj["run"].get("run_id") or "")
            except Exception:
                pass
        elif rtype == "wcag_comparison_summary.csv":
            try:
                rows = _parse_csv_rows(raw)
                tot_p = None
                tot_axe = None
                tot_ibm = None
                for row in rows:
                    m = row.get("metric", "")
                    if m == "Total Pages Audited":
                        tot_p = _safe_int(row.get("axe_core", -1), -1)
                    elif m == "Total Violations Found":
                        tot_axe = _safe_int(row.get("axe_core", -1), -1)
                        tot_ibm = _safe_int(row.get("ibm_equal_access", -1), -1)
                if tot_p is not None and tot_axe is not None:
                    summary_sig = (tot_p, tot_axe, tot_ibm)
            except Exception:
                pass
        elif rtype.endswith(".csv"):
            try:
                rows = _parse_csv_rows(raw)
                urls = [(r.get("page_url") or r.get("page") or r.get("url") or "").strip() for r in rows]
                _, domain = _root_site_url([u for u in urls if u])
            except Exception:
                pass

        classified.append({
            "rel_path": norm_rel,
            "folder_key": folder_key,
            "rtype": rtype,
            "raw": raw,
            "domain": domain,
            "run_id": run_id,
            "summary_sig": summary_sig,
        })

    # Group files into bundles:
    # Priority 1: Distinct folder path when files came from folders/ZIPs (and verify single domain per folder)
    # Priority 2: Domain (+ run_id if present in JSON)
    # Priority 3: Attach orphan wcag_comparison_summary.csv by matching summary_sig
    groups: Dict[str, Dict[str, bytes]] = defaultdict(dict)
    group_labels: Dict[str, str] = {}
    deferred_summaries: List[Dict[str, Any]] = []

    for item in classified:
        if item["rtype"] == "wcag_comparison_summary.csv" and not item["folder_key"]:
            deferred_summaries.append(item)
            continue
        if item["folder_key"]:
            gkey = f"folder::{item['folder_key']}::{item['domain'] or 'any'}"
            # If folder has both domain-less files and domain files from a single folder, merge by folder_key
            existing_folder_keys = [k for k in groups if k.startswith(f"folder::{item['folder_key']}::")]
            if item["domain"] == "" and existing_folder_keys:
                gkey = existing_folder_keys[0]
            elif item["domain"] and f"folder::{item['folder_key']}::any" in groups:
                groups[gkey].update(groups.pop(f"folder::{item['folder_key']}::any"))
            label = item["folder_key"]
        elif item["domain"]:
            gkey = f"domain::{item['domain']}::{item['run_id'] or 'auto'}"
            existing_dom = [k for k in groups if k.startswith(f"domain::{item['domain']}::")]
            if not item["run_id"] and existing_dom:
                gkey = existing_dom[0]
            elif item["run_id"] and f"domain::{item['domain']}::auto" in groups:
                groups[gkey].update(groups.pop(f"domain::{item['domain']}::auto"))
            label = item["domain"]
        else:
            rejected_files.append({"filename": item["rel_path"], "reason": "Could not determine university domain for file"})
            continue

        groups[gkey][item["rtype"]] = item["raw"]
        group_labels[gkey] = label

    # Build preliminary datasets, attach deferred summaries by (total_pages, axe_issues, ibm_issues)
    datasets: List[UniversityDataset] = []
    duplicates: List[Dict[str, str]] = []
    invalid_bundles: List[Dict[str, Any]] = []

    use_override = university_name_override if len(groups) == 1 else None
    prelim_datasets: List[Tuple[str, UniversityDataset]] = []
    for gkey, fmap in groups.items():
        ds = _make_dataset_from_files(fmap, source_label=group_labels.get(gkey, gkey), university_name_override=use_override)
        prelim_datasets.append((gkey, ds))

    for s_item in deferred_summaries:
        sig = s_item["summary_sig"]
        matched = False
        if sig:
            for gkey, ds in prelim_datasets:
                if (ds.total_pages_attempted, len(ds.axe_records), len(ds.ibm_records)) == sig:
                    groups[gkey]["wcag_comparison_summary.csv"] = s_item["raw"]
                    ds.bundle_validation["present_files"] = sorted(groups[gkey].keys())
                    if "wcag_comparison_summary.csv" in ds.bundle_validation["missing_files"]:
                        ds.bundle_validation["missing_files"].remove("wcag_comparison_summary.csv")
                    ds.bundle_validation["present_count"] = len([f for f in ds.bundle_validation["present_files"] if f in EXPECTED_REPORT_TYPES])
                    matched = True
                    break
        if not matched:
            rejected_files.append({
                "filename": s_item["rel_path"],
                "reason": "Summary CSV could not be matched uniquely to an uploaded university scan",
            })

    for _, ds in prelim_datasets:
        if not ds.bundle_validation["is_valid"]:
            invalid_bundles.append({
                "source": ds.source_label,
                "reason": "No scannable page or compliance records found in bundle.",
                "warnings": ds.bundle_validation["warnings"],
            })
            continue
        if ds.scan_fingerprint in existing_fps:
            duplicates.append({
                "university_name": ds.university_name,
                "website_url": ds.website_url,
                "scan_run_id": ds.scan_run_id,
                "reason": "Duplicate scan detected (same website and scan run ID already imported).",
            })
            continue
        existing_fps.add(ds.scan_fingerprint)
        datasets.append(ds)

    return {
        "datasets": datasets,
        "duplicates": duplicates,
        "rejected_files": rejected_files,
        "invalid_bundles": invalid_bundles,
    }
