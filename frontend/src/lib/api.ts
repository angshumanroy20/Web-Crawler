import type {
  AnalyticsSummaryResponse,
  CsvEntry,
  OverviewResponse,
  ParsedCsvResponse,
  RunReportResponse,
  ScanOptions,
} from "../types/audit";
import type { BenchmarkSuiteResponse, BenchmarkUniversity, WorkspaceBundleInfo } from "../types/benchmark";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error((data as { error?: string; output?: string }).error || (data as { output?: string }).output || `HTTP ${res.status}`);
  }
  return data as T;
}

export const api = {
  getOverview: () => requestJson<OverviewResponse>("/api/overview"),

  getAnalytics: (batchId?: string | null) =>
    requestJson<AnalyticsSummaryResponse>(batchId ? `/api/analytics?batch_id=${encodeURIComponent(batchId)}` : "/api/analytics"),

  getRunReport: (runId: string) => requestJson<RunReportResponse>(`/api/runs/${encodeURIComponent(runId)}/report`),

  importScanArchiveZip: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return requestJson<{
      batch_id: string;
      imported_count: number;
      skipped_count: number;
      error_count: number;
      imported: Array<{ run_id: string; start_url: string; base_domain: string; pages: number; violations: number }>;
      skipped: Array<{ run_id: string; start_url: string; base_domain: string }>;
      errors: Array<{ folder: string; error: string }>;
    }>("/api/runs/import-zip", { method: "POST", body: fd });
  },

  parseCsvFile: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return requestJson<ParsedCsvResponse>("/api/parse-csv", { method: "POST", body: fd });
  },

  parseCsvText: (csvText: string, filename = "pasted_urls.csv") =>
    requestJson<ParsedCsvResponse>("/api/parse-csv", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ csv_text: csvText, filename }),
    }),

  startSingleScan: (url: string, options: ScanOptions) =>
    requestJson<{ batch_id: string; run_ids: string[] }>("/api/scans/single", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, options }),
    }),

  startBatchScan: (urls: CsvEntry[], options: ScanOptions, batchName?: string, concurrency?: number) =>
    requestJson<{ batch_id: string; run_ids: string[]; total_sites: number; concurrency: number }>("/api/scans/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        urls,
        batch_name: batchName || undefined,
        concurrency: concurrency && concurrency > 0 ? concurrency : undefined,
        options,
      }),
    }),

  cancelRun: (runId: string) =>
    requestJson<{ cancelled: boolean; run_id: string }>(`/api/runs/${encodeURIComponent(runId)}/cancel`, {
      method: "POST",
    }),

  execConsole: (command: string) =>
    requestJson<{ ok: boolean; output: string; batch_id?: string; run_ids?: string[] }>("/api/console/exec", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command }),
    }),

  getWorkspaceBundles: () => requestJson<{ available: WorkspaceBundleInfo[] }>("/api/benchmark/workspace"),

  getBenchmarkSuite: () => requestJson<BenchmarkSuiteResponse>("/api/benchmark/analyze"),

  getBenchmarkUniversity: (datasetId: string) =>
    requestJson<{ university: BenchmarkUniversity }>(`/api/benchmark/university/${encodeURIComponent(datasetId)}`),

  importWorkspaceBundles: (runIds: string[], nameOverrides?: Record<string, string>) =>
    requestJson<{ imported: any[]; duplicates: any[]; errors: any[]; total_loaded: number }>(
      "/api/benchmark/import-workspace",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run_ids: runIds, name_overrides: nameOverrides || {} }),
      }
    ),

  importUploadedReports: (files: FileList | File[], universityName?: string) => {
    const fd = new FormData();
    const relPaths: string[] = [];
    Array.from(files).forEach((f) => {
      fd.append("files", f);
      const rel = (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name;
      relPaths.push(rel);
    });
    fd.append("relative_paths", JSON.stringify(relPaths));
    if (universityName && universityName.trim()) {
      fd.append("university_name", universityName.trim());
    }
    return requestJson<{
      imported: any[];
      duplicates: any[];
      rejected_files: any[];
      invalid_bundles: any[];
      total_loaded: number;
    }>("/api/benchmark/import-files", { method: "POST", body: fd });
  },

  renameBenchmarkUniversity: (datasetId: string, universityName: string) =>
    requestJson<{ updated: boolean }>(`/api/benchmark/university/${encodeURIComponent(datasetId)}/rename`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ university_name: universityName }),
    }),

  removeBenchmarkUniversity: (datasetId: string) =>
    requestJson<{ removed: boolean }>(`/api/benchmark/university/${encodeURIComponent(datasetId)}/remove`, {
      method: "POST",
    }),

  clearBenchmark: () => requestJson<{ cleared: boolean }>("/api/benchmark/clear", { method: "POST" }),
};

