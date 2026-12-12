"""
Phase 10: Benchmarking Export Generators.
All exports read directly from the exact compute_benchmark_suite() output
so exported tables and PDF reports match dashboard calculations 1:1.
"""
import csv
import html
import io
import json
import zipfile
from datetime import datetime
from typing import Any, Dict

from .wcag_taxonomy import PRINCIPLES


def _csv_bytes(headers, rows) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""))


def export_ranking_csv_bytes(suite: Dict[str, Any]) -> bytes:
    headers = [
        "Rank",
        "University Name",
        "Website URL",
        "Scan Run ID",
        "Estimated Performance Score (0-100)",
        "Performance Category",
        "Baseline Compliance Status",
        "Confidence Level",
        "Pages Attempted",
        "Pages Scanned Successfully",
        "Affected Pages",
        "Affected Pages (%)",
        "Axe Violation Records",
        "IBM Violation Records",
        "IBM Potential Issues",
        "IBM Recommendations",
        "IBM Manual Checks",
        "Consolidated Unique Findings",
        "Unique Rule Types",
        "Unique WCAG Criteria",
        "Critical (Consolidated)",
        "Serious (Consolidated)",
        "Moderate (Consolidated)",
        "Minor (Consolidated)",
        "Severity-Weighted Issue Rate (pts/page)",
        "Critical+Serious Rate (/page)",
        "WCAG A Findings",
        "WCAG AA Findings",
        "WCAG AAA Findings",
        "Rank Explanation",
    ]
    rows = []
    for u in suite.get("universities", []):
        ov = u["overall"]
        sc = u["scoring"]
        sev = u["severity"]["consolidated"]
        rm = sc.get("raw_metrics", {})
        ibm_cat = u["engines"]["ibm_equal_access"]["categories"]
        lv = u["wcag_levels"]["consolidated"]
        rows.append([
            sc.get("rank") if sc.get("rank") is not None else "Unrankable",
            u["university_name"],
            u["website_url"],
            u["scan_config"]["scan_run_id"],
            sc.get("estimated_score") if sc.get("estimated_score") is not None else "N/A",
            sc.get("performance_category", ""),
            sc.get("baseline_status", ""),
            sc.get("confidence", ""),
            ov["total_pages_attempted"],
            ov["successfully_scanned_pages"],
            ov["pages_with_violations"],
            ov["affected_pages_pct"] if ov["affected_pages_pct"] is not None else "N/A",
            ov["total_axe_violation_records"],
            ov["total_ibm_violation_records"],
            ibm_cat["potential_issues"],
            ibm_cat["recommendations"],
            ibm_cat["manual_checks"],
            ov["consolidated_unique_findings"],
            ov["unique_accessibility_rules"],
            ov["unique_wcag_criteria_violated"],
            sev["critical"],
            sev["serious"],
            sev["moderate"],
            sev["minor"],
            rm.get("severity_weighted_issue_rate", "N/A"),
            rm.get("critical_serious_rate", "N/A"),
            lv["WCAG A"]["violations"],
            lv["WCAG AA"]["violations"],
            lv["WCAG AAA"]["violations"],
            sc.get("rank_explanation", ""),
        ])
    return _csv_bytes(headers, rows)


def export_severity_csv_bytes(suite: Dict[str, Any]) -> bytes:
    headers = [
        "Rank",
        "University Name",
        "Successfully Scanned Pages",
        "Consolidated Critical",
        "Consolidated Serious",
        "Consolidated Moderate",
        "Consolidated Minor",
        "Consolidated Total",
        "Axe Critical",
        "Axe Serious",
        "Axe Moderate",
        "Axe Minor",
        "IBM Critical (WCAG-Mapped)",
        "IBM Serious (WCAG-Mapped)",
        "IBM Moderate (WCAG-Mapped)",
        "IBM Minor (WCAG-Mapped)",
    ]
    rows = []
    for u in suite.get("universities", []):
        cs = u["severity"]["consolidated"]
        ax = u["severity"]["axe"]
        ib = u["severity"]["ibm"]
        rows.append([
            u["scoring"].get("rank") or "Unrankable",
            u["university_name"],
            u["overall"]["successfully_scanned_pages"],
            cs["critical"], cs["serious"], cs["moderate"], cs["minor"],
            sum(cs.values()),
            ax["critical"], ax["serious"], ax["moderate"], ax["minor"],
            ib["critical"], ib["serious"], ib["moderate"], ib["minor"],
        ])
    return _csv_bytes(headers, rows)


