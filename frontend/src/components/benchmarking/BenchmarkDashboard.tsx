import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpDown,
  Award,
  BarChart3,
  BookOpen,
  ChevronDown,
  ChevronUp,
  Download,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  Info,
  Layers,
  Scale,
  Search,
  ShieldAlert,
  Sparkles,
  Trophy,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../../lib/api";
import type { BenchmarkSuiteResponse, BenchmarkUniversity } from "../../types/benchmark";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { BenchmarkImportPanel } from "./BenchmarkImportPanel";
import { UniversityDetailDialog } from "./UniversityDetailDialog";

interface BenchmarkDashboardProps {
  refreshKey?: number;
}

type SortField =
  | "rank"
  | "university_name"
  | "estimated_score"
  | "pages_scanned"
  | "affected_pages_pct"
  | "critical"
  | "serious"
  | "moderate"
  | "minor";

const SCORE_COLOR = (score: number | null) => {
  if (score === null) return "bg-zinc-400";
  if (score >= 80) return "bg-emerald-500";
  if (score >= 60) return "bg-amber-500";
  if (score >= 40) return "bg-orange-500";
  return "bg-rose-600";
};

const SEV_BADGE = (sev: string): "danger" | "warning" | "info" | "neutral" => {
  const s = sev.toLowerCase();
  if (s === "critical") return "danger";
  if (s === "serious" || s === "moderate") return "warning";
  return "neutral";
};

const SHORT_NAME = (name: string) => (name.length > 22 ? `${name.slice(0, 20)}...` : name);

