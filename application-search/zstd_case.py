"""Replay Zstd on the frozen multi-codec ELF; measure code size and optional A/B/A."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
INPUT = HERE / "workload/codecs"
FUNCTIONS = ("ZSTD_updateDUBT.isra.0", "ZSTD_DUBT_findBestMatch")


def invoke(cmd, data=b""):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE,
                          check=True, timeout=150).stdout


def sizes(path, functions=FUNCTIONS):
    sections = invoke(["size", "-A", path]).decode().splitlines()
    text = next(int(line.split()[1]) for line in sections if line.startswith(".text "))
    symbols = {}
    for line in invoke(["nm", "-S", path]).decode().splitlines():
        fields = line.split()
        if len(fields) == 4 and fields[3] in functions:
            symbols[fields[3]] = {"address": fields[0], "bytes": int(fields[1], 16)}
    if set(symbols) != set(functions):
        raise ValueError("Missing measured symbol")
    return {"elf": path.stat().st_size, "text": text, "symbols": symbols,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def summarize(rows):
    def stats(key, v):
        ratios = sorted(row["off"][key] / row[v][key] for row in rows)
        result = [statistics.median(ratios), sum(x > 1 for x in ratios)]
        if len(rows) == 24:
            result += [ratios[6], ratios[17]]
        return result
    return {key: {v: stats(key, v) for v in ("on", "aa")} for key in rows[0]["off"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scope", choices=["all", "focus"], default="focus")
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)) if os.getenv("ZEXT_IMAGE") else 2)
    parser.add_argument("--rounds", type=int, choices=[0, 6, 24], default=0)
    args = parser.parse_args()
    if os.getenv("ZEXT_IMAGE") and args.rounds:
        parser.error("Use the native host for perf counters; this image checks output and sizes.")
    if args.cpu not in os.sched_getaffinity(0):
        parser.error("Select an available logical CPU")
    os.sched_setaffinity(0, {args.cpu})
    bolt, original, corpus = ROOT / "bin/llvm-bolt", INPUT / "original", INPUT / "iso_3166-2.json"
    hashes = json.loads((ROOT / "MANIFEST.json").read_text())["files"]
    for path in (bolt, original, corpus):
        if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[str(path.relative_to(ROOT))]:
            raise ValueError(f"Input changed: {path}")
    out = Path(tempfile.mkdtemp(prefix="zstd-", dir=os.getenv("ZEXT_OUT", HERE / "results")))
    print(out, flush=True)
    data = corpus.read_bytes()
    workload = ["0", "13", "10"]
    expected = invoke([original, *workload], data)
    if invoke(["zstd", "-dc"], expected) != data:
        raise ValueError("Round trip failed")
    report = {"scope": args.scope, "cpu": args.cpu, "rounds": args.rounds,
              "compressed_sha256": hashlib.sha256(expected).hexdigest()}
    for v in ("off", "on"):
        cmd = [bolt, original, "--relocs", "--no-threads", "--indirect-call-promotion=none"]
        if args.scope == "focus":
            cmd.append("--funcs=" + ",".join(f + ".*" for f in FUNCTIONS))
        cmd += ["--eliminate-redundant-zext=" + str(int(v == "on")), "-o", out / v]
        log = out / (v + ".log")
        with log.open("wb") as stream:
            subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, check=True)
        count = 7 if args.scope == "focus" else 72
        if v == "on" and f"removed {count} proven" not in log.read_text():
            raise ValueError("Unexpected removal count")
        if invoke([out / v, *workload], data) != expected:
            raise ValueError("Compressed bytes differ")
        report[v] = sizes(out / v)
    print("OFF/ON bytes:", {k: [report[v][k] for v in ("off", "on")] for k in ("text", "elf")})
    report["removed"] = count
    report["round_trip_and_output_match"] = True
    saved = {k: report["off"][k] - report["on"][k] for k in ("text", "elf")}
    saved["functions"] = sum(report["off"]["symbols"][f]["bytes"] -
                             report["on"]["symbols"][f]["bytes"] for f in FUNCTIONS)
    report["saved_bytes"] = saved
    print("PASS: round trip and byte equality; removed", count, "moves; saved bytes:", saved)
    orders = list(itertools.permutations(["off", "on", "aa"])) * (args.rounds // 6)
    random.Random(861 + args.cpu).shuffle(orders)
    rows = []
    for i, order in enumerate(orders):
        row = {}
        for v in order:
            log = out / f"{i}-{v}.perf"
            cmd = ["perf", "stat", "-x,", "-e", "instructions:u,cycles:u", "-o", log,
                   out / ("on" if v == "on" else "off"), *workload]
            start = time.perf_counter()
            result = invoke(cmd, data)
            elapsed = time.perf_counter() - start
            if result != expected:
                raise ValueError("Output mismatch during timing")
            counts = {line.split(",")[2]: int(line.split(",")[0])
                      for line in log.read_text().splitlines() if ":u," in line}
            row[v] = dict(seconds=elapsed, instructions=counts["instructions:u"], cycles=counts["cycles:u"])
        rows.append(row)
    if rows:
        report.update(rows=rows, ratios=summarize(rows))
        print(report["ratios"])
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
