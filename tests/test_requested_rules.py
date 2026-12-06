import copy
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from test_effect_coverage import knowledge,own,rest_frame
from test_followups import request
from test_rest_previews import card,encoded
from test_outcomes import public_case,Scorer
from frame import Frame,Projection
from choices import Unsupported
from public_items import PublicItems
from outcome_rules import event_steps
from outcomes import OutcomeEvaluator,gain_potion
from worker import assess


def duplicate_case(k,egg=False,bing=False):
    f,meta=public_case(k);f.tables[1]=[];f.tables[2]=[v for v in f.tables[2] if v[0]!=1]
    f.tables[12][0][3]=k.vocab['event_option_key']['entries'].index('REFLECTIONS.pages.INITIAL.options.SHATTER')
    f.tables[12][0][7:9]=[-1,-1]
    card(f,k,'ANTICIPATE',count=2)
    upgraded=card(f,k,'POISONED_STAB',level=1);f.tables[1][upgraded][12:14]=[2,3]
    card(f,k,'INJURY')
    f.tables[0][0][18]=4
    if egg:own(f,k,'TOXIC_EGG')
    if bing:own(f,k,'BING_BONG')
    child=f.clone();child.glob[:2]=[3,8];child.tables[15]=[]
    for i,c in enumerate(f.tables[1]):
        choice=child.import_item(f,1,i);child.tables[1][choice][0]=7;child.tables[1][choice][22]=i
        if egg and k.name('card',c[4])=='ANTICIPATE':preview=card(child,k,'ANTICIPATE',level=1,zone=9,link=choice)
        else:
            preview=child.import_item(f,1,i);child.tables[1][preview][0]=9;child.tables[1][preview][22]=choice
        child.tables[15].append([7,0,1,choice,-1,0,0])
    meta['public']['targets']['duplicate']={'frame':encoded(child),'labels':['copy']*len(child.tables[15])}
    curse=f.clone();i=card(curse,k,'BAD_LUCK',zone=7);curse.tables[15]=[[7,0,1,i,-1,0,0]]
    meta['public']['cards'].append({'frame':encoded(curse),'upgraded':False})
    return f,meta


def potion_case(k,shop=False,price=25):
    f=fixture(7 if shop else 4)
    names=[k.name('potion',int(i)) for i,p in k.catalog['potion'].items() if p.get('pool')=='SHARED_POTION_POOL'][:4]
    ids=[k.vocab['potion']['entries'].index(n) for n in names]
    f.tables[7]=[[0,1,i,p,0,-1,0] for i,p in enumerate(ids[:3])]+[[0,2,0,ids[3],0,-1,0]]
    key=k.vocab['shop_section' if shop else 'enum:RewardType']['entries'].index('POTION' if shop else 'Potion')
    f.tables[12]=[[4 if shop else 3,0,0,key,25 if shop else 1,price if shop else -1,-1,7,3,-1,-1,0,-1,0]]
    # The original advisor only has Proceed; replacement is an appended preview.
    f.tables[15]=[[13,0,-1,-1,-1,0,0],[11,0,12,0,-1,0,0]]
    return f,{'potion_replacements':[1]},ids


class PotionScorer:
    def __init__(self,ids):self.ids=ids;self.states=[]
    def evaluate(self,raw,*args):
        f=Frame(raw);self.states.append(f);held=frozenset(r[3] for r in f.tables[7]);a,b,c,new=self.ids
        values={frozenset():.4,frozenset((a,b,c)):.6,frozenset((b,c)):.5,frozenset((a,c)):.58,frozenset((a,b)):.48,
                frozenset((a,c,new)):.69,frozenset((b,c,new)):.99,frozenset((a,b,new)):.7}
        return values[held]+(f.tables[0][0][8]-100)*.001


class RequestedRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_copy_entire_deck_preserves_counts_upgrades_enchantments_then_one_curse(self):
        f,meta=duplicate_case(self.k);before=f.encode(),copy.deepcopy(meta);states=[];bank=PublicItems(f,meta,self.k)
        OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+5).run(Projection(f).build(),event_steps(f,0,self.k,bank))
        self.assertEqual(1,len(states));out=states[0]
        self.assertEqual(9,out.tables[0][0][18])
        for old in f.tables[1]:
            matches=[c for c in out.tables[1] if c[4]==old[4]]
            self.assertEqual(1,len(matches));self.assertEqual(old[3]*2,matches[0][3]);self.assertEqual(old[5],matches[0][5]);self.assertEqual(old[12:14],matches[0][12:14])
        self.assertEqual(1,sum(c[3] for c in out.tables[1] if self.k.name('card',c[4])=='BAD_LUCK'))
        self.assertEqual(before,(f.encode(),meta))

    def test_duplicate_egg_preview_only_upgrades_new_copies(self):
        f,meta=duplicate_case(self.k,egg=True);bank=PublicItems(f,meta,self.k);states=[]
        OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+5).run(Projection(f).build(),event_steps(f,0,self.k,bank))
        cards=[c for c in states[0].tables[1] if self.k.name('card',c[4])=='ANTICIPATE']
        self.assertEqual({(0,2),(1,2)},{(c[5],c[3]) for c in cards})

    def test_duplicate_uses_original_deck_snapshot_with_acquisition_hooks(self):
        f,meta=duplicate_case(self.k,bing=True);bank=PublicItems(f,meta,self.k);states=[]
        OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+5).run(Projection(f).build(),event_steps(f,0,self.k,bank))
        self.assertEqual(14,states[0].tables[0][0][18]) # 4 original + 8 copies + 2 curse acquisitions.

    def test_incomplete_duplicate_preview_is_rejected(self):
        f,meta=duplicate_case(self.k);meta['public']['targets']['duplicate']['empty']=True;bank=PublicItems(f,meta,self.k)
        with self.assertRaisesRegex(Unsupported,'全部牌组'):
            OutcomeEvaluator(bank,lambda raw:.5,time.monotonic()+5).run(Projection(f).build(),event_steps(f,0,self.k,bank))

    def test_replacement_selects_best_combination_instead_of_weakest_discard(self):
        f,meta,ids=potion_case(self.k);before=f.encode();scorer=PotionScorer(ids)
        result=assess(request(f,['leave','replace'],meta),scorer,self.k);row=result['rows'][1]
        self.assertEqual(1,row['potion_replacements']);self.assertAlmostEqual(.99,row['pwin'])
        self.assertAlmostEqual(-20,row['discard_delta_pp']);self.assertAlmostEqual(59,row['gain_delta_pp'])
        self.assertAlmostEqual(row['delta_pp'],row['discard_delta_pp']+row['gain_delta_pp'])
        self.assertTrue(all(len(s.tables[7])<=3 for s in scorer.states));self.assertEqual(before,f.encode())

    def test_shop_replacement_keeps_cost_and_telescope_identity(self):
        f,meta,ids=potion_case(self.k,shop=True);row=assess(request(f,['leave','replace'],meta),PotionScorer(ids),self.k)['rows'][1]
        self.assertAlmostEqual(.965,row['pwin']);self.assertAlmostEqual(-2.5,row['cost_delta_pp'])
        self.assertAlmostEqual(row['delta_pp'],sum(row[n] for n in ('cost_delta_pp','discard_delta_pp','gain_delta_pp')))

    def test_locked_potion_needs_explicit_replacement_preview(self):
        f,_,ids=potion_case(self.k);row=assess(request(f,['leave','locked']),PotionScorer(ids),self.k)['rows'][1]
        self.assertIsNone(row['pwin'])

    def test_known_potion_with_space_has_clear_refill_intermediate(self):
        f,_,ids=potion_case(self.k);p=Projection(f);p.potions.remove(1);state=p.build()
        out,cleared,old=gain_potion(state,f,3,self.k,lambda raw:.5,time.monotonic()+5)
        self.assertIsNone(old);self.assertEqual([],cleared.tables[7]);self.assertEqual({ids[0],ids[2],ids[3]},{r[3] for r in out.tables[7]})

    def test_tiny_mailbox_rest_still_heals_with_full_potion_slots(self):
        f=rest_frame(self.k,'HEAL',{'Heal':24});own(f,self.k,'TINY_MAILBOX')
        potions,_,_=potion_case(self.k);f.tables[7]=potions.tables[7][:3]
        states=[]
        class Recorder:
            def evaluate(self,raw,*args):states.append(Frame(raw));return Frame(raw).tables[0][0][5]/100
        _,meta=public_case(self.k)
        row=assess(request(f,['rest'],meta),Recorder(),self.k)['rows'][0]
        self.assertTrue(row['random_potion_rule']);self.assertNotIn('random_potion_bonus_pp',row)
        self.assertAlmostEqual(24,row['delta_pp'])
        self.assertTrue(any(s.tables[7]==f.tables[7] for s in states))


if __name__=='__main__':unittest.main()
