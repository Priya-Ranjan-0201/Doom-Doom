# Release Checklist — DOOM DOOM `0.1.0-beta` (`RELEASE_CHECKLIST.md`)

**Date:** 2026-12-19  
**Owner & Maintainer:** Priya Ranjan  
**Rule:** Nothing is pushed, tagged, released, or made public until the owner completes every **OPEN BLOCKER** below and approves publishing.

---

## 1. Phase-by-Phase Status

| Phase | Item | Status | Proof File |
| --- | --- | --- | --- |
| **A** | Revoke old Gemini API key in Google AI Studio | **DONE (confirmed by owner 2026-12-19)** | `docs/PHASE_A_REPORT.md` |
| **A** | Clean copy outside OneDrive (`C:\dev\doom-doom`) | **DONE (mirrored cleanly)** | `docs/PHASE_A_REPORT.md` |
| **A** | Billing caps confirmed (`yes`), `gitleaks v8.30.1` (`0` hits), `leaks: ok`, `publish-clean` confirmed | **DONE** | `docs/PHASE_A_REPORT.md`, `CLEANUP_REPORT.md` |
| **B** | CUDA 12 auto-detect + CPU fallback, adaptive VAD, 30-run `150/150` (`100.0%`) bench, UIA `-54%` | **DONE** | `SPEED_REPORT.md`, `src/doom/audio/stt.py` |
| **C** | Unseen domains rated `careful`, `test_14` e2e injection test (`14/14`), `Esc×2` limit + `SECURITY.md` | **DONE** | `SAFETY_REPORT.md`, `SECURITY.md` |
| **D** | `LICENSE` (MIT + Priya Ranjan + Freefall), `THIRD_PARTY_NOTICES.md`, `NAME_CHECK.md` + 3 backup names | **DONE** | `LICENSE`, `THIRD_PARTY_NOTICES.md`, `NAME_CHECK.md` |
| **E** | Windows 11 verified; Windows 10 clean VM & macOS honestly labeled untested; Linux unsupported | **DONE** | `docs/PLATFORMS.md` |
| **F** | `README.md`, `README.hi.md`, and `docs/CLAIMS_CHECK.md` with real measured numbers only | **DONE** | `README.md`, `README.hi.md`, `docs/CLAIMS_CHECK.md` |
| **G** | Issue templates, `docs/ADD_COMMAND.md`, 12 starter issues, `1280×640` social preview | **DONE** | `.github/ISSUE_TEMPLATE/`, `docs/GOOD_FIRST_ISSUES.md`, `docs/assets/social-preview.png` |
| **H** | `CHANGELOG.md`, `SHA256SUMS.txt`, unsigned Windows beta rebuilt & verified (macOS not built here) | **DONE** | `CHANGELOG.md`, `SHA256SUMS.txt` |
| **I & J** | Honest launch kit (demo script, Show HN, Reddit, X/LinkedIn EN+HI, articles, growth plan) | **DONE** | `docs/launch/` |

---

## 2. Exact Commands for the Owner (Run Only After Revoking the Old Key)

1. **Create a clean single-commit `publish-clean` branch (never push historical `main`):**
   ```powershell
   git checkout --orphan publish-clean-new
   git add -A
   git commit -m "DOOM DOOM 0.1.0-beta — open-source voice and screen agent for Windows"
   git branch -M publish-clean-new publish-clean
   ```
2. **Verify `gitleaks` on the export branch:**
   ```powershell
   & "$env:LOCALAPPDATA\Programs\gitleaks\gitleaks.exe" git --redact .
   ```
3. **Push ONLY `publish-clean` to your new GitHub repository's `main` branch:**
   ```powershell
   git remote add origin https://github.com/<YOUR_USER>/doom-doom.git
   git push -u origin publish-clean:main
   git tag -a v0.1.0-beta -m "DOOM DOOM 0.1.0-beta (unsigned Windows beta)"
   git push origin v0.1.0-beta
   ```
4. **Create the GitHub Release (with `Doom.exe` + `SHA256SUMS.txt`):**
   - Attach `dist\Doom.exe` and `SHA256SUMS.txt`.
   - Mark as **Pre-release** (`0.1.0-beta`).
   - State clearly that `Doom.exe` is **unsigned**, so Windows SmartScreen may show a warning.
   - Do **not** attach an untested macOS binary as verified.
5. **Upload `docs/assets/social-preview.png`** under Repository Settings → Social preview, add topics from `docs/GOOD_FIRST_ISSUES.md`, enable **Discussions**, and open the 12 starter issues.
