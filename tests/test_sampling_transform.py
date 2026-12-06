"""Configurable outcome budgets, exact player choices and additive transforms."""
import base64
import copy
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge
from test_outcomes import public_case
from test_selected_transform import selected_case
from test_enchant_projection import full_enchant_case
from test_rest_previews import card,encoded
from test_followups import request
from frame import Frame,Projection
from public_items import PublicItems,sampling_count
from outcome_rules import transform,select,reward,random_items,fixed
from outcomes import OutcomeEvaluator
from worker import assess


def transform_deck(k,names):
    f,meta=public_case(k)
    f.tables[1]=[];f.tables[2]=[r for r in f.tables[2] if r[0]!=1]
    for name in names:card(f,k,name)
    f.tables[0][0][18]=len(names)
    child=f.clone();child.glob[:2]=[3,8];child.glob[27:29]=[1,1];child.tables[15]=[]
    for i,name in enumerate(names):
        target=card(child,k,name,zone=7,link=i)
        child.tables[15].append([7,0,1,target,-1,0,0])
    meta['public']['targets']['transform']={'frame':encoded(child),'labels':names}
    return f,meta


class SamplingTransformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_config_validation_matches_ui(self):
        for source,expected in [(None,16),(True,16),('32',16),(1.5,16),(-3,1),(0,1),(32,32),(9999,256)]:
            self.assertEqual(expected,sampling_count(source))
        f,meta=public_case(self.k);meta['sampling_count']=37
        self.assertEqual(37,OutcomeEvaluator(PublicItems(f,meta,self.k),lambda raw:.5,time.monotonic()+5).samples)

    def test_large_transform_obeys_request_count_but_small_pool_is_enumerated(self):
        f,meta=selected_case(self.k);f.glob[27:29]=[8,8]
        target=f.tables[15][0][3];f.tables[1][target][3]=8;f.tables[1][target][24]=7
        f.tables[1][f.tables[1][target][22]][3]=8;f.tables[0][0][18]=10;f.tables[15]=f.tables[15][:1]
        class Constant:
            def evaluate(self,*args):return .5
        for count in (3,19):
            meta['sampling_count']=count
            row=assess(request(f,['transform'],meta),Constant(),self.k)['rows'][0]
            self.assertTrue(row['sampled']);self.assertEqual(count+2,row['candidates'])
        f,meta=selected_case(self.k);meta['sampling_count']=1
        row=assess(request(f,['a','b','c'],meta),Constant(),self.k)['rows'][0]
        self.assertFalse(row['sampled']);self.assertEqual(4,row['candidates'])

    def test_transform_adds_two_independent_deltas_with_nonlinear_deck_score(self):
        f,meta=selected_case(self.k);bank=PublicItems(f,meta,self.k);state=Projection(f).build()
        def score(raw):return .1+.02*sum(c[3] for c in Frame(raw).tables[1])**2
        target=(f,f.tables[15][0][3],None,1)
        before=score(state.encode());removed=score(bank.change(state,target,'remove').encode())
        gain=sum(score(bank.add(state,1,n).encode()) for n in ('BLADE_DANCE','POISONED_STAB'))/2
        result=OutcomeEvaluator(bank,score,time.monotonic()+5).run(state,[('selected_transform',[(target,['BLADE_DANCE','POISONED_STAB'])])])
        self.assertAlmostEqual(removed+gain-before,result.p)
        self.assertAlmostEqual(.46,result.p)
        self.assertNotAlmostEqual(before,result.p) # sequential remove + add preserves deck size
        self.assertTrue(result.additive_transform);self.assertFalse(result.sampled)

    def test_same_random_gain_is_reused_across_target_schemes(self):
        f,meta=public_case(self.k)
        meta['public']['transforms']={n:['BLADE_DANCE','POISONED_STAB'] for n in meta['public']['transforms']}
        calls=[];bank=PublicItems(f,meta,self.k)
        def score(raw):calls.append(Frame(raw));return .5
        result=OutcomeEvaluator(bank,score,time.monotonic()+5).run(Projection(f).build(),[transform()])
        self.assertFalse(result.partial)
        self.assertEqual(2,len([s for s in calls if sum(c[3] for c in s.tables[1])==5]))

    def test_parent_exact_small_pool_matches_each_opened_target_max(self):
        f,meta=selected_case(self.k);bank=PublicItems(f,meta,self.k);state=Projection(f).build()
        def score(raw):
            s=Frame(raw)
            return .2+sum(c[3]*{'ANTICIPATE':.02,'BLADE_DANCE':.03,'POISONED_STAB':.04}.get(self.k.name('card',c[4]),0) for c in s.tables[1])
        parent=OutcomeEvaluator(bank,score,time.monotonic()+5).run(state,[transform()])
        values=[]
        for action in f.tables[15]:
            target=(f,action[3],None,1)
            value=OutcomeEvaluator(bank,score,time.monotonic()+5).run(state,[('selected_transform',[(target,['BLADE_DANCE','POISONED_STAB'])])])
            values.append(value.p)
        self.assertAlmostEqual(max(values),parent.p);self.assertFalse(parent.sampled)

    def test_player_enchantment_all_combinations_exceeds_old_sampling_threshold(self):
        names=[self.k.name('card',int(i)) for i,levels in self.k.catalog['card'].items() if levels[0].get('type')=='Attack'][:18]
        f,meta,_,_=full_enchant_case(self.k,cards=[(n,0,1) for n in names]);bank=PublicItems(f,meta,self.k)
        last=set(names[-2:])
        def score(raw):
            return .2+sum(.25 if self.k.name('card',c[4]) in last else .001 for c in Frame(raw).tables[1] if c[12]>1)
        ev=OutcomeEvaluator(bank,score,time.monotonic()+20,samples=1)
        result=ev.run(Projection(f).build(),[select('GNARLED_HAMMER',2)])
        self.assertEqual(153,ev.leaves);self.assertAlmostEqual(.7,result.p)
        self.assertFalse(result.partial);self.assertFalse(result.sampled)

    def test_parent_transform_finds_optimum_after_old_64_combination_cap(self):
        _,base=public_case(self.k)
        names=[n for n in base['public']['pools']['SILENT_CARD_POOL'] if n!='ANTICIPATE'][:12]
        f,meta=transform_deck(self.k,names)
        meta['public']['transforms']={n:['ANTICIPATE'] for n in names}
        last=set(names[-2:]);bank=PublicItems(f,meta,self.k)
        def score(raw):return .5-.15*sum(c[3] for c in Frame(raw).tables[1] if self.k.name('card',c[4]) in last)
        ev=OutcomeEvaluator(bank,score,time.monotonic()+20,samples=1)
        result=ev.run(Projection(f).build(),[transform(2)])
        self.assertAlmostEqual(.5,result.p);self.assertEqual(' + '.join(names[-2:]),result.target)
        self.assertFalse(result.partial);self.assertFalse(result.sampled)

    def test_parent_excludes_curses_and_uses_each_original_pool(self):
        f,meta=transform_deck(self.k,['ANTICIPATE','INJURY'])
        meta['public']['transforms']={'ANTICIPATE':['BLADE_DANCE'],'INJURY':['REGRET']}
        states=[];bank=PublicItems(f,meta,self.k)
        result=OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+5).run(Projection(f).build(),[transform()])
        self.assertEqual('ANTICIPATE',result.target);self.assertFalse(result.partial)
        for state in states:
            names=[self.k.name('card',c[4]) for c in state.tables[1]]
            self.assertIn('INJURY',names);self.assertNotIn('REGRET',names)
        self.assertTrue(any('BLADE_DANCE' in [self.k.name('card',c[4]) for c in s.tables[1]] for s in states))

    def test_astrolabe_opened_transform_uses_upgraded_acquisition(self):
        f,meta=selected_case(self.k);meta['selection_transform_upgraded']=True
        class Score:
            def evaluate(self,raw,*args):return .2+.1*sum(c[3] for c in Frame(raw).tables[1] if c[5]>0)
        row=assess(request(f,['a','b','c'],meta),Score(),self.k)['rows'][0]
        self.assertAlmostEqual(.3,row['pwin']);self.assertAlmostEqual(10,row['delta_pp'])

    def test_transform_cross_pool_candidate_does_not_silently_gain_its_benefit(self):
        f,meta=selected_case(self.k)
        meta['public']['transforms']['ANTICIPATE']=['BLADE_DANCE','APOTHEOSIS']
        class Constant:
            def evaluate(self,*args):return .5
        row=assess(request(f,['a','b','c'],meta),Constant(),self.k)['rows'][0]
        self.assertTrue(row['partial']);self.assertAlmostEqual(.5,row['coverage'])
        self.assertIn('原牌',row['note'])
        meta['public']['transforms']['ANTICIPATE']=['APOTHEOSIS']
        row=assess(request(f,['a','b','c'],meta),Constant(),self.k)['rows'][0]
        self.assertIsNone(row['pwin']);self.assertIn('原牌',row['note'])

    def test_future_rewards_and_sea_glass_use_configured_count(self):
        f,meta=public_case(self.k);meta['sampling_count']=3;bank=PublicItems(f,meta,self.k);state=Projection(f).build()
        ev=OutcomeEvaluator(bank,lambda raw:.5,time.monotonic()+5)
        ev.run(state,[reward(offered=1,can_skip=False)])
        self.assertEqual(3,ev.leaves)
        # One eligible card per rarity lets us count the three reward batches
        # independently of the random subset duplicates within each batch.
        totals=[]
        original=bank.pool
        def pool(table,pool=None,rarity=None,*args,**kwargs):
            if table==1 and rarity in ('Common','Uncommon','Rare'):totals.append(rarity)
            return original(table,pool,rarity,*args,**kwargs)
        bank.pool=pool
        ev.run(state,[('sea_glass',dict(pool='SILENT_CARD_POOL',count=1))])
        self.assertEqual(9,len(totals))

    def test_deadline_keeps_completed_target_but_marks_search_incomplete(self):
        f,meta=public_case(self.k);bank=PublicItems(f,meta,self.k)
        def score(raw):ev.deadline=0;return .5
        ev=OutcomeEvaluator(bank,score,time.monotonic()+5)
        result=ev.run(Projection(f).build(),[select('upgrade')])
        self.assertAlmostEqual(.5,result.p);self.assertTrue(result.partial)
        self.assertEqual(1,ev.leaves)

    def test_incomplete_losing_scheme_does_not_claim_a_proven_optimum(self):
        f,meta=transform_deck(self.k,['ANTICIPATE','BLADE_DANCE'])
        meta['public']['transforms']={'ANTICIPATE':['BLADE_DANCE'],'BLADE_DANCE':['BLADE_DANCE','NO_SUCH_CARD']}
        result=OutcomeEvaluator(PublicItems(f,meta,self.k),lambda raw:.5,time.monotonic()+5).run(Projection(f).build(),[transform()])
        self.assertEqual('ANTICIPATE',result.target)
        self.assertAlmostEqual(1,result.coverage);self.assertTrue(result.partial)

    def test_worker_keeps_additive_delta_when_composite_exceeds_probability_bounds(self):
        f,meta=selected_case(self.k)
        for base,alternative,raw,bounded,delta in ((.1,.9,1.7,1.,160),(.9,.1,-.7,0.,-160)):
            with self.subTest(raw=raw):
                class Score:
                    def evaluate(self,payload,*args):
                        count=sum(c[3] for c in Frame(payload).tables[1])
                        return base if count==4 else alternative
                row=assess(request(f,['a','b','c'],meta),Score(),self.k)['rows'][0]
                self.assertTrue(row['additive_transform'])
                self.assertEqual(bounded,row['pwin'])
                self.assertAlmostEqual(raw,row['additive_score'])
                self.assertAlmostEqual(delta,row['delta_pp'])

    def test_transform_entrance_cost_is_counted_once_with_shared_paid_baseline(self):
        f,meta=public_case(self.k)
        meta['public']['transforms']={n:['BLADE_DANCE'] for n in meta['public']['transforms']}
        state=Projection(f).build();bank=PublicItems(f,meta,self.k)
        def score(raw):
            frame=Frame(raw)
            return .2+.001*frame.tables[0][0][8]+.02*sum(c[3] for c in frame.tables[1])**2
        result=OutcomeEvaluator(bank,score,time.monotonic()+5).run(state,[fixed('gold',-20),transform()])
        self.assertAlmostEqual(.64,result.p)
        self.assertAlmostEqual(.02,result.p-score(state.encode()))


if __name__=='__main__':unittest.main()
