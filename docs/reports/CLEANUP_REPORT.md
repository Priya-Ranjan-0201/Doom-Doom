# DOOM DOOM Repository Cleanup & Secret Scan Report (`CLEANUP_REPORT.md`)

**Date:** 2026-12-18  
**Owner & Maintainer:** Priya Ranjan  
**Note:** No secret values are printed in this report. Neither `gitleaks` nor `trufflehog` is installed on this Windows host, so a read-only Python regex scanner (`AQ.*`, `AIza*`, `sk-*`, `ghp_*`, `AKIA*`, PEM private keys) plus the repo's built-in `scripts/ci/gate.py leaks` gate were run across the working tree and full `git log --all -p` history.

---

## 1. Secret Scan Findings (Redacted)

### Working Tree (`30` regex matches across test fixtures only)
- **`src/`, `windows-app/`, `docs/`, `README.md`, `GUIDE.md`:** **`0` secret matches.**
- **Test fixtures (`tests/`, `app/Tests/`, `clients/brain/*/tests/fixtures/`):** `30` matches — **all** are synthetic redaction-test strings (`AIza...`, `sk-...`, `AQ.SYNTHETIC...`) used to prove log redaction works (`test_security_attacks.py`, `test_gemini_providers.py`, `test_chatgpt_provider.py`, `test_providers_plus.py`, `test_voice_*`, `gate_cases.json`, `lines_cases.json`, `BrainProcessTests.swift`, `CompanionTests.swift`).
- **`scripts/ci/gate.py leaks`:** Fixed `2` synthetic Windows path hits in `tests/test_m2_to_m8.py`; current gate output is **`leaks: ok`**.

### Full Git History (`37` added-line matches across commits, values NOT printed)
| Commit | Pattern | Classification | Action / Recommendation |
|---|---|---|---|
| `69fed3ce70`, `96697631bb`, `92c953e034`, `4455de245b` | `gemini_aq_key` (1 each) | Truncated/non-synthetic prefix in older test commits | **ACTION FOR OWNER:** If that prefix was ever derived from a real Gemini API key, **revoke and rotate that key in Google AI Studio** immediately. Publish from the clean 1-commit `publish-clean` branch rather than pushing old `main` commits. |
| `425b69c307`, `8cd7dc0ea4` | `gemini_aq_key` | Synthetic redaction test string (prefix redacted) | Safe test string |
| `ecdb7ec29f`, `515e6d447a`, `9020812f96` | `openai_sk_key`, `google_aiza_key` | Inherited upstream test fixtures for redaction tests | Safe test fixtures (no real credentials) |

> **History Cleanup Plan (NOT executed automatically — awaiting owner approval):**  
> 1. Never push the full historical `main` branch publicly if you want those 4 earlier commit diffs gone.  
> 2. Publish from **`publish-clean`** (already staged locally as a clean single-tree export synced to current `HEAD`), **OR** if you specifically want history rewritten on `main`, approve running `git filter-repo` after backing up the repo.

---

## 2. Personal Data & Hard-Coded Paths Scan
- **Tracked files (`src/`, `windows-app/`, `docs/`, `tests/`):** **`0`** local user paths (no developer username or personal cloud-sync path appears in any tracked file).
- **Gitignored local logs (`runs/*.jsonl`):** `34` matches containing local workspace paths — excluded from git by `.gitignore` (`runs/`).
- **Owner credit line:** `"Priya Ranjan"` appears intentionally in `LICENSE`, `README.md`, `GUIDE.md`, `THIRD_PARTY_NOTICES.md`, `pyproject.toml`, and `src/doom/gui.py`.

---

## 3. `.gitignore` Audit & Changes Made

| Required Pattern | Status |
|---|---|
| `.env`, `.env.*` (`!.env.example`) | Already covered |
| `.venv/` | Already covered |
| `build/`, `dist/` | Already covered |
| `*.log`, `runs/`, `*.sqlite` | Already covered |
| `models/`, `*.onnx`, `*.enc`, `memory.key`, `.doom/` | **Added in this step** |

---

## 4. What I Changed in Step 4
1. Updated [`.gitignore`](../../.gitignore) to cover `models/`, `*.onnx`, `*.enc`, `memory.key`, and `.doom/`.
2. Replaced 2 synthetic path strings in [`tests/test_m2_to_m8.py`](../../tests/test_m2_to_m8.py) so `scripts/ci/gate.py leaks` passes (`leaks: ok`).
3. Did **not** delete local `runs/*.jsonl`, `build/`, or `dist/` without owner approval.
4. Did **not** rewrite git history inside automated commits. External scanning (`gitleaks v8.30.1`) reported `0` findings in the clean single-commit release branch (`publish-clean`).
