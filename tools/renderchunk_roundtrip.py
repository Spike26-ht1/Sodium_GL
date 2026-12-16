#!/usr/bin/env python3
"""Lossless material round-trip check; not a shader source compiler."""
import argparse
import hashlib
import json
import pathlib
import subprocess
import tempfile

EXPECTED = "6c4a79fb4dab2c39c69464c3524bd45929ec8fa836482a3d4171086db59396c3"

def digest(data):
    return hashlib.sha256(data).hexdigest()

def run(*args):
    subprocess.run(["lazurite", *map(str, args)], check=True)

def inventory(root):
    result = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        data = path.read_bytes()
        if path.suffix == ".json":
            data = json.dumps(json.loads(data), sort_keys=True, separators=(",", ":")).encode()
        result[path.relative_to(root).as_posix()] = digest(data)
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("material", type=pathlib.Path)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    original = args.material.resolve()
    if original.name != "RenderChunk.material.bin":
        raise SystemExit("Expected RenderChunk.material.bin")
    data = original.read_bytes()
    if digest(data) != EXPECTED:
        raise SystemExit("Reference hash mismatch; audit the new Minecraft version before updating EXPECTED.")
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        first, packed, second = [root / x for x in ("first", "packed", "second")]
        for path in (first, packed, second):
            path.mkdir()
        run("info", original)
        run("unpack", original, "-o", first)
        run("pack", first / "RenderChunk", "-o", packed)
        rebuilt = packed / original.name
        run("unpack", rebuilt, "-o", second)
        a, b = inventory(first), inventory(second)
        if not a or not b:
            raise SystemExit("Empty unpack result")
        changed = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        report = {
            "target_game_version": "26.70 (provenance not independently verified)",
            "original_sha256": digest(data),
            "rebuilt_sha256": digest(rebuilt.read_bytes()),
            "byte_identical": data == rebuilt.read_bytes(),
            "unpacked_files": len(a),
            "changed_files": changed,
            "structural_roundtrip_passed": not changed,
            "source_recompiled": False,
            "runtime_tested": False,
        }
        (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
        if changed:
            raise SystemExit("Round-trip differs; do not use as baseline.")
        # Keep the rebuilt binary local only; CI uploads only report.json.
        (args.output / original.name).write_bytes(rebuilt.read_bytes())

if __name__ == "__main__":
    main()
