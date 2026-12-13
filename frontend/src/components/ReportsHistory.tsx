import React, { useMemo, useState } from "react";
import { ExternalLink, FolderArchive, Search } from "lucide-react";
import { formatDateTime } from "../lib/utils";
import type { RunRecord } from "../types/audit";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui/card";

import { Upload } from "lucide-react";
import { api } from "../lib/api";

interface ReportsHistoryProps {
  runs: RunRecord[];
  onOpenReport: (runId: string) => void;
  onRefresh?: () => Promise<void> | void;
}

export const ReportsHistory: React.FC<ReportsHistoryProps> = ({ runs, onOpenReport, onRefresh }) => {
  const fileInputRef = React.useRef<HTMLInputElement | null>(null);
  const [importingZip, setImportingZip] = React.useState(false);
  const [importNotice, setImportNotice] = React.useState<{ type: "ok" | "err"; message: string } | null>(null);

  const handleZipChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setImportingZip(true);
    setImportNotice(null);
    try {
      const res = await api.importScanArchiveZip(file);
      await onRefresh?.();
      setImportNotice({
        type: "ok",
        message: `Batch ${res.batch_id}: imported ${res.imported_count} website dataset(s), skipped ${res.skipped_count} existing${res.error_count ? `, ${res.error_count} error(s)` : ""}.`,
      });
    } catch (err) {
      setImportNotice({
        type: "err",
        message: err instanceof Error ? err.message : "Failed to import ZIP archive.",
      });
    } finally {
      setImportingZip(false);
    }
  };
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return runs;
    return runs.filter((r) => `${r.start_url} ${r.run_id} ${r.base_domain} ${r.compliance_grade}`.toLowerCase().includes(q));
  }, [runs, query]);

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Audit History &amp; Separate Website Reports</CardTitle>
          <CardDescription>Every audited website URL ({runs.length} total) with standalone HTML, CSV, JSON, and ZIP reports.</CardDescription>
        </div>
        <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
          <input
            ref={fileInputRef}
            type="file"
            accept=".zip,application/zip"
            className="hidden"
            onChange={handleZipChange}
            aria-label="Upload Scan Reports ZIP"
          />
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={importingZip}
            onClick={() => fileInputRef.current?.click()}
          >
            <Upload className="h-3.5 w-3.5" />
            {importingZip ? "Importing ZIP..." : "Import Scan ZIP"}
          </Button>
          <div className="relative flex-1 sm:w-64">
            <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-zinc-400" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter URL, domain, run ID..."
              className="h-8 w-full rounded-lg border border-zinc-200 bg-white pl-8 pr-3 text-xs dark:border-zinc-700 dark:bg-zinc-950"
            />
          </div>
        </div>
      </CardHeader>
      <CardContent className="p-0">
        {importNotice && (
          <div
            className={`mx-4 mt-3 mb-2 rounded-lg border px-3 py-2 text-xs ${
              importNotice.type === "ok"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300"
                : "border-red-200 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300"
            }`}
          >
            {importNotice.message}
          </div>
        )}
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-zinc-50 text-zinc-500 border-b border-zinc-200 dark:bg-zinc-950 dark:border-zinc-800">
              <tr>
                <th className="px-4 py-2.5 text-left font-medium">Website URL</th>
                <th className="px-4 py-2.5 text-left font-medium">Run ID</th>
                <th className="px-4 py-2.5 text-left font-medium">Started</th>
                <th className="px-4 py-2.5 text-right font-medium">Pages</th>
                <th className="px-4 py-2.5 text-right font-medium">Issues</th>
                <th className="px-4 py-2.5 text-left font-medium">Grade</th>
                <th className="px-4 py-2.5 text-right font-medium">Reports</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-zinc-500">
                    No matching audit runs found.
                  </td>
                </tr>
              ) : (
                filtered.map((r) => (
                  <tr key={r.run_id} className="hover:bg-zinc-50/60 dark:hover:bg-zinc-800/30">
                    <td className="px-4 py-3 font-medium break-all">{r.start_url}</td>
                    <td className="px-4 py-3 font-mono text-zinc-500">{r.run_id}</td>
                    <td className="px-4 py-3 text-zinc-500 whitespace-nowrap">{formatDateTime(r.started_at)}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{r.total_pages_crawled}</td>
                    <td className="px-4 py-3 text-right tabular-nums font-semibold">{r.total_violations_found}</td>
                    <td className="px-4 py-3">
                      <Badge
                        variant={
                          r.compliance_grade.toLowerCase().includes("aaa compliant")
                            ? "success"
                            : r.compliance_grade.toLowerCase().includes("non-compliant")
                              ? "danger"
                              : "warning"
                        }
                      >
                        {r.compliance_grade}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end gap-1.5">
                        <Button size="sm" onClick={() => onOpenReport(r.run_id)}>
                          Inspect
                        </Button>
                        <a
                          href={`/api/runs/${encodeURIComponent(r.run_id)}/download/html`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex h-8 items-center gap-1 rounded-md border border-zinc-200 bg-white px-2.5 text-xs font-medium hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900"
                        >
                          <ExternalLink className="h-3 w-3" />
                          HTML
                        </a>
                        <a
                          href={`/api/runs/${encodeURIComponent(r.run_id)}/download/zip`}
                          download
                          className="inline-flex h-8 items-center gap-1 rounded-md border border-zinc-200 bg-white px-2.5 text-xs font-medium hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900"
                        >
                          <FolderArchive className="h-3 w-3" />
                          ZIP
                        </a>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  );
};

