# Security Policy — DOOM DOOM

DOOM DOOM is owned and maintained by **Priya Ranjan**. It can see your screen and, in Live mode, control your mouse and keyboard. Treat it like any tool with those powers.

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.1.0-beta` | Yes (Windows 10/11) |
| Older snapshots | No |

## Reporting a Vulnerability

Please report security issues **privately** using GitHub **Private Security Advisories** once the repository is public (or directly to the maintainer). Do **not** open a public GitHub issue for unpatched vulnerabilities. We aim to acknowledge reports within **7 days**.

## What DOOM DOOM Guarantees

- **Safety gate outside the model:** Action risk (`safe`, `careful`, `dangerous`, `blocked`) is enforced by deterministic code in `src/doom/safety/gate.py` and `src/doom/actions_schema.py`. The model cannot lower its own risk level, grant permissions, or edit the safety gate.
- **First visit to a new web domain is `careful`:** Unseen HTTP/HTTPS domains are never classified as `safe` on first visit.
- **No free-form shell execution by default:** Only allowlisted actions with validated arguments run; shell metacharacters and `..` path traversal are blocked.
- **Emergency stop:** Press **`Esc` twice within 1 s** OR say **`"DOOM DOOM stop"` / `"DOOM DOOM ruko"`**.
  - **Important Windows limit:** Windows UIPI blocks low-level `Esc×2` hooks when an elevated (`Run as Administrator`) window or the secure desktop has focus. Say **`"DOOM DOOM stop"`** as the backup (and note DOOM DOOM cannot click elevated windows anyway).
- **Confirmations & physical approval:** Deleting, sending, posting, installing, and security/payment changes require explicit confirmation. Payments and security changes require a **physical key press or click**, never voice alone.
- **Encrypted local memory & secrets:** API keys are read from environment variables / OS credential store, never written to code, logs, or memory. Memory is encrypted at rest (`~/.doom/memory.enc`).
- **Disclosure before cloud upload:** The app shows a privacy notice when audio or screenshots go to a cloud model. Local-only mode (`faster-whisper` + `ollama`) keeps data on your computer.
- **MCP server:** Off by default, loopback-only, Bearer-token authenticated, and routed through the same `SafetyGate`.

## Optional Owner-Voice-Only Setting (Honest Limits)

DOOM DOOM documents an optional speaker-verification ("owner voice only") gate as a future/opt-in convenience layer — it is **not** a security boundary. Voice prints can be spoofed by recorded playback or synthetic AI voice cloning. That is why high-risk actions (payments, deletes, security changes) **always** require a physical click or key press regardless of voice match.

## Known Limits

- Screenshots sent to a cloud model provider (Gemini, OpenAI, Anthropic, etc.) are processed by that provider under your own API key. Use local models (`ollama:`, `lmstudio:`) for full offline privacy.
- Custom or unlabeled browser tabs displaying secrets or QR codes may not be auto-blurred.
- Windows `Esc×2` hooks do not fire over elevated (`Admin`) windows, UAC prompts, or the lock screen.
- `runs/*.jsonl` logs contain task text and action outcomes — keep them private (`.gitignore` excludes them).
