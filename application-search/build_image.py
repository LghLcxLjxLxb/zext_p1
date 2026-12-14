"""Build a single-layer Docker/OCI archive on Ubuntu 24.04 amd64, without a daemon."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TAG = "bolt-zext-zstd:93c2450"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(root):
    def copy(src, dest):
        dst = root / dest.lstrip("/")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        dst.chmod(0o755 if os.access(src, os.X_OK) else 0o644)

    for name in ("results", "tmp"):
        (root / name).mkdir()
        (root / name).chmod(0o1777)
    paths = ["bin/llvm-bolt", "application-search/zstd_case.py",
             "application-search/workload/codecs/original",
             "application-search/workload/codecs/iso_3166-2.json"]
    hashes = {}
    for name in paths:
        copy(ROOT / name, "opt/zext/" + name)
        hashes[name] = digest(ROOT / name)
    (root / "opt/zext/MANIFEST.json").write_text(json.dumps({"files": hashes}))
    # Only system Python, never user site packages or host configuration.
    modules = subprocess.check_output(["/usr/bin/python3.12", "-I", "-S", "-B", "-c",
        "import argparse,hashlib,itertools,json,os,pathlib,random,statistics,subprocess,"
        "tempfile,time,sys,locale,shutil,gettext,encodings.ascii,encodings.latin_1,"
        "encodings.utf_8,encodings.utf_8_sig,struct,traceback,textwrap,signal,fcntl;"
        "print('\\n'.join(str(getattr(m,'__file__','')) for m in sys.modules.values()))"],
        text=True).splitlines()
    binaries = [ROOT / paths[0], ROOT / paths[2]]
    for name in sorted(set(modules)):
        if name.startswith("/usr/lib/python3.12/"):
            copy(name, name)
            if name.endswith(".so"):
                binaries.append(Path(name))
    for name in ["python3.12", "size", "nm", "zstd"]:
        exe = Path("/usr/bin") / name
        copy(exe, "/usr/bin/" + ("python3" if name == "python3.12" else name))
        binaries.append(exe)
    for exe in binaries:
        deps = subprocess.check_output(["ldd", exe], text=True)
        if "not found" in deps:
            raise RuntimeError(deps)
        for lib in re.findall(r"(/\S+) \(0x", deps):
            copy(lib, lib)
    for lic in (HERE / "licenses").iterdir():
        if lic.name not in ("uuid.md", "libjs-underscore"):
            copy(lic, "usr/share/doc/zext/" + lic.name)
    copy(ROOT / "synthetic/results/records/LICENSE-LLVM.txt", "usr/share/doc/zext/LLVM")
    for pkg in ("python3.12", "libc6", "binutils", "libstdc++6", "libgcc-s1",
                "libssl3t64", "libbz2-1.0", "libexpat1", "liblz4-1", "zstd"):
        lic = Path("/usr/share/doc") / pkg / "copyright"
        if lic.exists():
            copy(lic, "usr/share/doc/zext/" + pkg)


def archive(root, folder):
    blobs = folder / "blobs/sha256"
    blobs.mkdir(parents=True)

    def add(path, media):
        h = digest(path)
        path.rename(blobs / h)
        return dict(mediaType="application/vnd.oci.image." + media,
                    digest="sha256:" + h, size=(blobs / h).stat().st_size)

    def obj(data, media):
        path = folder / "temp.json"
        path.write_text(json.dumps(data, sort_keys=True))
        return add(path, media)

    def normalize(info):
        info.uid = info.gid = info.mtime = 0
        info.uname = info.gname = ""
        info.pax_headers = {}
        return info

    with tarfile.open(folder / "layer.tar", "w") as tar:
        for p in sorted(root.rglob("*")):
            tar.add(p, str(p.relative_to(root)), recursive=False, filter=normalize)
    layer = add(folder / "layer.tar", "layer.v1.tar")
    config = obj(dict(architecture="amd64", os="linux",
        rootfs=dict(type="layers", diff_ids=[layer["digest"]]),
        history=[dict(created_by="Zstd workload and BOLT runtime")],
        config=dict(Env=["PATH=/usr/bin:/bin", "LC_ALL=C", "ZEXT_IMAGE=1", "ZEXT_OUT=/results"],
                    WorkingDir="/opt/zext", Entrypoint=["/usr/bin/python3", "-I", "-S", "-B",
                    "/opt/zext/application-search/zstd_case.py"])), "config.v1+json")
    manifest = obj(dict(schemaVersion=2, mediaType="application/vnd.oci.image.manifest.v1+json",
                        config=config, layers=[layer]), "manifest.v1+json")
    manifest["annotations"] = {"org.opencontainers.image.ref.name": TAG,
                               "io.containerd.image.name": "docker.io/library/" + TAG}
    (folder / "index.json").write_text(json.dumps(dict(schemaVersion=2, manifests=[manifest])))
    (folder / "oci-layout").write_text('{"imageLayoutVersion":"1.0.0"}')
    def blob(x):
        return x["digest"].replace("sha256:", "blobs/sha256/")
    (folder / "manifest.json").write_text(json.dumps([dict(Config=blob(config), RepoTags=[TAG],
                                                          Layers=[blob(layer)])]))
    dest = HERE / "bolt-zext-zstd-image.tar.gz"
    with tarfile.open(dest, "w:gz", compresslevel=5) as tar:
        for p in sorted(folder.iterdir()):
            tar.add(p, p.name, filter=normalize)
    print(dest, config["digest"], digest(dest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rootfs", type=Path, help="Create a fresh Docker build context only")
    args = parser.parse_args()
    if args.rootfs:
        args.rootfs.mkdir()
        prepare(args.rootfs)
    else:
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            root = Path(temp) / "root"
            root.mkdir()
            prepare(root)
            archive(root, Path(temp) / "image")