export const BenchmarkDashboard: React.FC<BenchmarkDashboardProps> = ({ refreshKey = 0 }) => {
  const [suite, setSuite] = useState<BenchmarkSuiteResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showMethodology, setShowMethodology] = useState(false);

  // Table search & sorting (Section 2)
  const [univQuery, setUnivQuery] = useState("");
  const [sortField, setSortField] = useState<SortField>("rank");
  const [sortAsc, setSortAsc] = useState(true);

  // Severity chart mode (Section 4)
  const [severitySource, setSeveritySource] = useState<"consolidated" | "axe" | "ibm">("consolidated");

  // Criteria table filters (Section 6)
  const [critQuery, setCritQuery] = useState("");
  const [critLevelFilter, setCritLevelFilter] = useState("ALL");
  const [critPrincipleFilter, setCritPrincipleFilter] = useState("ALL");

  // Side-by-side comparison selection (Section 7)
  const [compareIds, setCompareIds] = useState<string[]>([]);

  // Detail modal (Phase 9)
  const [inspectUniv, setInspectUniv] = useState<BenchmarkUniversity | null>(null);

  const loadSuite = useCallback(async () => {
    try {
      setError(null);
      const data = await api.getBenchmarkSuite();
      setSuite(data);
      // Keep valid comparison selections or default to top 3 universities
      const ids = data.universities.map((u) => u.dataset_id);
      setCompareIds((prev) => {
        const validPrev = prev.filter((id) => ids.includes(id));
        if (validPrev.length >= 2) return validPrev;
        return ids.slice(0, Math.min(3, ids.length));
      });
      // Update inspect modal if open
      setInspectUniv((curr) =>
        curr ? data.universities.find((u) => u.dataset_id === curr.dataset_id) || null : null
      );
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSuite();
  }, [loadSuite, refreshKey]);

  const universities = suite?.universities || [];

  // Sorted & filtered ranking rows
  const filteredUniversities = useMemo(() => {
    const q = univQuery.trim().toLowerCase();
    const list = universities.filter(
      (u) =>
        !q ||
        u.university_name.toLowerCase().includes(q) ||
        u.website_url.toLowerCase().includes(q) ||
        u.base_domain.toLowerCase().includes(q)
    );
    const getVal = (u: BenchmarkUniversity): string | number => {
      switch (sortField) {
        case "rank":
          return u.scoring.rank ?? 9999;
        case "university_name":
          return u.university_name.toLowerCase();
        case "estimated_score":
          return u.scoring.estimated_score ?? -1;
        case "pages_scanned":
          return u.overall.successfully_scanned_pages;
        case "affected_pages_pct":
          return u.overall.affected_pages_pct ?? -1;
        case "critical":
          return u.severity.consolidated.critical;
        case "serious":
          return u.severity.consolidated.serious;
        case "moderate":
          return u.severity.consolidated.moderate;
        case "minor":
          return u.severity.consolidated.minor;
      }
    };
    return [...list].sort((a, b) => {
      const va = getVal(a);
      const vb = getVal(b);
      if (va < vb) return sortAsc ? -1 : 1;
      if (va > vb) return sortAsc ? 1 : -1;
      return 0;
    });
  }, [universities, univQuery, sortField, sortAsc]);

  function toggleSort(field: SortField) {
    if (sortField === field) {
      setSortAsc(!sortAsc);
    } else {
      setSortField(field);
      setSortAsc(field === "rank" || field === "university_name");
    }
  }

  // Section 3 Chart Data
  const engineChartData = useMemo(
    () =>
      universities.map((u) => ({
        name: SHORT_NAME(u.university_name),
        fullName: u.university_name,
        "axe-core Records": u.engines.axe_core.total_violation_records,
        "IBM Confirmed": u.engines.ibm_equal_access.total_violation_records,
        "Cross-Engine Consensus": u.engines.cross_engine.consensus_count,
        "axe-Only Findings": u.engines.cross_engine.axe_only_count,
        "IBM-Only Findings": u.engines.cross_engine.ibm_only_count,
      })),
    [universities]
  );

  // Section 4 Severity Chart Data
  const severityChartData = useMemo(
    () =>
      universities.map((u) => {
        const s = u.severity[severitySource];
        return {
          name: SHORT_NAME(u.university_name),
          fullName: u.university_name,
          Critical: s.critical,
          Serious: s.serious,
          Moderate: s.moderate,
          Minor: s.minor,
        };
      }),
    [universities, severitySource]
  );

  // Section 5 POUR Principle Chart Data
  const principleChartData = useMemo(
    () =>
      universities.map((u) => {
        const p = u.wcag_principles.consolidated;
        return {
          name: SHORT_NAME(u.university_name),
          fullName: u.university_name,
          Perceivable: p.Perceivable?.findings || 0,
          Operable: p.Operable?.findings || 0,
          Understandable: p.Understandable?.findings || 0,
          Robust: p.Robust?.findings || 0,
          Unclassified: p.Unclassified?.findings || 0,
        };
      }),
    [universities]
  );

  // Section 6 Criteria Filter
  const filteredCriteria = useMemo(() => {
    const rows = suite?.criteria_analysis || [];
    const q = critQuery.trim().toLowerCase();
    return rows.filter((c) => {
      if (critLevelFilter !== "ALL" && c.level !== critLevelFilter) return false;
      if (critPrincipleFilter !== "ALL" && c.principle !== critPrincipleFilter) return false;
      if (
        q &&
        !c.criterion.toLowerCase().includes(q) &&
        !c.title.toLowerCase().includes(q) &&
        !c.associated_issues.some((r) => r.toLowerCase().includes(q))
      ) {
        return false;
      }
      return true;
    });
  }, [suite, critQuery, critLevelFilter, critPrincipleFilter]);

  const comparedUniversities = useMemo(
    () => universities.filter((u) => compareIds.includes(u.dataset_id)),
    [universities, compareIds]
  );

  function toggleCompareId(id: string) {
    setCompareIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  const cards = suite?.summary_cards;
  const comp = suite?.comparative_extremes || {};

  return (
    <div className="space-y-6">
      {/* Top Disclaimer & Methodology Banner */}
      <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-4 dark:border-indigo-900/60 dark:bg-indigo-950/25">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-indigo-700 dark:text-indigo-300">
              <Scale className="h-4 w-4" />
              Estimated Accessibility Performance Benchmarking (Two-Engine Deduplicated Analytics)
            </div>
            <p className="text-xs text-zinc-700 dark:text-zinc-300 max-w-4xl">
              {suite?.methodology.disclaimer ||
                "Accessibility Performance Score is an estimated comparative metric (0-100), NOT an official WCAG compliance percentage. Automated testing cannot establish full WCAG conformance or replace manual evaluation."}
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setShowMethodology(!showMethodology)}
          >
            <BookOpen className="h-3.5 w-3.5" />
            {showMethodology ? "Hide Scoring Formulas" : "Scoring Formulas & Limitations"}
            {showMethodology ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </Button>
        </div>

        {showMethodology && suite?.methodology && (
          <div className="mt-4 space-y-3 border-t border-indigo-200/80 pt-3 text-xs dark:border-indigo-900/60">
            <div className="flex flex-wrap items-center gap-3 text-zinc-700 dark:text-zinc-300">
              <span className="font-semibold">Severity Weights:</span>
              {Object.entries(suite.methodology.severity_weights).map(([k, v]) => (
                <Badge key={k} variant={SEV_BADGE(k)}>
                  {k}: {v}
                </Badge>
              ))}
              <span className="text-zinc-500">
                Normalization: {suite.methodology.normalization_method}
              </span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {suite.methodology.metrics.map((m) => (
                <div
                  key={m.key}
                  className="rounded-lg border border-indigo-200/70 bg-white/90 p-3 dark:border-indigo-900/50 dark:bg-zinc-900/70"
                >
                  <div className="flex items-center justify-between font-semibold">
                    <span>{m.label}</span>
                    <Badge variant="info">{m.weight_pct}%</Badge>
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-indigo-700 dark:text-indigo-300">
                    {m.formula}
                  </div>
                  <div className="mt-1 text-[11px] text-zinc-500">
                    <strong>Denominator:</strong> {m.denominator}
                  </div>
                  <div className="mt-0.5 text-[11px] text-zinc-600 dark:text-zinc-400">
                    <strong>Meaning:</strong> {m.interpretation}
                  </div>
                  <div className="mt-0.5 text-[11px] text-amber-700 dark:text-amber-400">
                    <strong>Limitation:</strong> {m.limitations}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Phase 2: Multi-University Report Importer */}
      <BenchmarkImportPanel loadedUniversities={universities} onChanged={loadSuite} />

      {/* Comparability Warnings */}
      {(suite?.comparability_summary?.cohort_warnings || []).length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50/80 p-3.5 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
          <div className="flex items-center gap-2 font-semibold mb-1">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            Cohort Comparability &amp; Scan Equivalence Notices
          </div>
          <ul className="list-disc pl-5 space-y-0.5">
            {(suite?.comparability_summary?.cohort_warnings || []).map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-300">
          Failed to load benchmark analysis: {error}
        </div>
      )}

      {loading && (
        <Card>
          <CardContent className="p-8 text-center text-sm text-zinc-500">
            Computing deduplicated two-engine benchmark metrics...
          </CardContent>
        </Card>
      )}

      {!loading && universities.length === 0 && (
        <Card>
          <CardContent className="p-10 text-center space-y-2">
            <Trophy className="mx-auto h-9 w-9 text-zinc-400" />
            <h3 className="text-base font-semibold">No University Scan Bundles Imported Yet</h3>
            <p className="text-xs text-zinc-500 max-w-lg mx-auto">
              Select existing multi-engine university scans from your workspace above, upload a folder or ZIP containing
              the 12 WCAG report files for each university, or run a Multi-Website batch scan and click &ldquo;Benchmark &amp; Rank Batch&rdquo;.
            </p>
          </CardContent>
        </Card>
      )}

      {!loading && suite && universities.length > 0 && cards && (
        <>
          {/* Phase 10: Cohort Export Toolbar */}
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-3.5">
              <div className="flex items-center gap-2 text-xs font-medium text-zinc-600 dark:text-zinc-300">
                <Download className="h-4 w-4 text-indigo-600" />
                <span>Download Synchronized Benchmarking Reports (matches live dashboard calculations):</span>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <a
                  href="/api/benchmark/export/ranking_csv"
                  download
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 font-medium hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-600" /> Ranking CSV
                </a>
                <a
                  href="/api/benchmark/export/comparative_pdf"
                  download
                  className="inline-flex h-8 items-center gap-1.5 rounded-md bg-indigo-600 px-3 font-medium text-white hover:bg-indigo-700"
                >
                  <FileText className="h-3.5 w-3.5" /> Comparative Analysis PDF
                </a>
                <a
                  href="/api/benchmark/export/severity_csv"
                  download
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 font-medium hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <Download className="h-3.5 w-3.5" /> Severity CSV
                </a>
                <a
                  href="/api/benchmark/export/principles_csv"
                  download
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 font-medium hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <Download className="h-3.5 w-3.5" /> WCAG Principles CSV
                </a>
                <a
                  href="/api/benchmark/export/consolidated_csv"
                  download
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 font-medium hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <Download className="h-3.5 w-3.5" /> Consolidated Findings CSV
                </a>
                <a
                  href="/api/benchmark/export/cross_engine_csv"
                  download
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 font-medium hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900"
                >
                  <Download className="h-3.5 w-3.5" /> Cross-Engine CSV
                </a>
              </div>
            </CardContent>
          </Card>

          {/* SECTION 1: Overall Summary Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7 gap-3">
            <Card>
              <CardContent className="p-4">
                <div className="text-[11px] font-medium text-zinc-500">Universities Analyzed</div>
                <div className="mt-1 text-2xl font-bold tabular-nums">{cards.universities_analyzed}</div>
                <div className="mt-0.5 text-[11px] text-zinc-500">{cards.rankable_universities} rankable cohorts</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-[11px] font-medium text-zinc-500">Total Pages Scanned</div>
                <div className="mt-1 text-2xl font-bold tabular-nums">{cards.total_pages_scanned}</div>
                <div className="mt-0.5 text-[11px] text-zinc-500">of {cards.total_pages_attempted} attempted URLs</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-[11px] font-medium text-zinc-500">Raw Engine Records</div>
                <div className="mt-1 text-lg font-bold tabular-nums">
                  {cards.raw_axe_violation_records} Axe / {cards.raw_ibm_violation_records} IBM
                </div>
                <div className="mt-0.5 text-[11px] text-amber-700 dark:text-amber-400">
                  Unadjusted sum: {cards.raw_combined_records_unadjusted} (not deduplicated)
                </div>
              </CardContent>
            </Card>
            <Card className="border-indigo-200 dark:border-indigo-900/70">
              <CardContent className="p-4">
                <div className="text-[11px] font-medium text-indigo-600 dark:text-indigo-400">
                  Consolidated Unique Findings
                </div>
                <div className="mt-1 text-2xl font-bold tabular-nums text-indigo-600 dark:text-indigo-400">
                  {cards.consolidated_unique_findings}
                </div>
                <div className="mt-0.5 text-[11px] text-zinc-500">Evidence-deduplicated issues</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-[11px] font-medium text-rose-600">Critical Findings</div>
                <div className="mt-1 text-2xl font-bold tabular-nums text-rose-600">
                  {cards.critical_findings_consolidated}
                </div>
                <div className="mt-0.5 text-[11px] text-zinc-500">Consolidated critical blockers</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-4">
                <div className="text-[11px] font-medium text-zinc-500">Avg. Performance Score</div>
                <div className="mt-1 text-2xl font-bold tabular-nums">
                  {cards.average_performance_score ?? "N/A"}
                </div>
                <div className="mt-0.5 text-[11px] text-zinc-500">Estimated scale 0-100</div>
              </CardContent>
            </Card>
            <Card className="border-emerald-200 dark:border-emerald-900/60">
              <CardContent className="p-4">
                <div className="flex items-center gap-1 text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                  <Trophy className="h-3.5 w-3.5" /> Best-Performing
                </div>
                <div className="mt-1 text-sm font-bold leading-snug">
                  {cards.best_performing_university?.university_name || "N/A"}
                </div>
                <div className="mt-0.5 text-[11px] text-emerald-600 dark:text-emerald-400 font-semibold tabular-nums">
                  Score: {cards.best_performing_university?.estimated_score ?? "--"} / 100
                </div>
              </CardContent>
            </Card>
          </div>

          {/* SECTION 2: University Ranking Table */}
          <Card>
            <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <CardTitle className="flex items-center gap-2">
                  <Award className="h-4 w-4 text-indigo-600" />
                  University Accessibility Ranking Table
                </CardTitle>
                <CardDescription>
                  Click any university name or row action to inspect the 17-section Detailed Accessibility Profile.
                  Rankings account for severity weights, scan completeness, affected-page spread, rule diversity, and WCAG criteria.
                </CardDescription>
              </div>
              <div className="relative w-full sm:w-64">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-zinc-400" />
                <input
                  type="text"
                  value={univQuery}
                  onChange={(e) => setUnivQuery(e.target.value)}
                  placeholder="Search university or domain..."
                  className="h-8 w-full rounded-lg border border-zinc-200 bg-white pl-8 pr-3 text-xs dark:border-zinc-700 dark:bg-zinc-950"
                />
              </div>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-zinc-200 text-left text-zinc-500 dark:border-zinc-800">
                    {(
                      [
                        ["rank", "Rank"],
                        ["university_name", "University"],
                        ["estimated_score", "Performance Score (Est.)"],
                        ["pages_scanned", "Pages Scanned"],
                        ["affected_pages_pct", "Affected Pages"],
                        ["critical", "Critical"],
                        ["serious", "Serious"],
                        ["moderate", "Moderate"],
                        ["minor", "Minor"],
                      ] as Array<[SortField, string]>
                    ).map(([field, label]) => (
                      <th key={field} className="pb-2.5 pr-3 font-semibold whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => toggleSort(field)}
                          className="inline-flex items-center gap-1 hover:text-zinc-900 dark:hover:text-zinc-100"
                        >
                          {label}
                          <ArrowUpDown className="h-3 w-3 opacity-60" />
                        </button>
                      </th>
                    ))}
                    <th className="pb-2.5 text-right font-semibold">Report</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/70">
                  {filteredUniversities.map((u) => {
                    const sc = u.scoring;
                    const ov = u.overall;
                    const sev = u.severity.consolidated;
                    return (
                      <tr
                        key={u.dataset_id}
                        className="hover:bg-zinc-50/80 dark:hover:bg-zinc-900/60 transition-colors"
                      >
                        <td className="py-3 pr-3 font-bold tabular-nums">
                          {sc.rank ? (
                            <span
                              className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-[11px] ${
                                sc.rank === 1
                                  ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                                  : "bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                              }`}
                            >
                              #{sc.rank}
                            </span>
                          ) : (
                            <Badge variant="neutral">N/A</Badge>
                          )}
                        </td>
                        <td className="py-3 pr-3">
                          <button
                            type="button"
                            onClick={() => setInspectUniv(u)}
                            className="text-left font-semibold text-indigo-600 hover:underline dark:text-indigo-400"
                          >
                            {u.university_name}
                          </button>
                          <div className="text-[11px] font-mono text-zinc-500">{u.website_url}</div>
                          <div className="mt-1 flex flex-wrap gap-1">
                            <Badge variant="neutral">{sc.performance_category}</Badge>
                            {sc.baseline_status.toLowerCase().includes("non-compliant") && (
                              <Badge variant="danger">{sc.baseline_status}</Badge>
                            )}
                            {sc.comparability_flags.length > 0 && (
                              <span
                                title={sc.comparability_flags.join(" | ")}
                                className="inline-flex items-center gap-0.5 text-[10px] text-amber-600 cursor-help"
                              >
                                <Info className="h-3 w-3" /> {sc.comparability_flags.length} note(s)
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="py-3 pr-3 min-w-[165px]">
                          {sc.estimated_score !== null ? (
                            <div className="space-y-1">
                              <div className="flex items-center justify-between tabular-nums font-bold">
                                <span>{sc.estimated_score.toFixed(2)}</span>
                                <span className="text-[10px] font-normal text-zinc-500">
                                  Confidence: {sc.confidence}
                                </span>
                              </div>
                              <div className="h-2 w-full rounded-full bg-zinc-200 dark:bg-zinc-800 overflow-hidden">
                                <div
                                  className={`h-full rounded-full ${SCORE_COLOR(sc.estimated_score)}`}
                                  style={{ width: `${Math.min(100, Math.max(2, sc.estimated_score))}%` }}
                                />
                              </div>
                            </div>
                          ) : (
                            <Badge variant="neutral">Unrankable</Badge>
                          )}
                        </td>
                        <td className="py-3 pr-3 tabular-nums">
                          <div className="font-semibold">
                            {ov.successfully_scanned_pages} / {ov.total_pages_attempted}
                          </div>
                          <div className="text-[11px] text-zinc-500">
                            {sc.scan_completeness_pct ?? 100}% complete
                          </div>
                        </td>
                        <td className="py-3 pr-3 tabular-nums">
                          <div className="font-semibold">
                            {ov.affected_pages_pct !== null ? `${ov.affected_pages_pct}%` : "N/A"}
                          </div>
                          <div className="text-[11px] text-zinc-500">
                            {ov.pages_with_violations} of {ov.successfully_scanned_pages} ok
                          </div>
                        </td>
                        <td className="py-3 pr-3 tabular-nums font-bold text-rose-600">{sev.critical}</td>
                        <td className="py-3 pr-3 tabular-nums font-semibold text-orange-600">{sev.serious}</td>
                        <td className="py-3 pr-3 tabular-nums text-amber-700 dark:text-amber-400">{sev.moderate}</td>
                        <td className="py-3 pr-3 tabular-nums text-zinc-500">{sev.minor}</td>
                        <td className="py-3 text-right">
                          <Button variant="outline" size="sm" onClick={() => setInspectUniv(u)}>
                            Details
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </CardContent>
          </Card>

          {/* SECTION 3 & SECTION 4: Engine Comparison & Severity Comparison */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* SECTION 3: Accessibility Engine Comparison */}
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <BarChart3 className="h-4 w-4 text-indigo-600" />
                  Accessibility Engine Comparison (Axe vs IBM vs Consensus)
                </CardTitle>
                <CardDescription>
                  Compares raw confirmed violation records by engine against cross-engine consensus deduplicated matches.
                  IBM Potential Issues, Recommendations, and Manual Checks are tracked separately below.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={engineChartData} margin={{ top: 8, right: 12, left: -12, bottom: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                      <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="axe-core Records" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="IBM Confirmed" fill="#0d9488" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="Cross-Engine Consensus" fill="#10b981" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="axe-Only Findings" fill="#a855f7" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="IBM-Only Findings" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                {/* Engine Agreement & Separated IBM Categories Table */}
                <div className="overflow-x-auto">
                  <table className="w-full text-[11px]">
                    <thead>
                      <tr className="border-b border-zinc-200 text-left text-zinc-500 dark:border-zinc-800">
                        <th className="pb-1.5 pr-2">University</th>
                        <th className="pb-1.5 pr-2">Axe Recs (Inst)</th>
                        <th className="pb-1.5 pr-2">IBM Viol (Inst)</th>
                        <th className="pb-1.5 pr-2">Consensus Rate</th>
                        <th className="pb-1.5 pr-2">IBM Potential</th>
                        <th className="pb-1.5 pr-2">IBM Rec</th>
                        <th className="pb-1.5">IBM Manual</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/60 tabular-nums">
                      {universities.map((u) => (
                        <tr key={u.dataset_id}>
                          <td className="py-1.5 pr-2 font-medium">{SHORT_NAME(u.university_name)}</td>
                          <td className="py-1.5 pr-2">
                            {u.engines.axe_core.total_violation_records} ({u.engines.axe_core.total_affected_instances})
                          </td>
                          <td className="py-1.5 pr-2">
                            {u.engines.ibm_equal_access.total_violation_records} ({u.engines.ibm_equal_access.total_affected_instances})
                          </td>
                          <td className="py-1.5 pr-2">
                            {u.engines.cross_engine.consensus_rate_pct !== null
                              ? `${u.engines.cross_engine.consensus_rate_pct}%`
                              : "N/A"}
                          </td>
                          <td className="py-1.5 pr-2">{u.engines.ibm_equal_access.categories.potential_issues}</td>
                          <td className="py-1.5 pr-2">{u.engines.ibm_equal_access.categories.recommendations}</td>
                          <td className="py-1.5">{u.engines.ibm_equal_access.categories.manual_checks}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>

            {/* SECTION 4: Severity Comparison */}
            <Card>
              <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <ShieldAlert className="h-4 w-4 text-rose-600" />
                    Severity Comparison
                  </CardTitle>
                  <CardDescription>
                    Stacked distribution across Critical, Serious, Moderate, and Minor impact tiers.
                  </CardDescription>
                </div>
                <div className="flex items-center gap-1 rounded-lg border border-zinc-200 p-0.5 text-[11px] dark:border-zinc-700">
                  {(["consolidated", "axe", "ibm"] as const).map((src) => (
                    <button
                      key={src}
                      type="button"
                      onClick={() => setSeveritySource(src)}
                      className={`rounded-md px-2 py-1 font-medium capitalize ${
                        severitySource === src
                          ? "bg-indigo-600 text-white"
                          : "text-zinc-600 hover:text-zinc-900 dark:text-zinc-400"
                      }`}
                    >
                      {src === "axe" ? "axe-core" : src === "ibm" ? "IBM" : "Consolidated"}
                    </button>
                  ))}
                </div>
              </CardHeader>
              <CardContent>
                <div className="h-80 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={severityChartData} margin={{ top: 8, right: 12, left: -12, bottom: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                      <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="Critical" stackId="sev" fill="#e11d48" />
                      <Bar dataKey="Serious" stackId="sev" fill="#f97316" />
                      <Bar dataKey="Moderate" stackId="sev" fill="#eab308" />
                      <Bar dataKey="Minor" stackId="sev" fill="#64748b" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>
          </div>

          {/* SECTION 5: WCAG Principle Analysis (POUR) */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Layers className="h-4 w-4 text-indigo-600" />
                WCAG Principle Analysis (Perceivable, Operable, Understandable, Robust)
              </CardTitle>
              <CardDescription>
                Mapped strictly via validated WCAG 2.0/2.1/2.2 Success Criteria taxonomy. Rules reporting non-numeric
                tokens (e.g., HTML or ARIA without a WCAG SC) are isolated under Unclassified rather than guessed.
              </CardDescription>
            </CardHeader>
            <CardContent className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={principleChartData} margin={{ top: 8, right: 12, left: -12, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                  <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="Perceivable" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Operable" fill="#0ea5e9" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Understandable" fill="#10b981" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Robust" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Unclassified" fill="#94a3b8" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          {/* SECTION 6: WCAG Success Criteria Analysis */}
          <Card>
            <CardHeader className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <div>
                <CardTitle>WCAG Success Criteria Analysis</CardTitle>
                <CardDescription>
                  Ranked by universities affected and total deduplicated instances across the cohort.
                </CardDescription>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <input
                  type="text"
                  value={critQuery}
                  onChange={(e) => setCritQuery(e.target.value)}
                  placeholder="Filter criterion or rule..."
                  className="h-8 w-48 rounded-lg border border-zinc-200 bg-white px-2.5 dark:border-zinc-700 dark:bg-zinc-950"
                />
                <select
                  value={critLevelFilter}
                  onChange={(e) => setCritLevelFilter(e.target.value)}
                  aria-label="Filter WCAG Level"
                  className="h-8 rounded-lg border border-zinc-200 bg-white px-2 dark:border-zinc-700 dark:bg-zinc-950"
                >
                  <option value="ALL">All Levels</option>
                  <option value="WCAG A">WCAG A</option>
                  <option value="WCAG AA">WCAG AA</option>
                  <option value="WCAG AAA">WCAG AAA</option>
                </select>
                <select
                  value={critPrincipleFilter}
                  onChange={(e) => setCritPrincipleFilter(e.target.value)}
                  aria-label="Filter WCAG Principle"
                  className="h-8 rounded-lg border border-zinc-200 bg-white px-2 dark:border-zinc-700 dark:bg-zinc-950"
                >
                  <option value="ALL">All Principles</option>
                  <option value="Perceivable">Perceivable</option>
                  <option value="Operable">Operable</option>
                  <option value="Understandable">Understandable</option>
                  <option value="Robust">Robust</option>
                </select>
              </div>
            </CardHeader>
            <CardContent className="overflow-x-auto max-h-96">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-zinc-200 text-left text-zinc-500 dark:border-zinc-800">
                    <th className="pb-2 pr-3">Criterion</th>
                    <th className="pb-2 pr-3">Level</th>
                    <th className="pb-2 pr-3">Principle</th>
                    <th className="pb-2 pr-3">Universities Affected</th>
                    <th className="pb-2 pr-3">Instances (Findings)</th>
                    <th className="pb-2 pr-3">Severity</th>
                    <th className="pb-2">Associated Accessibility Rules</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/70">
                  {filteredCriteria.map((c) => (
                    <tr key={c.criterion}>
                      <td className="py-2 pr-3">
                        <div className="font-semibold">
                          {c.criterion} &mdash; {c.title}
                        </div>
                        {c.w3c_url && (
                          <a
                            href={c.w3c_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-[11px] text-indigo-600 hover:underline"
                          >
                            W3C Understanding <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </td>
                      <td className="py-2 pr-3 whitespace-nowrap">
                        <Badge variant={c.level === "WCAG A" ? "danger" : "neutral"}>{c.level}</Badge>
                      </td>
                      <td className="py-2 pr-3">{c.principle}</td>
                      <td className="py-2 pr-3">
                        <span className="font-semibold tabular-nums">
                          {c.universities_affected} / {universities.length}
                        </span>
                        <div className="text-[11px] text-zinc-500">{c.university_names.join(", ")}</div>
                      </td>
                      <td className="py-2 pr-3 tabular-nums font-medium">
                        {c.total_instances} ({c.total_findings})
                      </td>
                      <td className="py-2 pr-3">
                        <Badge variant={SEV_BADGE(c.severity)}>{c.severity}</Badge>
                      </td>
                      <td className="py-2 font-mono text-[11px] text-zinc-600 dark:text-zinc-400">
                        {c.associated_issues.slice(0, 6).join(", ")}
                        {c.associated_issues.length > 6 ? ` +${c.associated_issues.length - 6}` : ""}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>

          {/* SECTION 7: Side-by-Side University Comparison */}
          <Card>
            <CardHeader>
              <CardTitle>Side-by-Side University Comparison</CardTitle>
              <CardDescription>
                Toggle two or more universities below to inspect differences across scores, raw vs consolidated counts,
                WCAG levels, POUR principles, engine agreement, and top recurring issues.
              </CardDescription>
              <div className="mt-2 flex flex-wrap gap-2">
                {universities.map((u) => {
                  const selected = compareIds.includes(u.dataset_id);
                  return (
                    <button
                      key={u.dataset_id}
                      type="button"
                      onClick={() => toggleCompareId(u.dataset_id)}
                      className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                        selected
                          ? "border-indigo-600 bg-indigo-600 text-white"
                          : "border-zinc-200 bg-white text-zinc-700 hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300"
                      }`}
                    >
                      {selected ? "✓ " : "+ "}
                      {u.university_name}
                    </button>
                  );
                })}
              </div>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {comparedUniversities.length === 0 ? (
                <p className="text-xs text-zinc-500">Select at least one university above to compare.</p>
              ) : (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-zinc-200 text-left text-zinc-500 dark:border-zinc-800">
                      <th className="pb-2 pr-4 w-52">Metric</th>
                      {comparedUniversities.map((u) => (
                        <th key={u.dataset_id} className="pb-2 pr-4 font-bold text-zinc-900 dark:text-zinc-100">
                          {u.university_name} (#{u.scoring.rank ?? "N/A"})
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/70 tabular-nums">
                    <tr>
                      <td className="py-2 pr-4 font-medium text-zinc-500">Estimated Performance Score</td>
                      {comparedUniversities.map((u) => (
                        <td key={u.dataset_id} className="py-2 pr-4 font-bold text-indigo-600 dark:text-indigo-400">
                          {u.scoring.estimated_score ?? "N/A"} / 100 ({u.scoring.performance_category})
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-4 font-medium text-zinc-500">Pages Scanned / Affected %</td>
                      {comparedUniversities.map((u) => (
                        <td key={u.dataset_id} className="py-2 pr-4">
                          {u.overall.successfully_scanned_pages}/{u.overall.total_pages_attempted} ok &bull;{" "}
                          {u.overall.affected_pages_pct ?? "N/A"}% affected
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-4 font-medium text-zinc-500">Consolidated Unique Findings</td>
                      {comparedUniversities.map((u) => (
                        <td key={u.dataset_id} className="py-2 pr-4 font-semibold">
                          {u.overall.consolidated_unique_findings} findings ({u.overall.consolidated_affected_instances} instances)
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-4 font-medium text-zinc-500">Raw Axe vs Raw IBM Records</td>
                      {comparedUniversities.map((u) => (
                        <td key={u.dataset_id} className="py-2 pr-4">
                          Axe: {u.overall.total_axe_violation_records} &bull; IBM: {u.overall.total_ibm_violation_records}
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-4 font-medium text-zinc-500">Engine Agreement (Consensus %)</td>
                      {comparedUniversities.map((u) => (
                        <td key={u.dataset_id} className="py-2 pr-4">
                          {u.engines.cross_engine.consensus_count} consensus (
                          {u.engines.cross_engine.consensus_rate_pct ?? "N/A"}%) &bull; Page agr:{" "}
                          {u.engines.cross_engine.page_agreement_pct ?? "N/A"}%
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-4 font-medium text-zinc-500">Severity (Crit / Ser / Mod / Min)</td>
                      {comparedUniversities.map((u) => {
                        const s = u.severity.consolidated;
                        return (
                          <td key={u.dataset_id} className="py-2 pr-4">
                            {s.critical} / {s.serious} / {s.moderate} / {s.minor}
                          </td>
                        );
                      })}
                    </tr>
                    <tr>
                      <td className="py-2 pr-4 font-medium text-zinc-500">WCAG Levels (A / AA / AAA)</td>
                      {comparedUniversities.map((u) => {
                        const lv = u.wcag_levels.consolidated;
                        return (
                          <td key={u.dataset_id} className="py-2 pr-4">
                            A: {lv["WCAG A"]?.violations || 0} &bull; AA: {lv["WCAG AA"]?.violations || 0} &bull; AAA:{" "}
                            {lv["WCAG AAA"]?.violations || 0}
                          </td>
                        );
                      })}
                    </tr>
                    <tr>
                      <td className="py-2 pr-4 font-medium text-zinc-500">WCAG Principles (P / O / U / R)</td>
                      {comparedUniversities.map((u) => {
                        const p = u.wcag_principles.consolidated;
                        return (
                          <td key={u.dataset_id} className="py-2 pr-4">
                            P: {p.Perceivable?.findings || 0} &bull; O: {p.Operable?.findings || 0} &bull; U:{" "}
                            {p.Understandable?.findings || 0} &bull; R: {p.Robust?.findings || 0}
                          </td>
                        );
                      })}
                    </tr>
                    <tr>
                      <td className="py-2 pr-4 font-medium text-zinc-500">Top Common Issues</td>
                      {comparedUniversities.map((u) => (
                        <td key={u.dataset_id} className="py-2 pr-4 font-mono text-[11px]">
                          {u.top_rules
                            .slice(0, 3)
                            .map((r) => `${r.rule_group} (${r.instances})`)
                            .join(", ") || "None"}
                        </td>
                      ))}
                    </tr>
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>

          {/* SECTION 8: Cross-University Comparative Extremes & Dynamic Insights */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Card className="lg:col-span-7">
              <CardHeader>
                <CardTitle>Cross-University Comparative Extremes (10 Leaderboards)</CardTitle>
                <CardDescription>
                  Computed dynamically from standardized two-engine metrics across the rankable university cohort.
                </CardDescription>
              </CardHeader>
              <CardContent className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                {[
                  ["1. Lowest Severity-Weighted Rate", comp.lowest_severity_weighted_rate, (v: any) => `${v.value} wt/page`],
                  ["2. Highest Severity-Weighted Rate", comp.highest_severity_weighted_rate, (v: any) => `${v.value} wt/page`],
                  ["3. Fewest Critical Findings", comp.fewest_critical_findings, (v: any) => `${v.value} critical`],
                  ["4. Highest Critical Rate / Page", comp.highest_critical_rate, (v: any) => `${v.value}/page`],
                  ["5. Fewest Affected Pages (%)", comp.fewest_affected_pages_pct, (v: any) => `${v.value}% affected`],
                  ["6. Most Unique Accessibility Rules", comp.most_unique_issues, (v: any) => `${v.value} rule types`],
                  ["7. Best axe-core Results / Page", comp.best_axe_results, (v: any) => `${v.value}/page (${v.records} recs)`],
                  ["8. Best IBM Results / Page", comp.best_ibm_results, (v: any) => `${v.value}/page (${v.records} recs)`],
                  [
                    "9. Highest Engine Agreement",
                    comp.highest_cross_engine_agreement,
                    (v: any) => `${v.consensus_rate_pct ?? 0}% consensus`,
                  ],
                  ["10. Highest Level A Failures", comp.highest_level_a_failures, (v: any) => `${v.value} findings`],
                ].map(([label, item, fmt]: any) => (
                  <div
                    key={label}
                    className="rounded-lg border border-zinc-200 p-2.5 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-950/50"
                  >
                    <div className="text-[11px] text-zinc-500">{label}</div>
                    {item ? (
                      <div className="mt-0.5 flex items-center justify-between gap-2">
                        <span className="font-semibold truncate">{item.university_name}</span>
                        <Badge variant="info">{fmt(item)}</Badge>
                      </div>
                    ) : (
                      <div className="mt-0.5 text-zinc-400">N/A</div>
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>

            <Card className="lg:col-span-5">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-indigo-600" />
                  Dynamic Accessibility Insights &amp; Recurring Issues
                </CardTitle>
                <CardDescription>
                  Generated automatically from observed empirical data &mdash; zero hardcoded narratives.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="space-y-2">
                  {suite.insights.map((ins, i) => (
                    <div
                      key={i}
                      className="rounded-lg border border-zinc-200 bg-white p-2.5 dark:border-zinc-800 dark:bg-zinc-950"
                    >
                      <Badge variant="neutral" className="mb-1">
                        {ins.category}
                      </Badge>
                      <p className="text-zinc-700 dark:text-zinc-300 leading-relaxed">{ins.text}</p>
                    </div>
                  ))}
                </div>

                {suite.recurring_issues.length > 0 && (
                  <div className="pt-2 border-t border-zinc-200 dark:border-zinc-800">
                    <div className="font-semibold mb-1.5 text-zinc-600 dark:text-zinc-300">
                      Top Multi-University Recurring Rule Groups
                    </div>
                    <div className="space-y-1.5">
                      {suite.recurring_issues.slice(0, 5).map((r) => (
                        <div
                          key={r.rule_group}
                          className="flex items-center justify-between gap-2 text-[11px] rounded border border-zinc-100 dark:border-zinc-800 px-2 py-1"
                        >
                          <span className="font-mono truncate">{r.rule_group}</span>
                          <span className="shrink-0 text-zinc-500">
                            {r.universities_affected} univ &bull; {r.total_instances} inst
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}

      {/* Phase 9: Detailed University Report Dialog */}
      <UniversityDetailDialog university={inspectUniv} onClose={() => setInspectUniv(null)} />
    </div>
  );
};

