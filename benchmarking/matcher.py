"""
Phase 4: Two-Engine Analysis & Evidence-Based Cross-Engine Deduplication.
Keeps Deque axe-core and IBM Equal Access raw statistics strictly separate, preserves IBM's
non-violation categories (potential, recommendation, manual), and builds a deduplicated
consolidated issue list using semantic rule equivalence + element/criterion evidence.
"""
import re
from collections import defaultdict
from typing import Any, Dict, List, Tuple

from .models import ConsolidatedIssue, NormalizedViolationRecord, SEVERITY_ORDER, UniversityDataset
from .wcag_taxonomy import classify_finding_principles

# Curated semantic equivalence groups across Deque axe-core & IBM Equal Access rules
# Based on WCAG 2.0/2.1/2.2 semantics and observed scanner outputs.
SEMANTIC_EQUIVALENCE_GROUPS: Dict[str, Tuple[set, set, str]] = {
    "image-alt-text": (
        {"image-alt", "image-redundant-alt", "svg-img-alt", "input-image-alt", "area-alt", "role-img-alt"},
        {"img_alt_valid", "img_alt_null", "img_alt_redundant", "img_alt_decorative", "svg_graphics_labelled", "imagemap_alt_exists", "input_image_alt"},
        "Missing or invalid non-text alternative text (1.1.1)",
    ),
    "color-contrast": (
        {"color-contrast", "color-contrast-enhanced"},
        {"text_contrast_sufficient"},
        "Insufficient foreground/background text color contrast (1.4.3 / 1.4.6)",
    ),
    "link-accessible-name": (
        {"link-name"},
        {"a_text_purpose", "aria_link_purpose"},
        "Link lacks discernible accessible name / purpose (2.4.4 / 4.1.2)",
    ),
    "button-and-widget-name": (
        {"button-name", "input-button-name"},
        {"aria_widget_labelled", "input_label_exists"},
        "Interactive button or widget lacks accessible name (4.1.2)",
    ),
    "form-input-label": (
        {"label", "select-name"},
        {"input_label_exists", "form_label_unique", "combobox_has_name"},
        "Form control lacks associated accessible label (1.3.1 / 4.1.2)",
    ),
    "page-language": (
        {"html-has-lang", "html-lang-valid", "valid-lang"},
        {"html_lang_exists", "html_lang_valid"},
        "Missing or invalid document language attribute (3.1.1)",
    ),
    "iframe-title": (
        {"frame-title", "frame-title-unique"},
        {"frame_title_exists"},
        "Frame or iframe lacks a descriptive title attribute (4.1.2)",
    ),
    "target-size": (
        {"target-size"},
        {"target_spacing_sufficient"},
        "Interactive touch target size/spacing below minimum (2.5.8)",
    ),
    "marquee-moving-content": (
        {"marquee"},
        {"marquee_elem_avoid"},
        "Deprecated <marquee> element causing unpausable movement (2.2.2)",
    ),
    "label-in-name": (
        {"label-content-name-mismatch"},
        {"label_name_visible"},
        "Accessible name does not contain visible label text (2.5.3)",
    ),
    "unique-id": (
        {"duplicate-id", "duplicate-id-active", "duplicate-id-aria"},
        {"element_id_unique", "aria_id_unique"},
        "Duplicate DOM element IDs affecting parsing/ARIA references (4.1.2 / HTML)",
    ),
    "landmarks-and-bypass": (
        {"bypass", "region", "landmark-one-main"},
        {"skip_main_exists", "aria_content_in_landmark", "aria_main_label_unique"},
        "Page landmarks / bypass blocks structure (2.4.1)",
    ),
    "autocomplete": (
        {"autocomplete-valid"},
        {"input_autocomplete_valid"},
        "Invalid or mismatched input autocomplete attribute (1.3.5)",
    ),
    "viewport-zoom": (
        {"meta-viewport", "meta-viewport-large"},
        {"meta_viewport_zoom"},
        "Viewport meta tag restricts pinch-zoom text scaling (1.4.4)",
    ),
    "table-headers": (
        {"td-headers-attr", "th-has-data-cells", "scope-attr-valid"},
        {"table_headers_exists", "table_headers_related"},
        "Data table header associations (1.3.1)",
    ),
}

