"""Check that all data files of a kind share one shape.

Every I-joist file (sizer/data/*/*joists.yml) and every specified-strength file
(sizer/data/*/*strengths.yml) must have identical key paths: in the file wrapper, in the
source block, and in every record (including every item of list values such as
reactions). Unknown values are null leaves, never missing keys.

Usage:
    python tools/check_shapes.py
"""

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

KINDS = {"I-joist": ("*joists.yml", "joists"), "specified strength": ("*strengths.yml", "grades")}


def shape(obj):
    """Structural signature: dict keys and nesting; leaves (incl. null) collapse to 'leaf'."""
    if isinstance(obj, dict):
        return {k: shape(v) for k, v in obj.items()}
    if isinstance(obj, list):
        item_shapes = {json.dumps(shape(i), sort_keys=True) for i in obj}
        if len(item_shapes) > 1:
            raise ValueError(f"list items differ in shape: {sorted(item_shapes)}")
        # A list of scalars is a leaf (e.g. widths_in); a list of objects keeps its item shape
        return ["list", json.loads(item_shapes.pop()) if item_shapes else None]
    return "leaf"


def merge_list_shapes(a, b):
    """Shapes equal, allowing an empty list (item shape None) to match any list."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(merge_list_shapes(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        if a[1] is None or b[1] is None:
            return True
        return merge_list_shapes(a[1], b[1])
    if a == "leaf" and isinstance(b, list) and b[1] in (None, "leaf"):
        return True  # null vs list-of-scalars leaf
    if b == "leaf" and isinstance(a, list) and a[1] in (None, "leaf"):
        return True
    return a == b


def diff_paths(a, b, prefix=""):
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{prefix}{k}" for k in a.keys() ^ b.keys()]
        for k in a.keys() & b.keys():
            out += diff_paths(a[k], b[k], f"{prefix}{k}.")
        return out
    if isinstance(a, list) and isinstance(b, list) and a[1] is not None and b[1] is not None:
        return diff_paths(a[1], b[1], f"{prefix}[].")
    return [] if merge_list_shapes(a, b) else [prefix.rstrip(".")]


def main() -> int:
    failures = 0
    for kind, (pattern, list_key) in KINDS.items():
        files = sorted((ROOT / "sizer" / "data").glob(f"*/{pattern}"))
        ref, ref_name = None, None
        n_records = 0
        for f in files:
            data = yaml.safe_load(f.read_text(encoding="utf-8"))
            records = data[list_key]
            n_records += len(records)
            wrapper = {k: v for k, v in data.items() if k != list_key}
            sigs = [("wrapper", shape(wrapper))] + [(f"{list_key}[{i}]", shape(r)) for i, r in enumerate(records)]
            if ref is None:
                ref, ref_name = {"wrapper": sigs[0][1], "record": sigs[1][1]}, f.relative_to(ROOT)
            for where, sig in sigs:
                target = ref["wrapper"] if where == "wrapper" else ref["record"]
                if not merge_list_shapes(sig, target):
                    failures += 1
                    print(f"FAIL {f.relative_to(ROOT)} {where}: differs from {ref_name} at {diff_paths(sig, target)}")
                elif where != "wrapper" and isinstance(target, dict):
                    # adopt a fuller shape (e.g. a non-empty reactions list) as the reference
                    for k, v in sig.items():
                        if isinstance(v, list) and v[1] is not None and target[k][1] is None:
                            target[k] = v
        print(f"{kind}: {len(files)} files, {n_records} records checked")
    if failures:
        print(f"{failures} shape mismatch(es)")
        return 1
    print("all shapes consistent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
