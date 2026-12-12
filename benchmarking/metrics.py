"""
Phases 5 & 7: Individual University Performance Metrics, Cross-University Comparative
Analysis, Dynamic Insights, and Detailed 17-Section University Reports.
"""
from collections import Counter, defaultdict
from typing import Any, Dict, List

from .matcher import match_and_consolidate
from .models import ConsolidatedIssue, NormalizedViolationRecord, SEVERITY_ORDER, UniversityDataset
from .scoring import score_and_rank_universities
from .wcag_taxonomy import PRINCIPLES, get_criterion_info

REMEDIATION_RECOMMENDATIONS = {
    "image-alt-text": "Add concise, meaningful `alt` attributes to informative `<img>` and `<svg>` elements; mark purely decorative media with `alt=\"\"` or `aria-hidden=\"true\"`.",
    "color-contrast": "Increase foreground/background contrast ratios to at least 4.5:1 for normal text and 3:1 for large text (WCAG 1.4.3 AA).",
    "link-accessible-name": "Ensure every `<a>` element has descriptive link text, `aria-label`, or alt text on nested images so screen readers convey link destination.",
    "button-and-widget-name": "Provide accessible text or `aria-label` on icon-only buttons, navbar toggles, and custom ARIA widgets.",
    "form-input-label": "Associate visible `<label for=\"...\">` elements or `aria-label` attributes with every form input, search box, and select control.",
    "page-language": "Declare a valid primary language on the root `<html>` element (e.g., `<html lang=\"en\">`).",
    "iframe-title": "Add concise, descriptive `title` attributes to all `<iframe>` embeds (maps, portals, videos).",
    "target-size": "Increase interactive click/tap target dimensions or spacing to at least 24x24 CSS pixels (WCAG 2.2 SC 2.5.8).",
    "marquee-moving-content": "Remove deprecated `<marquee>` elements and replace scrolling announcements with static or pauseable CSS/ARIA components.",
    "label-in-name": "Ensure programmatic `aria-label` attributes contain the exact visible text label shown on buttons and links.",
    "unique-id": "Eliminate duplicate `id` attributes across repeated template components so ARIA and label references remain unambiguous.",
    "landmarks-and-bypass": "Wrap page sections in semantic `<header>`, `<nav>`, `<main>`, and `<footer>` landmarks and provide a visible 'Skip to main content' link.",
    "autocomplete": "Use valid HTML `autocomplete` tokens on user identity/contact input fields.",
    "viewport-zoom": "Remove `user-scalable=no` and `maximum-scale=1` from `<meta name=\"viewport\">` so users can zoom up to 200%+.",
    "table-headers": "Add properly scoped `<th>` headers (`scope=\"col\"` / `scope=\"row\"`) to all data tables.",
}


def _level_stats_from_records(records: List[Any]) -> Dict[str, Dict[str, Any]]:
    levels = ("WCAG A", "WCAG AA", "WCAG AAA", "Best Practice")
    out = {lvl: {"violations": 0, "instances": 0, "unique_criteria": 0, "criteria_list": []} for lvl in levels}
    crit_sets = {lvl: set() for lvl in levels}
    for r in records:
        lvl = r.wcag_level if r.wcag_level in out else "WCAG A"
        out[lvl]["violations"] += 1
        out[lvl]["instances"] += r.instances_count
        crit_sets[lvl].update(r.validated_criteria)
    for lvl in levels:
        out[lvl]["unique_criteria"] = len(crit_sets[lvl])
        out[lvl]["criteria_list"] = sorted(crit_sets[lvl])
    return out


