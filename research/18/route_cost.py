"""Run python research/18/route_cost.py (tiktoken 0.14.0).

過去データの再集計。実モデルの新規実行、料金・実使用量の計測はない。

simulated は need の日本語24件。初回の取得判断には依頼文の固定ルールと
該当メモの長さだけを使う。learn は固定ルールの真偽ごとに旧仕様が必要
だった割合を推定し、先に渡す費用と後から取得する期待費用を比較する。
初見は固定ルール。各6件の終了後、全件の作成者ラベルが判明する仮定。
実装成功率は学習していない。先送りで不足した場合は必ず気づき1回で
取得できると仮定。共通の初回依頼と最終回答は除外し、メモと再試行の
追加本文だけを数える。delta は差分、resend は依頼・不足応答も再送。
元順序の delta / resend は常時544/544、先送り450/808、固定341/399、
learn 341/462。4組の24順序で vs_fixed は学習が安い・高い順序数。
blind は不足を一切検出できない場合。未解消件数を残し、成功扱いしない。

recorded は routing の独立した旧AI回答を再採点。英語2組各3問。
explicit は依頼に単語 old があれば組全体に既存メモを先に付ける。
既存の条件別の回答を組単位で選んだ事後分析。全問合格で433本文、
常時提示504本文。明示的な依頼に限定され、未知の依頼への保証はない。
両集計の本文は範囲が違うため合算しない。
"""
from collections import Counter
from itertools import permutations
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "need"), str(HERE / "routing")]
from measure import ENC, study
from policies import fixed
from replay import measure as replay
from study import TEXT


class Router:
    """Choose whether to attach a local note before the first attempt.

    Estimate the probability of missing necessary context within each fixed
    rule bucket. Feedback is a post-batch audit, including for fetched notes.
    A uniform Beta prior avoids interpreting zero observations as certainty.
    """
    def __init__(self):
        self.seen = Counter()
        self.required = Counter()

    def fetch(self, signal, note, retry):
        if note <= 0 or retry < 0:
            raise ValueError("invalid body costs")
        if not self.seen[signal]:
            return signal
        # Compare note cost to P(need) * (note + retry overhead).
        return note * (self.seen[signal]+2) <= (self.required[signal]+1)*(note+retry)

    def audit(self, signal, needed):
        self.seen[signal] += 1
        self.required[signal] += int(needed)


def size(text):
    return len(ENC.encode(text))


def costs(data, rows, policy, order, resend, detect=True):
    router = Router()
    counts = Counter()
    for batch in order:
        feedback = []
        for i in range(6*batch, 6*batch+6):
            request = data[i][2]
            signal = fixed(request)
            note = rows[i]["tokens"]
            # Synthetic missing-context response followed by a retry.
            notice = size("旧仕様が必要です。")
            retry = notice + size("旧仕様を参照して続行。")
            if resend:
                retry += size(request) + notice
            if policy == "learn":
                fetch = router.fetch(signal, note, retry)
            else:
                fetch = {"always": True, "skip": False, "fixed": signal}[policy]
            needed = bool(rows[i]["label"])
            feedback.append((signal, needed))
            counts["first"] += int(fetch)
            counts["unneeded"] += int(fetch and not needed)
            counts["miss"] += int(not fetch and needed)
            late = not fetch and needed and detect
            counts["unresolved"] += int(not fetch and needed and not detect)
            counts["notes"] += note if fetch or late else 0
            counts["retry"] += retry if late else 0
        for signal, needed in feedback:
            router.audit(signal, needed)
    counts["body"] = counts["notes"] + counts["retry"]
    return dict(counts)


def simulated():
    data, rows = study()
    result = {}
    for resend in (False, True):
        table = {p: costs(data, rows, p, range(4), resend)
                 for p in ("always", "skip", "fixed", "learn")}
        runs = [costs(data, rows, "learn", order, resend)
                for order in permutations(range(4))]
        table["learn_range"] = [min(r["body"] for r in runs), max(r["body"] for r in runs)]
        table["vs_fixed"] = [sum((r["body"]-table["fixed"]["body"])*sign > 0
                                 for r in runs) for sign in (-1, 1)]
        result["resend" if resend else "delta"] = table
    result["blind"] = {p: costs(data, rows, p, range(4), True, detect=False)
                       for p in ("always", "skip", "fixed", "learn")}
    return result


def recorded():
    # Select complete original transcripts. Never splice answers from separate calls.
    runs = replay()["runs"]
    result = {}
    for policy in ("skip", "always", "on_failure", "explicit"):
        total = Counter()
        for batch, request in TEXT.items():
            arm = {"skip": "A", "always": "B", "on_failure": "C",
                   "explicit": "B" if "old" in request.lower().split() else "A"}[policy]
            row = runs[batch+arm]
            total.update(passed=row["passed"], body=row["input"]+row["output"],
                         resent=row["resent"], calls=row["calls"])
        result[policy] = dict(total)
    return result


def checks():
    r = Router()
    assert not r.fetch(False, 10, 80) and r.fetch(True, 10, 0)
    r.audit(False, True)
    assert r.fetch(False, 10, 80) and not r.fetch(False, 100, 1)
    assert r.seen[True] == 0
    r.audit(True, False)
    assert not r.fetch(True, 10, 1)
    data, rows = study()
    assert costs(data, rows, "fixed", range(4), True, False)["unresolved"] == 2
    for mode in (True, False):
        all_notes = costs(data, rows, "always", range(4), mode)
        assert all_notes["body"] == 544 and all_notes["miss"] == 0
        assert costs(data, rows, "skip", range(4), mode)["miss"] == 12
        assert costs(data, rows, "fixed", range(4), mode)["miss"] == 2


if __name__ == "__main__":
    checks()
    print(json.dumps(dict(simulated=simulated(), recorded=recorded()), indent=2))
