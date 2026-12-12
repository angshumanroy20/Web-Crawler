"""
Standardized internal data structures for Multi-University WCAG Benchmarking.
Preserves strict distinction between:
  1. Violation records
  2. Unique accessibility rule types
  3. Affected HTML element instances
  4. Unique WCAG success criteria
  5. Pages containing violations
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

SEVERITY_ORDER = {"critical": 1, "serious": 2, "moderate": 3, "minor": 4}
SEVERITY_WEIGHTS = {"critical": 10, "serious": 7, "moderate": 4, "minor": 1}
LEVEL_ORDER = {"WCAG A": 1, "WCAG AA": 2, "WCAG AAA": 3, "Best Practice": 4}

EXPECTED_REPORT_TYPES = (
    "wcag_comparison_results.json",
    "wcag_axe_compliance_report.csv",
    "wcag_ibm_compliance_report.csv",
    "wcag_compliance_report.csv",
    "wcag_axe_page_compliance.csv",
    "wcag_ibm_page_compliance.csv",
    "wcag_page_compliance.csv",
    "wcag_comparison_report.csv",
    "wcag_page_comparison.csv",
    "wcag_failing_elements.csv",
    "wcag_summary.csv",
    "wcag_comparison_summary.csv",
)


@dataclass
class NormalizedViolationRecord:
    """Standardized single-engine violation record on a single page."""
    university_id: str
    university_name: str
    website_url: str
    scan_run_id: str
    scan_timestamp: str
    engine: str  # 'axe-core' | 'ibm-equal-access'
    page_url: str
    page_title: str
    depth: int
    wcag_version: str
    wcag_level: str
    raw_criteria: str
    validated_criteria: List[str]
    non_standard_criteria: List[str]
    principles: List[str]
    rule_id: str
    impact: str  # 'critical' | 'serious' | 'moderate' | 'minor'
    impact_source: str  # 'native-axe' | 'ibm-wcag-tier-mapped' | 'csv-repaired'
    instances_count: int
    description: str
    failing_selector_sample: str
    failing_html_sample: str
    failure_summary: str
    help_url: str
    failing_elements: List[Dict[str, str]] = field(default_factory=list)


@dataclass
class ConsolidatedIssue:
    """Deduplicated accessibility issue after cross-engine evidence matching."""
    issue_id: str
    page_url: str
    page_title: str
    depth: int
    wcag_level: str
    validated_criteria: List[str]
    non_standard_criteria: List[str]
    principles: List[str]
    detection_status: str  # 'Both Engines (Consensus)' | 'Deque axe-core Only' | 'IBM Equal Access Only'
    match_reason: str
    semantic_group: str
    axe_rule_ids: List[str]
    ibm_rule_ids: List[str]
    primary_rule_id: str
    impact: str
    instances_count: int  # max(axe, ibm) when matched, never axe + ibm
    axe_instances: int
    ibm_instances: int
    description: str
    help_urls: List[str]
    failing_selector_sample: str
    failing_html_sample: str
    failing_elements: List[Dict[str, str]] = field(default_factory=list)


@dataclass
class UniversityDataset:
    """Complete standardized scan dataset for one university."""
    dataset_id: str
    scan_fingerprint: str
    university_name: str
    website_url: str
    base_domain: str
    scan_run_id: str
    scan_timestamp: str
    source_label: str  # folder path, upload label, or workspace run
    engines_present: List[str]
    standards_checked: List[str]
    wcag_version: str
    total_pages_crawled: int
    total_pages_attempted: int
    successfully_scanned_pages: int
    scan_error_pages: int
    pages_meta: Dict[str, Dict[str, Any]]
    axe_records: List[NormalizedViolationRecord]
    ibm_records: List[NormalizedViolationRecord]
    ibm_potential_count: int
    ibm_recommendation_count: int
    ibm_manual_count: int
    failing_elements_index: Dict[str, List[Dict[str, str]]]
    comparison_rows: List[Dict[str, Any]]
    page_comparison_rows: List[Dict[str, Any]]
    bundle_validation: Dict[str, Any]

