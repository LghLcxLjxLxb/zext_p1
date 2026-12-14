"""Rebuild the BOLT pair and check every timed output against Python."""
import argparse
from collections import Counter
import hashlib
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
W = HERE / "workload"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reference(case, data):
    if case == "checksum":
        raw = data.rsplit(b"var input=new Uint8Array(", 1)[1].split(b");", 1)[0]
        blob = bytes(json.loads(raw))
        if blob != (HERE / "licenses/GPL-3").read_bytes():
            raise ValueError("Unexpected checksum input")
        answer = ",".join(map(str, hashlib.sha1(blob).digest()))
    else:
        rows = json.loads(data.rsplit(b";var rows=", 1)[1].split(b";\n", 1)[0])
        counts = Counter(row["type"] for row in rows)
        answer = json.dumps(sorted(counts.items()), separators=(",", ":"))
    return (answer + "\n").encode()


def make_pad(out):
    # File offsets apply only to the archived OFF image, including its ELF layout.
    off = out / "off"
    def code_hash(path):
        return hashlib.sha256(path.read_bytes()[0x400000:0x41e4eb]).hexdigest()

    if code_hash(off) != "43f1bacae354500f43ba8e4c2339216aed262fe3f2d25cfec20390f4ba254ecd":
        raise ValueError("OFF differs from recorded image. Refusing fixed offsets.")
    buf = bytearray(off.read_bytes())
    for pc, opcode in [(0x80079e, "89c9"), (0x803dd7, "89c9"), (0x815f80, "89c0")]:
        i = 0x400000 + pc - 0x800000
        if buf[i:i+2] != bytes.fromhex(opcode):
            raise ValueError(hex(pc))
        buf[i:i+2] = bytes.fromhex("6690")
    pad = out / "pad"
    pad.write_bytes(buf)
    if code_hash(pad) != "c9b0ed67f9a51c4f8930ea6edc39d010436fe75fe4b1dc8a05cc471468efec33":
        raise ValueError("Unexpected PAD image")
    pad.chmod(0o755)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", choices=["checksum", "iso", "pad"], default="checksum")
    parser.add_argument("--cpu", type=int, default=2)
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--repeat", type=int)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    args = parser.parse_args()
    if args.cpu not in os.sched_getaffinity(0) or args.rounds < 2 or args.rounds % 2:
        parser.error("Choose an available CPU and a positive even number of rounds")
    repeat = args.repeat if args.repeat is not None else (80 if args.case == "iso" else 12)
    if not 1 <= repeat <= 1000:
        parser.error("--repeat must be in [1,1000]")
    os.sched_setaffinity(0, {args.cpu})
    args.out.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix=args.case + "-", dir=args.out)).resolve()
    print(out, flush=True)
    case = "iso" if args.case == "iso" else "checksum"
    js = W / (case + ".js")
    bolt = ROOT / "bin/llvm-bolt"
    original = W / "original"
    profile = W / "train.fdata"
    files = json.loads((ROOT / "MANIFEST.json").read_text())["files"]
    for file in [bolt, original, profile, js]:
        if digest(file) != files[str(file.relative_to(ROOT))]:
            raise ValueError("Input hash mismatch: " + str(file))
    data = js.read_bytes()
    expected = reference(case, data) * repeat
    for name in ["off", "on"]:
        cmd = [bolt, original, "--relocs", "--no-threads", "--indirect-call-promotion=none",
               "--eliminate-redundant-zext=" + str(int(name == "on")),
               "--data=" + str(profile), "-o", out / name]
        with (out / (name + ".log")).open("wb") as log:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True)
    if "redundant-zext: removed 3 proven" not in (out / "on.log").read_text():
        raise ValueError("Expected three removals")
    other = "pad" if args.case == "pad" else "on"
    if other == "pad":
        make_pad(out)

    def timed(path):
        start = time.perf_counter()
        output = subprocess.check_output([path, str(repeat)], input=data, timeout=300)
        elapsed = time.perf_counter() - start
        if output != expected:
            raise ValueError("Output mismatch: " + str(path))
        return elapsed

    timed(original)
    timed(out / "off")
    timed(out / other)
    orders = [["off", other], [other, "off"]] * (args.rounds // 2)
    random.Random(574).shuffle(orders)
    pairs = []
    for order in orders:
        times = {v: timed(out / v) for v in order}
        pairs.append(dict(order=order, **times, ratio=times["off"] / times[other]))
    ratios = [r["ratio"] for r in pairs]
    result = dict(case=args.case, cpu=args.cpu, repeat=repeat, rounds=args.rounds,
                  comparison="off/" + other, median=statistics.median(ratios),
                  wins=sum(r > 1 for r in ratios), output_sha256=hashlib.sha256(expected).hexdigest(),
                  images={v: digest(out / v) for v in {"off", "on", other}}, pairs=pairs)
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result["comparison"], result["median"], "wins", result["wins"], "/", args.rounds)


if __name__ == "__main__":
    main()
