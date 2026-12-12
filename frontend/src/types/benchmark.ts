export interface WorkspaceBundleInfo {
  run_id: string;
  dataset_id: string;
  university_name: string;
  website_url: string;
  base_domain: string;
  scan_timestamp: string;
  pages_attempted: number;
  pages_scanned: number;
  engines: string[];
  report_files_count: number;
  source_dir: string;
}

export interface BenchmarkEngineStats {
  total_violation_records: number;
  total_affected_instances: number;
  unique_rules: number;
  unique_rule_ids: string[];
  unique_wcag_criteria: number;
  unique_criteria_list: string[];
  pages_with_violations: number;
  affected_page_pct: number | null;
  severity_records: Record<"critical" | "serious" | "moderate" | "minor", number>;
  severity_instances: Record<"critical" | "serious" | "moderate" | "minor", number>;
  categories?: {
    violations: number;
    violation_records: number;
    potential_issues: number;
    recommendations: number;
    manual_checks: number;
  };
}

export interface BenchmarkCrossEngineStats {
  both_engines_ran: boolean;
  consensus_count: number;
  axe_only_count: number;
  ibm_only_count: number;
  total_consolidated_count: number;
  consensus_instances: number;
  axe_only_instances: number;
  ibm_only_instances: number;
  common_criteria: string[];
  axe_only_criteria: string[];
  ibm_only_criteria: string[];
  criteria_jaccard: number;
  compared_pages: number;
  agreed_pages: number;
  a_agreed_pages: number;
  aa_agreed_pages: number;
  page_agreement_pct: number | null;
  consensus_rate_pct: number | null;
}

export interface BenchmarkUniversity {
  dataset_id: string;
  scan_fingerprint: string;
  university_name: string;
  website_url: string;
  base_domain: string;
  scan_config: {
    scan_run_id: string;
    scan_timestamp: string;
    engines_present: string[];
    standards_checked: string[];
    wcag_version: string;
    source_label: string;
  };
  bundle_validation: {
    primary_source: string;
    present_files: string[];
    present_count: number;
    expected_count: number;
    missing_files: string[];
    warnings: string[];
    is_valid: boolean;
  };
  overall: {
    total_pages_crawled: number;
    total_pages_attempted: number;
    successfully_scanned_pages: number;
    scan_error_pages: number;
    pages_with_violations: number;
    pages_without_violations: number;
    affected_pages_pct: number | null;
    total_axe_violation_records: number;
    total_ibm_violation_records: number;
    raw_combined_records_unadjusted: number;
    consolidated_unique_findings: number;
    consolidated_affected_instances: number;
    unique_accessibility_rules: number;
    axe_affected_instances: number;
    ibm_affected_instances: number;
    unique_wcag_criteria_violated: number;
    unique_wcag_criteria_list: string[];
  };
  engines: {
    axe_core: BenchmarkEngineStats;
    ibm_equal_access: BenchmarkEngineStats & {
      categories: NonNullable<BenchmarkEngineStats["categories"]>;
    };
    cross_engine: BenchmarkCrossEngineStats;
  };
  severity: {
    axe: Record<"critical" | "serious" | "moderate" | "minor", number>;
    ibm: Record<"critical" | "serious" | "moderate" | "minor", number>;
    consolidated: Record<"critical" | "serious" | "moderate" | "minor", number>;
    consolidated_instances: Record<"critical" | "serious" | "moderate" | "minor", number>;
  };
  wcag_levels: {
    axe: Record<string, { violations: number; instances: number; unique_criteria: number; criteria_list: string[] }>;
    ibm: Record<string, { violations: number; instances: number; unique_criteria: number; criteria_list: string[] }>;
    consolidated: Record<string, { violations: number; instances: number; unique_criteria: number; criteria_list: string[] }>;
  };
  wcag_principles: {
    consolidated: Record<string, { findings: number; instances: number; unique_criteria: number; criteria_list: string[] }>;
  };
  top_criteria: Array<{
    criterion: string;
    title: string;
    level: string;
    principle: string;
    w3c_url: string;
    findings: number;
    instances: number;
    highest_impact: string;
    affected_pages: number;
    associated_rules: string[];
  }>;
  top_rules: Array<{
    rule_group: string;
    description: string;
    wcag_level: string;
    impact: string;
    findings: number;
    instances: number;
    affected_pages: number;
    criteria: string[];
    axe_rules: string[];
    ibm_rules: string[];
    help_urls: string[];
  }>;
  page_wise: Array<{
    page_url: string;
    page_title: string;
    depth: number;
    scan_error: string | null;
    axe_violations: number;
    ibm_violations: number;
    consolidated_findings: number;
    consolidated_instances: number;
    severity: Record<string, number>;
    axe_compliance: string | null;
    ibm_compliance: string | null;
  }>;
  failing_elements_sample: Array<{
    page_url: string;
    rule: string;
    wcag_level: string;
    criteria: string;
    impact: string;
    target_selector: string;
    html_snippet: string;
    failure_summary: string;
    help_url: string;
  }>;
  recommendations: Array<{
    priority: string;
    rule_group: string;
    criteria: string[];
    affected_pages: number;
    instances: number;
    recommendation: string;
    help_urls: string[];
  }>;
  scoring: {
    rank: number | null;
    rankable: boolean;
    estimated_score: number | null;
    performance_category: string;
    baseline_status: string;
    confidence: string;
    scan_completeness_pct?: number;
    comparability_flags: string[];
    rank_explanation: string;
    raw_metrics: Record<string, number>;
    sub_scores: Record<string, number>;
    weighted_contributions: Record<string, number>;
  };
}

export interface BenchmarkSuiteResponse {
  summary_cards: {
    universities_analyzed: number;
    rankable_universities: number;
    total_pages_attempted: number;
    total_pages_scanned: number;
    raw_axe_violation_records: number;
    raw_ibm_violation_records: number;
    raw_combined_records_unadjusted: number;
    consolidated_unique_findings: number;
    critical_findings_consolidated: number;
    average_performance_score: number | null;
    best_performing_university: {
      university_name: string;
      estimated_score: number;
      dataset_id: string;
    } | null;
  };
  universities: BenchmarkUniversity[];
  comparative_extremes: Record<string, any>;
  criteria_analysis: Array<{
    criterion: string;
    title: string;
    level: string;
    principle: string;
    w3c_url: string;
    universities_affected: number;
    university_names: string[];
    total_findings: number;
    total_instances: number;
    severity: string;
    associated_issues: string[];
  }>;
  recurring_issues: Array<{
    rule_group: string;
    description: string;
    impact: string;
    wcag_level: string;
    universities_affected: number;
    university_names: string[];
    total_findings: number;
    total_instances: number;
    criteria: string[];
    help_urls: string[];
  }>;
  insights: Array<{ category: string; text: string }>;
  comparability_summary: {
    fully_comparable: boolean;
    cohort_warnings: string[];
    engines_observed: string[][];
    page_range: { min: number; max: number };
  };
  methodology: {
    disclaimer: string;
    severity_weights: Record<string, number>;
    normalization_method: string;
    metrics: Array<{
      key: string;
      label: string;
      weight_pct: number;
      formula: string;
      denominator: string;
      interpretation: string;
      limitations: string;
    }>;
  };
}

