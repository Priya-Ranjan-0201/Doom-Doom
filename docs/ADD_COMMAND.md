# Add a Command in 10 Minutes (`docs/ADD_COMMAND.md`)

DOOM DOOM routes common commands through fast local rules in `src/doom/route.py` (`p50 = 0.048 ms`, 100% offline). Here is how to add a new English, Hindi, or Hinglish command safely:

## 1. Add the Rule in `src/doom/route.py`
Add a compiled regex tuple to `_SYS_RULES`:

```python
(
    re.compile(r"^(?:open\s+calculator|calculator\s+kholo)$", re.I),
    "sys_calc",
    ["open calculator", 'say "Opening Calculator."'],
),
```

Rules:
- Only use allowlisted verbs (`open`, `press`, `scroll`, `say`, `done`).
- **Never** bypass `SafetyGate` or add destructive commands (`delete`, `send`, `pay`) to the instant lane.
- Strip wake words cleanly by relying on `_clean_text(text)` (already runs before `_SYS_RULES`).

## 2. Add a Test Case
Add your phrase to `src/doom/bench_trilingual.py` (or a new unit test in `tests/`).

## 3. Run the Checks
```powershell
.venv\Scripts\python.exe -m pytest tests/test_m1_bus_speed.py tests/safety/test_attacks.py -v
.venv\Scripts\python.exe scripts/ci/gate.py leaks
```

If all tests pass, open a pull request using `.github/pull_request_template.md`!
