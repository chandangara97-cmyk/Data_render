#!/usr/bin/env python3
"""Run the extraction scripts on one PDF, Excel or CSV file at the same time.

Run: python run_all.py file.pdf|file.xlsx [-o results]
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = ["truescan", "hr_fetch", "fetch_entries", "fetch_balance_sheet", "fetch_salary",
           "fetch_manday", "fetch_fixed_assets", "fetch_other"]


PDF_ONLY = {"truescan", "fetch_entries"}  # these cannot read spreadsheets
TYPES = {".pdf", ".xls", ".xlsx", ".xlsm", ".csv"}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("-o", "--output", type=Path, default=Path("results"))
    a = ap.parse_args()
    if not a.file.is_file():
        sys.exit(f"File not found: {a.file}")
    ext = a.file.suffix.lower()
    if ext not in TYPES:
        sys.exit(f"Use a PDF, Excel or CSV file, not {ext or 'a file without an extension'}")
    env = {**os.environ, "OMP_THREAD_LIMIT": "1", "PYTHONUNBUFFERED": "1"}
    running, start = {}, time.time()
    for name in SCRIPTS:  # start all; nothing waits for another
        if ext != ".pdf" and name in PDF_ONLY:
            print(f"{name}: skipped (PDF only)")
            continue
        folder = (a.output / name).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        source = folder / ("input_" + a.file.name)  # private copy, never overwritten by an output
        shutil.copy(a.file, source)
        cmd = [sys.executable, str(HERE / f"{name}.py"), str(source)]
        cmd += ["--once"] if name == "truescan" else ["-o", str(folder / f"{name}.xlsx")]
        log = open(folder / "log.txt", "w")
        running[name] = (subprocess.Popen(cmd, cwd=folder, env=env, stdout=log,
                                          stderr=subprocess.STDOUT), log)
    failed = 0
    while running:  # report each one the moment it finishes
        for name, (proc, log) in list(running.items()):
            if proc.poll() is None:
                continue
            log.close()
            failed += proc.returncode != 0
            state = "done" if proc.returncode == 0 else f"FAILED (see {name}/log.txt)"
            print(f"{name}: {state} after {time.time() - start:.1f}s", flush=True)
            del running[name]
        time.sleep(0.2)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
