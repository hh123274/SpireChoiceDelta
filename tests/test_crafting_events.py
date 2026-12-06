"""Crafting is a typed-card proxy; rider text is never an immediate effect."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge
from test_outcomes import public_case
from test_followups import request
from frame import Frame
from public_items import PublicItems
from outcome_rules import event_steps
from worker import assess


TYPES={'ATTACK':'POISONED_STAB','SKILL':'ANTICIPATE','POWER':'FOOTWORK'}
RIDERS=('CHAOS','CHOKING','CURIOUS','ENERGIZED','EXPERTISE','IMPROVEMENT','SAPPING','VIOLENCE','WISDOM')


def case(k,suffix='CHOOSE_CARD_TYPE.options.ATTACK',event='TINKER_TIME'):
    f,meta=public_case(k)
    f.tables[12][0][3]=k.vocab['event_option_key']['entries'].index(event+'.pages.'+suffix)
    f.tables[12][0][7:9]=[-1,-1]
    meta['public']['pools']['SILENT_CARD_POOL']=list(TYPES.values())
    return f,meta


class Scorer:
    def __init__(self,k,gains=None):self.k=k;self.gains=gains or {'POISONED_STAB':.05,'ANTICIPATE':-.03,'FOOTWORK':.12};self.states=[]
    def evaluate(self,raw,*args):
        f=Frame(raw);self.states.append(f)
        return .2+sum(c[3]*self.gains.get(self.k.name('card',c[4]),0) for c in f.tables[1])


class CraftingEventTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_every_type_adds_exactly_one_from_its_own_pool_without_free_skip(self):
        for kind,name in TYPES.items():
            with self.subTest(kind=kind):
                f,meta=case(self.k,'CHOOSE_CARD_TYPE.options.'+kind);before=f.encode(),copy.deepcopy(meta)
                scorer=Scorer(self.k)
                row=assess(request(f,[kind],meta),scorer,self.k)['rows'][0]
                self.assertAlmostEqual(scorer.gains[name]*100,row['delta_pp'])
                self.assertFalse(row['partial']);self.assertFalse(row['sampled'])
                self.assertEqual(2,len(scorer.states))
                self.assertEqual(5,scorer.states[1].tables[0][0][18])
                self.assertEqual(before,(f.encode(),meta))

    def test_accept_averages_best_type_expectation_in_each_actual_random_pair(self):
        f,meta=case(self.k,'INITIAL.options.CHOOSE_CARD_TYPE');meta['sampling_count']=1
        scorer=Scorer(self.k)
        row=assess(request(f,['accept'],meta),scorer,self.k)['rows'][0]
        self.assertAlmostEqual(100*(.05+.12+.12)/3,row['delta_pp'])
        self.assertFalse(row['partial']);self.assertFalse(row['sampled']);self.assertEqual(1,row['coverage'])
        self.assertEqual(4,len(scorer.states))
        self.assertNotAlmostEqual(12,row['delta_pp']) # the best type is not offered in one pair

    def test_rider_options_reuse_selected_type_and_never_apply_combat_text(self):
        for rider in RIDERS:
            with self.subTest(rider=rider):
                f,meta=case(self.k,'CHOOSE_RIDER.options.'+rider)
                meta['public']['tinker_time']={'chosen_card_type':'Power'}
                scorer=Scorer(self.k)
                row=assess(request(f,[rider],meta),scorer,self.k)['rows'][0]
                self.assertAlmostEqual(12,row['delta_pp'])
                self.assertFalse(row['partial'])
                before,after=scorer.states
                self.assertEqual(before.tables[0][0][:18],after.tables[0][0][:18])
                self.assertEqual(before.tables[0][0][19:],after.tables[0][0][19:])
                self.assertEqual(5,after.tables[0][0][18])
                self.assertTrue(all(c[5]==0 for c in after.tables[1]))

    def test_rider_missing_or_invalid_type_never_guesses_from_combat_description(self):
        for chosen in (None,'None','Curse'):
            f,meta=case(self.k,'CHOOSE_RIDER.options.CHAOS')
            meta['public']['tinker_time']={'chosen_card_type':chosen}
            row=assess(request(f,['chaos'],meta),Scorer(self.k),self.k)['rows'][0]
            self.assertIsNone(row['pwin']);self.assertIn('类型',row['note'])

    def test_type_expectation_uses_public_card_probabilities(self):
        f,meta=case(self.k)
        _,full=public_case(self.k);bank=PublicItems(f,full,self.k)
        names=[bank.pool(1,rarity=rarity,card_type='Attack')[0] for rarity in ('Common','Uncommon','Rare')]
        meta['public']['pools']['SILENT_CARD_POOL']=names
        scorer=Scorer(self.k,dict(zip(names,(.02,.1,.3))))
        row=assess(request(f,['weapon'],meta),scorer,self.k)['rows'][0]
        self.assertAlmostEqual(100*(.6*.02+.37*.1+.03*.3),row['delta_pp'])
        self.assertFalse(row['sampled']);self.assertEqual(4,len(scorer.states))

    def test_unknown_missing_candidate_preserves_partial_probability(self):
        f,meta=case(self.k)
        del meta['public']['cards'][:]
        row=assess(request(f,['weapon'],meta),Scorer(self.k),self.k)['rows'][0]
        self.assertIsNone(row['pwin'])

    def test_finished_continue_does_not_grant_the_crafted_card_again(self):
        f,meta=case(self.k);f.tables[15]=[[13,0,-1,-1,-1,0,0]]
        row=assess(request(f,['continue'],meta),Scorer(self.k),self.k)['rows'][0]
        self.assertEqual(0,row['delta_pp'])

    def test_colorful_philosophers_uses_three_rarity_rewards_and_matching_role_pool(self):
        f,meta=case(self.k,'INITIAL.options.SILENT','COLORFUL_PHILOSOPHERS')
        f.tables[2].append([12,0,-1,self.k.vocab['var_name']['entries'].index('Cards'),3,3,3,0])
        bank=PublicItems(f,meta,self.k);steps=event_steps(f,0,self.k,bank)
        self.assertEqual(['Common','Uncommon','Rare'],[s[1]['rarity'] for s in steps])
        self.assertTrue(all(s[0]=='reward' and s[1]['pool']=='SILENT_CARD_POOL' and s[1]['offered']==3 and s[1]['roll_upgrade'] for s in steps))
        self.assertTrue(all(not s[1]['can_skip'] for s in steps))
        # A full pool supports all three native rarity reward screens.
        _,full=public_case(self.k);meta['public']['pools']['SILENT_CARD_POOL']=full['public']['pools']['SILENT_CARD_POOL']
        meta['sampling_count']=1
        row=assess(request(f,['silent cards'],meta),Scorer(self.k),self.k)['rows'][0]
        self.assertIsNotNone(row['pwin'],row);self.assertTrue(row['sampled'])

    def test_colorful_unrevealed_rewards_do_not_replace_negative_card_gains_with_skip(self):
        f,meta=case(self.k,'INITIAL.options.SILENT','COLORFUL_PHILOSOPHERS')
        f.tables[2].append([12,0,-1,self.k.vocab['var_name']['entries'].index('Cards'),3,3,3,0])
        _,full=public_case(self.k)
        names=full['public']['pools']['SILENT_CARD_POOL']
        meta['public']['pools']['SILENT_CARD_POOL']=names
        meta['sampling_count']=1
        row=assess(request(f,['silent cards'],meta),Scorer(self.k,{name:-.01 for name in names}),self.k)['rows'][0]
        self.assertAlmostEqual(-3,row['delta_pp'])

    def test_colorful_missing_public_count_or_role_pool_does_not_make_up_a_reward(self):
        f,meta=case(self.k,'INITIAL.options.SILENT','COLORFUL_PHILOSOPHERS')
        row=assess(request(f,['silent'],meta),Scorer(self.k),self.k)['rows'][0]
        self.assertIsNone(row['pwin'])
        f.tables[2].append([12,0,-1,self.k.vocab['var_name']['entries'].index('Cards'),3,3,3,0])
        meta['public']['pools'].pop('SILENT_CARD_POOL')
        row=assess(request(f,['silent'],meta),Scorer(self.k),self.k)['rows'][0]
        self.assertIsNone(row['pwin'])


if __name__=='__main__':unittest.main()
