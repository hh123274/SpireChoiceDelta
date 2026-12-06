import base64
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture,FakeKnowledge
from frame import Frame,Projection
from choices import Knowledge,project_choice,Unsupported
from worker import assess


class Names(FakeKnowledge):
    def name(self,cat,i):
        extra={('rest_option',3):'SMITH',('shop_section',3):'CARD_REMOVAL',('card_reward_alt',4):'SKIP'}
        return extra.get((cat,i),super().name(cat,i))


def parent_and_child(kind=8,sub=7):
    parent=fixture(kind)
    parent.tables[1][1][0]=6;parent.tables[0][0][18]=2
    parent.tables[12]=[[2,0,0,3,0,75,-1,-1,-1,-1,-1,0,-1,0]]
    parent.tables[15]=[[11,0,12,0,-1,0,0]]
    child=parent.clone();child.glob[0]=3;child.glob[1]=sub
    child.glob[27:30]=[1,1,0]
    child.tables[12]=[];child.tables[15]=[]
    for i in range(2):
        row=child.tables[1][i][:];row[0]=7;row[22]=i
        child.tables[1].append(row)
        child.tables[15].append([7,0,1,2+i,-1,0,0])
    if sub==7:
        for i in range(2):
            row=child.tables[1][2+i][:];row[0]=9;row[5]=1;row[22]=2+i
            child.tables[1].append(row)
    return parent,child


def request(frame,labels,meta=None):
    return {'serial':1,'frame':base64.b64encode(frame.encode()).decode(),'game':'test',
            'labels':labels,'model_file':'test.pt','version':1,'meta':meta or {}}


class Scorer:
    def evaluate(self,raw,game,expected):
        f=Frame(raw)
        # Deliberately non-policy score, with different upgrade benefits and gold cost.
        return .3+.001*f.tables[0][0][8]+sum((.06 if c[4]==10 else .14)*c[5]*c[3] for c in f.tables[1])


