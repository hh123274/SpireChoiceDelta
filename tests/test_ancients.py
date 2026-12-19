"""Real protocol regressions: RELIC_OPTION has no events description; REFS has six columns."""
import base64
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from test_followups import parent_and_child,request,Scorer
from frame import Projection
from choices import Knowledge,project_choice,Unsupported
from worker import assess
from plans import candidates_for


def knowledge():
    k=object.__new__(Knowledge)
    relics=['VERY_HOT_COCOA','TOASTY_MITTENS','PUMPKIN_CANDLE','SILKEN_TRESS',
            'NEOWS_TORMENT','SCROLL_BOXES','PRECISE_SCISSORS','PRECARIOUS_SHEARS',
            'NUTRITIOUS_OYSTER','POMANDER','NEOWS_SACRIFICE','PAELS_TOOTH']
    k.vocab={cat:{'entries':['<PAD>','<UNK>']+names} for cat,names in {
        'relic':relics,'card':['NEOWS_FURY','GUILTY'],'potion':['AMBERGRIS'],
        'event_option_key':['RELIC_OPTION','TEST'],'var_name':['Cards','Damage','MaxHp']}.items()}
    k.catalog={'relic':{str(i+2):{'has_upon_pickup_effect':False,'text':'At combat start, gain energy.'} for i in range(len(relics))}}
    k.texts={'events':{'TEST.description':'Obtain {Relic}.'}}
    for name,flag,text,values in (
        ('SILKEN_TRESS',False,'Upon pickup, lose all Gold. Enchant your first card reward.',{}),
        ('NEOWS_TORMENT',True,"Upon pickup, add 1 Neow's Fury to your Deck.",{}),
        ('SCROLL_BOXES',False,'Upon pickup, choose 1 of 2 packs of cards to add to your Deck.',{}),
        ('PRECISE_SCISSORS',True,'Upon pickup, remove {Cards} cards from your Deck.',{'Cards':1}),
        ('PRECARIOUS_SHEARS',True,'Upon pickup, remove {Cards} cards and lose {Damage} HP.',{'Cards':2,'Damage':16}),
        ('NUTRITIOUS_OYSTER',True,'Upon pickup, raise your Max HP by {MaxHp}.',{'MaxHp':11}),
        ('PAELS_TOOTH',True,'Upon pickup, remove {Cards} cards. Return one upgraded after each combat.',{'Cards':5}),
        ('POMANDER',False,'Upon pickup, Upgrade a card.',{'Cards':1}),
        ('NEOWS_SACRIFICE',True,'Upon pickup, procure Ambergris and add Guilty to your Deck.',{}),
    ):
        k.catalog['relic'][str(k.vocab['relic']['entries'].index(name))]={
            'has_upon_pickup_effect':flag,'text':text,'vars':{n:{'base':v} for n,v in values.items()}}
    return k


def ancient_frame(k,names):
    f=fixture(6);f.glob[33]=2
    f.tables[12]=[];f.tables[13]=[];f.tables[15]=[];f.tables[6]=[]
    key=k.vocab['event_option_key']['entries'].index('RELIC_OPTION')
    for i,name in enumerate(names):
        rid=k.vocab['relic']['entries'].index(name)
        f.tables[6].append([0,2,i,rid,-1,0,0,-1,0])
        f.tables[12].append([1,0,i,key,0,-1,-1,6,i,-1,-1,0,len(f.tables[13]),1])
        f.tables[13].append([12,i,2,rid,6,i])
        f.tables[15].append([11,0,12,i,-1,0,0])
    return f


def add_tip(f,k,option,category,name):
    tid={'card':1,'potion':7}[category];cid=k.vocab[category]['entries'].index(name)
    idx=len(f.tables[tid])
    if tid==1:
        row=f.tables[1][0][:];row[0]=8;row[3]=1;row[4]=cid
    else: row=[0,2,option,cid,0,-1,0]
    f.tables[tid].append(row)
    f.tables[13].append([12,option,1 if tid==1 else 3,cid,tid,idx])
    return idx