def _principle_stats(records: List[Any]) -> Dict[str, Dict[str, Any]]:
    """
    Classifies findings under Perceivable, Operable, Understandable, Robust using validated criteria.
    Findings with missing/non-standard criteria (e.g. 'HTML', 'ARIA') go to 'Unclassified'.
    Multi-principle findings (e.g. '2.4.4, 4.1.2') are recorded both per-criterion (for exact POUR attribution)
    and tracked so totals remain transparent without silent guessing.
    """
    buckets = list(PRINCIPLES) + ["Unclassified"]
    out = {p: {"findings": 0, "instances": 0, "unique_criteria": 0, "criteria_list": []} for p in buckets}
    crit_sets = {p: set() for p in buckets}
    multi_principle_count = 0

    for r in records:
        val_crit = r.validated_criteria
        if not val_crit:
            out["Unclassified"]["findings"] += 1
            out["Unclassified"]["instances"] += r.instances_count
            crit_sets["Unclassified"].update(r.non_standard_criteria or ["Unspecified"])
            continue
        p_set = []
        for c in val_crit:
            info = get_criterion_info(c)
            if info:
                p = info["principle"]
                crit_sets[p].add(c)
                if p not in p_set:
                    p_set.append(p)
        if not p_set:
            out["Unclassified"]["findings"] += 1
            out["Unclassified"]["instances"] += r.instances_count
        else:
            if len(p_set) > 1:
                multi_principle_count += 1
            for p in p_set:
                out[p]["findings"] += 1
                out[p]["instances"] += r.instances_count

    for p in buckets:
        out[p]["unique_criteria"] = len(crit_sets[p])
        out[p]["criteria_list"] = sorted(crit_sets[p])
    out["_meta"] = {"multi_principle_findings_count": multi_principle_count}
    return out


