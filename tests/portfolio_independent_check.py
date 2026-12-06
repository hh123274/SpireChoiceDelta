"""Independent invariants for potion combination construction and telescoping."""
import math
import sys
import time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge
from test_outcomes import public_case
from frame import Frame,Projection
from public_items import PublicItems
from potion_portfolio import portfolio_candidates,optimize_potions
from outcomes import OutcomeEvaluator,portfolio_fields
from outcome_rules import fixed

k=knowledge()
f,meta=public_case(k)
f.tables[7]=[]
state=Projection(f).build()
state.tables[0][state.seat][9]=2
bank=PublicItems(f,meta,k)
names=bank.pools['potions'][:4]
a,b,c,d=names
ids={n:k.vocab['potion']['entries'].index(n) for n in names}

def bottles(frame):
    return tuple(r[3] for r in sorted(frame.tables[7],key=lambda r:r[2]) if r[:2]==[frame.seat,1])

before=f.encode()
variants=list(portfolio_candidates(state,[bank.get(7,n) for n in (a,b,a)],k,time.monotonic()+5))
assert {bottles(s) for s,_,_ in variants}=={(ids[a],ids[a]),(ids[a],ids[b]),(ids[b],ids[a])}

# Existing slots are retained, and new items fill the actual hole.
held=bank.add(state,7,c)
held=bank.add(held,7,d)
held.tables[0][held.seat][9]=3
held.tables[7][1][2]=2
variants=list(portfolio_candidates(held,[bank.get(7,a)],k,time.monotonic()+5))
assert len(variants)==1
slots={r[3]:r[2] for r in variants[0][0].tables[7]}
assert slots=={ids[c]:0,ids[d]:2,ids[a]:1},slots

# A pair can be better jointly although both singleton substitutions are worse.
held.tables[0][held.seat][9]=2
held.tables[7][1][2]=1
def score(raw):
    pair=set(bottles(Frame(raw)))
    return .9 if pair=={ids[a],ids[b]} else .6 if pair=={ids[c],ids[d]} else .3
best=optimize_potions(held,[bank.get(7,a),bank.get(7,b)],k,score,time.monotonic()+5)
assert best.p==.9 and set(bottles(best.frame))=={ids[a],ids[b]}
fields=best.fields(.6)
assert math.isclose(fields['cost_delta_pp']+fields['discard_delta_pp']+fields['gain_delta_pp'],30,abs_tol=1e-10)

# Subsequent non-potion effects and a second grant must survive optimization.
state.tables[0][state.seat][9]=1
gold=state.tables[0][state.seat][8]
def chain_score(raw):
    s=Frame(raw)
    return .3+s.tables[0][s.seat][8]/10000+sum(.1 if r[3]==ids[a] else .2 for r in s.tables[7])
steps=[('gift',7,a,1,False),fixed('gold',-10),('gift',7,b,1,False)]
result=OutcomeEvaluator(bank,chain_score,time.monotonic()+5).run(state,steps)
expected=.5+(gold-10)/10000
assert math.isclose(result.p,expected,abs_tol=1e-10),(result,expected)
parts=portfolio_fields(result,chain_score(state.encode()))
assert math.isclose(sum(parts[n] for n in ('cost_delta_pp','discard_delta_pp','gain_delta_pp')),100*(expected-chain_score(state.encode())),abs_tol=1e-10)
assert result.potion_before_p==chain_score(state.encode())
assert f.encode()==before
print('PASS: ABA order, retained slots, nonlinear joint optimum, multi-grant/non-potion chain, telescoping deltas and immutable source')
