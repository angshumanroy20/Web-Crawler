# Acessa — Full-Site Web Crawler, Dual-Engine WCAG Workbench & Multi-University Accessibility Benchmarking Platform

**Acessa** is a comprehensive web accessibility auditing, monitoring, and benchmarking suite. It crawls websites (single URLs or concurrent multi-website batches), runs **WCAG 2.0 / 2.1 / 2.2 (Level A, AA, and AAA)** accessibility evaluations using **Playwright Chromium** with **two testing engines running side by side**, and transforms multi-university scan bundles into a fair, deduplicated **Comparative Accessibility Benchmarking and Ranking Platform**:

1. **Deque axe-core** ([https://github.com/dequelabs/axe-core](https://github.com/dequelabs/axe-core))
2. **IBM Equal Access Accessibility Checker** ([https://github.com/IBMa/equal-access](https://github.com/IBMa/equal-access))

---

## Architecture Overview

```
                      ┌─────────────────────────┐
                      │  Target Website(s) URL  │
                      │  (Single URL or CSV)    │
                      └────────────┬────────────┘
                                   │
                                   ▼
        ┌─────────────────────────────────────────────────────┐
        │         Stage 1: crawl_site.py / audit_runner.py    │
        │  - Single URL & concurrent Multi-Website CSV runner │
        │  - BFS queue with depth tracking & subdomains       │
        │  - RFC 9309 robots.txt cache + URL normalization    │
        │  - Sitemap.xml orphan page discovery                │
        └──────────────────────────┬──────────────────────────┘
                                   │
                     ┌─────────────┴─────────────┐
                     ▼                           ▼
             `site_map.json`                `pages.csv`
       (Full link graph & hierarchy)    (Spreadsheet report)
                     │
                     ▼
        ┌─────────────────────────────────────────────────────┐
        │      Stage 2: Side-by-Side Dual-Engine WCAG Audit   │
        │  - Evaluates live JS-rendered DOM in Playwright     │
        │  - Engine 1: Deque axe-core (official axe.min.js)   │
        │  - Engine 2: IBM Equal Access (official ace.js)     │
        │  - Audits WCAG 2.0 / 2.1 / 2.2: Levels A, AA, AAA   │
        └──────────────────────────┬──────────────────────────┘
                                   │
       12 Structured CSV + JSON Report Bundle per University (`reports/<run_id>/`)
                                   │
                                   ▼
        ┌─────────────────────────────────────────────────────┐
        │   Stage 3: Multi-University Benchmarking Engine     │
        │   (`benchmarking/` package + `/api/benchmark/*`)    │
        │  - Groups 12 report files per university scan       │
        │  - Cross-engine semantic & DOM deduplication        │
        │  - Validated WCAG A/AA/AAA & POUR taxonomy          │
        │  - Estimated Performance Score (0-100) & Ranking    │
        │  - 8-Section Dashboard + 17-Section Detail + Exports│
        └─────────────────────────────────────────────────────┘
```

---

## Core Platform Capabilities

### 1. Web UI & Multi-Tab Workbench (`server.py` + `frontend/`)
Built with **React 19, TypeScript, Tailwind CSS, Radix UI, and Recharts** (bundled into `static/`):

```bash
python server.py --open
```

Then open `http://127.0.0.1:8000` in your browser:
- **Audit Runner & Monitor**:
  - **Single Website URL**: Launch individual website WCAG crawls without altering single-site reporting behavior.
  - **Multi-Website CSV Upload**: Upload or paste a CSV list of university/website URLs, configure concurrency workers, run all audits simultaneously, monitor live page progress, and generate isolated reports per URL (`reports/<run_id>/`) plus batch ZIP downloads.
  - **Benchmark & Rank Scope**: Send completed batch runs directly into the Multi-University Benchmarking Platform with one click.
- **Visual Analytics**: Post-scan visual dashboard with completion rates, compliance tier distribution, pages vs. violations charts, severity/level breakdowns, failing rules, and page latency metrics.
- **University Benchmarking**: Full multi-university comparative WCAG analytics, fair 0–100 ranking, engine deduplication, POUR principle comparison, side-by-side comparison, 17-section university drill-down profiles, and synchronized CSV/PDF/HTML/ZIP exports.
- **Console & Logs**: Interactive terminal inside the browser supporting `single`, `multi`, `list-runs`, `summary`, and `help`, plus live filtered multi-worker logs and copyable CLI commands.
- **Reports & History**: Searchable historical audit explorer with instant report viewers and CSV/ZIP downloads.

---

### 2. Multi-University WCAG Benchmarking & Ranking System (`benchmarking/`)

Designed to evaluate and fairly compare **2, 5, 8, or more universities** using actual dual-engine scan datasets:

- **12-Report Bundle Grouping & Validation ([importer.py](file:///e:/Web%20Crawler/benchmarking/importer.py))**:
  - Groups all associated files (`wcag_comparison_results.json` and 11 CSV reports) belonging to the same university scan rather than treating separate files as separate institutions.
  - Supports multi-file uploads, full folder uploads, multi-university ZIP archives (e.g., one subfolder per university), and direct import from workspace scans in `reports/`.
  - Infers university names dynamically without hardcoding, verifies scan run ID & timestamp consistency, rejects duplicate imports via content fingerprints, prefers `wcag_comparison_results.json`, and falls back cleanly to CSV reconstruction when optional files or JSON are missing.
- **Two-Engine Separation & Evidence-Based Deduplication ([matcher.py](file:///e:/Web%20Crawler/benchmarking/matcher.py))**:
  - Tracks **Deque axe-core** and **IBM Equal Access** metrics independently (`total_violation_records`, `total_affected_instances`, unique rules, criteria, and severities).
  - Keeps IBM's non-violation categories (**Potential Issues**, **Recommendations**, **Manual Checks**) strictly separate from confirmed violations.
  - Performs transparent cross-engine matching using curated rule-equivalence groups (`SEMANTIC_EQUIVALENCE_GROUPS`), WCAG criteria, page URLs, and failing HTML selector/snippet evidence (`max(axe_instances, ibm_instances)` rather than blind summation).
  - Preserves the 5 distinct metric granularities: **Violation Records**, **Unique Rule Types**, **Affected HTML Instances**, **Unique WCAG Success Criteria**, and **Pages Containing Violations**.
- **Validated WCAG Taxonomy ([wcag_taxonomy.py](file:///e:/Web%20Crawler/benchmarking/wcag_taxonomy.py))**:
  - Maps validated numeric WCAG 2.0/2.1/2.2 Success Criteria to **WCAG Level (A, AA, AAA)** and **POUR Principles (Perceivable, Operable, Understandable, Robust)**; non-numeric or ambiguous tokens (such as generic `HTML` or `ARIA` checks) are isolated under **`Unclassified`** rather than guessed.
  - Explicitly flags sites failing any **WCAG Level A** criterion as `Baseline Non-Compliant`.
- **Transparent 0–100 Accessibility Performance Score & Ranking ([scoring.py](file:///e:/Web%20Crawler/benchmarking/scoring.py))**:
  - Calculates an **Estimated Accessibility Performance Score (0–100)** *(explicitly disclaimed as NOT an official WCAG compliance percentage)*.
  - Severity weights: `Critical = 10`, `Serious = 7`, `Moderate = 4`, `Minor = 1`.
  - Composite scoring weights normalized via bounded exponential decay over `successfully_scanned_pages`:
    1. **Severity-Weighted Issue Rate (40%)**
    2. **Critical + Serious Issue Rate (25%)**
    3. **Affected-Page Percentage (15%)**
    4. **Unique Accessibility Rule Diversity (10%)**
    5. **Unique WCAG Criteria Rate (10%)**
  - Detects and flags partial/non-equivalent scans (such as page timeouts or single-engine scans), documents every formula/denominator/limitation, and generates plain-language explanations for each university's rank.
- **Interactive 8-Section Dashboard & 17-Section Detail Profile ([metrics.py](file:///e:/Web%20Crawler/benchmarking/metrics.py))**:
  - **Dashboard Sections**: (1) Summary KPIs separating raw engine records from consolidated findings, (2) Searchable & sortable University Ranking Table, (3) Accessibility Engine Comparison (`axe-core`, `IBM Equal Access`, `Consensus`, `axe-Only`, `IBM-Only` + separated IBM non-violation counts), (4) Stacked Severity Comparison, (5) WCAG POUR Principle Analysis, (6) Filterable WCAG Success Criteria Analysis with W3C links, (7) Side-by-Side University Comparison, and (8) All 10 Cross-University Comparative Leaderboards + Dynamic Insights.
  - **17-Section University Detail Dialog**: Complete breakdown of scan configuration, engine counts, severity, levels, POUR principles, top criteria & rules with original rule docs, sample failing HTML elements/selectors, page-wise breakdown, and prioritized recommendations.
- **Synchronized Exports ([exporter.py](file:///e:/Web%20Crawler/benchmarking/exporter.py))**:
  - Ranking CSV, Comparative Analysis PDF (Chromium-rendered multi-page report), Severity Comparison CSV, WCAG Principles CSV, Consolidated Findings CSV, Cross-Engine Comparison CSV, and per-university HTML / Metrics JSON / ZIP bundles matching live dashboard calculations 1:1.

---

### 3. Full-Site Crawler (`crawl_site.py`) & Dual-Engine Scanner (`wcag_scan.py`)

- **Stage 1 (`crawl_site.py`)**:
  - Traverses homepage, internal links, and subdomains with BFS depth tracking and two-part TLD detection (`.co.uk`, `.ac.in`, `.ernet.in`, `.edu.au`).
  - Caches `robots.txt` per host (`--ignore-robots` optional), strips UTM/tracking query parameters, discovers unlinked pages via `sitemap.xml`, and protects authenticated sessions from hitting `/logout` or `/signout` routes.
  - Supports session cookies (`--cookie`, `--cookies-file`), custom headers (`--header`), or interactive Playwright login (`--login` saved to `cookies.json` / `storage_state.json`).
- **Stage 2 (`wcag_scan.py`)**:
  - Evaluates the live rendered DOM in Chromium using both **Deque `axe-core`** (`axe.min.js`) and **IBM Equal Access** (`ace.js`) in one session.
  - Supports `--engine both` (default), `--engine axe`, or `--engine ibm`, and engine updates via `--update-axe` / `--update-ibm`.

---

## Generated Per-University Report Files (12-Report Bundle)

Each dual-engine university audit generates the following report artifacts inside `reports/<run_id>/`:

| Report File | Source / Purpose | Description |
| :--- | :--- | :--- |
| **`wcag_comparison_results.json`** | **Primary Unified JSON** | Complete structured dual-engine payload with scan metadata, page-level errors/timeouts, engine metrics, failing DOM elements, and comparison data. |
| **`wcag_axe_compliance_report.csv`** | Deque axe-core | Hierarchical rule violations organized by page, WCAG standard, severity impact, criterion, instances, and selectors. |
| **`wcag_ibm_compliance_report.csv`** | IBM Equal Access | Confirmed rule violations from IBM Equal Access. |
| **`wcag_compliance_report.csv`** | Combined Engine CSV | Unified rule compliance view exported for backward compatibility. |
| **`wcag_axe_page_compliance.csv`** | Deque axe-core | Page-by-page Pass/Fail/Error compliance matrix for Level A, AA, AAA. |
| **`wcag_ibm_page_compliance.csv`** | IBM Equal Access | Page-by-page matrix including IBM **Violation**, **Potential**, **Recommendation**, and **Manual Check** counts. |
| **`wcag_page_compliance.csv`** | Unified Page Matrix | Executive per-page status and severity count summary. |
| **`wcag_comparison_report.csv`** | Side-by-Side Rule Matrix | Criterion/rule comparison flagging **Both Engines (Consensus)**, **Axe Only**, or **IBM Only**. |
| **`wcag_page_comparison.csv`** | Side-by-Side Page Matrix | Direct page-level Axe vs IBM comparison with A/AA/AAA agreement checks (`AGREE`/`DIVERGE`) and consensus %. |
| **`wcag_failing_elements.csv`** | Element Evidence | Granular failing CSS selectors, outer HTML snippets, failure summaries, and help documentation links. |
| **`wcag_summary.csv`** | Page/Rule Summary | Flattened violation summary table. |
| **`wcag_comparison_summary.csv`** | Site Comparison Summary | Aggregate agreement metrics and divergent criteria lists across engines. |

*(Legacy/single-engine scans may also produce `wcag_results.json`, `site_map.json`, and `pages.csv`.)*

---

## Project Structure

```text
.
├── benchmarking/                  # Multi-University Benchmarking engine (Phases 1-10)
│   ├── __init__.py
│   ├── exporter.py                # Synchronized CSV, HTML, ZIP & Playwright PDF exporters
│   ├── importer.py                # 12-file bundle discovery, ZIP/folder upload & CSV fallback
│   ├── matcher.py                 # Independent engine stats & cross-engine deduplication
│   ├── metrics.py                 # University metrics, 10 extremes, recurring issues & insights
│   ├── models.py                  # Standardized NormalizedViolationRecord & ConsolidatedIssue dataclasses
│   ├── scoring.py                 # 0-100 Estimated Accessibility Performance Score & methodology
│   ├── session.py                 # Thread-safe BenchmarkManager state controller
│   └── wcag_taxonomy.py           # Validated WCAG 2.0/2.1/2.2 A/AA/AAA & POUR principle registry
├── frontend/                      # React 19 + TypeScript + Tailwind + Recharts + Radix UI source
│   ├── src/
│   │   ├── App.tsx
│   │   ├── components/
│   │   │   ├── ScanWorkbench.tsx  # Single URL & Multi-Website CSV scanner launcher
│   │   │   ├── AnalyticsDashboard.tsx
│   │   │   ├── ConsoleWorkspace.tsx
│   │   │   ├── ReportsHistory.tsx
│   │   │   └── benchmarking/      # Benchmarking UI (Importer, 8-Section Dashboard, 17-Section Modal)
│   │   ├── lib/api.ts
│   │   └── types/{audit,benchmark}.ts
├── static/                        # Compiled production frontend bundle served by server.py
├── audit_runner.py                # Concurrent single-URL & multi-website batch orchestrator
├── cli.py                         # Terminal CLI for single/batch/multi scans
├── crawl_site.py                  # Stage 1 full-site BFS crawler
├── database.py                    # SQLite (WAL) persistence & CSV export generator
├── report_generator.py            # Per-run standalone HTML report builder
├── server.py                      # Built-in HTTP server + REST API & /api/benchmark/* endpoints
├── wcag_scan.py                   # Stage 2 dual-engine Playwright scanner (axe-core + IBM Ace)
└── requirements.txt
```

---

## Installation & Quick Start

### 1. Prerequisites
- **Python 3.10+** (tested on Python 3.10–3.14)
- **Node.js 18+** *(only needed if modifying and rebuilding the frontend UI in `frontend/`)*
- **Git**

### 2. Clone the Repository
```bash
git clone https://github.com/angshumanroy20/Web-Crawler.git
cd Web-Crawler
```

### 3. Create Virtual Environment & Install Python Dependencies
**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```
*(If PowerShell restricts script execution, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first.)*

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

### 4. Start Acessa Web Workbench & Benchmarking UI
```bash
python server.py --open
```
Optional flags:
- `--host 127.0.0.1` `--port 8000` `--db audit_database.db` `--open`

### 5. Rebuild Frontend Bundle *(Optional, for Frontend Development)*
```bash
cd frontend
npm install
npm run build
```
*(Outputs compiled assets directly to `static/`.)*

---

## CLI Usage Guide (`cli.py`, `crawl_site.py`, `wcag_scan.py`, `database.py`)

### Unified Scan CLI (`cli.py`)
```bash
python cli.py single https://example.com --max-pages 25
python cli.py batch websites.csv --concurrency 6 --max-pages 15
python cli.py multi https://example.com https://quotes.toscrape.com --concurrency 2
python cli.py list
```

### Direct Stage 1 Crawler (`crawl_site.py`)
```bash
# Crawl up to 50 pages and run Deque axe-core + IBM Equal Access side by side (default)
python crawl_site.py https://example.com 50

# Unlimited crawl across all subdomains
python crawl_site.py https://example.com --unlimited

# Select a single engine
python crawl_site.py https://example.com 50 --engine axe
python crawl_site.py https://example.com 50 --engine ibm

# Authenticated crawls (session cookies or interactive login)
python crawl_site.py https://example.com 50 --cookie "session_token=abc123xyz..." --ignore-robots
python crawl_site.py https://example.com 50 --login
```

### Direct Stage 2 Scanner (`wcag_scan.py`)
```bash
python wcag_scan.py                 # Run both engines on existing site_map.json
python wcag_scan.py --engine axe    # Deque axe-core only
python wcag_scan.py --engine ibm    # IBM Equal Access only
python wcag_scan.py --update-axe    # Update local axe-core bundle
python wcag_scan.py --update-ibm    # Update local IBM Equal Access bundle
```

### Database CLI (`database.py`)
```bash
python database.py --export-csv                  # Export latest run CSVs
python database.py --export-csv --run-id <run_id> # Export a specific historical run
python database.py --summary                     # Print executive summary
python database.py --list-runs                   # List all historical runs
```

---

## Automated Testing vs. Manual Verification Disclaimer

- Automated scanners detect roughly **30% to 50%** of real-world WCAG issues.
- **Acessa's Estimated Accessibility Performance Score (0–100) is a comparative benchmarking index and NOT an official WCAG conformance certification.**
- A site with fewer automated violations or a high estimated score may still fail manual accessibility barriers (semantic alt-text quality, keyboard focus traps, dynamic screen-reader announcements, or logical reading order).
- Items flagged under `potential_issues`, `recommendations`, and `manual_checks` in IBM Equal Access or `"needs_manual_review"` in JSON require human accessibility evaluation.

---

## License

MIT License. Free for personal and commercial audits.
