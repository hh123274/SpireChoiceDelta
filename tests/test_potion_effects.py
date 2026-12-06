import copy
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from test_effect_coverage import knowledge,own
from test_followups import request
from test_outcomes import public_case
from choices import project_choice,Unsupported
from frame import Frame,Projection
from outcome_rules import event_steps
from public_items import PublicItems
from outcomes import OutcomeEvaluator
from worker import assess


def held_potion(f,k,name,slot=0):
    i=len(f.tables[7]);f.tables[7].append([f.seat,1,slot,k.vocab['potion']['entries'].index(name),0,-1,0])
    return i


def potion_trade_case(k,stone=False):
    f,meta=public_case(k);f.tables[7]=[]
    held_potion(f,k,'FRUIT_JUICE',0);held_potion(f,k,'BLOOD_POTION',2)
    key='STONE_OF_ALL_TIME.pages.INITIAL.options.LIFT' if stone else 'THE_FUTURE_OF_POTIONS.pages.INITIAL.options.POTION'
    f.tables[12][0][2]=1;f.tables[12][0][3]=k.vocab['event_option_key']['entries'].index(key)
    f.tables[12][0][7:9]=[-1,-1]
    info={'slot':2,'potion':'BLOOD_POTION'}
    if stone:
        f.tables[2].append([12,0,-1,k.vocab['var_name']['entries'].index('DrinkMaxHpGain'),9,9,9,2])
    else:info.update(card_type='Skill',rarity='Common')
    meta['public']['potion_payments' if stone else 'future_potions']={'1':info}
    return f,meta


class PotionEffectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_blood_potion_consumes_only_selected_bottle_and_truncates_healing(self):
        for kind in (1,4,6,7,8,9):
            with self.subTest(kind=kind):
                f=fixture(kind);held_potion(f,self.k,'FRUIT_JUICE',0);i=held_potion(f,self.k,'BLOOD_POTION',2)
                f.tables[0][0][6]=83;f.tables[15]=[[4,0,7,i,-1,0,0]];before=f.encode()
                out,_=project_choice(f,0,self.k)
                self.assertEqual([56,83],out.tables[0][0][5:7])
                self.assertEqual(['FRUIT_JUICE'],[self.k.name('potion',r[3]) for r in out.tables[7]])
                self.assertEqual(before,f.encode())

    def test_full_health_blood_potion_still_costs_the_bottle(self):
        f=fixture(1);i=held_potion(f,self.k,'BLOOD_POTION');f.tables[0][0][5]=80;f.tables[15]=[[4,0,7,i,-1,0,0]]
        out,_=project_choice(f,0,self.k)
        self.assertEqual(80,out.tables[0][0][5]);self.assertEqual([],out.tables[7])

    def test_fruit_juice_uses_observed_base_value_for_max_hp_and_healing(self):
        f=fixture(1);i=held_potion(f,self.k,'FRUIT_JUICE');f.tables[15]=[[4,0,7,i,-1,0,0]]
        f.tables[2].append([7,i,-1,self.k.vocab['var_name']['entries'].index('MaxHp'),17,9,9,0])
        out,_=project_choice(f,0,self.k)
        self.assertEqual([49,89],out.tables[0][0][5:7]);self.assertEqual([],out.tables[7])

    def test_potion_use_does_not_add_combat_only_relic_buffs(self):
        f=fixture(1);i=held_potion(f,self.k,'BLOOD_POTION');f.tables[15]=[[4,0,7,i,-1,0,0]]
        own(f,self.k,'REPTILE_TRINKET');belt=own(f,self.k,'BELT_BUCKLE');f.tables[6][belt][5]=3
        out,_=project_choice(f,0,self.k)
        self.assertEqual([],out.tables[4]);self.assertEqual(2,out.tables[6][belt][5]);self.assertEqual(56,out.tables[0][0][5])

    def test_unmodeled_potion_or_multiplayer_use_remains_explicitly_unavailable(self):
        f=fixture(1);i=held_potion(f,self.k,'BLOCK_POTION');f.tables[15]=[[4,0,7,i,-1,0,0]]
        with self.assertRaisesRegex(Unsupported,'局外使用效果'):project_choice(f,0,self.k)
        f.tables[7][i][3]=self.k.vocab['potion']['entries'].index('BLOOD_POTION');f.glob[2]=2
        with self.assertRaisesRegex(Unsupported,'联机'):project_choice(f,0,self.k)

    def test_future_potion_trade_discards_exact_slot_and_compares_upgraded_filtered_reward(self):
        f,meta=potion_trade_case(self.k);before=f.encode(),copy.deepcopy(meta);states=[]
        class Scorer:
            def evaluate(self,raw,*args):
                s=Frame(raw);states.append(s);return .4+sum(c[3]*c[5] for c in s.tables[1])/100
        row=assess(request(f,['trade'],meta),Scorer(),self.k)['rows'][0]
        self.assertIsNotNone(row['pwin'],row);self.assertEqual('mean',row['aggregation']);self.assertAlmostEqual(.41,row['pwin'])
        for s in states[1:]:
            self.assertEqual(['FRUIT_JUICE'],[self.k.name('potion',r[3]) for r in s.tables[7]])
            for c in s.tables[1]:
                if c[5]:
                    card=self.k.catalog['card'][str(c[4])][0]
                    self.assertEqual('Common',card['rarity']);self.assertEqual('Skill',card['type'])
        self.assertEqual(before,(f.encode(),meta))

    def test_future_potion_trade_missing_or_stale_payment_data_is_not_free_reward(self):
        for missing in ('slot','card_type'):
            f,meta=potion_trade_case(self.k);del meta['public']['future_potions']['1'][missing]
            bank=PublicItems(f,meta,self.k)
            with self.assertRaises(Unsupported):event_steps(f,0,self.k,bank)
        f,meta=potion_trade_case(self.k);meta['public']['future_potions']['1']['potion']='FRUIT_JUICE'
        with self.assertRaises(Unsupported):event_steps(f,0,self.k,PublicItems(f,meta,self.k))

    def test_stone_lift_discards_named_potion_without_applying_its_drink_effect(self):
        f,meta=potion_trade_case(self.k,stone=True);before=f.encode();states=[]
        class Scorer:
            def evaluate(self,raw,*args):states.append(Frame(raw));return .5
        row=assess(request(f,['lift'],meta),Scorer(),self.k)['rows'][0]
        self.assertIsNotNone(row['pwin'],row)
        self.assertEqual([49,89],states[-1].tables[0][0][5:7])
        self.assertEqual(['FRUIT_JUICE'],[self.k.name('potion',r[3]) for r in states[-1].tables[7]])
        self.assertEqual(before,f.encode())


if __name__=='__main__':unittest.main()
