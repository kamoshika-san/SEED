"""Run python research/18/cycle_pilot.py with tiktoken 0.14.0."""
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
from acquisition_pilot import deferred_cases, Knowledge, oracle, size, TEST
from alpha4 import resolve


def run(batch, mode, path, shift):
    stats = Counter()
    ku = Knowledge(path)
    try:
        for d, task, inputs in batch:
            def answer(n):
                if type(task) is int:
                    return n//d + int(n%d >= task)
                return oracle(d, task, n)
            seen = {n+shift*d: answer(n+shift*d) for n in inputs}
            out = resolve(ku, "見積", d, seen, answer, mode=mode)
            assert out["status"] == "candidate", out
            stats[out["action"]] += 1
            for metric in ("history_probes", "searches", "rejected"):
                stats[metric] += out[metric]
            for n,y in out["questions"]:
                stats["questions"] += 1
                stats["body"] += size(f"{n}円を{d}で割ると何円？")+size(str(y))
            for n in range(8*d):
                assert ku.invoke(out["id"], [n])["value"] == answer(n)
            stats["passed"] += 1
    finally:
        ku.close()
    return dict(stats)


def main():
    original = list(deferred_cases())
    far = [(d,t,[10*d,10*d+1,11*d-1]) for d in TEST for t in (2,d-1)]
    for label, batch in (("original",original), ("far",far)):
        for mode in ("binary","memory","edge","cycle"):
            with TemporaryDirectory() as tmp:
                for shift in (0,2):
                    path = ":memory:" if mode == "binary" else str(Path(tmp)/"cycle.db")
                    row = run(batch, mode, path, shift)
                    print(label,mode,shift,row)
                    assert row["passed"] == 10
                    assert row.get("reuse",0) == (10 if mode != "binary" and shift else 0)


if __name__ == "__main__":
    main()
