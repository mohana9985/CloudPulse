# loadgen/tests

Pytest suite for the website workload generator: **17 tests** (14 functions, one parametrised),
no Docker needed.

| File | Covers |
|---|---|
| `test_loadgen.py` | Request plan: same seed → same requests, offsets follow the rate, mix and catalogue respected, valid order payloads, encoded category filters; invalid run configs rejected (4 cases); error classification and percentiles; execution against a fake store (backend headers recorded, server and network errors counted, stop halts a run); API: full run, concurrent run rejected (`409`) and stop, input validation |
| `__init__.py` | Makes the folder a package |

```bash
cd cloudpulse-store/loadgen
.venv/bin/python -m pytest          # 17 passed
```

Windows (PowerShell) — see the [translation table](../../../README.md#windows-powershell):

```powershell
cd cloudpulse-store\loadgen
.venv\Scripts\python -m pytest       # 17 passed
```

Setup of `.venv`: [`../README.md`](../README.md#tests).
