"""
Phase 6: Fair, Explainable Accessibility Performance Scoring & Ranking Algorithm.
IMPORTANT: Produces an Estimated Automated Accessibility Performance Score (0-100),
NEVER an official WCAG compliance percentage.

Severity Weights:
  - Critical: 10
  - Serious : 7
  - Moderate: 4
  - Minor   : 1

Metric Weights:
  - Severity-weighted issue rate : 40%
  - Critical & serious issue rate: 25%
  - Affected-page percentage     : 15%
  - Unique issue diversity       : 10%
  - WCAG criteria failure load   : 10%
"""
import math
from typing import Any, Dict, List

from .models import SEVERITY_WEIGHTS

METRIC_WEIGHTS = {
    "severity_weighted_rate": 0.40,
    "critical_serious_rate": 0.25,
    "affected_page_pct": 0.15,
    "unique_issue_diversity": 0.10,
    "wcag_criteria_performance": 0.10,
}

# Reference saturation scales for reproducible bounded exponential normalization (0..100):
# score = 100 * exp(-raw / scale), strictly monotonic and cohort-size invariant.
NORMALIZATION_SCALES = {
    "severity_weighted_rate": 75.0,
    "critical_serious_rate": 6.0,
    "unique_issue_diversity": 18.0,
    "wcag_criteria_performance": 12.0,
}

METHODOLOGY_DOCUMENTATION = {
    "disclaimer": (
        "This 0-100 Accessibility Performance Score is an estimated comparative metric based on "
        "automated Deque axe-core and/or IBM Equal Access checks. It is NOT an official WCAG "
        "compliance percentage, and zero automated violations never prove full WCAG conformance."
    ),
    "severity_weights": SEVERITY_WEIGHTS,
    "normalization_method": (
        "Bounded exponential saturation: score_i = 100 * exp(-metric_i / scale_i) for unbounded rate/count "
        "metrics, and (100 - affected_page_pct) for bounded percentage metrics. Unlike min-max cohort scaling, "
        "reference-anchored exponential normalization preserves absolute reproducibility when adding or removing "
        "universities and prevents small 2-university cohorts from collapsing one university to 0 and the other to 100."
    ),
    "metrics": [
        {
            "key": "severity_weighted_rate",
            "label": "Severity-Weighted Issue Rate",
            "weight_pct": 40,
            "formula": "SWIR = (10*Critical + 7*Serious + 4*Moderate + 1*Minor) / successfully_scanned_pages; SubScore = 100 * exp(-SWIR / 75)",
            "denominator": "successfully_scanned_pages (non-error pages only)",
            "interpretation": "Lower weighted severity density per scanned page yields a higher sub-score (100 = 0 issues).",
            "limitations": "Measures rule-finding density per page rather than total failing DOM nodes, preventing single repeated template widgets from completely obscuring structural defects.",
        },
        {
            "key": "critical_serious_rate",
            "label": "Critical & Serious Issue Performance",
            "weight_pct": 25,
            "formula": "CSRate = (Critical + Serious consolidated findings) / successfully_scanned_pages; SubScore = 100 * exp(-CSRate / 6)",
            "denominator": "successfully_scanned_pages",
            "interpretation": "Penalizes high-impact blockers affecting assistive technologies per scanned page.",
            "limitations": "IBM Equal Access severity is derived from WCAG level (A->critical, AA->serious) whereas axe-core provides native impact ratings.",
        },
        {
            "key": "affected_page_pct",
            "label": "Affected-Page Percentage",
            "weight_pct": 15,
            "formula": "AffectedPct = (pages_with_violations / successfully_scanned_pages) * 100; SubScore = 100 - AffectedPct",
            "denominator": "successfully_scanned_pages",
            "interpretation": "Rewards sites where a higher proportion of sampled pages have zero detected violations.",
            "limitations": "Most university sites share global header/footer templates, often pushing AffectedPct toward 100%.",
        },
        {
            "key": "unique_issue_diversity",
            "label": "Unique Issue Diversity",
            "weight_pct": 10,
            "formula": "UniqueTypes = count(distinct consolidated semantic issue rules/groups); SubScore = 100 * exp(-UniqueTypes / 18)",
            "denominator": "Site-wide distinct consolidated rule groups",
            "interpretation": "Fewer distinct classes of accessibility defects indicate narrower remediation scope.",
            "limitations": "Larger page samples may naturally encounter slightly more distinct template components.",
        },
        {
            "key": "wcag_criteria_performance",
            "label": "WCAG Success Criteria Performance",
            "weight_pct": 10,
            "formula": "UniqueCriteria = count(distinct validated WCAG 2.x criteria failed); SubScore = 100 * exp(-UniqueCriteria / 12)",
            "denominator": "Distinct validated numeric WCAG criteria failed",
            "interpretation": "Measures breadth of WCAG guideline failures across A, AA, and AAA.",
            "limitations": "Automated engines test ~30-45% of WCAG success criteria; non-tested criteria require manual testing.",
        },
    ],
}


