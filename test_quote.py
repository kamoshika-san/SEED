from fractions import Fraction
from importlib.util import module_from_spec, spec_from_file_location
import json
from math import ceil, floor
from pathlib import Path
import random
import subprocess
import sys
import unittest

APP = Path(__file__).resolve().parent/'examples'/'quote'
spec = spec_from_file_location('seed_quote', APP/'quote.py')
quote = module_from_spec(spec)
spec.loader.exec_module(quote)
EXAMPLE = json.loads((APP/'sample.json').read_text())


class QuoteTests(unittest.TestCase):
    def test_app_entry_point(self):
        out = json.loads(subprocess.check_output([sys.executable, str(APP/'quote.py'),
                                                  str(APP/'sample.json')]))
        self.assertEqual(out['estimate']['quote_yen'], 4033)
        self.assertEqual(out['estimate']['cost_yen'], 2750)

    def test_differential(self):
        rng = random.Random(1226)
        program = quote.graph()
        for i in range(512):
            p = {k: rng.randint(low, min(high, 10000)) for k,(low,high) in quote.FIELDS.items()}
            if i == 0:
                p.update(quantity=0, machine_minutes=0, hand_minutes=0, overhead_yen=0)
            out = quote.estimate(p, program)['estimate']
            packs = len(range(0,p['quantity'],p['units_per_pack']))
            materials = packs*p['pack_yen']
            machine = ceil(Fraction(p['machine_minutes'],60)*p['machine_hour_yen'])
            hand = ceil(Fraction(p['hand_minutes'],60)*p['hand_hour_yen'])
            cost = materials+machine+hand+p['overhead_yen']
            price = ceil(Fraction(cost)/(1-Fraction(p['margin_bps'],10000)))
            tax = floor(Fraction(price*p['tax_bps'],10000))
            self.assertEqual(list(out.values()), [packs,materials,machine,hand,cost,price,tax,price+tax])

    def test_bad_fields(self):
        for p in (dict(EXAMPLE, units_per_pack=0),dict(EXAMPLE, quantity=True),
                  dict(EXAMPLE, margin_bps=10000), dict(EXAMPLE, unknown=2)):
            with self.assertRaises(ValueError):
                quote.estimate(p)
