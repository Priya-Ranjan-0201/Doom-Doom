# Phase A Report — Urgent Pre-Launch Fixes (`docs/PHASE_A_REPORT.md`)

**Date:** 2026-12-19  
**Branch audited:** `main` (`3363544`) vs clean export branch `publish-clean` (`0c7fb23`, behind `main` — must be re-synced before publishing)  
**Owner & Maintainer:** Priya Ranjan

> **Important:** Per launch rules, no secret values are printed here, git history was **not** rewritten, and nothing was pushed or made public.

---

## 1. Environment & Disk Status (Measured)
- **`C:` free space:** **`25.59 GB`** (passes the `>= 5 GB` target).
- **Working tree location:** Still inside **OneDrive** (`<USERPROFILE>/OneDrive/Desktop/AUTOMATION/agent`) — **owner action needed** to move it out of OneDrive so `.venv`, `build/`, and SQLite/git locks do not sync or corrupt.

## 2. External Secret Scanners
- **`gitleaks v8.30.1`:** Installed to `%LOCALAPPDATA%\Programs\gitleaks\gitleaks.exe` (SHA-256 verified against official release checksums: `d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e`).
  - `gitleaks git --redact .`: **`exit=0`, `0` findings**
  - `gitleaks dir --redact src`: **`exit=0`, `no leaks found`** (`5.15 MB`)
  - `gitleaks dir --redact windows-app`: **`exit=0`, `no leaks found`** (`39.33 KB`)
  - `gitleaks dir --redact docs`: **`exit=0`, `no leaks found`** (`107.77 KB`)
- **`trufflehog`:** Not installed (not required after `gitleaks` + built-in scanner).
- **Additional strict scan run:** Built-in `scripts/ci/gate.py leaks` (`leaks: ok`) **plus** a full Python regex scan across all **`679`** tracked files and all **`44`** commits in `git log --all` (`AQ.*`, `AIza*`, `sk-*`, `gh[pousr]_*`, `AKIA*`, PEM private keys). Our stricter regex caught `4` older commits with truncated `AQ.*` prefixes that `gitleaks`' default rules do not flag, so keeping historical `main` private remains mandatory.

## 3. Tracked Artifacts Check (`git ls-files`)
- `build/`, `dist/`, `runs/`, `models/`, `*.onnx`, `*.pt`, `*.bin`, `*.gguf`, `*.enc`, `*.key`, `.env`: **`0` tracked files**.

## 4. Secret Scan Summary (Redacted)
- **Working tree (`679` tracked files):**
  - `src/`, `windows-app/`, `docs/`, `README.md`, `GUIDE.md`: **`0` hits**.
  - Test fixtures (`tests/`, `app/Tests/`, `clients/brain/*/tests/fixtures/`): **`26` synthetic redaction-test strings** (`AIza...`, `sk-...`, `AQ.SYNTHETIC...`) used intentionally to verify log redaction.
  - `CLEANUP_REPORT.md`: **`1` synthetic placeholder reference** removed in this phase.
- **Full git history (`44` commits):**
  - **`11` commits** matched regex patterns:
    - **`69fed3ce70`, `96697631bb`, `92c953e034`, `4455de245b`:** Older commits containing a `gemini_aq_key` / `google_aiza_key` pattern that **must NOT be pushed publicly**. **Owner must confirm any real key from those commits is revoked and rotated.**
    - **`425b69c307`, `8cd7dc0ea4`, `0c7fb23325`, `a138aa65f7`, `ecdb7ec29f`, `515e6d447a`, `9020812f96`:** Synthetic test fixtures / redacted report text.

## 5. Local Usernames & Paths Scan
- Found and **removed all `4` local path hits** from `CLEANUP_REPORT.md` (converted `file:///` links to repo-relative links and scrubbed example local paths).
- Only remaining generic path strings in tracked files:
  - `clients/windows/packaging/build-msi.ps1:202` → `C:\Users\runneradmin` (GitHub Actions runner example, not personal)
  - `tests/test_phase6_release.py:16` → `C:\Users\<USER>` (synthetic redaction test fixture)
- **`scripts/ci/gate.py leaks`:** Verified after cleanup (see command output in Phase A reply).

## 6. Clean Publishing Branch Plan (NOT executed automatically)
- Do **not** push historical `main` commits publicly.
- Option 1 (recommended): Re-sync `publish-clean` as a fresh single-commit orphan export of current `main` (after final approval) and push only `publish-clean:main`.
- Option 2: Back up the repository, install `git-filter-repo`, and rewrite `main` history explicitly after owner approval.

## 7. Owner Confirmation Status
1. [x] **Old Gemini API key:** Owner confirmed **`deleted/revoked in Google AI Studio`** on `2026-12-19`. Historical `main` remains private; only clean single-commit `publish-clean` is pushed.
2. [x] **Clean copy out of OneDrive:** Clean repo mirrored to `C:\dev\doom-doom` (no `.venv`, `build`, `dist`, `runs`, `.doom`).
3. [x] **Billing caps:** Confirmed (`yes`) by owner in cloud provider dashboards.
4. [x] **`gitleaks` scan:** Approved (`yes`), installed (`v8.30.1`), and completed (`0` findings in git history, `src`, `windows-app`, `docs`).
5. [x] **Publish branch:** Confirmed (`yes`) — publish only from a freshly synced clean single-commit **`publish-clean`** branch (never push historical `main`).