def export_principles_csv_bytes(suite: Dict[str, Any]) -> bytes:
    headers = [
        "Rank",
        "University Name",
        "Perceivable Findings",
        "Perceivable Instances",
        "Operable Findings",
        "Operable Instances",
        "Understandable Findings",
        "Understandable Instances",
        "Robust Findings",
        "Robust Instances",
        "Unclassified / Non-Standard Findings",
        "Unclassified Instances",
    ]
    rows = []
    for u in suite.get("universities", []):
        pr = u["wcag_principles"]["consolidated"]
        rows.append([
            u["scoring"].get("rank") or "Unrankable",
            u["university_name"],
            pr["Perceivable"]["findings"], pr["Perceivable"]["instances"],
            pr["Operable"]["findings"], pr["Operable"]["instances"],
            pr["Understandable"]["findings"], pr["Understandable"]["instances"],
            pr["Robust"]["findings"], pr["Robust"]["instances"],
            pr["Unclassified"]["findings"], pr["Unclassified"]["instances"],
        ])
    return _csv_bytes(headers, rows)


def export_consolidated_csv_bytes(suite: Dict[str, Any]) -> bytes:
    headers = [
        "University Name",
        "Website URL",
        "Page URL",
        "Detection Status",
        "Match Reason",
        "Semantic Group",
        "WCAG Level",
        "Validated WCAG Criteria",
        "Non-Standard Criteria",
        "WCAG Principles",
        "Impact",
        "Deduplicated Instances",
        "Axe Instances",
        "IBM Instances",
        "Axe Rule IDs",
        "IBM Rule IDs",
        "Description",
    ]
    rows = []
    for u in suite.get("universities", []):
        for ci in u.get("consolidated_issues", []):
            rows.append([
                u["university_name"],
                u["website_url"],
                ci["page_url"],
                ci["detection_status"],
                ci["match_reason"],
                ci["semantic_group"],
                ci["wcag_level"],
                ", ".join(ci["criteria"]) or "N/A",
                ", ".join(ci["non_standard_criteria"]) or "",
                ", ".join(ci["principles"]),
                ci["impact"],
                ci["instances_count"],
                ci["axe_instances"],
                ci["ibm_instances"],
                "; ".join(ci["axe_rule_ids"]),
                "; ".join(ci["ibm_rule_ids"]),
                ci["description"],
            ])
    return _csv_bytes(headers, rows)


def export_cross_engine_csv_bytes(suite: Dict[str, Any]) -> bytes:
    headers = [
        "Rank",
        "University Name",
        "Engines Run",
        "Axe Violation Records",
        "Axe Affected Instances",
        "Axe Unique Rules",
        "Axe Unique Criteria",
        "IBM Violation Records",
        "IBM Affected Instances",
        "IBM Unique Rules",
        "IBM Unique Criteria",
        "IBM Potential Issues",
        "IBM Recommendations",
        "IBM Manual Checks",
        "Cross-Engine Consensus Findings",
        "Axe-Only Findings",
        "IBM-Only Findings",
        "Total Consolidated Findings",
        "Consensus Rate (%)",
        "Page Agreement (%)",
        "Criteria Jaccard Overlap",
        "Common Criteria",
        "Axe-Only Criteria",
        "IBM-Only Criteria",
    ]
    rows = []
    for u in suite.get("universities", []):
        ax = u["engines"]["axe_core"]
        ib = u["engines"]["ibm_equal_access"]
        ce = u["engines"]["cross_engine"]
        cat = ib["categories"]
        rows.append([
            u["scoring"].get("rank") or "Unrankable",
            u["university_name"],
            ", ".join(u["scan_config"]["engines_present"]),
            ax["total_violation_records"],
            ax["total_affected_instances"],
            ax["unique_rules"],
            ax["unique_wcag_criteria"],
            ib["total_violation_records"],
            ib["total_affected_instances"],
            ib["unique_rules"],
            ib["unique_wcag_criteria"],
            cat["potential_issues"],
            cat["recommendations"],
            cat["manual_checks"],
            ce["consensus_count"],
            ce["axe_only_count"],
            ce["ibm_only_count"],
            ce["total_consolidated_count"],
            ce["consensus_rate_pct"] if ce["consensus_rate_pct"] is not None else "N/A",
            ce["page_agreement_pct"] if ce["page_agreement_pct"] is not None else "N/A",
            ce["criteria_jaccard"],
            ", ".join(ce["common_criteria"]),
            ", ".join(ce["axe_only_criteria"]),
            ", ".join(ce["ibm_only_criteria"]),
        ])
    return _csv_bytes(headers, rows)