def build_university_summary(dataset: UniversityDataset) -> Dict[str, Any]:
    """Computes Phases 4, 5 & 9 metrics for a single UniversityDataset."""
    matched = match_and_consolidate(dataset)
    axe_stats = matched["axe_stats"]
    ibm_stats = matched["ibm_stats"]
    consolidated: List[ConsolidatedIssue] = matched["consolidated"]
    cross_engine = matched["cross_engine"]

    n_ok = dataset.successfully_scanned_pages
    affected_pages = sorted({c.page_url for c in consolidated})
    ok_page_urls = [u for u, pm in dataset.pages_meta.items() if not pm.get("scan_error")]
    clean_pages = [u for u in ok_page_urls if u not in set(affected_pages)]

    cons_sev = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
    cons_sev_inst = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
    cons_rules = set()
    cons_criteria = set()
    for c in consolidated:
        imp = c.impact if c.impact in cons_sev else "moderate"
        cons_sev[imp] += 1
        cons_sev_inst[imp] += c.instances_count
        cons_rules.add(c.primary_rule_id)
        cons_criteria.update(c.validated_criteria)

    overall = {
        "total_pages_crawled": dataset.total_pages_crawled,
        "total_pages_attempted": dataset.total_pages_attempted,
        "successfully_scanned_pages": n_ok,
        "scan_error_pages": dataset.scan_error_pages,
        "pages_with_violations": len(affected_pages),
        "pages_without_violations": len(clean_pages),
        "affected_pages_pct": round((len(affected_pages) / n_ok) * 100, 1) if n_ok > 0 else None,
        "total_axe_violation_records": axe_stats["total_violation_records"],
        "total_ibm_violation_records": ibm_stats["total_violation_records"],
        "raw_combined_records_unadjusted": axe_stats["total_violation_records"] + ibm_stats["total_violation_records"],
        "consolidated_unique_findings": len(consolidated),
        "consolidated_affected_instances": sum(c.instances_count for c in consolidated),
        "unique_accessibility_rules": len(cons_rules),
        "axe_affected_instances": axe_stats["total_affected_instances"],
        "ibm_affected_instances": ibm_stats["total_affected_instances"],
        "unique_wcag_criteria_violated": len(cons_criteria),
        "unique_wcag_criteria_list": sorted(cons_criteria),
    }

    wcag_levels = {
        "axe": _level_stats_from_records(dataset.axe_records),
        "ibm": _level_stats_from_records(dataset.ibm_records),
        "consolidated": _level_stats_from_records(consolidated),
    }

    wcag_principles = {
        "axe": _principle_stats(dataset.axe_records),
        "ibm": _principle_stats(dataset.ibm_records),
        "consolidated": _principle_stats(consolidated),
    }

    # Most problematic criteria & rules for this university
    crit_agg: Dict[str, Dict[str, Any]] = {}
    rule_agg: Dict[str, Dict[str, Any]] = {}
    for c in consolidated:
        for cr in c.validated_criteria:
            if cr not in crit_agg:
                info = get_criterion_info(cr) or {}
                crit_agg[cr] = {
                    "criterion": cr,
                    "title": info.get("title", f"WCAG {cr}"),
                    "level": info.get("level", c.wcag_level),
                    "principle": info.get("principle", "Unclassified"),
                    "w3c_url": info.get("w3c_url", ""),
                    "findings": 0,
                    "instances": 0,
                    "highest_impact": c.impact,
                    "pages": set(),
                    "rules": set(),
                }
            crit_agg[cr]["findings"] += 1
            crit_agg[cr]["instances"] += c.instances_count
            crit_agg[cr]["pages"].add(c.page_url)
            crit_agg[cr]["rules"].add(c.primary_rule_id)
            if SEVERITY_ORDER.get(c.impact, 99) < SEVERITY_ORDER.get(crit_agg[cr]["highest_impact"], 99):
                crit_agg[cr]["highest_impact"] = c.impact

        rkey = c.primary_rule_id
        if rkey not in rule_agg:
            rule_agg[rkey] = {
                "rule_group": rkey,
                "description": c.description,
                "wcag_level": c.wcag_level,
                "criteria": set(),
                "impact": c.impact,
                "findings": 0,
                "instances": 0,
                "pages": set(),
                "axe_rules": set(),
                "ibm_rules": set(),
                "help_urls": list(c.help_urls),
            }
        rule_agg[rkey]["findings"] += 1
        rule_agg[rkey]["instances"] += c.instances_count
        rule_agg[rkey]["pages"].add(c.page_url)
        rule_agg[rkey]["criteria"].update(c.validated_criteria)
        rule_agg[rkey]["axe_rules"].update(c.axe_rule_ids)
        rule_agg[rkey]["ibm_rules"].update(c.ibm_rule_ids)
        for hu in c.help_urls:
            if hu not in rule_agg[rkey]["help_urls"]:
                rule_agg[rkey]["help_urls"].append(hu)

    top_criteria = sorted(
        [
            {
                **{k: v for k, v in item.items() if k not in ("pages", "rules")},
                "affected_pages": len(item["pages"]),
                "associated_rules": sorted(item["rules"]),
            }
            for item in crit_agg.values()
        ],
        key=lambda x: (-x["instances"], -x["findings"], x["criterion"]),
    )

    top_rules = sorted(
        [
            {
                **{k: v for k, v in item.items() if k not in ("pages", "criteria", "axe_rules", "ibm_rules")},
                "affected_pages": len(item["pages"]),
                "criteria": sorted(item["criteria"]),
                "axe_rules": sorted(item["axe_rules"]),
                "ibm_rules": sorted(item["ibm_rules"]),
            }
            for item in rule_agg.values()
        ],
        key=lambda x: (-x["instances"], -x["findings"], x["rule_group"]),
    )

    # Page-wise performance breakdown
    page_wise = []
    for u, pmeta in dataset.pages_meta.items():
        p_cons = [c for c in consolidated if c.page_url == u]
        p_axe = [r for r in dataset.axe_records if r.page_url == u]
        p_ibm = [r for r in dataset.ibm_records if r.page_url == u]
        p_sev = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
        for c in p_cons:
            if c.impact in p_sev:
                p_sev[c.impact] += 1
        page_wise.append({
            "page_url": u,
            "page_title": pmeta.get("title", ""),
            "depth": pmeta.get("depth", 0),
            "scan_error": pmeta.get("scan_error"),
            "axe_violations": len(p_axe),
            "ibm_violations": len(p_ibm),
            "consolidated_findings": len(p_cons),
            "consolidated_instances": sum(c.instances_count for c in p_cons),
            "severity": p_sev,
            "axe_compliance": pmeta.get("axe_overall_compliance"),
            "ibm_compliance": pmeta.get("ibm_overall_compliance"),
        })

    # Sample failing HTML elements across consolidated findings
    failing_elements_sample = []
    for c in sorted(consolidated, key=lambda x: (SEVERITY_ORDER.get(x.impact, 99), -x.instances_count)):
        if c.failing_elements:
            for el in c.failing_elements[:3]:
                failing_elements_sample.append({
                    "page_url": c.page_url,
                    "rule": c.primary_rule_id,
                    "wcag_level": c.wcag_level,
                    "criteria": ", ".join(c.validated_criteria) or "N/A",
                    "impact": c.impact,
                    "target_selector": el.get("target_selector", c.failing_selector_sample),
                    "html_snippet": el.get("html_snippet", c.failing_html_sample),
                    "failure_summary": el.get("failure_summary", ""),
                    "help_url": c.help_urls[0] if c.help_urls else "",
                })
        elif c.failing_selector_sample or c.failing_html_sample:
            failing_elements_sample.append({
                "page_url": c.page_url,
                "rule": c.primary_rule_id,
                "wcag_level": c.wcag_level,
                "criteria": ", ".join(c.validated_criteria) or "N/A",
                "impact": c.impact,
                "target_selector": c.failing_selector_sample,
                "html_snippet": c.failing_html_sample,
                "failure_summary": c.description,
                "help_url": c.help_urls[0] if c.help_urls else "",
            })
        if len(failing_elements_sample) >= 120:
            break

    # Actionable university-specific recommendations
    recommendations = []
    for r in top_rules[:8]:
        rg = r["rule_group"]
        advice = REMEDIATION_RECOMMENDATIONS.get(
            rg,
            f"Remediate '{rg}' across {r['affected_pages']} affected page(s) ({r['instances']} element instances): {r['description']}",
        )
        recommendations.append({
            "priority": r["impact"],
            "rule_group": rg,
            "criteria": r["criteria"],
            "affected_pages": r["affected_pages"],
            "instances": r["instances"],
            "recommendation": advice,
            "help_urls": r["help_urls"],
        })

    return {
        "dataset_id": dataset.dataset_id,
        "scan_fingerprint": dataset.scan_fingerprint,
        "university_name": dataset.university_name,
        "website_url": dataset.website_url,
        "base_domain": dataset.base_domain,
        "scan_config": {
            "scan_run_id": dataset.scan_run_id,
            "scan_timestamp": dataset.scan_timestamp,
            "engines_present": dataset.engines_present,
            "standards_checked": dataset.standards_checked,
            "wcag_version": dataset.wcag_version,
            "source_label": dataset.source_label,
        },
        "bundle_validation": dataset.bundle_validation,
        "overall": overall,
        "engines": {
            "axe_core": axe_stats,
            "ibm_equal_access": ibm_stats,
            "cross_engine": cross_engine,
        },
        "severity": {
            "axe": axe_stats["severity_records"],
            "axe_instances": axe_stats["severity_instances"],
            "ibm": ibm_stats["severity_records"],
            "ibm_instances": ibm_stats["severity_instances"],
            "consolidated": cons_sev,
            "consolidated_instances": cons_sev_inst,
        },
        "wcag_levels": wcag_levels,
        "wcag_principles": wcag_principles,
        "top_criteria": top_criteria,
        "top_rules": top_rules,
        "page_wise": page_wise,
        "failing_elements_sample": failing_elements_sample,
        "recommendations": recommendations,
        "consolidated_issues": [
            {
                "issue_id": c.issue_id,
                "page_url": c.page_url,
                "wcag_level": c.wcag_level,
                "criteria": c.validated_criteria,
                "non_standard_criteria": c.non_standard_criteria,
                "principles": c.principles,
                "detection_status": c.detection_status,
                "match_reason": c.match_reason,
                "semantic_group": c.semantic_group,
                "primary_rule_id": c.primary_rule_id,
                "axe_rule_ids": c.axe_rule_ids,
                "ibm_rule_ids": c.ibm_rule_ids,
                "impact": c.impact,
                "instances_count": c.instances_count,
                "axe_instances": c.axe_instances,
                "ibm_instances": c.ibm_instances,
                "description": c.description,
                "help_urls": c.help_urls,
            }
            for c in consolidated
        ],
    }


