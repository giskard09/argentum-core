import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
# Many sets have a verify.py: load this one by path, under its own name.
_spec = importlib.util.spec_from_file_location("criteria_commitment_verify", HERE / "verify.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
evaluate = _module.evaluate

VECTORS = {v["id"]: v for v in json.loads((HERE / "vectors.json").read_text())["vectors"]}
JUNK = [None, True, 0, -1, 2**60, "", "x", [], {}, [None], {"op": "x"}, 1.5]


def paths(node, prefix=()):
    items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
    for k, v in items:
        yield prefix + (k,)
        yield from paths(v, prefix + (k,))


def altered(base):
    """Every field of every input, replaced by junk, removed, or given an extra sibling."""
    for p in list(paths(base)):
        for change in [*JUNK, "DELETE", "EXTRA"]:
            case = copy.deepcopy(base)
            parent = case
            for k in p[:-1]:
                parent = parent[k]
            if change == "EXTRA" and len(p) == 1:
                continue  # a sibling of an argument is not an input
            if change == "DELETE":
                del parent[p[-1]]
            elif change == "EXTRA":
                if not isinstance(parent, dict):
                    continue
                parent["extra"] = 1
            elif parent[p[-1]] == change and type(parent[p[-1]]) is type(change):
                continue
            else:
                parent[p[-1]] = change
            yield p, change, case


def test_vectors_match():
    assert subprocess.run([sys.executable, str(HERE / "verify.py")]).returncode == 0


def test_vectors_are_what_the_generator_writes():
    before = (HERE / "vectors.json").read_bytes()
    subprocess.run([sys.executable, str(HERE / "generate.py")], check=True)
    assert (HERE / "vectors.json").read_bytes() == before


def test_no_altered_input_keeps_the_full_result():
    v = VECTORS["control-meets"]
    base = {k: v[k] for k in ("bundle", "pinned_ref", "anchors")}
    good = evaluate(**base)
    assert good["order"] == "ESTABLISHED" and good["checks"] == "BOUND" and good["pinned"]
    survivors, n = [], 0
    for path, change, case in altered(base):
        got = evaluate(case.get("bundle"), case.get("pinned_ref"), case.get("anchors"))
        n += 1
        if got != good:
            continue
        # Legitimate: another integer anchor time that keeps the order, or an unrelated anchor entry.
        if path[0] == "anchors" and len(path) == 2 and (type(change) is int or change == "EXTRA"):
            continue
        survivors.append((path, change))
    assert n > 200
    assert not survivors, survivors


def test_empty_corpus_fails(tmp_path):
    empty = tmp_path / "v.json"
    empty.write_text(json.dumps({"vectors": []}))
    assert subprocess.run([sys.executable, str(HERE / "verify.py"), str(empty)]).returncode == 1
