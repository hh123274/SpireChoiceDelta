import base64
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from test_followups import request,Scorer,parent_and_child
from test_ancients import ancient_frame,add_tip
from choices import Knowledge,Unsupported,project_choice,add_item
from frame import Projection
from plans import candidates_for
from worker import assess
from effects import gold,damage


def knowledge():
    k=object.__new__(Knowledge)
    for key,value in json.loads((Path(__file__).parent/'data'/'knowledge.json').read_text(encoding='utf-8')).items():
        setattr(k,key,value)
    return k


def own(f,k,name,counter=-1,flags=0):
    index=len(f.tables[6]);rid=k.vocab['relic']['entries'].index(name)
    f.tables[6].append([f.seat,1,index,rid,counter,2,flags,-1,0])
    return index


def rest_frame(k,name,values=None):
    f=fixture(8)
    f.tables[12]=[[2,0,0,k.vocab['rest_option']['entries'].index(name),0,-1,-1,-1,-1,-1,-1,0,-1,0]]
    f.tables[15]=[[11,0,12,0,-1,0,0]]
    f.glob[15]=k.vocab['enum:RoomType']['entries'].index('RestSite')
    for key,value in (values or {}).items():
        f.tables[2].append([12,0,-1,k.vocab['var_name']['entries'].index(key),value,value,value,2])
    return f


def shop_frame(k,name,price=50):
    f=ancient_frame(k,[name]);f.glob[0]=7;f.glob[33]=0
    f.tables[12][0][0]=4
    f.tables[12][0][3]=k.vocab['shop_section']['entries'].index('RELIC')
    f.tables[12][0][5]=price
    return f


