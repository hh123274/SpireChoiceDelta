"""Small repeatable Python-only comparison; no real model/server/game access."""
import itertools
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_evaluation_performance import reward_duplicates,Capture
from test_effect_coverage import knowledge
from test_followups import request
from candidate_reuse import bounded_combinations
from plans import candidates_for
from worker import assess


def timed(call):
    start=time.perf_counter();value=call();return value,(time.perf_counter()-start)*1000


capacities=dict.fromkeys(range(8),1)
old,t_old=timed(lambda:[c for c in itertools.combinations_with_replacement(capacities,8)
    if all(n<=capacities[i] for i,n in Counter(c).items())])
new,t_new=timed(lambda:list(bounded_combinations(capacities,8)))
assert old==new
rows=[];k=knowledge();f=reward_duplicates(k,32);q=request(f,[str(i) for i in range(32)])
expected=None
for reuse in (False,True):
    elapsed=[];result=None
    for _ in range(3):
        scorer=Capture()
        with patch('worker.candidates_for',wraps=candidates_for) as projections:
            if reuse:result,duration=timed(lambda:assess(q,scorer,k))
            else:
                with patch('worker.card_action_key',return_value=None):result,duration=timed(lambda:assess(q,scorer,k))
        elapsed.append(duration)
        values=[(r['index'],r['label'],r['pwin'],r['delta_pp']) for r in result['rows']]
        if expected is None:expected=values
        assert expected==values
    rows.append(dict(reuse=reuse,median_ms=round(statistics.median(elapsed),3),
        projections=projections.call_count,**result['performance']))
print(json.dumps(dict(no_real_model=True,
    full_selection_8=dict(old_generated=6435,new_generated=1,old_ms=round(t_old,3),new_ms=round(t_new,3),same_results=True),
    identical_card_rows_32=rows),indent=2))
