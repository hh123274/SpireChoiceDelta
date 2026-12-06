import copy
import random
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge
from test_outcomes import public_case
from test_requested_rules import duplicate_case
from test_followups import request
from frame import Frame,Projection
from public_items import PublicItems
from outcome_rules import relic_steps
from outcomes import OutcomeEvaluator
from worker import assess


def mirror_case(k,egg=False,bing=False):
    f,meta=duplicate_case(k,egg=egg,bing=bing)
    offered,_=public_case(k,['DOLLYS_MIRROR'])
    # Retain owned egg/Bing relics and replace the original offered relic.
    f.tables[6][0]=offered.tables[6][0]
    f.tables[12]=offered.tables[12];f.tables[15]=offered.tables[15]
    meta['public']['targets']['clone']=meta['public']['targets']['duplicate']
    return f,meta


def fur_case(k,count=2,nodes=4):
    f,meta=public_case(k,['FUR_COAT'])
    # This enum was omitted from the older minimal unit-test catalog.
    k.vocab.setdefault('enum:MapPointType',{'entries':['<PAD>','<UNK>','Unassigned','Unknown','Shop','Treasure','RestSite','Monster','Elite','Boss','Ancient']})
    typ=k.vocab['enum:MapPointType']['entries'].index('Monster')
    f.tables[10]=[[i,0,typ,3 if i==0 else 1,0,0] for i in range(nodes)]
    f.tables[11]=[[i,i+1] for i in range(nodes-1)]
    f.tables[2].append([6,0,-1,k.vocab['var_name']['entries'].index('Combats'),count,count,count,0])
    meta['public']['fur_coat_nodes']=[[i,0] for i in range(nodes)]
    return f,meta


class RemainingRelicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_mirror_copies_one_card_without_removing_original_and_preserves_egg_preview(self):
        f,meta=mirror_case(self.k,egg=True);bank=PublicItems(f,meta,self.k);state=Projection(f).build()
        before=f.encode(),copy.deepcopy(meta)
        target=next(t for t in bank.targets(state,'clone') if self.k.name('card',t[0].tables[1][t[1]][4])=='ANTICIPATE')
        out=bank.change(state,target,'clone')
        cards=[c for c in out.tables[1] if self.k.name('card',c[4])=='ANTICIPATE']
        self.assertEqual({(0,2),(1,1)},{(c[5],c[3]) for c in cards})
        self.assertEqual(5,out.tables[0][0][18]);self.assertEqual(before,(f.encode(),meta))

    def test_mirror_acquisition_hooks_add_only_one_selected_copy(self):
        f,meta=mirror_case(self.k,bing=True);bank=PublicItems(f,meta,self.k);state=Projection(f).build()
        target=bank.targets(state,'clone')[0];out=bank.change(state,target,'clone')
        self.assertEqual(6,out.tables[0][0][18])

    def test_mirror_shop_parent_compares_targets_and_keeps_cost(self):
        f,meta=mirror_case(self.k);f.glob[0]=7
        f.tables[12][0][0]=4;f.tables[12][0][3]=self.k.vocab['shop_section']['entries'].index('RELIC');f.tables[12][0][5]=25
        states=[]
        class Score:
            def evaluate(self,raw,*args):
                out=Frame(raw);states.append(out)
                return .2+out.tables[0][0][8]/1000+sum(c[3]*(.04 if c[5] else .01) for c in out.tables[1])
        row=assess(request(f,['mirror'],meta),Score(),self.k)['rows'][0]
        self.assertIsNotNone(row['pwin'],row);self.assertAlmostEqual(1.5,row['delta_pp'])
        self.assertTrue(all(s.tables[0][0][18]==5 and s.tables[0][0][8]==75 for s in states[1:]))

    def test_fur_coat_exact_uniform_subsets_mark_only_map_flags(self):
        f,meta=fur_case(self.k);before=f.encode(),copy.deepcopy(meta);bank=PublicItems(f,meta,self.k);states=[]
        def score(raw):
            out=Frame(raw);states.append(out)
            return .2+sum((i+1)*.01 for i,n in enumerate(out.tables[10]) if n[5]&1)
        result=OutcomeEvaluator(bank,score,time.monotonic()+10).run(Projection(f).build(),relic_steps('FUR_COAT',bank))
        self.assertEqual(6,len(states));self.assertAlmostEqual(.25,result.p);self.assertTrue(result.average)
        self.assertFalse(result.sampled);self.assertFalse(result.partial)
        self.assertEqual(6,len({tuple(i for i,n in enumerate(s.tables[10]) if n[5]&1) for s in states}))
        self.assertTrue(all(len(s.tables[6])==1 for s in states));self.assertEqual(before,(f.encode(),meta))

    def test_fur_coat_large_pool_samples_uniform_without_replacement(self):
        f,meta=fur_case(self.k,count=8,nodes=20);bank=PublicItems(f,meta,self.k);state=Projection(f).build()
        a,sampled=bank.fur_coat_branches(state,8,random.Random(42),16)
        b,_=bank.fur_coat_branches(state,8,random.Random(42),16)
        self.assertTrue(sampled);self.assertEqual(a,b);self.assertEqual(16,len(a))
        self.assertAlmostEqual(1,sum(w for _,w,_ in a))
        self.assertTrue(all(len(set(steps[0][1]))==8 for steps,_,_ in a))

    def test_fur_coat_uses_explicit_eligibility_preserves_other_quests(self):
        f,meta=fur_case(self.k,count=8);f.tables[10][0][5]=1;meta['public']['fur_coat_nodes']=[[1,0],[2,0]]
        bank=PublicItems(f,meta,self.k);states=[]
        OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+10).run(Projection(f).build(),relic_steps('FUR_COAT',bank))
        self.assertEqual([1,1,1,0],[n[5] for n in states[0].tables[10]])


if __name__=='__main__':unittest.main()