def compute_benchmark_suite(datasets: List[UniversityDataset]) -> Dict[str, Any]:
    """
    Executes Phases 4-8 across all imported UniversityDataset objects:
      - Individual university metrics
      - Fair 0-100 ranking & comparability warnings
      - Cross-university extremes & recurring criteria/rules
      - Dynamic evidence-backed analytical insights
    """
    summaries = [build_university_summary(ds) for ds in datasets]
    ranking_res = score_and_rank_universities(summaries)
    ranked = ranking_res["ranked"]

    rankable = [u for u in ranked if u["scoring"]["rankable"]]

    # Cross-university criteria aggregation (Section 6)
    crit_global: Dict[str, Dict[str, Any]] = {}
    rule_global: Dict[str, Dict[str, Any]] = {}
    consensus_global: Counter = Counter()

    for u in ranked:
        uname = u["university_name"]
        for cr in u["top_criteria"]:
            cid = cr["criterion"]
            if cid not in crit_global:
                crit_global[cid] = {
                    "criterion": cid,
                    "title": cr["title"],
                    "level": cr["level"],
                    "principle": cr["principle"],
                    "w3c_url": cr["w3c_url"],
                    "universities": set(),
                    "total_findings": 0,
                    "total_instances": 0,
                    "highest_impact": cr["highest_impact"],
                    "associated_rules": set(),
                }
            crit_global[cid]["universities"].add(uname)
            crit_global[cid]["total_findings"] += cr["findings"]
            crit_global[cid]["total_instances"] += cr["instances"]
            crit_global[cid]["associated_rules"].update(cr["associated_rules"])
            if SEVERITY_ORDER.get(cr["highest_impact"], 99) < SEVERITY_ORDER.get(crit_global[cid]["highest_impact"], 99):
                crit_global[cid]["highest_impact"] = cr["highest_impact"]

        for rl in u["top_rules"]:
            rg = rl["rule_group"]
            if rg not in rule_global:
                rule_global[rg] = {
                    "rule_group": rg,
                    "description": rl["description"],
                    "impact": rl["impact"],
                    "wcag_level": rl["wcag_level"],
                    "universities": set(),
                    "total_findings": 0,
                    "total_instances": 0,
                    "criteria": set(),
                    "help_urls": list(rl["help_urls"]),
                }
            rule_global[rg]["universities"].add(uname)
            rule_global[rg]["total_findings"] += rl["findings"]
            rule_global[rg]["total_instances"] += rl["instances"]
            rule_global[rg]["criteria"].update(rl["criteria"])
            if SEVERITY_ORDER.get(rl["impact"], 99) < SEVERITY_ORDER.get(rule_global[rg]["impact"], 99):
                rule_global[rg]["impact"] = rl["impact"]

        for ci in u["consolidated_issues"]:
            if ci["detection_status"] == "Both Engines (Consensus)":
                consensus_global[ci["primary_rule_id"]] += 1

    criteria_analysis = sorted(
        [
            {
                "criterion": k,
                "title": v["title"],
                "level": v["level"],
                "principle": v["principle"],
                "w3c_url": v["w3c_url"],
                "universities_affected": len(v["universities"]),
                "university_names": sorted(v["universities"]),
                "total_findings": v["total_findings"],
                "total_instances": v["total_instances"],
                "severity": v["highest_impact"],
                "associated_issues": sorted(v["associated_rules"]),
            }
            for k, v in crit_global.items()
        ],
        key=lambda x: (-x["universities_affected"], -x["total_instances"], x["criterion"]),
    )

    recurring_issues = sorted(
        [
            {
                "rule_group": k,
                "description": v["description"],
                "impact": v["impact"],
                "wcag_level": v["wcag_level"],
                "universities_affected": len(v["universities"]),
                "university_names": sorted(v["universities"]),
                "total_findings": v["total_findings"],
                "total_instances": v["total_instances"],
                "criteria": sorted(v["criteria"]),
                "help_urls": v["help_urls"],
            }
            for k, v in rule_global.items()
        ],
        key=lambda x: (-x["universities_affected"], -x["total_instances"], x["rule_group"]),
    )

    # Phase 7: Cross-University Comparative Extremes
    comparative = _compute_comparative_extremes(rankable, criteria_analysis, recurring_issues, consensus_global)

    # Overall Summary Cards (Section 1)
    scores = [u["scoring"]["estimated_score"] for u in rankable if u["scoring"]["estimated_score"] is not None]
    best_u = rankable[0] if rankable else None
    summary_cards = {
        "universities_analyzed": len(ranked),
        "rankable_universities": len(rankable),
        "total_pages_attempted": sum(u["overall"]["total_pages_attempted"] for u in ranked),
        "total_pages_scanned": sum(u["overall"]["successfully_scanned_pages"] for u in ranked),
        "raw_axe_violation_records": sum(u["overall"]["total_axe_violation_records"] for u in ranked),
        "raw_ibm_violation_records": sum(u["overall"]["total_ibm_violation_records"] for u in ranked),
        "raw_combined_records_unadjusted": sum(u["overall"]["raw_combined_records_unadjusted"] for u in ranked),
        "consolidated_unique_findings": sum(u["overall"]["consolidated_unique_findings"] for u in ranked),
        "critical_findings_consolidated": sum(u["severity"]["consolidated"]["critical"] for u in ranked),
        "average_performance_score": round(sum(scores) / len(scores), 2) if scores else None,
        "best_performing_university": {
            "university_name": best_u["university_name"],
            "estimated_score": best_u["scoring"]["estimated_score"],
            "dataset_id": best_u["dataset_id"],
        } if best_u else None,
    }

    # Dynamic Analytical Insights (Section 8)
    insights = _generate_dynamic_insights(rankable, comparative, criteria_analysis, recurring_issues)

    return {
        "summary_cards": summary_cards,
        "universities": ranked,
        "comparative_extremes": comparative,
        "criteria_analysis": criteria_analysis,
        "recurring_issues": recurring_issues,
        "insights": insights,
        "comparability_summary": ranking_res["comparability_summary"],
        "methodology": ranking_res["methodology"],
    }