class EffectCoverageTests(unittest.TestCase):
    def test_all_known_max_hp_pickups_include_price_and_heal_gain(self):
        k=knowledge()
        for name,amount in [('MANGO',14),('FAKE_MANGO',3),('PEAR',10),('STRAWBERRY',7),('BIG_MUSHROOM',20),('LOOMING_FRUIT',31),('NUTRITIOUS_OYSTER',11)]:
            # Read real catalog values to catch a future game-data change.
            amount=k.relic_meta(k.vocab['relic']['entries'].index(name))['vars']['MaxHp']['base']
            with self.subTest(name=name):
                f=shop_frame(k,name);before=f.encode();out,_=project_choice(f,0,k)
                self.assertEqual([40+amount,80+amount],out.tables[0][0][5:7])
                self.assertEqual(50,out.tables[0][0][8]);self.assertEqual(before,f.encode())

    def test_fake_mango_observed_public_value_takes_precedence(self):
        k=knowledge();f=shop_frame(k,'FAKE_MANGO')
        v=k.vocab['var_name']['entries'].index('MaxHp')
        f.tables[2].append([6,0,-1,v,4,3,4,0])
        out,_=project_choice(f,0,k);self.assertEqual(84,out.tables[0][0][6])

    def test_waffles_use_distinct_full_vs_percentage_effects(self):
        k=knowledge()
        out,_=project_choice(shop_frame(k,'LEES_WAFFLE'),0,k)
        self.assertEqual([87,87],out.tables[0][0][5:7])
        f=shop_frame(k,'FAKE_LEES_WAFFLE');f.tables[0][0][6]=83
        out,_=project_choice(f,0,k);self.assertEqual([48,83],out.tables[0][0][5:7])

    def test_potion_belt_updates_slot_capacity(self):
        k=knowledge();f=shop_frame(k,'POTION_BELT');out,_=project_choice(f,0,k)
        self.assertEqual(5,out.tables[0][0][9])

    def test_old_coin_with_dragon_fruit_gains_hp_once(self):
        k=knowledge();f=shop_frame(k,'OLD_COIN');own(f,k,'DRAGON_FRUIT')
        out,_=project_choice(f,0,k)
        self.assertEqual(350,out.tables[0][0][8]);self.assertEqual([41,81],out.tables[0][0][5:7])

    def test_gold_loss_does_not_trigger_dragon_fruit_or_maw_bank_outside_shop(self):
        k=knowledge();f=fixture();own(f,k,'DRAGON_FRUIT');own(f,k,'MAW_BANK')
        p=Projection(f);gold(p,-20,k);out=p.build()
        self.assertEqual([40,80],out.tables[0][0][5:7]);self.assertFalse(out.tables[6][1][6]&1)

    def test_maw_bank_spent_shop_state_is_preserved(self):
        k=knowledge();f=shop_frame(k,'FAKE_MANGO');i=own(f,k,'MAW_BANK')
        out,_=project_choice(f,0,k)
        maw=next(r for r in out.tables[6] if k.name('relic',r[3])=='MAW_BANK')
        self.assertTrue(maw[6]&1);self.assertEqual('Disabled',k.name('enum:RelicStatus',maw[5]))
        self.assertFalse(f.tables[6][i][6]&1)

    def test_copy_gold_and_fifth_card_heal_hooks_compose(self):
        k=knowledge();f=fixture();f.tables[1][1][4]=k.vocab['card']['entries'].index('ANTICIPATE')
        own(f,k,'BING_BONG');own(f,k,'LUCKY_FYSH');own(f,k,'BOOK_OF_FIVE_RINGS',4)
        out,_=project_choice(f,0,k)
        self.assertEqual(3,out.tables[0][0][18]);self.assertEqual(130,out.tables[0][0][8])
        self.assertEqual(60,out.tables[0][0][5]);self.assertEqual(1,out.tables[6][2][4])

    def test_fresnel_public_enchantment_and_non_block_cards_are_accepted(self):
        k=knowledge();f=fixture();own(f,k,'FRESNEL_LENS')
        f.tables[1][1][4]=k.vocab['card']['entries'].index('BLADE_DANCE')
        project_choice(f,0,k)
        f.tables[1][1][4]=k.vocab['card']['entries'].index('DEFEND_SILENT')
        f.tables[1][1][12]=k.vocab['enchantment']['entries'].index('NIMBLE')
        project_choice(f,0,k)
        f.tables[1][1][12]=0
        with self.assertRaises(Unsupported):project_choice(f,0,k)

    def test_passive_healing_and_room_entry_relics_do_not_block_rest(self):
        k=knowledge()
        for name in ['BOOK_REPAIR_KNIFE','ETERNAL_FEATHER','FAKE_VENERABLE_TEA_SET','LIZARD_TAIL','MEAL_TICKET','PLANISPHERE','VENERABLE_TEA_SET']:
            with self.subTest(name=name):
                f=rest_frame(k,'HEAL',{'Heal':24});own(f,k,name)
                out,_=project_choice(f,0,k);self.assertEqual(64,out.tables[0][0][5])

    def test_dream_catcher_does_not_trigger_on_card_acquisition(self):
        k=knowledge();f=fixture();own(f,k,'DREAM_CATCHER');project_choice(f,0,k)

    def test_rest_healing_does_not_double_add_pillow_and_adds_humidifier(self):
        k=knowledge();f=rest_frame(k,'HEAL',{'Heal':39});own(f,k,'REGAL_PILLOW');own(f,k,'STONE_HUMIDIFIER')
        out,_=project_choice(f,0,k);self.assertEqual([84,85],out.tables[0][0][5:7])

    def test_passive_enchantments_do_not_block_actual_enchant_previews(self):
        k=knowledge();_,f=parent_and_child(6,9)
        for i in range(2):
            row=f.tables[1][2+i][:];row[0]=9;row[22]=2+i;row[12]=k.vocab['enchantment']['entries'].index('NIMBLE');f.tables[1].append(row)
        for name in ['GLITTER','MYSTIC_LIGHTER','SILKEN_TRESS','TRI_BOOMERANG','WING_CHARM','FRESNEL_LENS']:own(f,k,name)
        out,_=project_choice(f,0,k);self.assertTrue(any(c[12]>1 for c in out.tables[1]))

    def test_damage_reduces_with_tungsten_and_ignores_combat_only_clay(self):
        k=knowledge();f=fixture();own(f,k,'SELF_FORMING_CLAY');own(f,k,'TUNGSTEN_ROD')
        p=Projection(f);damage(p,6,k);self.assertEqual(35,p.hp)

    def test_used_up_or_melted_relic_does_not_trigger(self):
        k=knowledge();f=fixture();own(f,k,'LUCKY_FYSH',flags=4)
        out,_=project_choice(f,0,k);self.assertEqual(100,out.tables[0][0][8])

    def test_kindle_and_lift_update_only_owned_public_counter(self):
        k=knowledge()
        for action,relic,before,after in [('KINDLE','PUMPKIN_CANDLE',4,9),('LIFT','GIRYA',1,2)]:
            with self.subTest(action=action):
                f=rest_frame(k,action);own(f,k,relic,before);out,_=project_choice(f,0,k)
                self.assertEqual(after,out.tables[6][0][4]);self.assertEqual(before,f.tables[6][0][4])

    def test_rest_clone_duplicates_all_instances_and_respects_bing_bong(self):
        k=knowledge();f=rest_frame(k,'CLONE');f.tables[1][0][12]=k.vocab['enchantment']['entries'].index('CLONE');f.tables[1][0][3]=2
        own(f,k,'BING_BONG');out,_=project_choice(f,0,k)
        self.assertEqual(6,out.tables[0][0][18])

    def test_kindling_extinguished_candle_reactivates_its_status(self):
        k=knowledge();f=rest_frame(k,'KINDLE');i=own(f,k,'PUMPKIN_CANDLE',0)
        f.tables[6][i][5]=k.vocab['enum:RelicStatus']['entries'].index('Disabled')
        out,_=project_choice(f,0,k)
        self.assertEqual(5,out.tables[6][i][4]);self.assertEqual('Normal',k.name('enum:RelicStatus',out.tables[6][i][5]))

    def test_cook_fallback_uses_public_removability_and_two_cards(self):
        k=knowledge();f=rest_frame(k,'COOK',{'Cards':2,'MaxHp':5})
        f.tables[1][0][3]=2;f.tables[1][1][0]=6;f.tables[1][1][11]=64
        result=list(candidates_for(f,0,k))
        self.assertEqual(1,len(result));out=result[0].frame
        self.assertEqual(1,out.tables[0][0][18]);self.assertEqual([45,85],out.tables[0][0][5:7])
        self.assertEqual(64,out.tables[1][0][11])

    def test_cook_completed_card_selection_includes_max_hp_once(self):
        k=knowledge();_,f=parent_and_child(8,10);f.glob[27:30]=[2,2,1]
        f.tables[1][2][24]=1;f.glob[15]=k.vocab['enum:RoomType']['entries'].index('RestSite');own(f,k,'MEAT_CLEAVER')
        out,_=project_choice(f,1,k)
        self.assertEqual(0,out.tables[0][0][18]);self.assertEqual([45,85],out.tables[0][0][5:7])

    def test_restore_syncs_wuppy_counter_and_hp_variable(self):
        k=knowledge();f=rest_frame(k,'RESTORE');i=own(f,k,'WUPPY',8)
        f.tables[6][i][5]=k.vocab['enum:RelicStatus']['entries'].index('Disabled')
        for name,val in [('CurrentHp',8),('MaxHp',30)]:
            f.tables[2].append([6,i,-1,k.vocab['var_name']['entries'].index(name),val,val,val,0])
        out,_=project_choice(f,0,k);self.assertEqual(30,out.tables[6][0][4])
        self.assertEqual([30,30,30],next(v for v in out.tables[2] if k.name('var_name',v[3])=='CurrentHp')[4:7])
        self.assertEqual('Normal',k.name('enum:RelicStatus',out.tables[6][i][5]))

    def test_dollys_mirror_clone_triggers_bing_bong(self):
        k=knowledge();_,f=parent_and_child(6,11);own(f,k,'BING_BONG')
        out,_=project_choice(f,0,k,{'selection_source':'DOLLYS_MIRROR'})
        self.assertEqual(4,out.tables[0][0][18])

    def test_locked_parent_option_is_not_evaluated(self):
        k=knowledge();f=shop_frame(k,'FAKE_MANGO');f.tables[12][0][4]|=1
        with self.assertRaisesRegex(Unsupported,'不可选择'):list(candidates_for(f,0,k))

    def test_public_relic_placeholder_and_multiple_fixed_cards(self):
        k=knowledge();f=ancient_frame(k,['FAKE_MANGO']);f.tables[12][0][3]=2
        key=k.name('event_option_key',2)+'.description'
        k.texts['events']={key:'Receive {RandomRelic}. Continue feasting.'}
        out,_=project_choice(f,0,k);self.assertEqual(83,out.tables[0][0][6])
        f=fixture(6);f.tables[12]=[[1,0,0,2,0,-1,-1,1,1,-1,-1,0,-1,0]]
        f.tables[15]=[[11,0,12,0,-1,0,0]]
        k.texts['events']={key:'Add 2 {Card} to your Deck.'}
        out,_=project_choice(f,0,k);self.assertEqual(3,out.tables[0][0][18])

    def test_real_random_rest_hook_still_requires_revealed_rewards(self):
        k=knowledge();f=rest_frame(k,'HEAL',{'Heal':24});own(f,k,'DREAM_CATCHER')
        with self.assertRaisesRegex(Unsupported,'DREAM_CATCHER'):project_choice(f,0,k)

    def test_large_best_followup_search_does_not_starve_later_option(self):
        from plans import Candidate
        k=knowledge();f=fixture();clock=[0.0]
        class SlowEvaluator:
            def evaluate(self,raw,*args):
                clock[0]+=1
                return Scorer().evaluate(raw,*args)
        def candidates(frame,index,*args):
            for n in range(100 if index==0 else 1):
                p=Projection(frame);p.gold-=n+1
                yield Candidate(p.build(),'public test effect',str(n) if index==0 else None)
        with patch('worker.time.monotonic',side_effect=lambda:clock[0]),patch('worker.candidates_for',side_effect=candidates):
            result=assess(request(f,['many targets','later simple choice']),SlowEvaluator(),k)
        self.assertTrue(result['rows'][0]['partial'])
        self.assertIsNotNone(result['rows'][1]['pwin'])
        self.assertLess(clock[0],25)

    def test_action_order_is_preserved_with_duplicate_labels(self):
        k=knowledge();f=fixture();f.tables[15].reverse()
        result=assess(request(f,['same','same']),Scorer(),k)
        self.assertEqual([0,1],[r['index'] for r in result['rows']])
        self.assertEqual(0,result['rows'][0]['delta_pp'])
        self.assertIn('基线',result['rows'][0]['note'])

    def test_gold_reward_and_potion_discard(self):
        k=knowledge();f=fixture(4)
        f.tables[12]=[[3,0,0,k.vocab['enum:RewardType']['entries'].index('Gold'),0,-1,25,-1,-1,-1,-1,0,-1,0]]
        f.tables[15]=[[11,0,12,0,-1,0,0]];out,_=project_choice(f,0,k)
        self.assertEqual(125,out.tables[0][0][8])
        f.tables[7]=[[0,1,0,2,0,-1,0]];f.tables[15]=[[5,0,7,0,-1,0,0]]
        out,_=project_choice(f,0,k);self.assertEqual([],out.tables[7]);self.assertEqual(3,out.tables[0][0][9])

    def test_dig_requires_aggregate_evaluation_not_a_single_made_up_outcome(self):
        k=knowledge();f=rest_frame(k,'DIG')
        with self.assertRaisesRegex(Unsupported,'加权平均'):project_choice(f,0,k)


if __name__=='__main__':unittest.main()
