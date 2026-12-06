import copy
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from test_effect_coverage import knowledge,own
from test_potion_effects import held_potion
from test_rest_previews import card
from choices import Unsupported
from frame import Frame,Projection
from potion_rewards import assess_potion_courier,COURIER_KEY


def potion_courier_case(k,count=3,held=(),slots=3,can_procure=True):
    """Small protocol fixture shared with all-model smoke validation."""
    f=fixture(6);f.tables[1]=[];card(f,k,'ANTICIPATE');f.tables[0][0][18]=1
    f.tables[0][0][9]=slots;f.tables[2]=[];f.tables[7]=[]
    for slot,name in enumerate(held):held_potion(f,k,name,slot)
    offered=len(f.tables[7]);pid=k.vocab['potion']['entries'].index('FOUL_POTION')
    f.tables[7].append([f.seat,2,0,pid,0,-1,0])
    key=k.vocab['event_option_key']['entries'].index(COURIER_KEY)
    f.tables[12]=[[1,f.seat,0,key,0,-1,-1,-1,-1,-1,-1,0,0,1]]
    f.tables[13]=[[12,0,3,pid,7,offered]]
    var=k.vocab['var_name']['entries'].index('FoulPotions')
    f.tables[2].append([12,0,-1,var,count,count,count,2])
    f.tables[15]=[[11,f.seat,12,0,-1,0,0]]
    return f,{'public':{'potion_courier':dict(option_index=0,potion='FOUL_POTION',count=count,can_procure=can_procure)}}


class PotionRewardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def run_case(self,f,meta,evaluate):
        baseline=evaluate(Projection(f).build().encode())
        return assess_potion_courier(f,0,self.k,meta,evaluate,time.monotonic()+10,baseline)

    def potion_score(self,raw,values=None):
        values=values or {'FOUL_POTION':.02}
        return .4+sum(values.get(self.k.name('potion',r[3]),0) for r in Frame(raw).tables[7] if r[1]==1)

    def test_all_three_known_rewards_and_immutable_source(self):
        f,meta=potion_courier_case(self.k);before=f.encode(),copy.deepcopy(meta)
        result=self.run_case(f,meta,self.potion_score)
        self.assertAlmostEqual(.46,result['pwin']);self.assertEqual(3,result['potions_taken'])
        self.assertEqual(1,result['candidates']);self.assertFalse(result['partial'])
        self.assertNotIn('random_potion_rule',result);self.assertEqual(before,(f.encode(),meta))

    def test_exact_capacity_count_replaces_old_optional_quantity_rule(self):
        f,meta=potion_courier_case(self.k)
        for scores,expected in (([.4,.38,.36,.34],3),([.4,.44,.47,.42],3)):
            with self.subTest(expected=expected):
                def evaluate(raw):return scores[len(Frame(raw).tables[7])]
                result=self.run_case(f,meta,evaluate)
                self.assertEqual(expected,result['potions_taken']);self.assertEqual(scores[expected],result['pwin'])

    def test_full_bar_discards_least_valuable_then_stops_if_no_improvement(self):
        f,meta=potion_courier_case(self.k,held=('FRUIT_JUICE','BLOOD_POTION','BLOCK_POTION'))
        values={'FRUIT_JUICE':.1,'BLOOD_POTION':.04,'BLOCK_POTION':.01,'FOUL_POTION':.03}
        states=[]
        def evaluate(raw):states.append(Frame(raw));return self.potion_score(raw,values)
        result=self.run_case(f,meta,evaluate)
        self.assertEqual(1,result['potions_taken']);self.assertEqual(1,result['potion_replacements'])
        self.assertAlmostEqual(.57,result['pwin'])
        acquired=[s for s in states if any(self.k.name('potion',r[3])=='FOUL_POTION' for r in s.tables[7])]
        self.assertTrue(acquired)
        for s in acquired:self.assertLessEqual(len(s.tables[7]),3)

    def test_blocked_procurement_has_no_gain_or_replacement(self):
        f,meta=potion_courier_case(self.k,held=('FRUIT_JUICE','BLOOD_POTION','BLOCK_POTION'),can_procure=False)
        own(f,self.k,'SOZU')
        with patch('potion_rewards.optimize_potions',side_effect=AssertionError('blocked reward tried acquisition')):
            result=self.run_case(f,meta,self.potion_score)
        self.assertEqual(.4,result['pwin']);self.assertEqual(0,result['potions_taken'])
        self.assertIn('禁止获得',result['note'])

    def test_missing_or_stale_public_permission_never_falls_through(self):
        for field in ('option_index','potion','count','can_procure'):
            f,meta=potion_courier_case(self.k);del meta['public']['potion_courier'][field]
            with self.subTest(field=field),self.assertRaisesRegex(Unsupported,'获取许可'):
                self.run_case(f,meta,self.potion_score)
        f,meta=potion_courier_case(self.k);meta['public']['potion_courier']['count']=2
        with self.assertRaisesRegex(Unsupported,'获取许可'):self.run_case(f,meta,self.potion_score)

    def test_worker_uses_optional_reward_adapter_even_when_public_metadata_is_missing(self):
        from test_followups import request
        from worker import assess
        f,meta=potion_courier_case(self.k)
        class Constant:
            def evaluate(self,*args):return .5
        result=assess(request(f,['courier'],meta),Constant(),self.k)['rows'][0]
        self.assertEqual(3,result['potions_taken'])
        self.assertEqual(0,result['delta_pp'])
        missing=assess(request(f,['courier']),Constant(),self.k)['rows'][0]
        self.assertIsNone(missing['pwin'])
        self.assertIn('获取许可',missing['note'])

    def test_requires_revealed_potion_count_singleplayer_and_valid_probability(self):
        for case in ('no_ref','wrong_potion','held_ref','no_count','multiplayer','bad_score'):
            f,meta=potion_courier_case(self.k);evaluate=self.potion_score
            if case=='no_ref':f.tables[13]=[]
            elif case=='wrong_potion':f.tables[7][0][3]=self.k.vocab['potion']['entries'].index('FRUIT_JUICE')
            elif case=='held_ref':f.tables[7][0][1]=1
            elif case=='no_count':f.tables[2]=[]
            elif case=='multiplayer':f.glob[2]=2
            else:evaluate=lambda raw:float('nan')
            with self.subTest(case=case),self.assertRaises(Unsupported):self.run_case(f,meta,evaluate)

    def test_unrelated_event_unchanged(self):
        f,meta=potion_courier_case(self.k);f.tables[12][0][3]=self.k.vocab['event_option_key']['entries'].index('POTION_COURIER.pages.INITIAL.options.RANSACK')
        self.assertIsNone(self.run_case(f,meta,self.potion_score))

    def test_deadline_never_labels_unchecked_quantities_complete(self):
        f,meta=potion_courier_case(self.k)
        with self.assertRaisesRegex(Unsupported,'尚未完成'):
            assess_potion_courier(f,0,self.k,meta,self.potion_score,time.monotonic()-1,.4)
        from potion_portfolio import portfolio_candidates
        def interrupted(*args):
            yield next(portfolio_candidates(*args))
            raise Unsupported('尚未完成后续组合')
        with patch('potion_portfolio.portfolio_candidates',side_effect=interrupted):result=self.run_case(f,meta,self.potion_score)
        self.assertTrue(result['partial']);self.assertEqual(3,result['potions_taken'])
        self.assertEqual(1,result['candidates']);self.assertAlmostEqual(.46,result['pwin'])


if __name__=='__main__':unittest.main()
