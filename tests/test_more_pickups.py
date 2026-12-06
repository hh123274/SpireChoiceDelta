import copy
import sys
import time
import unittest
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge,own
from test_outcomes import public_case
from test_followups import request
from test_rest_previews import encoded
from frame import Frame,Projection
from public_items import PublicItems
from outcome_rules import relic_steps
from outcomes import OutcomeEvaluator
from worker import assess
from choices import Unsupported
from relics import relic_effects


def enchant_shop_case(k,name):
    f,meta=public_case(k,[name]);f.glob[0]=7
    f.tables[12][0][0]=4;f.tables[12][0][3]=k.vocab['shop_section']['entries'].index('RELIC');f.tables[12][0][5]=25
    child=f.clone();child.glob[:2]=[3,9];child.tables[15]=[]
    # Target eligibility and concrete enchantment previews originate in the
    # C# game APIs. Keep only the exact intended options in this fixture.
    for i,c in enumerate(f.tables[1]):
        if name in ('GNARLED_HAMMER','PUNCH_DAGGER') and k.catalog['card'][str(c[4])][0]['type']!='Attack':continue
        choice=child.import_item(f,1,i);child.tables[1][choice][0]=7;child.tables[1][choice][22]=i
        preview=child.import_item(f,1,i);child.tables[1][preview][0]=9;child.tables[1][preview][22]=choice
        child.tables[1][preview][12:14]=[2,3]
        child.tables[15].append([7,0,1,choice,-1,0,0])
    meta['public']['targets'][name]={'frame':encoded(child),'labels':['enchant']*len(child.tables[15])}
    return f,meta


class MorePickupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_map_replacement_remains_explicitly_unsupported(self):
        f,_=public_case(self.k,['GOLDEN_COMPASS'])
        with self.assertRaisesRegex(Unsupported,'重建第二幕地图'):
            relic_effects(f,0,self.k)

    def test_fragrant_mushroom_keeps_damage_and_averages_physical_upgrade_combinations(self):
        f,meta=public_case(self.k,['FRAGRANT_MUSHROOM']);before=f.encode(),copy.deepcopy(meta);states=[]
        def score(raw):
            out=Frame(raw);states.append(out)
            anticipates=sum(c[3] for c in out.tables[1] if c[5] and self.k.name('card',c[4])=='ANTICIPATE')
            return .2+out.tables[0][0][5]/1000+(.12 if anticipates==2 else 0)
        bank=PublicItems(f,meta,self.k)
        result=OutcomeEvaluator(bank,score,time.monotonic()+10).run(Projection(f).build(),relic_steps('FRAGRANT_MUSHROOM',bank))
        self.assertAlmostEqual(.245,result.p);self.assertFalse(result.partial);self.assertFalse(result.sampled)
        self.assertTrue(all(s.tables[0][0][5]==25 for s in states))
        self.assertTrue(all(sum(c[3] for c in s.tables[1] if c[5])==2 for s in states))
        self.assertEqual(before,(f.encode(),meta))

    def test_mushroom_applies_existing_damage_reduction_hook(self):
        f,meta=public_case(self.k,['FRAGRANT_MUSHROOM']);own(f,self.k,'TUNGSTEN_ROD');states=[];bank=PublicItems(f,meta,self.k)
        OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+10).run(Projection(f).build(),relic_steps('FRAGRANT_MUSHROOM',bank))
        self.assertTrue(all(s.tables[0][0][5]==26 for s in states))

    def test_orrery_counts_all_five_separate_rewards_and_keeps_skip(self):
        f,meta=public_case(self.k,['ORRERY']);meta['public']['pools']['SILENT_CARD_POOL']=['ANTICIPATE'];bank=PublicItems(f,meta,self.k)
        state=Projection(f).build();before=f.encode(),copy.deepcopy(meta)
        def count(raw):return sum(c[3] for c in Frame(raw).tables[1])
        beneficial=OutcomeEvaluator(bank,lambda raw:.2+.02*count(raw),time.monotonic()+10,samples=1).run(state,relic_steps('ORRERY',bank))
        harmful=OutcomeEvaluator(bank,lambda raw:.8-.02*count(raw),time.monotonic()+10,samples=1).run(state,relic_steps('ORRERY',bank))
        self.assertAlmostEqual(.38,beneficial.p);self.assertAlmostEqual(.72,harmful.p)
        self.assertFalse(beneficial.partial);self.assertTrue(beneficial.average);self.assertEqual(before,(f.encode(),meta))

    def test_orrery_deep_choices_finish_one_outcome_before_slicing_budget(self):
        f,meta=public_case(self.k,['ORRERY']);bank=PublicItems(f,meta,self.k)
        clock=[0.]
        def tick():clock[0]+=.0001;return clock[0]
        evaluator=OutcomeEvaluator(bank,lambda raw:.5,.04)
        with patch('outcomes.time.monotonic',tick):
            result=evaluator.run(Projection(f).build(),relic_steps('ORRERY',bank))
        self.assertGreater(evaluator.leaves,0);self.assertAlmostEqual(.5,result.p)
        self.assertTrue(result.partial);self.assertTrue(result.sampled)
        self.assertGreater(result.coverage,0);self.assertLess(result.coverage,1)
        self.assertLess(clock[0],.045) # Bounded loop unwinding after the option deadline.

    def test_shop_enchants_keep_price_and_choose_real_targets(self):
        for name,count in [('GNARLED_HAMMER',1),('KIFUDA',3),('PUNCH_DAGGER',1),('ROYAL_STAMP',1)]:
            with self.subTest(name=name):
                f,meta=enchant_shop_case(self.k,name);before=f.encode(),copy.deepcopy(meta)
                class Score:
                    def evaluate(self,raw,*args):
                        out=Frame(raw)
                        return .2+out.tables[0][0][8]/1000+.03*sum(c[3] for c in out.tables[1] if c[12]==2)
                row=assess(request(f,[name],meta),Score(),self.k)['rows'][0]
                self.assertIsNotNone(row['pwin'],row);self.assertAlmostEqual(count*3-2.5,row['delta_pp'])
                self.assertEqual(before,(f.encode(),meta))

    def test_up_to_three_enchants_can_choose_none_but_single_target_is_required(self):
        class Score:
            def evaluate(self,raw,*args):
                out=Frame(raw)
                return .5+out.tables[0][0][8]/1000-.03*sum(c[3] for c in out.tables[1] if c[12]==2)
        for name,expected in [('GNARLED_HAMMER',-2.5),('KIFUDA',-2.5),('PUNCH_DAGGER',-5.5),('ROYAL_STAMP',-5.5)]:
            with self.subTest(name=name):
                f,meta=enchant_shop_case(self.k,name);row=assess(request(f,[name],meta),Score(),self.k)['rows'][0]
                self.assertIsNotNone(row['pwin'],row);self.assertAlmostEqual(expected,row['delta_pp'])


if __name__=='__main__':unittest.main()
