# Doom for Windows (`windows-app/`)

Native-feeling, zero-cost Windows Desktop App for **Doom**.

## Build Standalone `Doom.exe`

```powershell
.\.venv\Scripts\python.exe -m PyInstaller windows-app\Doom.spec
```

The standalone executable is output to `dist\Doom.exe` (no console window, no Python required on target machines).

## Run from Source

```powershell
.\.venv\Scripts\python.exe windows-app\main.py
```
