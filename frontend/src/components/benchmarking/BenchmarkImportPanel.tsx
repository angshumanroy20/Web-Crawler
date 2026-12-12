import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Database, FolderUp, Loader2, Pencil, Trash2, UploadCloud } from "lucide-react";
import { api } from "../../lib/api";
import type { BenchmarkUniversity, WorkspaceBundleInfo } from "../../types/benchmark";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";

interface BenchmarkImportPanelProps {
  loadedUniversities: BenchmarkUniversity[];
  onChanged: () => Promise<void>;
}

export const BenchmarkImportPanel: React.FC<BenchmarkImportPanelProps> = ({ loadedUniversities, onChanged }) => {
  const filesInputRef = useRef<HTMLInputElement>(null);
  const folderInputRef = useRef<HTMLInputElement>(null);

  const [workspaceBundles, setWorkspaceBundles] = useState<WorkspaceBundleInfo[]>([]);
  const [selectedRunIds, setSelectedRunIds] = useState<Set<string>>(new Set());
  const [univNameOverride, setUnivNameOverride] = useState("");
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<{ ok: boolean; text: string; details?: string[] } | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editNameVal, setEditNameVal] = useState("");

  async function refreshWorkspaceList() {
    try {
      const res = await api.getWorkspaceBundles();
      setWorkspaceBundles(res.available || []);
      // Auto-select multi-engine bundles (12 report files) if nothing loaded yet
      const dualOnes = (res.available || []).filter((b) => b.report_files_count >= 6).map((b) => b.run_id);
      if (dualOnes.length > 0 && selectedRunIds.size === 0) {
        setSelectedRunIds(new Set(dualOnes));
      }
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void refreshWorkspaceList();
  }, []);

  async function handleFileUpload(files: FileList | null) {
    if (!files || files.length === 0) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await api.importUploadedReports(files, univNameOverride);
      const details: string[] = [];
      for (const imp of res.imported) {
        details.push(
          `Imported ${imp.university_name} (${imp.website_url}) — ${imp.bundle_validation.present_count}/12 report files grouped (${imp.bundle_validation.primary_source}).`
        );
      }
      for (const dup of res.duplicates) {
        details.push(`Skipped duplicate: ${dup.university_name} (${dup.scan_run_id}).`);
      }
      for (const rej of res.rejected_files) {
        details.push(`Ignored file ${rej.filename}: ${rej.reason}`);
      }
      for (const inv of res.invalid_bundles) {
        details.push(`Invalid bundle (${inv.source}): ${inv.reason}`);
      }
      setStatusMsg({
        ok: res.imported.length > 0,
        text: `Imported ${res.imported.length} university scan bundle(s). ${res.duplicates.length} duplicate(s) prevented.`,
        details,
      });
      setUnivNameOverride("");
      await onChanged();
    } catch (err) {
      setStatusMsg({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
      if (filesInputRef.current) filesInputRef.current.value = "";
      if (folderInputRef.current) folderInputRef.current.value = "";
    }
  }

  async function handleImportWorkspace() {
    if (selectedRunIds.size === 0) return;
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await api.importWorkspaceBundles(Array.from(selectedRunIds));
      const details = [
        ...res.imported.map((x) => `Loaded ${x.university_name} (${x.scan_run_id}) — ${x.bundle_validation.present_count}/12 report files.`),
        ...res.duplicates.map((x) => `Skipped already loaded: ${x.university_name} (${x.scan_run_id}).`),
        ...res.errors.map((x) => `Error (${x.run_id}): ${x.reason}`),
      ];
      setStatusMsg({
        ok: res.imported.length > 0 || res.duplicates.length > 0,
        text: `Loaded ${res.imported.length} university dataset(s) from workspace reports.`,
        details,
      });
      await onChanged();
    } catch (err) {
      setStatusMsg({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>University Scan Bundle Importer</CardTitle>
          <CardDescription>
            Group all 12 report files per university automatically. Upload folders, ZIP archives, individual files, or import existing workspace scans.
          </CardDescription>
        </div>
        {loadedUniversities.length > 0 && (
          <Button
            size="sm"
            variant="destructive"
            onClick={() => void api.clearBenchmark().then(onChanged)}
            disabled={busy}
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clear All ({loadedUniversities.length})
          </Button>
        )}
      </CardHeader>

      <CardContent className="space-y-5">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* Upload Files / Folders / ZIP */}
          <div className="space-y-3 rounded-xl border border-zinc-200 bg-zinc-50/50 p-4 dark:border-zinc-800 dark:bg-zinc-950/40">
            <div className="flex items-center justify-between">
              <div className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
                1. Upload Report Files / Folders / ZIPs
              </div>
              <Badge variant="info">Auto-Groups by Scan</Badge>
            </div>

            <div>
              <label className="block text-xs text-zinc-500 mb-1">
                Optional University Name (when uploading a single university bundle)
              </label>
              <input
                type="text"
                value={univNameOverride}
                onChange={(e) => setUnivNameOverride(e.target.value)}
                placeholder="Auto-detected from page titles & domain if blank"
                className="h-8 w-full rounded-md border border-zinc-200 bg-white px-2.5 text-xs dark:border-zinc-700 dark:bg-zinc-900"
              />
            </div>

            <div className="flex flex-wrap gap-2">
              <input
                ref={filesInputRef}
                type="file"
                multiple
                accept=".json,.csv,.zip"
                className="hidden"
                onChange={(e) => void handleFileUpload(e.target.files)}
              />
              <input
                ref={folderInputRef}
                type="file"
                multiple
                webkitdirectory=""
                className="hidden"
                onChange={(e) => void handleFileUpload(e.target.files)}
              />
              <Button type="button" size="sm" onClick={() => filesInputRef.current?.click()} disabled={busy}>
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <UploadCloud className="h-3.5 w-3.5" />}
                Upload Files / ZIPs
              </Button>
              <Button type="button" size="sm" variant="outline" onClick={() => folderInputRef.current?.click()} disabled={busy}>
                <FolderUp className="h-3.5 w-3.5" />
                Upload University Folder
              </Button>
            </div>
            <p className="text-[11px] text-zinc-500">
              Supports uploading 2, 5, 8+ universities at once (e.g. a ZIP with subfolders per university, or multi-selected CSV/JSON files). Duplicate scans are automatically rejected.
            </p>
          </div>

          {/* Import Existing Workspace Scans */}
          <div className="space-y-3 rounded-xl border border-zinc-200 bg-zinc-50/50 p-4 dark:border-zinc-800 dark:bg-zinc-950/40">
            <div className="flex items-center justify-between">
              <div className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
                2. Import Existing Workspace Scans
              </div>
              <Button size="sm" variant="ghost" onClick={() => void refreshWorkspaceList()}>
                Refresh
              </Button>
            </div>

            {workspaceBundles.length === 0 ? (
              <div className="text-xs text-zinc-500 py-4">No existing scan bundles found in workspace reports/ directory.</div>
            ) : (
              <>
                <div className="max-h-36 overflow-y-auto divide-y divide-zinc-200 rounded-lg border border-zinc-200 bg-white dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-900">
                  {workspaceBundles.map((b) => {
                    const checked = selectedRunIds.has(b.run_id);
                    const alreadyLoaded = loadedUniversities.some((u) => u.scan_config.scan_run_id === b.run_id);
                    return (
                      <label
                        key={b.run_id}
                        className="flex items-center justify-between gap-2 px-3 py-2 text-xs cursor-pointer hover:bg-zinc-50 dark:hover:bg-zinc-800/50"
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) => {
                              const next = new Set(selectedRunIds);
                              if (e.target.checked) next.add(b.run_id);
                              else next.delete(b.run_id);
                              setSelectedRunIds(next);
                            }}
                          />
                          <div className="min-w-0">
                            <div className="font-medium truncate">{b.university_name}</div>
                            <div className="text-[11px] font-mono text-zinc-500 truncate">
                              {b.website_url} &bull; {b.pages_scanned}/{b.pages_attempted} pages &bull; {b.report_files_count}/12 files
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          <Badge variant={b.engines.length > 1 ? "success" : "warning"}>
                            {b.engines.length > 1 ? "Axe+IBM" : b.engines[0]}
                          </Badge>
                          {alreadyLoaded && <Badge variant="info">Loaded</Badge>}
                        </div>
                      </label>
                    );
                  })}
                </div>
                <div className="flex justify-end">
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => void handleImportWorkspace()}
                    disabled={busy || selectedRunIds.size === 0}
                  >
                    <Database className="h-3.5 w-3.5" />
                    Load Selected ({selectedRunIds.size})
                  </Button>
                </div>
              </>
            )}
          </div>
        </div>

        {/* Status / Validation Feedback */}
        {statusMsg && (
          <div
            className={`rounded-lg border p-3 text-xs ${
              statusMsg.ok
                ? "border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-200"
                : "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200"
            }`}
          >
            <div className="flex items-center gap-2 font-semibold">
              {statusMsg.ok ? <CheckCircle2 className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
              <span>{statusMsg.text}</span>
            </div>
            {statusMsg.details && statusMsg.details.length > 0 && (
              <ul className="mt-1.5 list-disc pl-5 space-y-0.5 text-[11px]">
                {statusMsg.details.map((d, i) => (
                  <li key={i}>{d}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Loaded Universities Chips */}
        {loadedUniversities.length > 0 && (
          <div className="space-y-2">
            <div className="text-xs font-medium text-zinc-500">
              Loaded University Datasets ({loadedUniversities.length})
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {loadedUniversities.map((u) => (
                <div
                  key={u.dataset_id}
                  className="flex flex-col justify-between rounded-lg border border-zinc-200 bg-white p-3 text-xs dark:border-zinc-800 dark:bg-zinc-900"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      {editingId === u.dataset_id ? (
                        <form
                          className="flex items-center gap-1 flex-1"
                          onSubmit={(e) => {
                            e.preventDefault();
                            void api.renameBenchmarkUniversity(u.dataset_id, editNameVal).then(() => {
                              setEditingId(null);
                              return onChanged();
                            });
                          }}
                        >
                          <input
                            type="text"
                            value={editNameVal}
                            onChange={(e) => setEditNameVal(e.target.value)}
                            className="h-7 flex-1 rounded border border-indigo-400 px-2 text-xs dark:bg-zinc-950"
                            autoFocus
                          />
                          <Button type="submit" size="sm">Save</Button>
                        </form>
                      ) : (
                        <div className="font-semibold text-sm flex items-center gap-1.5">
                          <span>{u.university_name}</span>
                          <button
                            type="button"
                            aria-label={`Rename ${u.university_name}`}
                            onClick={() => {
                              setEditingId(u.dataset_id);
                              setEditNameVal(u.university_name);
                            }}
                            className="text-zinc-400 hover:text-indigo-600 cursor-pointer"
                          >
                            <Pencil className="h-3 w-3" />
                          </button>
                        </div>
                      )}
                      <button
                        type="button"
                        aria-label={`Remove ${u.university_name}`}
                        onClick={() => void api.removeBenchmarkUniversity(u.dataset_id).then(onChanged)}
                        className="text-zinc-400 hover:text-rose-600 cursor-pointer"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="font-mono text-[11px] text-zinc-500 truncate mt-0.5">{u.website_url}</div>
                    <div className="text-[11px] text-zinc-500 mt-1">
                      Run: <span className="font-mono">{u.scan_config.scan_run_id}</span>
                    </div>
                  </div>
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                    <Badge variant="neutral">{u.bundle_validation.present_count}/12 files</Badge>
                    <Badge variant={u.scan_config.engines_present.length > 1 ? "success" : "warning"}>
                      {u.scan_config.engines_present.join(" + ")}
                    </Badge>
                    {u.bundle_validation.missing_files.length > 0 && (
                      <Badge variant="warning">{u.bundle_validation.missing_files.length} missing</Badge>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
};
