import base64
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge
from test_outcomes import public_case
from test_followups import request
from frame import Frame,Projection
from public_items import PublicItems
from worker import assess


def selected_case(k):
    f,meta=public_case(k)
    f=Frame(base64.b64decode(meta['public']['targets']['transform']['frame']))
    meta['selection_random_transform']=True
    # Distinct outputs make it possible to distinguish a mean from the maximum.
    meta['public']['transforms']={name:['BLADE_DANCE','POISONED_STAB'] for name in ('ANTICIPATE','BLADE_DANCE','POISONED_STAB')}
    return f,meta


class TransformScorer:
    def __init__(self,k):self.k=k;self.states=[]
    def evaluate(self,raw,*args):
        f=Frame(raw);self.states.append(f)
        return .3+sum(c[3]*{'ANTICIPATE':.01,'BLADE_DANCE':.04,'POISONED_STAB':.1}.get(self.k.name('card',c[4]),.02) for c in f.tables[1])


class SelectedTransformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_each_target_uses_all_public_outcomes_with_equal_weights(self):
        f,meta=selected_case(self.k);before=f.encode(),copy.deepcopy(meta)
        response=assess(request(f,['anticipate','dance','stab'],meta),TransformScorer(self.k),self.k)
        for i,row in enumerate(response['rows']):
            self.assertIsNotNone(row['pwin'],row)
            bank=PublicItems(f,meta,self.k);target=(f,f.tables[15][i][3],None,1)
            states=[bank.change(Projection(f).build(),target,'transform',name) for name in ('BLADE_DANCE','POISONED_STAB')]
            values=[TransformScorer(self.k).evaluate(s.encode()) for s in states]
            self.assertAlmostEqual(sum(values)/2,row['pwin']);self.assertNotAlmostEqual(max(values),row['pwin'])
            self.assertEqual(4,row['candidates']);self.assertEqual(1,row['coverage']);self.assertFalse(row['sampled']);self.assertFalse(row['partial'])
            self.assertTrue(row['additive_transform'])
        self.assertEqual(before,(f.encode(),meta))

    def test_multiselect_counts_already_picked_physical_copy_and_current_target(self):
        f,meta=selected_case(self.k);f.glob[27:29]=[2,2]
        target=f.tables[15][0][3];f.tables[1][target][24]=1
        f.tables[15]=[f.tables[15][0]]
        scorer=TransformScorer(self.k);row=assess(request(f,['second copy'],meta),scorer,self.k)['rows'][0]
        self.assertIsNotNone(row['pwin'],row);self.assertEqual(6,row['candidates'])
        self.assertAlmostEqual(.58,row['pwin']);self.assertFalse(row['partial'])
        removal=[state for state in scorer.states if sum(c[3] for c in state.tables[1])==2]
        additions=[state for state in scorer.states if sum(c[3] for c in state.tables[1])==6]
        self.assertTrue(removal);self.assertTrue(additions)
        self.assertTrue(all('ANTICIPATE' not in [self.k.name('card',c[4]) for c in state.tables[1]] for state in removal))
        self.assertTrue(all(sum(c[3] for c in state.tables[1] if self.k.name('card',c[4])=='ANTICIPATE')==2 for state in additions))

    def test_pending_selection_is_marked_incomplete_then_confirm_evaluates_exact_set(self):
        f,meta=selected_case(self.k);f.glob[27:29]=[2,2]
        row=assess(request(f,['a','b','c'],meta),TransformScorer(self.k),self.k)['rows'][0]
        self.assertTrue(row['partial']);self.assertIn('其余待选牌尚未计入',row['note'])
        f.tables[1][f.tables[15][0][3]][24]=2;f.tables[15]=[[8,0,-1,-1,-1,0,0]]
        row=assess(request(f,['confirm'],meta),TransformScorer(self.k),self.k)['rows'][0]
        self.assertFalse(row['partial']);self.assertAlmostEqual(.58,row['pwin'])

    def test_unknown_transform_pool_and_custom_context_do_not_guess(self):
        f,meta=selected_case(self.k);del meta['public']['transforms']['ANTICIPATE']
        row=assess(request(f,['a','b','c'],meta),TransformScorer(self.k),self.k)['rows'][0]
        self.assertIsNone(row['pwin']);self.assertIn('缺少转化候选池',row['note'])
        meta.pop('selection_random_transform')
        rows=assess(request(f,['a','b','c'],meta),TransformScorer(self.k),self.k)['rows']
        self.assertTrue(all(r['pwin'] is None for r in rows))

    def test_missing_public_template_is_partial_probability_not_zero_or_max(self):
        f,meta=selected_case(self.k);meta['public']['transforms']['ANTICIPATE']=['BLADE_DANCE','NO_SUCH_CARD']
        row=assess(request(f,['a','b','c'],meta),TransformScorer(self.k),self.k)['rows'][0]
        self.assertIsNotNone(row['pwin']);self.assertTrue(row['partial']);self.assertAlmostEqual(.5,row['coverage'])
        self.assertEqual(3,row['candidates'])

    def test_large_joint_space_is_reproducible_and_marked_sampled(self):
        f,meta=selected_case(self.k);f.glob[27:29]=[8,8]
        target=f.tables[15][0][3];f.tables[1][target][3]=8;f.tables[1][target][24]=7
        original=f.tables[1][target][22];f.tables[1][original][3]=8
        f.tables[0][0][18]=10;f.tables[15]=[f.tables[15][0]]
        class Constant:
            def evaluate(self,*args):return .5
        query=request(f,['last copy'],meta)
        a=assess(query,Constant(),self.k)['rows'][0];b=assess(query,Constant(),self.k)['rows'][0]
        self.assertEqual(a,b);self.assertTrue(a['sampled']);self.assertFalse(a['partial']);self.assertEqual(18,a['candidates'])


if __name__=='__main__':unittest.main()
