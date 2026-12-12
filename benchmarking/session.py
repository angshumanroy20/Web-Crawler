"""
Thread-safe Benchmarking Session Manager for Multi-University Analysis.
Manages imported UniversityDataset bundles, prevents duplicate scan imports,
and computes cached/live benchmarking & ranking suites.
"""
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from report_generator import ensure_run_artifacts
from database import DEFAULT_DB_PATH, get_run_report_data
from .importer import discover_workspace_bundles, import_uploaded_files, load_bundle_from_directory
from .metrics import compute_benchmark_suite
from .models import UniversityDataset


class BenchmarkManager:
    """Manages active university datasets for comparative benchmarking and ranking."""

    def __init__(self, reports_root: str = "reports", db_path: str = DEFAULT_DB_PATH, auto_load_workspace: bool = True):
        self.reports_root = reports_root
        self.db_path = db_path
        self._lock = threading.Lock()
        self._datasets: Dict[str, UniversityDataset] = {}
        self._cached_suite: Optional[Dict[str, Any]] = None
        if auto_load_workspace:
            self._auto_load_existing_bundles()

    def _auto_load_existing_bundles(self) -> None:
        """Pre-loads complete multi-engine scan bundles from reports/ on startup."""
        try:
            avail = discover_workspace_bundles(reports_root=self.reports_root, db_path=self.db_path)
            run_ids = [
                b["run_id"]
                for b in avail
                if b.get("report_files_count", 0) >= 6 or len(b.get("engines") or []) >= 2
            ]
            if run_ids:
                self.import_from_workspace(run_ids)
        except Exception:
            pass

    def list_workspace_available(self) -> List[Dict[str, Any]]:
        return discover_workspace_bundles(reports_root=self.reports_root, db_path=self.db_path)

    def _invalidate(self):
        self._cached_suite = None

    def get_suite(self) -> Dict[str, Any]:
        with self._lock:
            if self._cached_suite is None:
                self._cached_suite = compute_benchmark_suite(list(self._datasets.values()))
            return self._cached_suite

    def get_university_detail(self, dataset_id: str) -> Optional[Dict[str, Any]]:
        suite = self.get_suite()
        for u in suite.get("universities", []):
            if u["dataset_id"] == dataset_id:
                return {
                    "university": u,
                    "methodology": suite["methodology"],
                    "comparability_summary": suite["comparability_summary"],
                }
        return None

    def import_from_workspace(self, run_ids: List[str], name_overrides: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        imported = []
        duplicates = []
        errors = []
        overrides = name_overrides or {}

        with self._lock:
            existing_fps = {ds.scan_fingerprint for ds in self._datasets.values()}

        for rid in run_ids:
            # Locate report_dir or materialize from database
            candidate_dir = os.path.join(self.reports_root, rid)
            if not os.path.isdir(candidate_dir):
                rep = get_run_report_data(rid, db_path=self.db_path)
                if rep and rep["run"].get("report_dir") and os.path.isdir(rep["run"]["report_dir"]):
                    candidate_dir = rep["run"]["report_dir"]
                elif rep:
                    candidate_dir = ensure_run_artifacts(rid, report_dir=candidate_dir, db_path=self.db_path)
                else:
                    errors.append({"run_id": rid, "reason": "Run ID not found in workspace reports or database."})
                    continue

            ds = load_bundle_from_directory(candidate_dir, university_name_override=overrides.get(rid))
            if not ds:
                errors.append({"run_id": rid, "reason": "Directory does not contain valid WCAG report files."})
                continue

            with self._lock:
                if ds.scan_fingerprint in existing_fps or ds.dataset_id in self._datasets:
                    duplicates.append({
                        "university_name": ds.university_name,
                        "website_url": ds.website_url,
                        "scan_run_id": ds.scan_run_id,
                        "reason": "Already imported into benchmark.",
                    })
                    continue
                existing_fps.add(ds.scan_fingerprint)
                self._datasets[ds.dataset_id] = ds
                imported.append({
                    "dataset_id": ds.dataset_id,
                    "university_name": ds.university_name,
                    "website_url": ds.website_url,
                    "scan_run_id": ds.scan_run_id,
                    "bundle_validation": ds.bundle_validation,
                })
                self._invalidate()

        return {
            "imported": imported,
            "duplicates": duplicates,
            "errors": errors,
            "total_loaded": len(self._datasets),
        }

    def import_uploaded(
        self,
        uploaded_items: List[Tuple[str, bytes]],
        university_name_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            existing_fps = {ds.scan_fingerprint for ds in self._datasets.values()}

        res = import_uploaded_files(
            uploaded_items,
            existing_fingerprints=existing_fps,
            university_name_override=university_name_override,
        )

        imported = []
        with self._lock:
            for ds in res["datasets"]:
                if ds.dataset_id in self._datasets:
                    res["duplicates"].append({
                        "university_name": ds.university_name,
                        "website_url": ds.website_url,
                        "scan_run_id": ds.scan_run_id,
                        "reason": "Duplicate university scan.",
                    })
                    continue
                self._datasets[ds.dataset_id] = ds
                imported.append({
                    "dataset_id": ds.dataset_id,
                    "university_name": ds.university_name,
                    "website_url": ds.website_url,
                    "scan_run_id": ds.scan_run_id,
                    "bundle_validation": ds.bundle_validation,
                })
            if imported:
                self._invalidate()

        return {
            "imported": imported,
            "duplicates": res["duplicates"],
            "rejected_files": res["rejected_files"],
            "invalid_bundles": res["invalid_bundles"],
            "total_loaded": len(self._datasets),
        }

    def rename_university(self, dataset_id: str, new_name: str) -> bool:
        cleaned = (new_name or "").strip()
        if not cleaned:
            return False
        with self._lock:
            ds = self._datasets.get(dataset_id)
            if not ds:
                return False
            ds.university_name = cleaned
            for rec in ds.axe_records + ds.ibm_records:
                rec.university_name = cleaned
            self._invalidate()
            return True

    def remove_university(self, dataset_id: str) -> bool:
        with self._lock:
            if dataset_id in self._datasets:
                del self._datasets[dataset_id]
                self._invalidate()
                return True
            return False

    def clear_all(self):
        with self._lock:
            self._datasets.clear()
            self._invalidate()

