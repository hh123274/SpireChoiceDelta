"""Actual probabilities, joint offers and capacity-aware model scores."""
import copy
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge,own,rest_frame
from test_followups import request
from test_outcomes import public_case
from test_requested_rules import potion_case
from frame import Frame,Projection
from choices import Unsupported
from public_items import PublicItems
from outcome_rules import random_items,relic_steps,event_steps
from outcomes import OutcomeEvaluator,assess_random_potions
from worker import assess
from evaluation_control import Cancelled,cancellation_scope


class RandomPotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def case(self,per_rarity=2):
        f,meta=public_case(self.k);bank=PublicItems(f,meta,self.k)
        meta['public']['pools']['potions']=[n for rarity in ('Common','Uncommon','Rare') for n in [n for n in bank.pools['potions'] if bank.info(7,n)['rarity']==rarity][:per_rarity]]
        return f,meta

    def evaluate(self,f,meta,steps,score=None):
        return OutcomeEvaluator(PublicItems(f,meta,self.k),score or self.score,time.monotonic()+10).run(Projection(f).build(),steps)

    def score(self,raw):
        frame=Frame(raw);ids=[r[3] for r in frame.tables[7] if r[:2]==[frame.seat,1]]
        # Species values and pair synergy distinguish actual model integration
        # from uniform sampling, fixed bonuses or a sum of single-bottle deltas.
        return .2+sum((i%17+1)/1000 for i in ids)+(.07 if len(ids)>1 and ids[0]==ids[1] else .015*len(ids)**2)

    def test_single_is_weighted_model_sum_and_preserves_source(self):
        f,meta=self.case();before=f.encode(),copy.deepcopy(meta);bank=PublicItems(f,meta,self.k);state=Projection(f).build()
        expected=sum(w*self.score(bank.add(state,7,n).encode()) for n,w in bank.potion_distribution(bank.pools['potions']))
        result=self.evaluate(f,meta,[random_items(7)])
        self.assertAlmostEqual(expected,result.p);self.assertFalse(result.sampled);self.assertFalse(result.partial)
        self.assertEqual(before,(f.encode(),meta));self.assertTrue(result.random_potion_rule)

    def test_batch_without_replacement_recalculates_denominators(self):
        f,meta=self.case();bank=PublicItems(f,meta,self.k);state=Projection(f).build();expected=0
        names=bank.pools['potions']
        for a,wa in bank.potion_distribution(names):
            for b,wb in bank.potion_distribution([n for n in names if n!=a]):
                expected+=wa*wb*self.score(bank.add(bank.add(state,7,a),7,b).encode())
        result=self.evaluate(f,meta,[random_items(7,2)])
        self.assertFalse(result.sampled);self.assertAlmostEqual(expected,result.p)

    def test_independent_rewards_repeat_and_choose_best_after_reveal(self):
        f,meta=self.case();f.tables[0][0][9]=1;bank=PublicItems(f,meta,self.k);state=Projection(f).build();expected=0
        dist=bank.potion_distribution(bank.pools['potions'])
        for a,wa in dist:
            for b,wb in dist:
                expected+=wa*wb*max(self.score(state.encode()),self.score(bank.add(state,7,a).encode()),self.score(bank.add(state,7,b).encode()))
        result=self.evaluate(f,meta,[random_items(7,2,replace=True,reward_choice=True)])
        self.assertAlmostEqual(expected,result.p);self.assertFalse(result.partial);self.assertFalse(result.sampled)

    def test_joint_rewards_preserve_non_linear_pair_synergy(self):
        f,meta=self.case();f.tables[0][0][9]=2;bank=PublicItems(f,meta,self.k);state=Projection(f).build();expected=0
        dist=bank.potion_distribution(bank.pools['potions'])
        for a,wa in dist:
            for b,wb in dist:
                pair=bank.add(bank.add(state,7,a),7,b)
                expected+=wa*wb*max(self.score(state.encode()),self.score(bank.add(state,7,a).encode()),self.score(bank.add(state,7,b).encode()),self.score(pair.encode()))
        self.assertAlmostEqual(expected,self.evaluate(f,meta,[random_items(7,2,replace=True,reward_choice=True)]).p)

    def test_new_rule_uses_fixed_capacity_count_even_for_negative_model_scores(self):
        f,meta=self.case();score=lambda raw:.8-.1*len(Frame(raw).tables[7])
        self.assertAlmostEqual(.6,self.evaluate(f,meta,[random_items(7,2,replace=True,reward_choice=True)],score).p)
        self.assertAlmostEqual(.6,self.evaluate(f,meta,[random_items(7,2)],score).p)

    def test_zero_count_needs_no_metadata_but_full_bar_now_requires_distribution(self):
        f,_,_=potion_case(self.k);state=Projection(f).build()
        for count in (0,):
            result=assess_random_potions(state,count,self.k,None,self.score,time.monotonic()+5,reward_choice=True)
            self.assertEqual(self.score(state.encode()),result.p);self.assertFalse(result.sampled)
        with self.assertRaises(Unsupported):assess_random_potions(state,1,self.k,None,self.score,time.monotonic()+5)

    def test_later_direct_draws_remain_candidates_for_the_best_portfolio(self):
        f,meta=self.case(5);f.tables[0][0][9]=1
        values=[self.evaluate(f,meta,[random_items(7,count)]) for count in (1,2,5)]
        self.assertFalse(values[0].sampled);self.assertTrue(values[2].sampled)
        self.assertTrue(all(not r.partial for r in values));self.assertGreater(values[1].p,values[0].p)

    def test_procurement_ban_keeps_its_probability_mass(self):
        f,meta=self.case();bank=PublicItems(f,meta,self.k);state=Projection(f).build();denied=bank.pools['potions'][0]
        meta['public']['potion_can_procure'][denied]=False
        expected=sum(w*self.score((state if n==denied else bank.add(state,7,n)).encode()) for n,w in bank.potion_distribution(bank.pools['potions']))
        self.assertAlmostEqual(expected,self.evaluate(f,meta,[random_items(7)]).p)

    def test_projected_sozu_blocks_snapshot_allowed_potions(self):
        f,meta=self.case();own(f,self.k,'SOZU')
        self.assertAlmostEqual(self.score(Projection(f).build().encode()),self.evaluate(f,meta,[random_items(7)]).p)

    def test_missing_metadata_never_falls_back_to_fixed_bonus(self):
        for field in ('potion_odds','potion_can_procure'):
            f,meta=self.case();meta['public'].pop(field)
            with self.assertRaises(Unsupported):self.evaluate(f,meta,[random_items(7)])

    def test_uniform_pool_and_filtered_uncommon(self):
        for uniform,rarity in ((True,None),(False,'Uncommon')):
            f,meta=self.case();bank=PublicItems(f,meta,self.k);state=Projection(f).build();names=bank.pool(7,rarity=rarity)
            expected=sum(self.score(bank.add(state,7,n).encode()) for n in names)/len(names)
            self.assertAlmostEqual(expected,self.evaluate(f,meta,[random_items(7,uniform=uniform,rarity=rarity)]).p)

    def test_empty_rarity_is_partial_not_redistributed(self):
        f,meta=self.case();bank=PublicItems(f,meta,self.k)
        meta['public']['pools']['potions']=[n for n in bank.pools['potions'] if bank.info(7,n)['rarity']!='Rare']
        result=self.evaluate(f,meta,[random_items(7)])
        self.assertTrue(result.partial);self.assertAlmostEqual(.9,result.coverage)

    def test_sequential_batches_use_actual_capacity(self):
        f,meta=self.case(5);f.tables[0][0][9]=1
        one=self.evaluate(f,meta,[random_items(7)])
        chain=self.evaluate(f,meta,[random_items(7),random_items(7,3)])
        self.assertGreater(chain.p,one.p)

    def test_large_joint_is_reproducible_and_marked_sampled(self):
        f,meta=self.case(5);steps=[random_items(7,5,replace=True,reward_choice=True)]
        a=self.evaluate(f,meta,steps);b=self.evaluate(f,meta,steps)
        self.assertTrue(a.sampled);self.assertFalse(a.partial);self.assertEqual(a.p,b.p)

    def test_expansion_then_repacking_uses_the_expanded_capacity(self):
        for name,slots in [('PHIAL_HOLSTER',4),('ALCHEMICAL_COFFER',7)]:
            f,meta=public_case(self.k,[name]);bank=PublicItems(f,meta,self.k);states=[]
            result=self.evaluate(f,meta,relic_steps(name,bank),lambda raw:states.append(Frame(raw)) or .5)
            self.assertFalse(result.partial)
            for state in states:
                self.assertEqual(slots,state.tables[0][0][9])
                self.assertLessEqual(len(state.tables[7]),slots)
                if name=='ALCHEMICAL_COFFER' and state.tables[7]:self.assertEqual([0,1,2,3],[r[2] for r in state.tables[7]])

    def test_mailbox_worker_uses_weighted_path_after_healing(self):
        f=rest_frame(self.k,'HEAL',{'Heal':24});own(f,self.k,'TINY_MAILBOX')
        _,meta=public_case(self.k);potions,_,_=potion_case(self.k);f.tables[7]=potions.tables[7][:2]
        from test_rest_previews import encoded
        import base64
        for batch in meta['public']['potions']:
            child=Frame(base64.b64decode(batch['frame']));child.header=f.header[:];child.glob[11]=f.glob[11];batch['frame']=encoded(child)
        class Recorder:
            def evaluate(_,raw,*args):return self.score(raw)+Frame(raw).tables[0][0][5]/1000
        row=assess(request(f,['rest'],meta),Recorder(),self.k)['rows'][0]
        self.assertIsNotNone(row['pwin'],row);self.assertTrue(row['random_potion_rule']);self.assertNotIn('random_potion_bonus_pp',row)
        self.assertGreater(row['delta_pp'],2.4)
        self.assertEqual('mean',row['aggregation'])

    def test_cauldron_public_and_legacy_paths_have_weighted_results(self):
        f,meta=public_case(self.k,['CAULDRON'])
        class Constant:
            def evaluate(_,raw,*args):return .5
        public=assess(request(f,['cauldron'],meta),Constant(),self.k)['rows'][0]
        with patch('outcomes.assess_outcome',return_value=None):
            legacy=assess(request(f,['cauldron'],meta),Constant(),self.k)['rows'][0]
        for row in (public,legacy):
            self.assertIsNotNone(row['pwin'],row);self.assertTrue(row['random_potion_rule']);self.assertTrue(row['sampled']);self.assertAlmostEqual(.5,row['pwin'])
            self.assertEqual('mean',row['aggregation'])

    def test_cancelled_distribution_stops_before_inference(self):
        f,meta=self.case()
        def cancel():raise Cancelled()
        with self.assertRaises(Cancelled):
            with cancellation_scope(cancel):self.evaluate(f,meta,[random_items(7,2)])

    def test_failed_random_branch_keeps_other_dig_probability(self):
        from plans import Candidate
        f,meta=self.case();state=Projection(f).build()
        class Constant:
            def evaluate(_,raw,*args):return .5
        def candidates(*args):
            yield Candidate(state,'ordinary relic',weight=.5,aggregation='mean')
            yield Candidate(state,'cauldron',weight=.5,aggregation='mean',random_potion_count=5)
        with patch('worker.candidates_for',candidates),patch('outcomes.assess_outcome',return_value=None),patch('outcomes.assess_random_potions',side_effect=Unsupported('missing potion template')):
            row=assess(request(f,['dig'],meta),Constant(),self.k)['rows'][0]
        self.assertEqual(.5,row['pwin']);self.assertEqual(.5,row['coverage']);self.assertTrue(row['partial'])

    def test_all_audited_event_sources_keep_their_generation_mode(self):
        cases=[('ENDLESS_CONVEYOR.pages.ALL.options.SUSPICIOUS_CONDIMENT',True,None,1),
            ('THE_LEGENDS_WERE_TRUE.pages.INITIAL.options.SLOWLY_FIND_AN_EXIT',True,None,1),
            ('WELLSPRING.pages.INITIAL.options.BOTTLE',True,None,1),
            ('WUPPY_IN_TROUBLE.pages.INITIAL.options.IGNORE',True,None,1),
            ('POTION_COURIER.pages.INITIAL.options.RANSACK',True,'Uncommon',1),
            ('WAR_HISTORIAN_REPY.pages.INITIAL.options.UNLOCK_CHEST',False,None,2),
            ('WHISPERING_HOLLOW.pages.INITIAL.options.GOLD',False,None,2)]
        for key,uniform,rarity,count in cases:
            with self.subTest(key=key):
                f,meta=self.case();f.tables[12][0][3]=self.k.vocab['event_option_key']['entries'].index(key)
                for name,value in [('Gold',20),('Damage',8)]:
                    f.tables[2].append([12,0,-1,self.k.vocab['var_name']['entries'].index(name),value,value,value,2])
                steps=event_steps(f,0,self.k,PublicItems(f,meta,self.k))
                rule=next(s[1] for s in steps if s[0]=='random_items' and s[1]['table']==7)
                self.assertEqual((uniform,rarity,count,True,True),(rule['uniform'],rule['rarity'],rule['count'],rule['replace'],rule['reward_choice']))


if __name__=='__main__':unittest.main()