def _score_category(score: float, level_a_failures: int) -> str:
    if level_a_failures > 0:
        if score >= 65:
            return "Moderate (Baseline Level A Failures)"
        if score >= 40:
            return "Needs Improvement (Baseline Level A Failures)"
        return "Critical Remediation Needed (Level A Failures)"
    if score >= 85:
        return "Strong Automated Performance (Requires Manual Audit)"
    if score >= 65:
        return "Moderate Automated Performance"
    return "Needs Improvement"


def score_and_rank_universities(university_summaries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Computes normalized sub-scores, overall 0-100 estimated Accessibility Performance Score,
    comparability audit flags, and deterministic rankings across all universities.
    """
    if not university_summaries:
        return {
            "ranked": [],
            "comparability_summary": {
                "fully_comparable": True,
                "cohort_warnings": [],
                "engines_observed": [],
                "page_range": {"min": 0, "max": 0},
            },
            "methodology": METHODOLOGY_DOCUMENTATION,
        }

    # Cohort reference checks for comparability
    engines_signatures = {tuple(sorted(u["scan_config"]["engines_present"])) for u in university_summaries}
    standards_signatures = {tuple(sorted(u["scan_config"]["standards_checked"])) for u in university_summaries}
    page_counts = [u["overall"]["successfully_scanned_pages"] for u in university_summaries if u["overall"]["successfully_scanned_pages"] > 0]
    min_pages = min(page_counts) if page_counts else 0
    max_pages = max(page_counts) if page_counts else 0

    cohort_warnings: List[str] = []
    if len(engines_signatures) > 1:
        cohort_warnings.append(
            "Engine mismatch across cohort: some universities were scanned with both Axe-Core + IBM Equal Access while others used a single engine."
        )
    if len(standards_signatures) > 1 and any(standards_signatures):
        cohort_warnings.append(
            "WCAG standards mismatch: imported scans evaluated different WCAG rule tag sets."
        )
    if min_pages > 0 and max_pages >= min_pages * 3:
        cohort_warnings.append(
            f"Sample-size disparity: scanned page counts range from {min_pages} to {max_pages} pages across universities."
        )

    scored_entries = []
    for u in university_summaries:
        ov = u["overall"]
        sev = u["severity"]["consolidated"]
        ok_pages = ov["successfully_scanned_pages"]
        attempted = ov["total_pages_attempted"]
        completeness_pct = round((ok_pages / attempted) * 100, 1) if attempted > 0 else 0.0

        flags: List[str] = []
        if ok_pages == 0:
            flags.append("Unrankable: 0 pages scanned successfully")
        if completeness_pct < 75.0:
            flags.append(f"Low scan completeness ({ok_pages}/{attempted} pages = {completeness_pct}%)")
        if len(u["scan_config"]["engines_present"]) < 2:
            flags.append(f"Single-engine scan only ({', '.join(u['scan_config']['engines_present'])})")
        if ok_pages > 0 and ok_pages < 5:
            flags.append(f"Small page sample ({ok_pages} pages)")
        if u["bundle_validation"]["missing_files"]:
            flags.append(f"Missing {len(u['bundle_validation']['missing_files'])} optional report file(s)")

        if ok_pages <= 0:
            scoring = {
                "rankable": False,
                "estimated_score": None,
                "performance_category": "Unrankable (Incomplete Scan)",
                "baseline_status": "Unknown (No Scanned Pages)",
                "confidence": "None",
                "comparability_flags": flags,
                "raw_metrics": {},
                "sub_scores": {},
                "weighted_contributions": {},
            }
        else:
            crit = sev["critical"]
            ser = sev["serious"]
            mod = sev["moderate"]
            mnr = sev["minor"]

            sw_total = (
                SEVERITY_WEIGHTS["critical"] * crit
                + SEVERITY_WEIGHTS["serious"] * ser
                + SEVERITY_WEIGHTS["moderate"] * mod
                + SEVERITY_WEIGHTS["minor"] * mnr
            )
            swir = sw_total / ok_pages
            cs_rate = (crit + ser) / ok_pages
            aff_pct = ov["affected_pages_pct"] or 0.0
            uniq_types = ov["unique_accessibility_rules"]
            uniq_crit = ov["unique_wcag_criteria_violated"]

            sub_swir = 100.0 * math.exp(-swir / NORMALIZATION_SCALES["severity_weighted_rate"])
            sub_cs = 100.0 * math.exp(-cs_rate / NORMALIZATION_SCALES["critical_serious_rate"])
            sub_aff = max(0.0, 100.0 - aff_pct)
            sub_div = 100.0 * math.exp(-uniq_types / NORMALIZATION_SCALES["unique_issue_diversity"])
            sub_crit = 100.0 * math.exp(-uniq_crit / NORMALIZATION_SCALES["wcag_criteria_performance"])

            total_score = (
                sub_swir * METRIC_WEIGHTS["severity_weighted_rate"]
                + sub_cs * METRIC_WEIGHTS["critical_serious_rate"]
                + sub_aff * METRIC_WEIGHTS["affected_page_pct"]
                + sub_div * METRIC_WEIGHTS["unique_issue_diversity"]
                + sub_crit * METRIC_WEIGHTS["wcag_criteria_performance"]
            )
            total_score = round(max(0.0, min(100.0, total_score)), 2)

            level_a_fail = u["wcag_levels"]["consolidated"]["WCAG A"]["violations"]
            level_aa_fail = u["wcag_levels"]["consolidated"]["WCAG AA"]["violations"]
            if level_a_fail > 0:
                baseline_status = f"Baseline Non-Compliant ({level_a_fail} Level A findings)"
            elif level_aa_fail > 0:
                baseline_status = f"Failed AA Baseline ({level_aa_fail} Level AA findings)"
            else:
                baseline_status = "No Automated A/AA Violations (Manual Audit Required)"

            confidence = "High"
            if completeness_pct < 70.0 or len(u["scan_config"]["engines_present"]) < 2:
                confidence = "Low"
            elif completeness_pct < 90.0 or ok_pages < 6:
                confidence = "Moderate"

            scoring = {
                "rankable": True,
                "estimated_score": total_score,
                "performance_category": _score_category(total_score, level_a_fail),
                "baseline_status": baseline_status,
                "confidence": confidence,
                "scan_completeness_pct": completeness_pct,
                "comparability_flags": flags,
                "raw_metrics": {
                    "severity_weighted_issue_rate": round(swir, 2),
                    "critical_serious_rate": round(cs_rate, 2),
                    "affected_page_pct": round(aff_pct, 1),
                    "unique_issue_diversity": uniq_types,
                    "unique_wcag_criteria_violated": uniq_crit,
                },
                "sub_scores": {
                    "severity_weighted_rate": round(sub_swir, 1),
                    "critical_serious_rate": round(sub_cs, 1),
                    "affected_page_pct": round(sub_aff, 1),
                    "unique_issue_diversity": round(sub_div, 1),
                    "wcag_criteria_performance": round(sub_crit, 1),
                },
                "weighted_contributions": {
                    "severity_weighted_rate": round(sub_swir * 0.40, 2),
                    "critical_serious_rate": round(sub_cs * 0.25, 2),
                    "affected_page_pct": round(sub_aff * 0.15, 2),
                    "unique_issue_diversity": round(sub_div * 0.10, 2),
                    "wcag_criteria_performance": round(sub_crit * 0.10, 2),
                },
            }

        u["scoring"] = scoring
        scored_entries.append(u)

    # Sort rankable universities highest score first; tie-break by lower SWIR, lower critical rate, higher completeness
    rankable = [u for u in scored_entries if u["scoring"]["rankable"]]
    unrankable = [u for u in scored_entries if not u["scoring"]["rankable"]]

    rankable.sort(
        key=lambda u: (
            -u["scoring"]["estimated_score"],
            u["scoring"]["raw_metrics"]["severity_weighted_issue_rate"],
            u["scoring"]["raw_metrics"]["critical_serious_rate"],
            -u["scoring"]["scan_completeness_pct"],
            u["university_name"].lower(),
        )
    )

    total_ranked = len(rankable)
    for idx, u in enumerate(rankable, 1):
        u["scoring"]["rank"] = idx
        u["scoring"]["rank_explanation"] = _explain_rank(u, idx, total_ranked, rankable)

    for u in unrankable:
        u["scoring"]["rank"] = None
        u["scoring"]["rank_explanation"] = "Excluded from numeric ranking because 0 pages completed accessibility scanning."

    return {
        "ranked": rankable + unrankable,
        "comparability_summary": {
            "fully_comparable": len(cohort_warnings) == 0 and all(len(u["scoring"]["comparability_flags"]) == 0 for u in scored_entries),
            "cohort_warnings": cohort_warnings,
            "engines_observed": [list(e) for e in engines_signatures],
            "page_range": {"min": min_pages, "max": max_pages},
        },
        "methodology": METHODOLOGY_DOCUMENTATION,
    }


def _explain_rank(u: Dict[str, Any], rank: int, total_ranked: int, cohort: List[Dict[str, Any]]) -> str:
    sc = u["scoring"]
    rm = sc["raw_metrics"]
    ov = u["overall"]
    lvl_a = u["wcag_levels"]["consolidated"]["WCAG A"]["violations"]
    parts = [
        f"Ranked #{rank} of {total_ranked} (Estimated Score: {sc['estimated_score']}/100) across {ov['successfully_scanned_pages']} successfully scanned pages.",
        f"Severity-weighted rate is {rm['severity_weighted_issue_rate']} pts/page with {rm['critical_serious_rate']} critical+serious findings/page across {rm['unique_issue_diversity']} distinct issue types and {rm['unique_wcag_criteria_violated']} WCAG criteria.",
    ]
    if rank == 1 and total_ranked > 1:
        runner_up = cohort[1]
        parts.append(
            f"Outperformed #{2} ({runner_up['university_name']}, score {runner_up['scoring']['estimated_score']}) primarily due to lower per-page severity density ({rm['severity_weighted_issue_rate']} vs {runner_up['scoring']['raw_metrics']['severity_weighted_issue_rate']} pts/page)."
        )
    elif rank > 1:
        leader = cohort[0]
        parts.append(
            f"Trails #1 ({leader['university_name']}, score {leader['scoring']['estimated_score']}) due to higher severity density ({rm['severity_weighted_issue_rate']} vs {leader['scoring']['raw_metrics']['severity_weighted_issue_rate']} pts/page)."
        )
    if lvl_a > 0:
        parts.append(f"Note: Fails Level A baseline with {lvl_a} consolidated Level A violation(s).")
    if sc["comparability_flags"]:
        parts.append("Comparability caveats: " + "; ".join(sc["comparability_flags"]) + ".")
    return " ".join(parts)