def export_university_html(u: Dict[str, Any]) -> str:
    """Renders a standalone analytical report HTML for a single university matching Phase 9."""
    sc = u["scoring"]
    ov = u["overall"]
    ce = u["engines"]["cross_engine"]
    ax = u["engines"]["axe_core"]
    ib = u["engines"]["ibm_equal_access"]
    cat = ib["categories"]
    pr = u["wcag_principles"]["consolidated"]
    lv = u["wcag_levels"]["consolidated"]
    sev = u["severity"]["consolidated"]

    crit_rows = "".join(
        f"<tr><td><code>{_esc(c['criterion'])}</code></td><td>{_esc(c['title'])}</td><td>{_esc(c['level'])}</td>"
        f"<td>{_esc(c['principle'])}</td><td>{_esc(c['highest_impact'])}</td><td>{c['affected_pages']}</td><td>{c['instances']}</td></tr>"
        for c in u.get("top_criteria", [])
    )
    page_rows = "".join(
        f"<tr><td><code>{_esc(p['page_url'])}</code></td><td>{p['axe_violations']}</td><td>{p['ibm_violations']}</td>"
        f"<td>{p['consolidated_findings']}</td><td>{p['consolidated_instances']}</td>"
        f"<td>{_esc(p['scan_error'] or 'Scanned OK')}</td></tr>"
        for p in u.get("page_wise", [])
    )
    rec_rows = "".join(
        f"<li><strong>[{_esc(r['priority'].upper())}] {_esc(r['rule_group'])}</strong> "
        f"({r['affected_pages']} pages, {r['instances']} elements): {_esc(r['recommendation'])}</li>"
        for r in u.get("recommendations", [])
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>University Accessibility Report — {_esc(u['university_name'])}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #111827; margin: 28px; line-height: 1.5; }}
  h1, h2 {{ margin: 0 0 8px; }}
  h2 {{ margin-top: 24px; font-size: 16px; border-bottom: 1px solid #e5e7eb; padding-bottom: 4px; }}
  .meta {{ font-size: 13px; color: #4b5563; margin-bottom: 16px; }}
  .disclaimer {{ background: #fffbeb; border: 1px solid #fde68a; padding: 10px 14px; border-radius: 6px; font-size: 12px; margin-bottom: 18px; }}
  .grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 16px; }}
  .kpi {{ border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px 12px; }}
  .kpi small {{ display: block; color: #6b7280; font-size: 11px; text-transform: uppercase; }}
  .kpi strong {{ font-size: 20px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 6px 8px; text-align: left; }}
  th {{ background: #f9fafb; }}
  code {{ font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11px; }}
</style>
</head>
<body>
  <h1>{_esc(u['university_name'])} — WCAG Accessibility Benchmark Report</h1>
  <div class="meta">
    Website: <code>{_esc(u['website_url'])}</code> &bull;
    Run ID: <code>{_esc(u['scan_config']['scan_run_id'])}</code> &bull;
    Scan Timestamp: {_esc(u['scan_config']['scan_timestamp'])} &bull;
    Engines: {_esc(', '.join(u['scan_config']['engines_present']))} &bull;
    Standard: {_esc(u['scan_config']['wcag_version'])}
  </div>
  <div class="disclaimer">
    <strong>Estimated Automated Score:</strong> {sc.get('estimated_score', 'N/A')}/100 (Rank #{sc.get('rank') or 'Unrankable'}).
    This is an estimated automated performance score, NOT an official WCAG compliance percentage.
    Baseline Status: <strong>{_esc(sc.get('baseline_status'))}</strong>.
  </div>
  <div class="grid">
    <div class="kpi"><small>Pages Scanned</small><strong>{ov['successfully_scanned_pages']} / {ov['total_pages_attempted']}</strong></div>
    <div class="kpi"><small>Affected Pages</small><strong>{ov['pages_with_violations']} ({ov['affected_pages_pct']}%)</strong></div>
    <div class="kpi"><small>Consolidated Issues</small><strong>{ov['consolidated_unique_findings']}</strong></div>
    <div class="kpi"><small>Raw Engine Records</small><strong>Axe {ov['total_axe_violation_records']} / IBM {ov['total_ibm_violation_records']}</strong></div>
  </div>
  <h2>Rank Explanation</h2>
  <p style="font-size:13px">{_esc(sc.get('rank_explanation', ''))}</p>
  <h2>Two-Engine Breakdown &amp; Cross-Engine Matching</h2>
  <table>
    <thead><tr><th>Metric</th><th>Deque axe-core</th><th>IBM Equal Access</th><th>Consolidated / Consensus</th></tr></thead>
    <tbody>
      <tr><td>Confirmed Violation Records</td><td>{ax['total_violation_records']}</td><td>{ib['total_violation_records']}</td><td>{ce['total_consolidated_count']} ({ce['consensus_count']} consensus, {ce['axe_only_count']} axe-only, {ce['ibm_only_count']} ibm-only)</td></tr>
      <tr><td>Affected Element Instances</td><td>{ax['total_affected_instances']}</td><td>{ib['total_affected_instances']}</td><td>{ov['consolidated_affected_instances']}</td></tr>
      <tr><td>IBM Potential / Recommendations / Manual</td><td>—</td><td>{cat['potential_issues']} / {cat['recommendations']} / {cat['manual_checks']}</td><td>Kept strictly separate from confirmed violations</td></tr>
    </tbody>
  </table>
  <h2>Severity, WCAG Level &amp; Principle Breakdown (Consolidated)</h2>
  <table>
    <thead><tr><th>Dimension</th><th>Breakdown</th></tr></thead>
    <tbody>
      <tr><td>Severity</td><td>Critical: {sev['critical']} | Serious: {sev['serious']} | Moderate: {sev['moderate']} | Minor: {sev['minor']}</td></tr>
      <tr><td>WCAG Levels</td><td>Level A: {lv['WCAG A']['violations']} ({lv['WCAG A']['unique_criteria']} criteria) | Level AA: {lv['WCAG AA']['violations']} ({lv['WCAG AA']['unique_criteria']} criteria) | Level AAA: {lv['WCAG AAA']['violations']} ({lv['WCAG AAA']['unique_criteria']} criteria)</td></tr>
      <tr><td>WCAG Principles (Validated)</td><td>{', '.join(f'{p}: {pr[p]["findings"]}' for p in PRINCIPLES)} | Unclassified: {pr['Unclassified']['findings']}</td></tr>
    </tbody>
  </table>
  <h2>Most Problematic WCAG Success Criteria</h2>
  <table>
    <thead><tr><th>Criterion</th><th>Title</th><th>Level</th><th>Principle</th><th>Impact</th><th>Pages</th><th>Instances</th></tr></thead>
    <tbody>{crit_rows or '<tr><td colspan="7">None</td></tr>'}</tbody>
  </table>
  <h2>Page-Wise Accessibility Performance</h2>
  <table>
    <thead><tr><th>Page URL</th><th>Axe</th><th>IBM</th><th>Consolidated</th><th>Instances</th><th>Status</th></tr></thead>
    <tbody>{page_rows}</tbody>
  </table>
  <h2>Recommended Improvements</h2>
  <ul style="font-size:13px">{rec_rows or '<li>No automated findings to remediate.</li>'}</ul>
</body>
</html>"""


def export_university_zip_bytes(u: Dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("university_report.html", export_university_html(u))
        zf.writestr("university_metrics.json", json.dumps(u, indent=2, ensure_ascii=False))
        single_suite = {"universities": [u]}
        zf.writestr("consolidated_findings.csv", export_consolidated_csv_bytes(single_suite))
    buf.seek(0)
    return buf.getvalue()


def render_comparative_pdf_html(suite: Dict[str, Any]) -> str:
    """Renders a publication-ready HTML analytical report for conversion to PDF."""
    cards = suite["summary_cards"]
    comp = suite["comparative_extremes"]
    ranked = suite["universities"]
    meth = suite["methodology"]
    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rank_rows = ""
    for u in ranked:
        sc = u["scoring"]
        ov = u["overall"]
        sev = u["severity"]["consolidated"]
        rank_rows += (
            f"<tr><td><strong>#{sc.get('rank') or '—'}</strong></td>"
            f"<td><strong>{_esc(u['university_name'])}</strong><br/><small>{_esc(u['website_url'])}</small></td>"
            f"<td><strong>{sc.get('estimated_score') if sc.get('estimated_score') is not None else 'N/A'}</strong></td>"
            f"<td>{ov['successfully_scanned_pages']}/{ov['total_pages_attempted']}</td>"
            f"<td>{ov['pages_with_violations']} ({ov['affected_pages_pct']}%)</td>"
            f"<td>{sev['critical']} / {sev['serious']} / {sev['moderate']} / {sev['minor']}</td>"
            f"<td>{ov['consolidated_unique_findings']} (Axe {ov['total_axe_violation_records']} / IBM {ov['total_ibm_violation_records']})</td>"
            f"<td>{_esc(sc.get('baseline_status'))}</td></tr>"
        )

    crit_rows = "".join(
        f"<tr><td><code>{_esc(c['criterion'])}</code></td><td>{_esc(c['title'])}</td><td>{_esc(c['level'])}</td>"
        f"<td>{_esc(c['principle'])}</td><td>{c['universities_affected']}</td><td>{c['total_instances']}</td>"
        f"<td>{_esc(c['severity'])}</td></tr>"
        for c in suite.get("criteria_analysis", [])[:15]
    )

    insight_items = "".join(
        f"<li><strong>{_esc(ins['category'])}:</strong> {_esc(ins['text'])}</li>"
        for ins in suite.get("insights", [])
    )

    meth_rows = "".join(
        f"<tr><td><strong>{_esc(m['label'])}</strong></td><td>{m['weight_pct']}%</td>"
        f"<td><code>{_esc(m['formula'])}</code></td><td>{_esc(m['limitations'])}</td></tr>"
        for m in meth["metrics"]
    )

    warnings_html = ""
    if suite["comparability_summary"]["cohort_warnings"]:
        warnings_html = "<div class='warn'><strong>Comparability Warnings:</strong><ul>" + "".join(
            f"<li>{_esc(w)}</li>" for w in suite["comparability_summary"]["cohort_warnings"]
        ) + "</ul></div>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #111827; font-size: 11px; line-height: 1.45; }}
  h1 {{ font-size: 20px; margin: 0 0 4px; }}
  h2 {{ font-size: 14px; margin: 18px 0 6px; border-bottom: 1.5px solid #4f46e5; padding-bottom: 3px; color: #1e1b4b; }}
  .sub {{ color: #4b5563; font-size: 11px; margin-bottom: 12px; }}
  .disclaimer {{ background: #fef3c7; border: 1px solid #f59e0b; padding: 8px 10px; border-radius: 5px; margin-bottom: 12px; font-size: 10.5px; }}
  .warn {{ background: #fef2f2; border: 1px solid #fca5a5; padding: 8px 10px; border-radius: 5px; margin-bottom: 12px; font-size: 10.5px; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 14px; }}
  .kpi {{ border: 1px solid #d1d5db; border-radius: 6px; padding: 8px; }}
  .kpi small {{ display: block; color: #6b7280; font-size: 9.5px; text-transform: uppercase; }}
  .kpi strong {{ font-size: 15px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 10px; }}
  th, td {{ border: 1px solid #d1d5db; padding: 5px 6px; text-align: left; vertical-align: top; }}
  th {{ background: #f3f4f6; font-weight: 600; }}
  code {{ font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 9.5px; }}
  ul {{ margin: 4px 0; padding-left: 18px; }}
  .page-break {{ page-break-before: always; }}
</style>
</head>
<body>
  <h1>Multi-University WCAG Accessibility Benchmarking Report</h1>
  <div class="sub">Generated: {gen_at} &bull; Engines: Deque axe-core &amp; IBM Equal Access &bull; Normalized Deduplicated Analysis</div>
  <div class="disclaimer"><strong>Methodological Notice:</strong> {_esc(meth['disclaimer'])}</div>
  {warnings_html}
  <div class="kpis">
    <div class="kpi"><small>Universities Analyzed</small><strong>{cards['universities_analyzed']}</strong></div>
    <div class="kpi"><small>Pages Scanned (OK / Attempted)</small><strong>{cards['total_pages_scanned']} / {cards['total_pages_attempted']}</strong></div>
    <div class="kpi"><small>Consolidated Findings (Raw: {cards['raw_combined_records_unadjusted']})</small><strong>{cards['consolidated_unique_findings']}</strong></div>
    <div class="kpi"><small>Average Estimated Score</small><strong>{cards['average_performance_score'] or 'N/A'} / 100</strong></div>
  </div>
  <h2>University Accessibility Ranking</h2>
  <table>
    <thead>
      <tr><th>Rank</th><th>University</th><th>Est. Score</th><th>Scanned</th><th>Affected Pages</th><th>C / S / M / m</th><th>Consolidated (Raw Engines)</th><th>Baseline Status</th></tr>
    </thead>
    <tbody>{rank_rows}</tbody>
  </table>
  <h2>Key Analytical Insights</h2>
  <ul>{insight_items}</ul>
  <h2>Top Violated WCAG Success Criteria Across Universities</h2>
  <table>
    <thead><tr><th>Criterion</th><th>Title</th><th>Level</th><th>Principle</th><th>Universities</th><th>Total Instances</th><th>Severity</th></tr></thead>
    <tbody>{crit_rows}</tbody>
  </table>
  <div class="page-break"></div>
  <h2>Scoring Methodology, Formulas &amp; Limitations</h2>
  <p><strong>Severity Weights:</strong> Critical = 10, Serious = 7, Moderate = 4, Minor = 1.<br/>
  <strong>Normalization:</strong> {_esc(meth['normalization_method'])}</p>
  <table>
    <thead><tr><th>Metric</th><th>Weight</th><th>Formula</th><th>Limitations</th></tr></thead>
    <tbody>{meth_rows}</tbody>
  </table>
  <h2>Rank Explanations by University</h2>
  <ul>
    {"".join(f"<li><strong>#{u['scoring'].get('rank') or '—'} {_esc(u['university_name'])}:</strong> {_esc(u['scoring'].get('rank_explanation', ''))}</li>" for u in ranked)}
  </ul>
</body>
</html>"""


def export_comparative_pdf_bytes(suite: Dict[str, Any]) -> bytes:
    """Renders the comparative analytical report to PDF bytes via Playwright Chromium."""
    from playwright.sync_api import sync_playwright

    html_doc = render_comparative_pdf_html(suite)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html_doc, wait_until="load")
            pdf_bytes = page.pdf(
                format="A4",
                print_background=True,
                margin={"top": "12mm", "bottom": "12mm", "left": "10mm", "right": "10mm"},
            )
            return pdf_bytes
        finally:
            browser.close()