class FollowupTests(unittest.TestCase):
    def test_rest_best_equals_max_of_individual_upgrade_previews(self):
        parent,child=parent_and_child()
        meta={'followups':{'upgrade':{'frame':base64.b64encode(child.encode()).decode(),'labels':['first','second']}}}
        before=parent.encode(),child.encode()
        result=assess(request(parent,['smith'],meta),Scorer(),Names())
        individual=assess(request(child,['first','second']),Scorer(),Names())
        self.assertEqual('second',result['rows'][0]['best_followup'])
        self.assertAlmostEqual(14,result['rows'][0]['delta_pp'])
        self.assertEqual(max(r['pwin'] for r in individual['rows']),result['rows'][0]['pwin'])
        self.assertEqual(before,(parent.encode(),child.encode()))

    def test_shop_remove_best_includes_price_once(self):
        parent,child=parent_and_child(7,10)
        meta={'followups':{'remove':{'frame':base64.b64encode(child.encode()).decode(),'labels':['first','second']}}}
        result=assess(request(parent,['remove'],meta),Scorer(),Names())
        self.assertAlmostEqual(-7.5,result['rows'][0]['delta_pp'])

    def test_event_upgrade_best_includes_its_cost(self):
        parent,child=parent_and_child(6)
        parent.tables[12][0][3]=2
        k=Names();k.texts={'events':{'TEST.description':'Pay 20 Gold. Upgrade a card in your Deck.'}}
        meta={'followups':{'upgrade':{'frame':base64.b64encode(child.encode()).decode(),'labels':['first','second']}}}
        result=assess(request(parent,['pay and smith'],meta),Scorer(),k)
        self.assertAlmostEqual(12,result['rows'][0]['delta_pp'])
        self.assertEqual('second',result['rows'][0]['best_followup'])

    def test_partial_candidates_are_labelled_partial(self):
        parent,child=parent_and_child()
        child.tables[1].pop() # one upgrade preview is unavailable
        meta={'followups':{'upgrade':{'frame':base64.b64encode(child.encode()).decode(),'labels':['first','second']}}}
        row=assess(request(parent,['smith'],meta),Scorer(),Names())['rows'][0]
        self.assertTrue(row['partial']);self.assertEqual('first',row['best_followup'])

    def test_stale_nested_frame_is_rejected(self):
        parent,child=parent_and_child();child.header[6]+=1
        meta={'followups':{'upgrade':{'frame':base64.b64encode(child.encode()).decode(),'labels':['first','second']}}}
        row=assess(request(parent,['smith'],meta),Scorer(),Names())['rows'][0]
        self.assertIsNone(row['pwin']);self.assertIn('过期',row['note'])

    def test_reward_skip_is_an_option_action_in_real_protocol(self):
        f=fixture();f.tables[12]=[[5,0,0,4,0,-1,-1,-1,-1,-1,-1,0,-1,0]]
        f.tables[15]=[[11,0,12,0,-1,0,0],[12,0,1,1,-1,0,0]]
        row=assess(request(f,['skip','pick']),Scorer(),Names())['rows'][0]
        self.assertEqual(0,row['delta_pp'])

    def test_choose_a_card_allows_zero_minimum(self):
        f=fixture(3);f.glob[1]=12;f.glob[27:30]=[0,1,0]
        f.tables[1][1][0]=7;f.tables[15]=[[7,0,1,1,-1,0,0]]
        out,_=project_choice(f,0,Names())
        self.assertEqual(2,out.tables[0][0][18])

    def test_deck_link_matches_unpowered_selection_preview(self):
        _,child=parent_and_child(sub=10)
        child.tables[1][2][6]=99 # UI preview differs, explicit deck link is authoritative
        out,_=project_choice(child,0,Names())
        self.assertEqual([11],[c[4] for c in out.tables[1]])

    def test_pending_upgrade_confirmation_keeps_selected_effect(self):
        _,child=parent_and_child();child.tables[1][3][24]=1;child.glob[29]=1
        child.tables[15]=[[8,0,-1,-1,-1,0,0]]
        out,_=project_choice(child,0,Names())
        self.assertEqual(1,next(c for c in out.tables[1] if c[4]==11)[5])

    def test_no_reachable_map_still_compares_card_rewards(self):
        f=fixture()
        for n in f.tables[10]: n[3]=0
        out,_=project_choice(f,0,Names())
        self.assertEqual(13,out.tables[15][0][0])
        self.assertEqual(2,out.tables[0][0][18])

    def test_event_max_hp_and_damage_are_both_applied(self):
        f=fixture(6);f.tables[12]=[[1,0,0,2,0,-1,-1,-1,-1,-1,-1,0,-1,0]]
        f.tables[15]=[[11,0,12,0,-1,0,0]]
        k=Names();k.texts={'events':{'TEST.description':'Gain 5 Max HP. Take 6 damage.'}}
        out,_=project_choice(f,0,k)
        self.assertEqual([39,85],out.tables[0][0][5:7])

    def test_random_upgrade_is_not_treated_as_best_selectable_upgrade(self):
        f,child=parent_and_child(6);f.tables[12][0][3]=2
        k=Names();k.texts={'events':{'TEST.description':'Upgrade a random card.'}}
        with self.assertRaises(Unsupported):project_choice(f,0,k)

    def test_enchant_entry_uses_its_own_option_id_and_best_real_preview(self):
        parent,child=parent_and_child(6)
        parent.tables[12][0][2:4]=[7,2];child.glob[1]=9
        k=Names();k.texts={'events':{'TEST.description':'Choose an Attack to Enchant with {Enchantment1} 2.'}}
        meta={'followups':{'enchant:7':{'frame':base64.b64encode(child.encode()).decode(),'labels':['first','second']}}}
        result=assess(request(parent,['enchant'],meta),Scorer(),k)
        individual=assess(request(child,['first','second']),Scorer(),k)
        self.assertEqual(max(r['pwin'] for r in individual['rows']),result['rows'][0]['pwin'])
        self.assertEqual('second',result['rows'][0]['best_followup'])
        meta['followups']['enchant:0']=meta['followups'].pop('enchant:7')
        self.assertIsNone(assess(request(parent,['enchant'],meta),Scorer(),k)['rows'][0]['pwin'])

    def test_multi_card_enchant_keeps_payment_and_all_targets(self):
        parent,child=parent_and_child(6);parent.tables[12][0][3]=2;child.glob[1]=9
        k=Names();k.texts={'events':{'TEST.description':'Pay 20 Gold. Enchant 2 cards with Steady.'}}
        meta={'followups':{'enchant:0':{'frame':base64.b64encode(child.encode()).decode(),'labels':['first','second']}}}
        result=assess(request(parent,['enchant two'],meta),Scorer(),k)
        self.assertAlmostEqual(18,result['rows'][0]['delta_pp'])
        self.assertEqual('first + second',result['rows'][0]['best_followup'])

    def test_enchant_entry_without_public_previews_remains_unavailable(self):
        parent,_=parent_and_child(6);parent.tables[12][0][3]=2
        k=Names();k.texts={'events':{'TEST.description':'Enchant a card with {Enchantment}.'}}
        result=assess(request(parent,['enchant']),Scorer(),k)
        self.assertIsNone(result['rows'][0]['pwin'])
        self.assertIn('预览',result['rows'][0]['note'])

    def test_designated_enchant_compares_schemes_beyond_old_512_limit(self):
        parent,_=parent_and_child(6)
        parent.tables[12][0][3]=2
        template=parent.tables[1][0]
        parent.tables[1]=[];parent.tables[2]=[]
        for i in range(34):
            row=template[:];row[4]=100+i;row[3]=1;row[5]=0
            parent.tables[1].append(row)
        parent.tables[0][0][18]=34
        child=parent.clone();child.glob[:2]=[3,9];child.glob[27:30]=[1,1,0]
        child.tables[12]=[];child.tables[15]=[]
        for i in range(34):
            before=child.tables[1][i][:];before[0]=7;before[22]=i
            target=len(child.tables[1]);child.tables[1].append(before)
            after=before[:];after[0]=9;after[5]=1;after[22]=target
            child.tables[1].append(after)
            child.tables[15].append([7,0,1,target,-1,0,0])
        k=Names();k.texts={'events':{'TEST.description':'Enchant 2 cards with Steady.'}}
        meta={'followups':{'enchant:0':{'frame':base64.b64encode(child.encode()).decode(),
              'labels':[str(i) for i in range(34)]}}}
        class FinalPair:
            def evaluate(self,raw,*args):
                out=Frame(raw)
                return .3+sum(.1 for c in out.tables[1] if c[5] and c[4] in (132,133))
        row=assess(request(parent,['enchant two'],meta),FinalPair(),k)['rows'][0]
        self.assertAlmostEqual(.5,row['pwin'])
        self.assertEqual('32 + 33',row['best_followup'])
        self.assertEqual(561,row['candidates'])
        self.assertFalse(row['partial'])

    def test_combat_healing_relic_does_not_block_event_healing(self):
        k=object.__new__(Knowledge)
        k.catalog={'relic':{'2':{'text':'At the end of each combat, heal 6 HP.'}}}
        k.vocab={};f=fixture();f.tables[6]=[[0,1,0,2,0,0,0,-1,0]]
        k.guard_hooks(f,'heal')
        k.catalog['relic']['2']['text']='Whenever you heal, draw a card.'
        with self.assertRaises(Unsupported):k.guard_hooks(f,'heal')


if __name__=='__main__':unittest.main()
