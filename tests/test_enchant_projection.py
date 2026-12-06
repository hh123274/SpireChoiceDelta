"""Enchanting evaluates the full changed card; it is not a card acquisition."""
import copy
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge,own
from test_outcomes import public_case
from test_rest_previews import card,encoded
from test_followups import request
from frame import Frame,Projection
from choices import project_choice
from public_items import PublicItems
from outcome_rules import relic_steps
from outcome_rules import reward
from outcomes import OutcomeEvaluator
from worker import assess
from choices import Unsupported


def full_enchant_case(k,relic='GNARLED_HAMMER',enchantment='SHARP',cards=None,hooks=False):
    f,meta=public_case(k,[relic]);f.tables[1]=[];f.tables[2]=[v for v in f.tables[2] if v[0]!=1]
    for name,level,count in cards or [('STRIKE_SILENT',1,2),('POISONED_STAB',0,1)]:
        card(f,k,name,level=level,count=count)
    f.tables[0][0][18]=sum(c[3] for c in f.tables[1])
    if hooks:
        own(f,k,'BING_BONG');own(f,k,'LUCKY_FYSH')
    child=f.clone();child.glob[:2]=[3,9];child.glob[27:29]=[1,1];child.tables[15]=[];previews=[]
    for i,c in enumerate(f.tables[1]):
        before=child.import_item(f,1,i);child.tables[1][before][0]=7;child.tables[1][before][22]=i
        after=child.import_item(f,1,i);child.tables[1][after][0]=9;child.tables[1][after][22]=before
        child.tables[1][after][12:14]=[k.vocab['enchantment']['entries'].index(enchantment),2]
        # A concrete Sharp preview includes its modified Damage variable too.
        for v in child.variables(1,after):
            if enchantment=='SHARP' and k.name('var_name',v[3])=='Damage':v[4:7]=[n+2 for n in v[4:7]]
        child.tables[15].append([7,0,1,before,-1,0,0]);previews.append(after)
    meta['public']['targets'][relic]={'frame':encoded(child),'labels':['first','second']}
    return f,meta,child,previews


class EnchantProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_exact_changed_card_keeps_upgrade_cost_variables_and_remaining_plain_copy(self):
        f,meta,child,previews=full_enchant_case(self.k);before=f.encode(),copy.deepcopy(meta),child.encode()
        bank=PublicItems(f,meta,self.k);state=Projection(f).build();target=bank.targets(state,'GNARLED_HAMMER')[0]
        out=bank.change(state,target,'enchant')
        modified=[(i,c) for i,c in enumerate(out.tables[1]) if c[12]>1]
        self.assertEqual(1,len(modified));i,row=modified[0]
        self.assertEqual(child.card_key(previews[0]),out.card_key(i))
        self.assertEqual(child.tables[1][previews[0]][4:18],row[4:18])
        self.assertEqual(1,row[3]);self.assertEqual(3,out.tables[0][0][18])
        plain=[c for c in out.tables[1] if c[4]==row[4] and c[12]<=1]
        self.assertEqual(1,len(plain));self.assertEqual(1,plain[0][3]);self.assertEqual(1,plain[0][5])
        self.assertEqual(before,(f.encode(),meta,child.encode()))

    def test_direct_selection_matches_parent_changed_card_without_add_remove_hooks(self):
        f,meta,child,_=full_enchant_case(self.k,hooks=True)
        bank=PublicItems(f,meta,self.k);state=Projection(f).build()
        out=bank.change(state,bank.targets(state,'GNARLED_HAMMER')[0],'enchant')
        direct,_=project_choice(child,0,self.k)
        self.assertEqual(out.encode(),direct.encode())
        self.assertEqual(3,direct.tables[0][0][18]);self.assertEqual(100,direct.tables[0][0][8])
        self.assertEqual(1,sum(c[3] for c in direct.tables[1] if c[12]>1))

    def test_event_entrance_uses_highest_actual_enchanted_card_prediction(self):
        f,meta,child,_=full_enchant_case(self.k)
        key='SELF_HELP_BOOK.pages.INITIAL.options.READ_THE_BACK'
        f.tables[12][0][2:4]=[7,self.k.vocab['event_option_key']['entries'].index(key)]
        f.tables[12][0][7:9]=[-1,-1]
        f.tables[2].append([12,0,-1,self.k.vocab['var_name']['entries'].index('Enchantment1Amount'),2,2,2,2])
        followups={'followups':{'enchant:7':{'frame':encoded(child),'labels':['first','second']}}}
        class Score:
            def evaluate(self,raw,*args):
                out=Frame(raw)
                return .3+sum(c[3]*(.04 if c[5] else .12) for c in out.tables[1] if c[12]>1)
        row=assess(request(f,['enchant'],followups),Score(),self.k)['rows'][0]
        individual=assess(request(child,['first','second']),Score(),self.k)['rows']
        self.assertAlmostEqual(max(r['pwin'] for r in individual),row['pwin'])
        self.assertAlmostEqual(.42,row['pwin']);self.assertEqual('second',row['best_followup'])

    def test_random_enchant_averages_physical_targets_not_best_target(self):
        f,meta,_,_=full_enchant_case(self.k,'BEAUTIFUL_BRACELET','SWIFT')
        f.tables[2].append([6,0,-1,self.k.vocab['var_name']['entries'].index('Cards'),1,1,1,0])
        bank=PublicItems(f,meta,self.k);states=[]
        def score(raw):
            out=Frame(raw);states.append(out)
            return .4+sum(c[3]*(.06 if c[5] else .24) for c in out.tables[1] if c[12]>1)
        result=OutcomeEvaluator(bank,score,time.monotonic()+5).run(Projection(f).build(),relic_steps('BEAUTIFUL_BRACELET',bank))
        self.assertAlmostEqual(.52,result.p);self.assertTrue(result.average);self.assertFalse(result.sampled)
        self.assertTrue(all(sum(c[3] for c in s.tables[1] if c[12]>1)==1 for s in states))
        self.assertTrue(all(s.tables[0][0][18]==3 for s in states))

    def test_enchant_all_preserves_each_upgraded_and_unupgraded_copy(self):
        cards=[('DEFEND_SILENT',1,2),('DEFEND_SILENT',0,1)]
        f,meta,_,_=full_enchant_case(self.k,'PAELS_CLAW','GOOPY',cards);bank=PublicItems(f,meta,self.k);states=[]
        OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+5).run(Projection(f).build(),relic_steps('PAELS_CLAW',bank))
        self.assertEqual(1,len(states));out=states[0]
        self.assertEqual({(1,2),(0,1)},{(c[5],c[3]) for c in out.tables[1]})
        self.assertTrue(all(c[12]==self.k.vocab['enchantment']['entries'].index('GOOPY') for c in out.tables[1]))
        self.assertEqual(3,out.tables[0][0][18])

    def test_missing_changed_card_does_not_silently_score_the_bare_card(self):
        _,_,child,_=full_enchant_case(self.k)
        child.tables[1]=[c for c in child.tables[1] if c[0]!=9]
        # Remove dangling variable rows; maintain coherent public choice links.
        child.tables[2]=[v for v in child.tables[2] if v[0]!=1]
        choice=next(i for i,c in enumerate(child.tables[1]) if c[0]==7);child.tables[15]=[[7,0,1,choice,-1,0,0]]
        class Score:
            def evaluate(self,*args):return .5
        row=assess(request(child,['missing preview']),Score(),self.k)['rows'][0]
        self.assertIsNone(row['pwin']);self.assertIn('预览',row['note'])

    def test_empty_event_enchant_keeps_public_payment_instead_of_requiring_a_target(self):
        f,_,_,_=full_enchant_case(self.k)
        key='WATERLOGGED_SCRIPTORIUM.pages.INITIAL.options.TENTACLE_QUILL'
        f.tables[12][0][3]=self.k.vocab['event_option_key']['entries'].index(key);f.tables[12][0][7:9]=[-1,-1]
        f.tables[2].append([12,0,-1,self.k.vocab['var_name']['entries'].index('Gold'),20,20,20,2])
        metadata={'followups':{'enchant:0':{'frame':encoded(f),'labels':[],'empty':True}}}
        class Gold:
            def evaluate(self,raw,*args):return .3+Frame(raw).tables[0][0][8]/1000
        row=assess(request(f,['empty enchant'],metadata),Gold(),self.k)['rows'][0]
        self.assertAlmostEqual(-2,row['delta_pp']);self.assertIn('没有可附魔的牌',row['note'])

    def test_unrevealed_rewards_do_not_erase_owned_reward_enchantment_modifiers(self):
        for name in ('GLITTER','WING_CHARM','SILKEN_TRESS'):
            with self.subTest(name=name):
                f,meta=public_case(self.k);own(f,self.k,name);bank=PublicItems(f,meta,self.k)
                def forbidden(raw):raise AssertionError('A bare random reward must not reach the model')
                with self.assertRaisesRegex(Unsupported,'附魔生成效果'):
                    OutcomeEvaluator(bank,forbidden,time.monotonic()+5).run(Projection(f).build(),[reward()])

    def test_used_reward_modifier_does_not_block_and_revealed_enchanted_card_is_retained(self):
        f,meta=public_case(self.k);own(f,self.k,'SILKEN_TRESS',flags=1);bank=PublicItems(f,meta,self.k)
        result=OutcomeEvaluator(bank,lambda raw:.5,time.monotonic()+5,samples=1).run(Projection(f).build(),[reward()])
        self.assertEqual(.5,result.p);self.assertFalse(result.partial)
        _,_,child,previews=full_enchant_case(self.k)
        child.glob[:2]=[5,0];card_row=previews[0];child.tables[1][card_row][0]=8
        child.tables[15]=[[12,0,1,card_row,-1,0,0]];own(child,self.k,'GLITTER')
        out,_=project_choice(child,0,self.k)
        matched=[i for i,c in enumerate(out.tables[1]) if c[12]>1]
        self.assertEqual(1,len(matched));self.assertEqual(child.card_key(card_row),out.card_key(matched[0]))


if __name__=='__main__':unittest.main()