def _compute_comparative_extremes(
    rankable: List[Dict[str, Any]],
    criteria_analysis: List[Dict[str, Any]],
    recurring_issues: List[Dict[str, Any]],
    consensus_global: Counter,
) -> Dict[str, Any]:
    if not rankable:
        return {}

    def pick_pair(fn, reverse=False):
        ordered = sorted(rankable, key=fn, reverse=reverse)
        u = ordered[0]
        return {"university_name": u["university_name"], "dataset_id": u["dataset_id"], "value": fn(u)}

    lowest_swir = pick_pair(lambda u: u["scoring"]["raw_metrics"]["severity_weighted_issue_rate"])
    highest_swir = pick_pair(lambda u: u["scoring"]["raw_metrics"]["severity_weighted_issue_rate"], reverse=True)
    fewest_critical = pick_pair(lambda u: u["severity"]["consolidated"]["critical"])
    highest_crit_rate = pick_pair(
        lambda u: round(u["severity"]["consolidated"]["critical"] / max(1, u["overall"]["successfully_scanned_pages"]), 2),
        reverse=True,
    )
    fewest_affected_pct = pick_pair(lambda u: u["overall"]["affected_pages_pct"] or 0.0)
    most_unique_issues = pick_pair(lambda u: u["overall"]["unique_accessibility_rules"], reverse=True)

    axe_users = [u for u in rankable if "axe-core" in u["scan_config"]["engines_present"]]
    ibm_users = [u for u in rankable if "ibm-equal-access" in u["scan_config"]["engines_present"]]
    both_users = [u for u in rankable if u["engines"]["cross_engine"]["both_engines_ran"]]

    best_axe = None
    if axe_users:
        u_axe = min(axe_users, key=lambda u: u["overall"]["total_axe_violation_records"] / max(1, u["overall"]["successfully_scanned_pages"]))
        best_axe = {
            "university_name": u_axe["university_name"],
            "dataset_id": u_axe["dataset_id"],
            "value": round(u_axe["overall"]["total_axe_violation_records"] / max(1, u_axe["overall"]["successfully_scanned_pages"]), 2),
            "records": u_axe["overall"]["total_axe_violation_records"],
        }

    best_ibm = None
    if ibm_users:
        u_ibm = min(ibm_users, key=lambda u: u["overall"]["total_ibm_violation_records"] / max(1, u["overall"]["successfully_scanned_pages"]))
        best_ibm = {
            "university_name": u_ibm["university_name"],
            "dataset_id": u_ibm["dataset_id"],
            "value": round(u_ibm["overall"]["total_ibm_violation_records"] / max(1, u_ibm["overall"]["successfully_scanned_pages"]), 2),
            "records": u_ibm["overall"]["total_ibm_violation_records"],
        }

    highest_agreement = None
    if both_users:
        u_ag = max(both_users, key=lambda u: u["engines"]["cross_engine"]["consensus_rate_pct"] or 0.0)
        highest_agreement = {
            "university_name": u_ag["university_name"],
            "dataset_id": u_ag["dataset_id"],
            "consensus_rate_pct": u_ag["engines"]["cross_engine"]["consensus_rate_pct"],
            "page_agreement_pct": u_ag["engines"]["cross_engine"]["page_agreement_pct"],
        }

    highest_level_a = pick_pair(lambda u: u["wcag_levels"]["consolidated"]["WCAG A"]["violations"], reverse=True)

    # Principle totals across cohort
    principle_totals = {p: 0 for p in PRINCIPLES}
    for u in rankable:
        for p in PRINCIPLES:
            principle_totals[p] += u["wcag_principles"]["consolidated"][p]["findings"]
    most_problematic_principle = max(principle_totals.items(), key=lambda kv: kv[1]) if principle_totals else ("N/A", 0)

    critical_issues = [r for r in recurring_issues if r["impact"] == "critical"]

    return {
        "lowest_severity_weighted_rate": lowest_swir,
        "highest_severity_weighted_rate": highest_swir,
        "fewest_critical_findings": fewest_critical,
        "highest_critical_rate": highest_crit_rate,
        "fewest_affected_pages_pct": fewest_affected_pct,
        "most_unique_issues": most_unique_issues,
        "best_axe_results": best_axe,
        "best_ibm_results": best_ibm,
        "highest_cross_engine_agreement": highest_agreement,
        "highest_level_a_failures": highest_level_a,
        "most_common_issue": recurring_issues[0] if recurring_issues else None,
        "most_violated_criterion": criteria_analysis[0] if criteria_analysis else None,
        "most_problematic_principle": {"principle": most_problematic_principle[0], "findings": most_problematic_principle[1], "totals": principle_totals},
        "most_common_critical_issue": critical_issues[0] if critical_issues else None,
        "multi_university_consensus_issues": [
            {"rule_group": rg, "consensus_occurrences": cnt}
            for rg, cnt in consensus_global.most_common(5)
        ],
    }


