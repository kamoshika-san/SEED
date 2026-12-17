"""Calculate a laser-work estimate using SEED; no network, storage or sending."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from library import link, snapshot
from seed import build, run

FIELDS = dict(quantity=(0, 10**7), units_per_pack=(1, 10**7), pack_yen=(0, 10**8),
              machine_minutes=(0, 10**6), machine_hour_yen=(0, 10**8),
              hand_minutes=(0, 10**6), hand_hour_yen=(0, 10**8), overhead_yen=(0, 10**8),
              margin_bps=(0, 9999), tax_bps=(0, 10000))
OUTPUT = ('packs', 'materials_yen', 'machine_yen', 'labor_yen', 'cost_yen',
          'subtotal_yen', 'tax_yen', 'quote_yen')


def graph():
    functions = build((ROOT/'materials.seed').read_text(encoding='utf-8'))
    linked = {}
    for name in ('bags', 'cost'):
        linked.update(link(snapshot(functions, name), name))
    return build(Path(__file__).with_suffix('.seed').read_text(encoding='utf-8'), linked)


def estimate(payload, program=None):
    if not isinstance(payload, dict) or payload.keys() != FIELDS.keys():
        raise ValueError('all and only documented fields are required')
    for field, (low, high) in FIELDS.items():
        val = payload[field]
        if type(val) is not int or not low <= val <= high:
            raise ValueError(f'{field}: integer {low}..{high} required')
    result = run(program if program is not None else graph(), 'estimate',
                 [payload[field] for field in FIELDS])
    if not result['ok']:
        return result
    return dict(ok=True, estimate=dict(zip(OUTPUT, result['value'], strict=True)))


def main():
    if len(sys.argv) != 2:
        result = dict(ok=False, detail='usage: quote.py INPUT.json')
    else:
        try:
            with Path(sys.argv[1]).open('rb') as file:
                text = file.read(16385)
            if len(text) > 16384:
                raise ValueError('quote input exceeds 16 KiB')
            result = estimate(json.loads(text))
        except (OSError, ValueError, RecursionError) as error:
            result = dict(ok=False, detail=str(error))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['ok'] else 2


if __name__ == '__main__':
    sys.exit(main())