_AXE_TO_GROUP: Dict[str, str] = {}
_IBM_TO_GROUP: Dict[str, str] = {}
for _grp, (_axe_set, _ibm_set, _) in SEMANTIC_EQUIVALENCE_GROUPS.items():
    for _r in _axe_set:
        _AXE_TO_GROUP[_r] = _grp
    for _r in _ibm_set:
        _IBM_TO_GROUP[_r] = _grp

_TAG_RE = re.compile(r"<\s*([a-zA-Z0-9-]+)")
_ATTR_RE = re.compile(r'(id|src|href|name|role|type)\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)


def _html_signature(html_str: str) -> Tuple[str, set]:
    """Extracts normalized HTML tag name and key attribute tokens for cross-engine element matching."""
    if not html_str:
        return "", set()
    tag_m = _TAG_RE.search(html_str)
    tag = tag_m.group(1).lower() if tag_m else ""
    attrs = set()
    for k, v in _ATTR_RE.findall(html_str):
        val = v.strip().lower()
        if val:
            # Use tail of URLs or full id/name
            if k.lower() in ("src", "href") and "/" in val:
                val = val.rsplit("/", 1)[-1]
            attrs.add(f"{k.lower()}={val[:60]}")
    return tag, attrs


def _collect_element_signatures(rec: NormalizedViolationRecord) -> Tuple[set, set]:
    tags = set()
    attr_tokens = set()
    samples = [rec.failing_html_sample] + [el.get("html_snippet", "") for el in rec.failing_elements[:25]]
    for snip in samples:
        t, attrs = _html_signature(snip or "")
        if t:
            tags.add(t)
        attr_tokens.update(attrs)
    return tags, attr_tokens


def _higher_severity(s1: str, s2: str) -> str:
    return s1 if SEVERITY_ORDER.get(s1, 99) <= SEVERITY_ORDER.get(s2, 99) else s2


def compute_engine_stats(records: List[NormalizedViolationRecord], scanned_pages: int) -> Dict[str, Any]:
    """Computes raw independent metrics for a single accessibility engine."""
    severity_records = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
    severity_instances = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
    unique_rules = set()
    unique_criteria = set()
    pages_with_violations = set()
    total_instances = 0

    for rec in records:
        imp = rec.impact if rec.impact in severity_records else "moderate"
        severity_records[imp] += 1
        severity_instances[imp] += rec.instances_count
        total_instances += rec.instances_count
        if rec.rule_id:
            unique_rules.add(rec.rule_id)
        unique_criteria.update(rec.validated_criteria)
        pages_with_violations.add(rec.page_url)

    return {
        "total_violation_records": len(records),
        "total_affected_instances": total_instances,
        "unique_rules": len(unique_rules),
        "unique_rule_ids": sorted(unique_rules),
        "unique_wcag_criteria": len(unique_criteria),
        "unique_criteria_list": sorted(unique_criteria),
        "pages_with_violations": len(pages_with_violations),
        "affected_page_pct": round((len(pages_with_violations) / scanned_pages) * 100, 1) if scanned_pages > 0 else None,
        "severity_records": severity_records,
        "severity_instances": severity_instances,
    }


def match_and_consolidate(dataset: UniversityDataset) -> Dict[str, Any]:
    """
    Performs transparent cross-engine matching on each page_url:
      1. Computes raw independent axe-core & IBM stats (preserving IBM potential/recommendation/manual).
      2. Matches axe-core and IBM findings on the same page ONLY when evidence supports a match:
         - Curated Semantic Rule Equivalence Group (with compatible criteria or group definition)
         - OR shared WCAG criterion + matching HTML element evidence (shared id/src/href/name attribute or tag)
      3. Never blindly adds counts: matched consensus issues take max(axe_instances, ibm_instances).
    """
    n_ok = dataset.successfully_scanned_pages
    axe_stats = compute_engine_stats(dataset.axe_records, n_ok)
    ibm_stats = compute_engine_stats(dataset.ibm_records, n_ok)
    ibm_stats["categories"] = {
        "violations": axe_or_ibm_sum(dataset.ibm_records),
        "violation_records": len(dataset.ibm_records),
        "potential_issues": dataset.ibm_potential_count,
        "recommendations": dataset.ibm_recommendation_count,
        "manual_checks": dataset.ibm_manual_count,
    }

    axe_by_page = defaultdict(list)
    ibm_by_page = defaultdict(list)
    for r in dataset.axe_records:
        axe_by_page[r.page_url].append(r)
    for r in dataset.ibm_records:
        ibm_by_page[r.page_url].append(r)

    all_pages = sorted(set(axe_by_page.keys()) | set(ibm_by_page.keys()))
    consolidated: List[ConsolidatedIssue] = []
    issue_seq = 0

    for page_url in all_pages:
        p_axe = axe_by_page.get(page_url, [])
        p_ibm = ibm_by_page.get(page_url, [])

        matched_ibm_indices = set()
        # Group axe records by semantic group when multiple axe rules map to one IBM rule? No, keep 1-to-many
        # carefully: allow multiple IBM rules in the same semantic group on the same page (e.g. img_alt_valid +
        # svg_graphics_labelled) or matching element evidence to consolidate cleanly with the matching Axe group.
        axe_groups_seen: Dict[str, List[NormalizedViolationRecord]] = defaultdict(list)
        axe_ungrouped: List[NormalizedViolationRecord] = []

        for a_rec in p_axe:
            grp = _AXE_TO_GROUP.get(a_rec.rule_id)
            if grp:
                axe_groups_seen[grp].append(a_rec)
            else:
                axe_ungrouped.append(a_rec)

        # 1. Semantic-group matching
        for grp, a_list in axe_groups_seen.items():
            matching_ibm: List[NormalizedViolationRecord] = []
            for idx, i_rec in enumerate(p_ibm):
                if idx in matched_ibm_indices:
                    continue
                if _IBM_TO_GROUP.get(i_rec.rule_id) == grp:
                    matching_ibm.append(i_rec)
                    matched_ibm_indices.add(idx)

            issue_seq += 1
            if matching_ibm:
                consolidated.append(
                    _build_consensus_issue(
                        f"{dataset.dataset_id}_iss_{issue_seq}",
                        page_url,
                        a_list,
                        matching_ibm,
                        grp,
                        f"Semantic rule equivalence ({', '.join(sorted(r.rule_id for r in a_list))} <-> {', '.join(sorted(r.rule_id for r in matching_ibm))})",
                    )
                )
            else:
                for a_rec in a_list:
                    issue_seq += 1
                    consolidated.append(_build_single_engine_issue(f"{dataset.dataset_id}_iss_{issue_seq}", a_rec, grp))

        # 2. Element + Criterion evidence matching for any remaining ungrouped Axe vs unmatched IBM records
        for a_rec in axe_ungrouped:
            a_tags, a_attrs = _collect_element_signatures(a_rec)
            a_crit = set(a_rec.validated_criteria)
            matched_list: List[NormalizedViolationRecord] = []
            reasons = []

            for idx, i_rec in enumerate(p_ibm):
                if idx in matched_ibm_indices:
                    continue
                i_crit = set(i_rec.validated_criteria)
                shared_crit = a_crit & i_crit
                if not shared_crit:
                    continue
                i_tags, i_attrs = _collect_element_signatures(i_rec)
                shared_attrs = a_attrs & i_attrs
                shared_tags = a_tags & i_tags
                if shared_attrs:
                    matched_list.append(i_rec)
                    matched_ibm_indices.add(idx)
                    reasons.append(f"Shared WCAG {', '.join(sorted(shared_crit))} + matching DOM element attribute ({next(iter(shared_attrs))})")
                elif shared_tags and len(a_list_same_crit(p_axe, shared_crit)) == 1 and len(a_list_same_crit(p_ibm, shared_crit)) == 1:
                    matched_list.append(i_rec)
                    matched_ibm_indices.add(idx)
                    reasons.append(f"Unique rule pair on page sharing WCAG {', '.join(sorted(shared_crit))} + <{next(iter(shared_tags))}> element")

            issue_seq += 1
            if matched_list:
                grp_name = _AXE_TO_GROUP.get(a_rec.rule_id) or f"criterion-{'_'.join(sorted(a_crit)) or a_rec.rule_id}"
                consolidated.append(
                    _build_consensus_issue(
                        f"{dataset.dataset_id}_iss_{issue_seq}",
                        page_url,
                        [a_rec],
                        matched_list,
                        grp_name,
                        "; ".join(reasons),
                    )
                )
            else:
                grp_name = _AXE_TO_GROUP.get(a_rec.rule_id) or a_rec.rule_id
                consolidated.append(_build_single_engine_issue(f"{dataset.dataset_id}_iss_{issue_seq}", a_rec, grp_name))

        # 3. Remaining unmatched IBM records (can group IBM rules in same semantic group on same page)
        ibm_rem_grouped: Dict[str, List[NormalizedViolationRecord]] = defaultdict(list)
        ibm_rem_ungrouped: List[NormalizedViolationRecord] = []
        for idx, i_rec in enumerate(p_ibm):
            if idx in matched_ibm_indices:
                continue
            grp = _IBM_TO_GROUP.get(i_rec.rule_id)
            if grp:
                ibm_rem_grouped[grp].append(i_rec)
            else:
                ibm_rem_ungrouped.append(i_rec)

        for grp, i_list in ibm_rem_grouped.items():
            issue_seq += 1
            if len(i_list) == 1:
                consolidated.append(_build_single_engine_issue(f"{dataset.dataset_id}_iss_{issue_seq}", i_list[0], grp))
            else:
                consolidated.append(_build_ibm_group_issue(f"{dataset.dataset_id}_iss_{issue_seq}", page_url, i_list, grp))

        for i_rec in ibm_rem_ungrouped:
            issue_seq += 1
            consolidated.append(_build_single_engine_issue(f"{dataset.dataset_id}_iss_{issue_seq}", i_rec, i_rec.rule_id))

    # Cross-engine comparison metrics
    consensus_items = [c for c in consolidated if c.detection_status == "Both Engines (Consensus)"]
    axe_only_items = [c for c in consolidated if c.detection_status == "Deque axe-core Only"]
    ibm_only_items = [c for c in consolidated if c.detection_status == "IBM Equal Access Only"]

    axe_crit_set = set(axe_stats["unique_criteria_list"])
    ibm_crit_set = set(ibm_stats["unique_criteria_list"])
    common_criteria = sorted(axe_crit_set & ibm_crit_set)
    axe_only_criteria = sorted(axe_crit_set - ibm_crit_set)
    ibm_only_criteria = sorted(ibm_crit_set - axe_crit_set)
    union_crit = axe_crit_set | ibm_crit_set
    criteria_jaccard = round(len(common_criteria) / len(union_crit), 3) if union_crit else 1.0

    # Page-level agreement from page_comparison_rows or computed from page findings
    comp_rows = dataset.page_comparison_rows
    if comp_rows:
        agreed_pages = sum(1 for r in comp_rows if str(r.get("overall_agreement", "")).upper() == "AGREE")
        a_agreed_pages = sum(1 for r in comp_rows if str(r.get("a_agreement", "")).upper() == "AGREE")
        aa_agreed_pages = sum(1 for r in comp_rows if str(r.get("aa_agreement", "")).upper() == "AGREE")
        compared_pages_count = len(comp_rows)
    else:
        compared_pages_count = n_ok
        agreed_pages = 0
        a_agreed_pages = 0
        aa_agreed_pages = 0
        for u, pmeta in dataset.pages_meta.items():
            if pmeta.get("scan_error"):
                continue
            p_a = axe_by_page.get(u, [])
            p_i = ibm_by_page.get(u, [])
            a_has_a = any(r.wcag_level == "WCAG A" for r in p_a)
            i_has_a = any(r.wcag_level == "WCAG A" for r in p_i)
            a_has_aa = any(r.wcag_level == "WCAG AA" for r in p_a)
            i_has_aa = any(r.wcag_level == "WCAG AA" for r in p_i)
            if a_has_a == i_has_a:
                a_agreed_pages += 1
            if a_has_aa == i_has_aa:
                aa_agreed_pages += 1
            if (a_has_a == i_has_a) and (a_has_aa == i_has_aa):
                agreed_pages += 1

    both_engines_ran = ("axe-core" in dataset.engines_present) and ("ibm-equal-access" in dataset.engines_present)
    page_agreement_pct = round((agreed_pages / compared_pages_count) * 100, 1) if (both_engines_ran and compared_pages_count > 0) else None
    consensus_rate_pct = round((len(consensus_items) / len(consolidated)) * 100, 1) if (both_engines_ran and consolidated) else None

    return {
        "axe_stats": axe_stats,
        "ibm_stats": ibm_stats,
        "consolidated": consolidated,
        "cross_engine": {
            "both_engines_ran": both_engines_ran,
            "consensus_count": len(consensus_items),
            "axe_only_count": len(axe_only_items),
            "ibm_only_count": len(ibm_only_items),
            "total_consolidated_count": len(consolidated),
            "consensus_instances": sum(c.instances_count for c in consensus_items),
            "axe_only_instances": sum(c.instances_count for c in axe_only_items),
            "ibm_only_instances": sum(c.instances_count for c in ibm_only_items),
            "common_criteria": common_criteria,
            "axe_only_criteria": axe_only_criteria,
            "ibm_only_criteria": ibm_only_criteria,
            "criteria_jaccard": criteria_jaccard,
            "compared_pages": compared_pages_count if both_engines_ran else 0,
            "agreed_pages": agreed_pages if both_engines_ran else 0,
            "a_agreed_pages": a_agreed_pages if both_engines_ran else 0,
            "aa_agreed_pages": aa_agreed_pages if both_engines_ran else 0,
            "page_agreement_pct": page_agreement_pct,
            "consensus_rate_pct": consensus_rate_pct,
        },
    }


def axe_or_ibm_sum(records: List[NormalizedViolationRecord]) -> int:
    return sum(r.instances_count for r in records)


def a_list_same_crit(records: List[NormalizedViolationRecord], crit_set: set) -> List[NormalizedViolationRecord]:
    return [r for r in records if set(r.validated_criteria) & crit_set]


def _pick_wcag_level(records: List[NormalizedViolationRecord]) -> str:
    levels = [r.wcag_level for r in records]
    for target in ("WCAG A", "WCAG AA", "WCAG AAA", "Best Practice"):
        if target in levels:
            return target
    return levels[0] if levels else "WCAG A"


def _build_consensus_issue(
    issue_id: str,
    page_url: str,
    axe_list: List[NormalizedViolationRecord],
    ibm_list: List[NormalizedViolationRecord],
    semantic_group: str,
    match_reason: str,
) -> ConsolidatedIssue:
    all_recs = axe_list + ibm_list
    val_crit = sorted({c for r in all_recs for c in r.validated_criteria})
    non_std = sorted({c for r in all_recs for c in r.non_standard_criteria})
    principles = classify_finding_principles(val_crit)
    impact = "minor"
    for r in all_recs:
        impact = _higher_severity(impact, r.impact)

    axe_inst = sum(r.instances_count for r in axe_list)
    ibm_inst = sum(r.instances_count for r in ibm_list)
    # Deduplicated instance count: max across engines, never blind sum
    dedup_inst = max(axe_inst, ibm_inst)

    elements = []
    for r in all_recs:
        elements.extend(r.failing_elements)

    first_axe = axe_list[0]
    first_ibm = ibm_list[0]
    desc = SEMANTIC_EQUIVALENCE_GROUPS.get(semantic_group, (None, None, first_axe.description))[2] if semantic_group in SEMANTIC_EQUIVALENCE_GROUPS else first_axe.description

    return ConsolidatedIssue(
        issue_id=issue_id,
        page_url=page_url,
        page_title=first_axe.page_title or first_ibm.page_title,
        depth=first_axe.depth,
        wcag_level=_pick_wcag_level(all_recs),
        validated_criteria=val_crit,
        non_standard_criteria=non_std,
        principles=principles,
        detection_status="Both Engines (Consensus)",
        match_reason=match_reason,
        semantic_group=semantic_group,
        axe_rule_ids=sorted({r.rule_id for r in axe_list if r.rule_id}),
        ibm_rule_ids=sorted({r.rule_id for r in ibm_list if r.rule_id}),
        primary_rule_id=semantic_group if semantic_group in SEMANTIC_EQUIVALENCE_GROUPS else first_axe.rule_id,
        impact=impact,
        instances_count=dedup_inst,
        axe_instances=axe_inst,
        ibm_instances=ibm_inst,
        description=desc,
        help_urls=[u for u in dict.fromkeys([r.help_url for r in all_recs if r.help_url])],
        failing_selector_sample=first_axe.failing_selector_sample or first_ibm.failing_selector_sample,
        failing_html_sample=first_axe.failing_html_sample or first_ibm.failing_html_sample,
        failing_elements=elements,
    )


def _build_single_engine_issue(issue_id: str, rec: NormalizedViolationRecord, semantic_group: str) -> ConsolidatedIssue:
    is_axe = rec.engine == "axe-core"
    return ConsolidatedIssue(
        issue_id=issue_id,
        page_url=rec.page_url,
        page_title=rec.page_title,
        depth=rec.depth,
        wcag_level=rec.wcag_level,
        validated_criteria=list(rec.validated_criteria),
        non_standard_criteria=list(rec.non_standard_criteria),
        principles=list(rec.principles),
        detection_status="Deque axe-core Only" if is_axe else "IBM Equal Access Only",
        match_reason=f"Flagged only by {'Deque axe-core' if is_axe else 'IBM Equal Access'} on this page",
        semantic_group=semantic_group,
        axe_rule_ids=[rec.rule_id] if is_axe and rec.rule_id else [],
        ibm_rule_ids=[rec.rule_id] if (not is_axe) and rec.rule_id else [],
        primary_rule_id=semantic_group if semantic_group in SEMANTIC_EQUIVALENCE_GROUPS else rec.rule_id,
        impact=rec.impact,
        instances_count=rec.instances_count,
        axe_instances=rec.instances_count if is_axe else 0,
        ibm_instances=rec.instances_count if not is_axe else 0,
        description=rec.description,
        help_urls=[rec.help_url] if rec.help_url else [],
        failing_selector_sample=rec.failing_selector_sample,
        failing_html_sample=rec.failing_html_sample,
        failing_elements=list(rec.failing_elements),
    )


def _build_ibm_group_issue(issue_id: str, page_url: str, ibm_list: List[NormalizedViolationRecord], semantic_group: str) -> ConsolidatedIssue:
    val_crit = sorted({c for r in ibm_list for c in r.validated_criteria})
    non_std = sorted({c for r in ibm_list for c in r.non_standard_criteria})
    impact = "minor"
    for r in ibm_list:
        impact = _higher_severity(impact, r.impact)
    inst = sum(r.instances_count for r in ibm_list)
    elements = []
    for r in ibm_list:
        elements.extend(r.failing_elements)
    first = ibm_list[0]
    desc = SEMANTIC_EQUIVALENCE_GROUPS.get(semantic_group, (None, None, first.description))[2] if semantic_group in SEMANTIC_EQUIVALENCE_GROUPS else first.description
    return ConsolidatedIssue(
        issue_id=issue_id,
        page_url=page_url,
        page_title=first.page_title,
        depth=first.depth,
        wcag_level=_pick_wcag_level(ibm_list),
        validated_criteria=val_crit,
        non_standard_criteria=non_std,
        principles=classify_finding_principles(val_crit),
        detection_status="IBM Equal Access Only",
        match_reason="Consolidated IBM Equal Access rules within same semantic group",
        semantic_group=semantic_group,
        axe_rule_ids=[],
        ibm_rule_ids=sorted({r.rule_id for r in ibm_list if r.rule_id}),
        primary_rule_id=semantic_group if semantic_group in SEMANTIC_EQUIVALENCE_GROUPS else first.rule_id,
        impact=impact,
        instances_count=inst,
        axe_instances=0,
        ibm_instances=inst,
        description=desc,
        help_urls=[u for u in dict.fromkeys([r.help_url for r in ibm_list if r.help_url])],
        failing_selector_sample=first.failing_selector_sample,
        failing_html_sample=first.failing_html_sample,
        failing_elements=elements,
    )

