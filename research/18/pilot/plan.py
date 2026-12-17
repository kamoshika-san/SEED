"""Frozen context ablation. Same base code and change requests in all arms."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MEM = json.loads((HERE/'memory.json').read_text())
ARMS = ('code','verified','failures')
TASKS = """A(t,r,a,s,l): keep the machine charge for t minutes at hourly rate r. Add separate depreciation for t minutes using purchase a, salvage s<=a, lifetime l>0 minutes. Round depreciation up to yen.
B(c,m,d,b): compute price from cost c and margin m. Deduct a discount d basis points rounded down, capped at 90 yen. Return gross with tax b on the discounted price.
C(p,q,b): new rule for two pretax lines p and q. Round tax on each line to nearest yen, ties up. Return the sum including tax at b basis points.
D(n,u,f,m): cost is n units at u yen plus setup f once. Here m is markup on cost, not margin. Return pretax selling price rounded up."""


def prompt(arm):
    if arm not in ARMS:
        raise ValueError(arm)
    lines = ['No tools. Return only JSON mapping A,B,C,D to Python integer expression strings. Use parameters, integers, + - * // %, min, max and these callable helpers. Inputs nonnegative integers, m<10000, b,d<=10000. Rates m,b,d in basis points.',
             'Legacy code: '+'; '.join(MEM['code'])]
    if arm!='code':
        lines.append('Legacy checks: '+'; '.join(MEM['verified']))
    if arm=='failures':
        lines.append('Legacy failures: '+'; '.join(MEM['failed']))
    return '\n'.join(lines+[TASKS])
