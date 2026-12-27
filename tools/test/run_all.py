"""Runs every Kosovnice test suite and writes a report.

    python tools/test/run_all.py              all suites (API, import, workflows, robustness, browser)
    python tools/test/run_all.py --quick      without the browser suites (no Playwright needed)
    python tools/test/run_all.py --only import,workflow
    python tools/test/run_all.py --list

Each suite starts its own server with an empty database in a temporary folder, so nothing touches real data.
Report: tools/test/results/RESULTS.md (+ results.json, and each suite's full output in results/<suite>.log).
Exit code 0 = every suite passed.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "results"
ORDER = ["api", "import", "workflow", "fuzz"]          # quick, no browser – first
EXTRA = [("api_nosignin", "api_test.py", ["--no-signin"])]
# break-it suites: slow (15–25 min) and meant to find bugs – run only with --abuse or --only abuse
ABUSE = ("abuse_api", "abuse_ui")
# the comprehensive harness (TESTING.md 2.2): other apps, tools, intended/newcomer use, screen layout – meant to find
# bugs, run with --deep (or --only …); layout alone takes 10–20 minutes
DEEP = ("contract", "journey", "tools", "layout")


def suites():
    found = []
    for p in sorted(HERE.glob("*_test.py")):
        name = p.stem[:-5]
        browser = "playwright" in p.read_text(encoding="utf-8", errors="replace")
        found.append((name, p.name, [], browser))
    for name, f, a in EXTRA:
        found.append((name, f, a, False))
    rank = {n: i for i, n in enumerate(ORDER)}
    return sorted(found, key=lambda s: (s[3], rank.get(s[0], 99), s[0]))


def version():
    try:
        sys.path.insert(0, str(ROOT))
        from kos import VERSION
        return VERSION
    except Exception:  # noqa
        return "?"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="skip the browser suites")
    ap.add_argument("--only", default="", help="comma-separated suite names (part of the name is enough)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--timeout", type=int, default=900, help="seconds per suite")
    ap.add_argument("--abuse", action="store_true", help="also the break-it suites (abuse_api, abuse_ui; slow)")
    ap.add_argument("--deep", action="store_true", help="also the comprehensive harness (contract, journey, tools, layout)")
    ap.add_argument("--all", action="store_true", help="everything: normal suites, --deep and --abuse")
    ap.add_argument("--out", default="", help="folder for the report (default tools/test/results)")
    a = ap.parse_args()
    global OUT
    if a.out:
        OUT = Path(a.out)
    todo = suites()
    if a.all:
        a.abuse = a.deep = True
    named = [w.strip() for w in a.only.split(",") if w.strip()]
    if not a.abuse and not any("abuse" in w for w in named):
        todo = [s for s in todo if s[0] not in ABUSE]
    if not a.deep and not any(w in d for w in named for d in DEEP):
        todo = [s for s in todo if s[0] not in DEEP]
    if a.abuse or a.deep or named:
        a.timeout = max(a.timeout, 2400)
    if a.quick:
        todo = [s for s in todo if not s[3]]
    if a.only:
        want = [w.strip() for w in a.only.split(",") if w.strip()]
        todo = [s for s in todo if any(w in s[0] for w in want)]
    if a.list:
        for n, f, args, br in todo:
            print(f"{n:16} {f} {' '.join(args)}{'   (browser)' if br else ''}")
        return 0
    if not todo:
        print("No suites match.")
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    results, t0 = [], time.time()
    print(f"Kosovnice {version()} – {len(todo)} suites\n")
    for n, f, args, br in todo:
        t = time.time()
        print(f"▶ {n:16}", end=" ", flush=True)
        try:
            p = subprocess.run([sys.executable, str(HERE / f), *args], cwd=str(ROOT), capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=a.timeout)
            out, code = p.stdout + ("\n" + p.stderr if p.stderr.strip() else ""), p.returncode
        except subprocess.TimeoutExpired as e:
            out, code = (e.stdout or "") if isinstance(e.stdout, str) else "", -9
            out += f"\nTIMEOUT after {a.timeout} s"
        dt = time.time() - t
        (OUT / f"{n}.log").write_text(out, encoding="utf-8")
        m = None
        for m in re.finditer(r"(\d+) passed(?:,\s*(\d+) failed)?", out):
            pass
        passed = int(m.group(1)) if m else 0
        failed = int(m.group(2) or 0) if m else 0
        if code != 0 and failed == 0:
            failed = 1      # crashed or timed out before its summary
        fails = [ln[5:].strip() for ln in out.splitlines() if ln.startswith("FAIL ")]
        if code != 0 and not fails:
            fails = [(out.strip().splitlines() or ["no output"])[-1][:300]]
        results.append({"suite": n, "file": f, "args": args, "browser": br, "passed": passed, "failed": failed,
                        "seconds": round(dt, 1), "exit": code, "failures": fails})
        print(f"{'OK  ' if code == 0 else 'FAIL'} {passed:4} passed {failed:3} failed  {dt:6.1f} s")
    total_p, total_f = sum(r["passed"] for r in results), sum(r["failed"] for r in results)
    bad = [r for r in results if r["exit"] != 0]
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    md = [f"# Kosovnice {version()} – test results", "", f"{stamp} · {len(results)} suites · **{total_p} passed, {total_f} failed** · "
          f"{time.time() - t0:.0f} s", "", "| Suite | Passed | Failed | Time | |", "|---|---:|---:|---:|---|"]
    for r in results:
        md.append(f"| {r['suite']}{' (browser)' if r['browser'] else ''} | {r['passed']} | {r['failed']} | {r['seconds']} s | {'✅' if r['exit'] == 0 else '❌'} |")
    if bad:
        md += ["", "## Failures", ""]
        for r in bad:
            md.append(f"### {r['suite']}  (full output: results/{r['suite']}.log)")
            md += [f"- {x}" for x in r["failures"][:40]] + [""]
    (OUT / "RESULTS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (OUT / "results.json").write_text(json.dumps({"version": version(), "time": stamp, "passed": total_p, "failed": total_f,
                                                  "suites": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{total_p} passed, {total_f} failed in {len(results)} suites – report: {OUT / 'RESULTS.md'}")
    for r in bad:
        print(f"  ❌ {r['suite']}: " + "; ".join(r["failures"][:3]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
