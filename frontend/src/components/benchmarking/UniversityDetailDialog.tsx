import React from "react";
import { Download, ExternalLink, FolderArchive } from "lucide-react";
import { formatDateTime } from "../../lib/utils";
import type { BenchmarkUniversity } from "../../types/benchmark";
import { Badge } from "../ui/badge";
import { Dialog, DialogContent } from "../ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/tabs";

interface UniversityDetailDialogProps {
  university: BenchmarkUniversity | null;
  onClose: () => void;
}

const PRINCIPLES = ["Perceivable", "Operable", "Understandable", "Robust", "Unclassified"] as const;

export const UniversityDetailDialog: React.FC<UniversityDetailDialogProps> = ({ university, onClose }) => {
  if (!university) return null;

  const u = university;
  const sc = u.scoring;
  const ov = u.overall;
  const ax = u.engines.axe_core;
  const ib = u.engines.ibm_equal_access;
  const ce = u.engines.cross_engine;
  const cat = ib.categories;
  const expBase = `/api/benchmark/export/university/${encodeURIComponent(u.dataset_id)}`;

  return (
    <Dialog open={Boolean(university)} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-w-6xl">
        <div className="space-y-5">
          {/* 1. University Header & 2. Scan Config & 3-4 Score/Rank */}
          <div className="pr-8">
            <div className="flex flex-wrap items-center gap-2 text-xs text-indigo-600 dark:text-indigo-400 font-semibold uppercase tracking-wider">
              <span>University Accessibility Profile</span>
              <span>&bull;</span>
              <span>Rank #{sc.rank ?? "Unrankable"}</span>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-3">
              <h2 className="text-xl font-bold">{u.university_name}</h2>
              <Badge variant={sc.estimated_score !== null && sc.estimated_score >= 65 ? "warning" : "danger"}>
                Estimated Score: {sc.estimated_score ?? "N/A"} / 100
              </Badge>
              <Badge variant="danger">{sc.baseline_status}</Badge>
              <Badge variant="neutral">Confidence: {sc.confidence}</Badge>
            </div>
            <p className="mt-1 text-xs text-zinc-500">
              URL: <span className="font-mono">{u.website_url}</span> &bull; Run ID:{" "}
              <span className="font-mono">{u.scan_config.scan_run_id}</span> &bull; Scanned:{" "}
              {formatDateTime(u.scan_config.scan_timestamp)} &bull; Engines: {u.scan_config.engines_present.join(", ")} &bull;{" "}
              {u.scan_config.wcag_version}
            </p>
            <p className="mt-2 text-xs text-zinc-700 dark:text-zinc-300 bg-zinc-50 dark:bg-zinc-950 rounded-lg border border-zinc-200 dark:border-zinc-800 p-2.5">
              {sc.rank_explanation}
            </p>
          </div>

          {/* Export Toolbar */}
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-zinc-200 bg-zinc-50 p-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-950">
            <span className="font-medium text-zinc-500 mr-1">Export Individual University Report:</span>
            <a
              href={`${expBase}/html`}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-7 items-center gap-1 rounded border border-zinc-200 bg-white px-2.5 font-medium hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900"
            >
              <ExternalLink className="h-3 w-3" /> HTML Report
            </a>
            <a
              href={`${expBase}/json`}
              download
              className="inline-flex h-7 items-center gap-1 rounded border border-zinc-200 bg-white px-2.5 font-medium hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900"
            >
              <Download className="h-3 w-3" /> Metrics JSON
            </a>
            <a
              href={`${expBase}/zip`}
              download
              className="inline-flex h-7 items-center gap-1 rounded bg-indigo-600 px-2.5 font-medium text-white hover:bg-indigo-700"
            >
              <FolderArchive className="h-3 w-3" /> ZIP Bundle
            </a>
          </div>

          {/* 5 & 6. Pages + Consolidated vs Engine Summary */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
              <div className="text-zinc-500">Pages Scanned / Attempted</div>
              <div className="mt-1 text-lg font-bold tabular-nums">
                {ov.successfully_scanned_pages} / {ov.total_pages_attempted}
              </div>
              <div className="text-[11px] text-zinc-500">{ov.scan_error_pages} scan error/timeout(s)</div>
            </div>
            <div className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
              <div className="text-zinc-500">Affected Pages</div>
              <div className="mt-1 text-lg font-bold tabular-nums">
                {ov.pages_with_violations} ({ov.affected_pages_pct ?? 0}%)
              </div>
              <div className="text-[11px] text-zinc-500">{ov.pages_without_violations} clean page(s)</div>
            </div>
            <div className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
              <div className="text-zinc-500">Consolidated Unique Issues</div>
              <div className="mt-1 text-lg font-bold tabular-nums">{ov.consolidated_unique_findings}</div>
              <div className="text-[11px] text-zinc-500">
                {ov.consolidated_affected_instances} dedup instances &bull; {ov.unique_accessibility_rules} rule groups
              </div>
            </div>
            <div className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
              <div className="text-zinc-500">Raw Engine Records</div>
              <div className="mt-1 text-lg font-bold tabular-nums">
                Axe {ov.total_axe_violation_records} / IBM {ov.total_ibm_violation_records}
              </div>
              <div className="text-[11px] text-zinc-500">
                Consensus: {ce.consensus_count} ({ce.consensus_rate_pct ?? 0}%)
              </div>
            </div>
          </div>

          <Tabs defaultValue="engines">
            <TabsList className="flex-wrap h-auto">
              <TabsTrigger value="engines">7-12. Engines, Severity, Levels &amp; POUR</TabsTrigger>
              <TabsTrigger value="criteria">13-14. Criteria &amp; Rules ({u.top_criteria.length})</TabsTrigger>
              <TabsTrigger value="elements">15. Failing HTML Elements ({u.failing_elements_sample.length})</TabsTrigger>
              <TabsTrigger value="pages">16. Page-Wise Performance ({u.page_wise.length})</TabsTrigger>
              <TabsTrigger value="recs">17. Recommendations ({u.recommendations.length})</TabsTrigger>
            </TabsList>

            <TabsContent value="engines" className="space-y-4">
              {/* 7, 8, 9 Two-Engine & Cross-Engine */}
              <div className="rounded-lg border border-zinc-200 dark:border-zinc-800 overflow-hidden">
                <table className="w-full text-xs">
                  <thead className="bg-zinc-50 dark:bg-zinc-950 text-zinc-500">
                    <tr>
                      <th className="px-3 py-2 text-left">Metric</th>
                      <th className="px-3 py-2 text-right">Deque axe-core</th>
                      <th className="px-3 py-2 text-right">IBM Equal Access</th>
                      <th className="px-3 py-2 text-right">Consolidated (Deduplicated)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800 tabular-nums">
                    <tr>
                      <td className="px-3 py-2 font-medium">Confirmed Violation Records</td>
                      <td className="px-3 py-2 text-right">{ax.total_violation_records}</td>
                      <td className="px-3 py-2 text-right">{ib.total_violation_records}</td>
                      <td className="px-3 py-2 text-right font-semibold">{ov.consolidated_unique_findings}</td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 font-medium">Affected Element Instances</td>
                      <td className="px-3 py-2 text-right">{ax.total_affected_instances}</td>
                      <td className="px-3 py-2 text-right">{ib.total_affected_instances}</td>
                      <td className="px-3 py-2 text-right font-semibold">{ov.consolidated_affected_instances}</td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 font-medium">Unique Rule Types / Criteria</td>
                      <td className="px-3 py-2 text-right">{ax.unique_rules} rules / {ax.unique_wcag_criteria} criteria</td>
                      <td className="px-3 py-2 text-right">{ib.unique_rules} rules / {ib.unique_wcag_criteria} criteria</td>
                      <td className="px-3 py-2 text-right font-semibold">{ov.unique_accessibility_rules} groups / {ov.unique_wcag_criteria_violated} criteria</td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 font-medium">Critical / Serious / Moderate / Minor</td>
                      <td className="px-3 py-2 text-right">
                        {u.severity.axe.critical} / {u.severity.axe.serious} / {u.severity.axe.moderate} / {u.severity.axe.minor}
                      </td>
                      <td className="px-3 py-2 text-right">
                        {u.severity.ibm.critical} / {u.severity.ibm.serious} / {u.severity.ibm.moderate} / {u.severity.ibm.minor}
                      </td>
                      <td className="px-3 py-2 text-right font-semibold">
                        {u.severity.consolidated.critical} / {u.severity.consolidated.serious} / {u.severity.consolidated.moderate} / {u.severity.consolidated.minor}
                      </td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 font-medium">IBM Separate Categories (Not Confirmed Violations)</td>
                      <td className="px-3 py-2 text-right text-zinc-400">—</td>
                      <td className="px-3 py-2 text-right" colSpan={2}>
                        Potential: <strong>{cat.potential_issues}</strong> &bull; Recommendations: <strong>{cat.recommendations}</strong> &bull; Manual Checks: <strong>{cat.manual_checks}</strong>
                      </td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 font-medium">Cross-Engine Matching Breakdown</td>
                      <td className="px-3 py-2 text-right" colSpan={3}>
                        Consensus (Both): <strong>{ce.consensus_count}</strong> &bull; Axe-Only: <strong>{ce.axe_only_count}</strong> &bull; IBM-Only: <strong>{ce.ibm_only_count}</strong> &bull; Page Agreement: <strong>{ce.page_agreement_pct ?? "N/A"}%</strong> &bull; Criteria Jaccard: <strong>{ce.criteria_jaccard}</strong>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* 11 & 12 WCAG Level + Principle Analysis */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800 space-y-2">
                  <div className="font-semibold">WCAG Level Analysis (Consolidated)</div>
                  {(["WCAG A", "WCAG AA", "WCAG AAA"] as const).map((lvl) => {
                    const row = u.wcag_levels.consolidated[lvl];
                    return (
                      <div key={lvl} className="flex justify-between border-b border-zinc-100 dark:border-zinc-800 pb-1">
                        <span>{lvl} {lvl === "WCAG A" && "(Baseline)"}</span>
                        <span className="tabular-nums font-medium">
                          {row.violations} findings ({row.unique_criteria} unique criteria)
                        </span>
                      </div>
                    );
                  })}
                </div>

                <div className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800 space-y-2">
                  <div className="font-semibold">WCAG POUR Principle Analysis (Validated Criteria)</div>
                  {PRINCIPLES.map((p) => {
                    const row = u.wcag_principles.consolidated[p];
                    return (
                      <div key={p} className="flex justify-between border-b border-zinc-100 dark:border-zinc-800 pb-1">
                        <span>{p}</span>
                        <span className="tabular-nums font-medium">
                          {row.findings} findings ({row.instances} instances)
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            </TabsContent>

            <TabsContent value="criteria" className="space-y-4">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="max-h-80 overflow-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
                  <table className="w-full text-xs">
                    <thead className="bg-zinc-50 sticky top-0 dark:bg-zinc-950">
                      <tr>
                        <th className="px-3 py-2 text-left">Criterion</th>
                        <th className="px-3 py-2 text-left">Level</th>
                        <th className="px-3 py-2 text-left">Principle</th>
                        <th className="px-3 py-2 text-right">Pages</th>
                        <th className="px-3 py-2 text-right">Instances</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                      {u.top_criteria.map((c) => (
                        <tr key={c.criterion}>
                          <td className="px-3 py-2">
                            {c.w3c_url ? (
                              <a href={c.w3c_url} target="_blank" rel="noopener noreferrer" className="font-mono text-indigo-600 hover:underline">
                                {c.criterion}
                              </a>
                            ) : (
                              <span className="font-mono">{c.criterion}</span>
                            )}{" "}
                            <span className="text-zinc-500">{c.title}</span>
                          </td>
                          <td className="px-3 py-2">{c.level}</td>
                          <td className="px-3 py-2">{c.principle}</td>
                          <td className="px-3 py-2 text-right tabular-nums">{c.affected_pages}</td>
                          <td className="px-3 py-2 text-right font-semibold tabular-nums">{c.instances}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="max-h-80 overflow-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
                  <table className="w-full text-xs">
                    <thead className="bg-zinc-50 sticky top-0 dark:bg-zinc-950">
                      <tr>
                        <th className="px-3 py-2 text-left">Rule Group</th>
                        <th className="px-3 py-2 text-left">Impact</th>
                        <th className="px-3 py-2 text-right">Pages</th>
                        <th className="px-3 py-2 text-right">Instances</th>
                        <th className="px-3 py-2 text-left">Docs</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                      {u.top_rules.map((r) => (
                        <tr key={r.rule_group}>
                          <td className="px-3 py-2">
                            <div className="font-mono font-medium">{r.rule_group}</div>
                            <div className="text-[11px] text-zinc-500">{r.description}</div>
                          </td>
                          <td className="px-3 py-2">
                            <Badge variant={r.impact === "critical" || r.impact === "serious" ? "danger" : "warning"}>
                              {r.impact}
                            </Badge>
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums">{r.affected_pages}</td>
                          <td className="px-3 py-2 text-right font-semibold tabular-nums">{r.instances}</td>
                          <td className="px-3 py-2">
                            <div className="flex flex-col gap-0.5">
                              {r.help_urls.map((hu, i) => (
                                <a key={i} href={hu} target="_blank" rel="noopener noreferrer" className="text-indigo-600 hover:underline">
                                  Rule {i + 1}
                                </a>
                              ))}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </TabsContent>

            <TabsContent value="elements">
              <div className="max-h-80 overflow-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
                <table className="w-full text-xs">
                  <thead className="bg-zinc-50 sticky top-0 dark:bg-zinc-950">
                    <tr>
                      <th className="px-3 py-2 text-left">Page</th>
                      <th className="px-3 py-2 text-left">Rule / Impact</th>
                      <th className="px-3 py-2 text-left">Selector</th>
                      <th className="px-3 py-2 text-left">HTML Snippet</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                    {u.failing_elements_sample.map((el, idx) => (
                      <tr key={idx}>
                        <td className="px-3 py-2 font-mono max-w-[160px] truncate">{el.page_url}</td>
                        <td className="px-3 py-2">
                          <div className="font-mono">{el.rule}</div>
                          <Badge variant={el.impact === "critical" || el.impact === "serious" ? "danger" : "warning"}>
                            {el.impact}
                          </Badge>
                        </td>
                        <td className="px-3 py-2 font-mono max-w-[200px] break-all">{el.target_selector}</td>
                        <td className="px-3 py-2 font-mono max-w-[280px] break-all">{el.html_snippet.slice(0, 150)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </TabsContent>

            <TabsContent value="pages">
              <div className="max-h-80 overflow-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
                <table className="w-full text-xs">
                  <thead className="bg-zinc-50 sticky top-0 dark:bg-zinc-950">
                    <tr>
                      <th className="px-3 py-2 text-left">Page URL</th>
                      <th className="px-3 py-2 text-right">Axe</th>
                      <th className="px-3 py-2 text-right">IBM</th>
                      <th className="px-3 py-2 text-right">Consolidated</th>
                      <th className="px-3 py-2 text-right">Instances</th>
                      <th className="px-3 py-2 text-left">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                    {u.page_wise.map((p) => (
                      <tr key={p.page_url}>
                        <td className="px-3 py-2 font-mono break-all">{p.page_url}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{p.axe_violations}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{p.ibm_violations}</td>
                        <td className="px-3 py-2 text-right font-semibold tabular-nums">{p.consolidated_findings}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{p.consolidated_instances}</td>
                        <td className="px-3 py-2">
                          {p.scan_error ? (
                            <Badge variant="danger">Timeout / Error</Badge>
                          ) : (
                            <Badge variant={p.consolidated_findings === 0 ? "success" : "warning"}>
                              {p.consolidated_findings === 0 ? "0 Auto Issues" : "Issues Detected"}
                            </Badge>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </TabsContent>

            <TabsContent value="recs">
              <div className="space-y-2.5">
                {u.recommendations.map((rec) => (
                  <div key={rec.rule_group} className="rounded-lg border border-zinc-200 p-3 text-xs dark:border-zinc-800">
                    <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
                      <div className="flex items-center gap-2">
                        <Badge variant={rec.priority === "critical" || rec.priority === "serious" ? "danger" : "warning"}>
                          {rec.priority.toUpperCase()}
                        </Badge>
                        <span className="font-mono font-semibold">{rec.rule_group}</span>
                        {rec.criteria.length > 0 && <span className="text-zinc-500">WCAG {rec.criteria.join(", ")}</span>}
                      </div>
                      <span className="text-zinc-500 tabular-nums">
                        {rec.affected_pages} page(s) &bull; {rec.instances} instances
                      </span>
                    </div>
                    <p className="text-zinc-700 dark:text-zinc-300">{rec.recommendation}</p>
                    {rec.help_urls.length > 0 && (
                      <div className="mt-1.5 flex flex-wrap gap-3">
                        {rec.help_urls.map((hu, i) => (
                          <a key={i} href={hu} target="_blank" rel="noopener noreferrer" className="text-indigo-600 hover:underline">
                            Documentation {i + 1}
                          </a>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </TabsContent>
          </Tabs>
        </div>
      </DialogContent>
    </Dialog>
  );
};

