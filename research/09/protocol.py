"""Fixed exercises and messaging protocol for the paired change pilot."""
PREFIX='Isolated language comparison. Do not use tools. Preserve v1; add a new answer function. Both arms have the same immutable helper versions and regression tests. Return only one JSON object in at most 900 characters. '
PYTHON='Python arm: return {"code":"def answer(...) ..."} with a Python function body as a JSON string. The named helpers are already callable.'
SEED='SEED arm: return {"use":["helper", ...]} to try composing named helpers, or {"code":"def answer(...) ..."} with code as a JSON string. The named helpers are already callable. The code supports standard integer operators, assignments and if/else blocks; no ternary.'
CASES={
'packs': {
 'task':'Bulk-order change. answer(n,s,p): n is item count, s>0 items per pack, p is yen per pack. n,p>=0. Round up to whole packs. For five packs or more discount exactly one pack, then add 10% tax rounded down. v1 had no discount. Examples: (40,10,100)->440; (41,10,100)->440; (50,10,137)->602; (0,10,23)->0. Helpers: bags(n,s) rounds up, cost(q,p) multiplies, tax(x) adds 10% rounded down.',
 'args':'n,s,p',
 'source': '''def bags(n,s): return (n+s-1)//s
def cost(q,p): return q*p
def tax(x): return x+x//10''',
 'before':'def previous(n,s,p): return tax(cost(bags(n,s),p))',
 'sig': {
  'bags':[['Items','PackSize'],'Packs'],
  'cost':[['Packs','UnitYen'],'Subtotal'],
  'tax':[['Subtotal'],'Result'],
 },
 'inputs':['Items','PackSize','UnitYen'],
 'examples':[[[40,10,100],440],[[41,10,100],440],[[50,10,137],602],[[0,10,23],0]],
 'checks':[[[20,5,137],602],[[21,5,137],602],[[1,5,9],9]],
},
'freight': {
 'task':'Freight change. answer(w,d,p): w is measured grams, d is dimensional grams, p is yen per 500g step; all nonnegative integers. Use the greater weight, round it up to 500g steps, then charge p per step. v1 used measured weight only. Examples: (400,510,120)->240; (500,499,120)->120; (0,0,7)->0; (501,120,19)->38. Helpers: heaviest(w,d) returns the larger, steps(w) rounds up to 500g steps, cost(q,p) multiplies.',
 'args':'w,d,p',
 'source':'''def heaviest(w,d): return max(w,d)
def steps(w): return (w+499)//500
def cost(q,p): return q*p''',
 'before':'def previous(w,d,p): return cost(steps(w),p)',
 'sig': {
  'heaviest':[['Measured','Dimensional'],'BillingWeight'],
  'steps':[['BillingWeight'],'Steps'],
  'cost':[['Steps','UnitYen'],'Result'],
 },
 'inputs':['Measured','Dimensional','UnitYen'],
 'examples':[[[400,510,120],240],[[500,499,120],120],[[0,0,7],0],[[501,120,19],38]],
 'checks':[[[600,1600,70],280],[[1000,20,13],26],[[0,1,9],9]],
},
'refund': {
 'task':'Refund change. answer(q,p): q is the number of returned packs, p is yen per pack, both nonnegative integers. Deduct an 8-yen fee per pack from the subtotal, floor at zero, then add 10% tax rounded down to the refund. v1 refunded the full tax-inclusive price without a fee. Examples: (3,100)->303; (3,8)->0; (2,7)->0; (1,19)->12. Helpers: cost(q,p) multiplies, fee(q) returns 8*q, subtract(x,y) returns x-y, clamp(x) floors at zero, tax(x) adds 10% rounded down.',
 'args':'q,p',
 'source':'''def cost(q,p): return q*p
def fee(q): return q*8
def subtract(x,y): return x-y
def clamp(x): return max(0,x)
def tax(x): return x+x//10''',
 'before':'def previous(q,p): return tax(cost(q,p))',
 'sig': {
  'cost':[['Packs','UnitYen'],'Raw'],
  'fee':[['Packs'],'Fee'],
  'subtract':[['Raw','Fee'],'Delta'],
  'clamp':[['Delta'],'Safe'],
  'tax':[['Safe'],'Result'],
 },
 'inputs':['Packs','UnitYen'],
 'examples':[[[3,100],303],[[3,8],0],[[2,7],0],[[1,19],12]],
 'checks':[[[0,8],0],[[2,9],2],[[7,21],100]],
},
}
MAX_REPLIES=2
MAX_CHARACTERS=900
FOLLOWUP={
 'format':'The submission could not be read. Return one valid JSON object in the stated format, at most 900 characters. No tools.',
 'compile':'The submitted function did not compile or used a feature outside the allowed interface. Return corrected JSON, at most 900 characters. No tools.',
 'need_implementation':'The library did not yield a validated composition. Return {"code":"def answer(...) ..."} in the stated SEED subset, at most 900 characters. No tools.',
 'invalid':'The submission did not satisfy all requirements or visible examples. Return corrected JSON, at most 900 characters. No tools.',
}
def prompt(task,arm):
    return PREFIX+CASES[task]['task']+' '+(PYTHON if arm=='python' else SEED)