class AncientTests(unittest.TestCase):
    def test_three_logged_passive_ancients_have_numeric_values_without_event_description(self):
        k=knowledge();f=ancient_frame(k,['VERY_HOT_COCOA','TOASTY_MITTENS','PUMPKIN_CANDLE'])
        before=f.encode()
        result=assess(request(f,['cocoa','mittens','candle']),Scorer(),k)
        self.assertTrue(all(row['pwin'] is not None for row in result['rows']),result)
        for i in range(3):
            after,_=project_choice(f,i,k)
            self.assertEqual(f.tables[6][i][3],after.tables[6][0][3])
            self.assertEqual(1,after.tables[6][0][1])
        self.assertEqual(before,f.encode())

    def test_pumpkin_candle_starts_with_five_combats(self):
        k=knowledge();f=ancient_frame(k,['PUMPKIN_CANDLE']);f.tables[6][0][4]=0
        out,_=project_choice(f,0,k)
        self.assertEqual(5,out.tables[6][0][4]);self.assertEqual(0,f.tables[6][0][4])

    def test_silken_tress_loses_all_gold_despite_false_pickup_flag(self):
        k=knowledge();f=ancient_frame(k,['SILKEN_TRESS'])
        out,_=project_choice(f,0,k)
        self.assertEqual(0,out.tables[0][0][8]);self.assertEqual(1,len(out.tables[6]))

    def test_neows_torment_adds_exact_public_gift_and_relic(self):
        k=knowledge();f=ancient_frame(k,['NEOWS_TORMENT'])
        add_tip(f,k,0,'card','NEOWS_FURY');before=f.encode()
        out,_=project_choice(f,0,k)
        self.assertEqual(2,out.tables[0][0][18]);self.assertEqual(1,len(out.tables[6]))
        self.assertEqual(1,sum(c[3] for c in out.tables[1] if k.name('card',c[4])=='NEOWS_FURY'))
        self.assertEqual(before,f.encode())

    def test_gift_from_different_option_is_not_taken(self):
        k=knowledge();f=ancient_frame(k,['NEOWS_TORMENT','PUMPKIN_CANDLE'])
        add_tip(f,k,1,'card','NEOWS_FURY')
        with self.assertRaisesRegex(Unsupported,'公开预览'):project_choice(f,0,k)

    def test_event_item_ref_schema_and_owner_are_respected(self):
        k=knowledge();f=ancient_frame(k,['VERY_HOT_COCOA'])
        f.tables[12][0][3]=k.vocab['event_option_key']['entries'].index('TEST')
        f.tables[12][0][7:9]=[-1,-1]  # only the REFS row identifies this item
        out,_=project_choice(f,0,k)
        self.assertEqual(1,len(out.tables[6]))
        f.tables[13][0][0]=1
        with self.assertRaises(Unsupported):project_choice(f,0,k)

    def test_unknown_event_with_relic_tip_does_not_become_free_relic(self):
        k=knowledge();f=ancient_frame(k,['PUMPKIN_CANDLE']);f.tables[12][0][3]=1
        with self.assertRaisesRegex(Unsupported,'描述'):project_choice(f,0,k)

    def test_scroll_boxes_does_not_ignore_random_pickup_when_flag_is_false(self):
        k=knowledge();f=ancient_frame(k,['SCROLL_BOXES'])
        with self.assertRaisesRegex(Unsupported,'待揭示'):project_choice(f,0,k)

    def test_revealed_bundle_adds_all_cards_in_only_selected_bundle(self):
        k=knowledge();f=fixture(11)
        f.tables[12]=[[7,0,i,0,0,-1,-1,-1,-1,i,-1,0,-1,0] for i in range(2)]
        f.tables[13]=[]
        add_tip(f,k,0,'card','NEOWS_FURY');add_tip(f,k,0,'card','NEOWS_FURY')
        add_tip(f,k,1,'card','GUILTY');f.tables[15]=[[11,0,12,i,-1,0,0] for i in range(2)]
        out,_=project_choice(f,0,k)
        self.assertEqual(3,out.tables[0][0][18])
        self.assertEqual(2,sum(c[3] for c in out.tables[1] if k.name('card',c[4])=='NEOWS_FURY'))

    def test_max_hp_relic_also_heals_gain(self):
        k=knowledge();f=ancient_frame(k,['NUTRITIOUS_OYSTER'])
        out,_=project_choice(f,0,k);self.assertEqual([51,91],out.tables[0][0][5:7])

    def test_two_removals_include_both_targets_and_hp_cost(self):
        k=knowledge();f=ancient_frame(k,['PRECARIOUS_SHEARS'])
        _,child=parent_and_child(6,10)
        meta={'followups':{'remove':{'frame':base64.b64encode(child.encode()).decode(),'labels':['first','second']}}}
        candidates=list(candidates_for(f,0,k,meta))
        self.assertEqual(1,len(candidates));out=candidates[0].frame
        self.assertEqual(0,out.tables[0][0][18]);self.assertEqual(24,out.tables[0][0][5])
        self.assertEqual(1,len(out.tables[6]));self.assertEqual('first + second',candidates[0].target)

    def test_paels_tooth_offer_does_not_score_permanent_removal(self):
        k=knowledge();f=ancient_frame(k,['PAELS_TOOTH','SILKEN_TRESS'])
        f.tables[1][0][3]=f.tables[0][0][18]=6
        for meta in ({'public':{'pools':{}}},{}):
            with self.subTest(meta=meta):
                tooth,other=assess(request(f,['tooth','tress'],meta),Scorer(),k)['rows']
                self.assertIsNone(tooth['pwin'],tooth)
                self.assertIsNone(tooth['delta_pp'])
                self.assertIn('佩尔之牙',tooth['note'])
                self.assertIsNotNone(other['pwin'],other)

    def test_paels_tooth_selection_and_confirmation(self):
        k=knowledge();_,f=parent_and_child(sub=10)
        tooth=k.vocab['relic']['entries'].index('PAELS_TOOTH')
        # Five identical copies share one deck row and one selection row.
        f.tables[1][0][3]=f.tables[1][2][3]=5
        f.tables[0][0][18]=6
        for picked in range(6):
            f.glob[27:30]=[5,5,picked]
            f.tables[1][2][24]=picked
            f.tables[15]=[[7,0,1,2,-1,0,0]] if picked<5 else [[8,0,-1,-1,-1,0,0]]
            for source in ('PAELS_TOOTH',''):
                with self.subTest(picked=picked,source=source):
                    f.tables[6]=[] if source else [[0,1,0,tooth,0,0,0,-1,0]]
                    row=assess(request(f,['pick'],{'selection_source':source}),Scorer(),k)['rows'][0]
                    self.assertIsNone(row['pwin'],row)
                    self.assertIsNone(row['delta_pp'])
                    self.assertIn('佩尔之牙',row['note'])

    def test_paels_tooth_does_not_disable_other_removals(self):
        k=knowledge();_,f=parent_and_child(sub=10)
        tooth=k.vocab['relic']['entries'].index('PAELS_TOOTH')
        f.tables[6]=[[0,1,0,tooth,0,0,0,-1,0]]
        f.tables[1][0][3]=f.tables[1][2][3]=5
        f.tables[0][0][18]=6
        for count,source in ((1,''),(2,''),(5,'OTHER_SOURCE')):
            f.glob[27:30]=[count,count,0]
            out,_=project_choice(f,0,k,{'selection_source':source})
            self.assertEqual(5,out.tables[0][0][18])
        f.tables[6]=[]
        out,_=project_choice(f,0,k)
        self.assertEqual(5,out.tables[0][0][18])

    def test_ancient_upgrade_parent_equals_best_individual(self):
        k=knowledge();f=ancient_frame(k,['POMANDER']);_,child=parent_and_child(6)
        meta={'followups':{'upgrade':{'frame':base64.b64encode(child.encode()).decode(),'labels':['first','second']}}}
        result=assess(request(f,['pomander'],meta),Scorer(),k)
        self.assertEqual('second',result['rows'][0]['best_followup'])
        self.assertAlmostEqual(14,result['rows'][0]['delta_pp'])

    def test_potion_gift_does_not_silently_overfill_slots(self):
        k=knowledge();f=ancient_frame(k,['NEOWS_SACRIFICE'])
        add_tip(f,k,0,'potion','AMBERGRIS');add_tip(f,k,0,'card','GUILTY')
        out,_=project_choice(f,0,k);self.assertEqual(1,len(out.tables[7]))
        f.tables[0][0][9]=0
        with self.assertRaisesRegex(Unsupported,'药水栏已满'):project_choice(f,0,k)


if __name__=='__main__':unittest.main()