def _generate_dynamic_insights(
    rankable: List[Dict[str, Any]],
    comp: Dict[str, Any],
    criteria_analysis: List[Dict[str, Any]],
    recurring_issues: List[Dict[str, Any]],
) -> List[Dict[str, str]]:
    """Generates evidence-backed analytical insights dynamically from actual computed metrics."""
    if not rankable:
        return []
    insights: List[Dict[str, str]] = []

    if len(rankable) >= 2:
        low_u = comp["lowest_severity_weighted_rate"]
        high_u = comp["highest_severity_weighted_rate"]
        insights.append({
            "category": "Performance Spread",
            "text": (
                f"{low_u['university_name']} achieved the lowest severity-weighted issue rate "
                f"({low_u['value']} pts/page) compared to {high_u['university_name']} "
                f"({high_u['value']} pts/page)."
            ),
        })

    lvl_a_sites = sum(1 for u in rankable if u["wcag_levels"]["consolidated"]["WCAG A"]["violations"] > 0)
    if lvl_a_sites > 0:
        high_a = comp["highest_level_a_failures"]
        insights.append({
            "category": "Baseline Compliance",
            "text": (
                f"{lvl_a_sites} of {len(rankable)} ranked universities failed WCAG Level A baseline checks; "
                f"{high_a['university_name']} recorded the most Level A findings ({high_a['value']})."
            ),
        })

    if comp.get("most_problematic_principle") and comp["most_problematic_principle"]["findings"] > 0:
        mp = comp["most_problematic_principle"]
        insights.append({
            "category": "WCAG Principle",
            "text": (
                f"{mp['principle']} is the most affected WCAG principle across the cohort "
                f"({mp['findings']} validated criterion-mapped findings)."
            ),
        })

    if recurring_issues:
        top_r = recurring_issues[0]
        insights.append({
            "category": "Recurring Issue",
            "text": (
                f"'{top_r['rule_group']}' ({top_r['description']}) recurs across "
                f"{top_r['universities_affected']} of {len(rankable)} universities with "
                f"{top_r['total_instances']} consolidated affected element instances."
            ),
        })

    if criteria_analysis:
        top_c = criteria_analysis[0]
        insights.append({
            "category": "WCAG Success Criterion",
            "text": (
                f"WCAG {top_c['criterion']} ({top_c['title']}, {top_c['level']}) is the most frequently violated "
                f"criterion, impacting {top_c['universities_affected']} universities ({top_c['total_instances']} element instances)."
            ),
        })

    if comp.get("highest_cross_engine_agreement"):
        ag = comp["highest_cross_engine_agreement"]
        insights.append({
            "category": "Dual-Engine Agreement",
            "text": (
                f"{ag['university_name']} showed the highest cross-engine consensus rate "
                f"({ag['consensus_rate_pct']}% consolidated issue consensus between axe-core and IBM Equal Access)."
            ),
        })

    low_completeness = [u for u in rankable if u["scoring"]["scan_completeness_pct"] < 80.0]
    if low_completeness:
        names = ", ".join(f"{u['university_name']} ({u['scoring']['scan_completeness_pct']}%)" for u in low_completeness)
        insights.append({
            "category": "Data Completeness",
            "text": f"Partial page-load timeouts occurred on {names}; rates use only successfully scanned pages.",
        })

    return insights

