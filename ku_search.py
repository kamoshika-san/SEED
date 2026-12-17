"""SEED alpha2. Local, opt-in disclosure of frozen knowledge units."""
import argparse
import json
from pathlib import Path
from contextlib import closing
from knowledge import Knowledge
from type_scope import checked_signature


def search(ku, signature, *, scope=None, dependencies=(), ref=None,
           level=1, limit=10, include_review=False):
    checked_signature(signature)
    if type(level) is not int or level not in range(5):
        raise ValueError("level must be 0..4")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be 1..100")
    if scope is not None and (not isinstance(scope, str) or not scope.strip()):
        raise ValueError("invalid scope")
    if not isinstance(dependencies, (list, tuple)) or not all(
            isinstance(d, str) and d.startswith("sha256:") for d in dependencies):
        raise ValueError("expected dependency IDs")
    if not level:
        return []
    refs = [ref] if ref is not None else (
        f"{name}@{v}" for name, v in ku.db.execute(
            "SELECT name, MAX(v) FROM ku_versions GROUP BY name ORDER BY name"))
    results = []
    for candidate in refs:
        info, graph = ku._read(candidate)
        unit = info["unit"]
        if unit["implementation"]["signature"] != signature:
            continue
        if scope is not None and scope != unit["scope"]:
            continue
        if not set(dependencies).issubset(unit["dependencies"].values()):
            continue
        ku._summary(info)
        if info["status"] != "tested" and not include_review:
            continue
        row = {k: info[k] for k in ("id", "ref", "status")}
        row["signature"] = signature
        if level >= 2:
            row.update({k: unit[k] for k in ("meaning", "scope", "contract", "dependencies") if k in unit})
        if level >= 3:
            row.update(graph=graph, tests=unit["tests"], implementation=unit["implementation"])
        if level >= 4:
            row.update(provenance=unit["provenance"], stats=info["stats"],
                       evidence=ku.evidence(info["id"]))
        results.append(row)
        if len(results) == limit:
            break
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("signature", type=json.loads)
    parser.add_argument("--scope")
    parser.add_argument("--dep", dest="dependencies", action="append", default=[])
    parser.add_argument("--ref")
    parser.add_argument("--level", type=int, default=1)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--include-review", action="store_true")
    args = vars(parser.parse_args())
    path = args.pop("db")
    if not path.is_file():
        parser.error("expected existing database")
    try:
        with closing(Knowledge(path)) as ku:
            print(json.dumps(search(ku, **args), ensure_ascii=False))
    except (KeyError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
