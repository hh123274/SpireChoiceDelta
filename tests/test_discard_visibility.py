import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge
from test_engine import fixture
from test_followups import request
from test_requested_rules import potion_case
from worker import assess,show_potion_discards


class DiscardVisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_no_available_offer_hides_discard_without_changing_action_ids(self):
        f=fixture(1);f.tables[7]=[[0,1,0,2,0,-1,0]]
        f.tables[15]=[[5,0,7,0,-1,0,0],[13,0,-1,-1,-1,0,0]];before=f.encode();calls=[]
        class Constant:
            def evaluate(self,raw,*args):calls.append(raw);return .5
        rows=assess(request(f,['discard','continue']),Constant(),self.k)['rows']
        self.assertEqual([0,1],[r['index'] for r in rows]);self.assertTrue(rows[0]['hidden'])
        self.assertIsNone(rows[0]['pwin']);self.assertEqual(.5,rows[1]['pwin'])
        self.assertEqual(1,len(calls));self.assertEqual(before,f.encode())

    def test_visible_free_reward_allows_discard_even_with_full_slots(self):
        f,meta,_=potion_case(self.k)
        f.tables[15].append([5,0,7,0,-1,0,0])
        class Constant:
            def evaluate(self,*args):return .5
        rows=assess(request(f,['continue','replace','discard'],meta),Constant(),self.k)['rows']
        self.assertTrue(show_potion_discards(f,meta));self.assertEqual(.5,rows[2]['pwin'])
        self.assertFalse(rows[2].get('hidden',False))

    def test_shop_offer_must_be_in_stock_and_affordable(self):
        f,meta,_=potion_case(self.k,shop=True,price=100)
        self.assertTrue(show_potion_discards(f,meta))
        f.tables[12][0][5]=101;self.assertFalse(show_potion_discards(f,meta))
        f.tables[12][0][5]=100;f.tables[12][0][4]&=~8
        self.assertFalse(show_potion_discards(f,meta))

    def test_live_eligibility_overrides_raw_offers(self):
        f,meta,_=potion_case(self.k);meta['show_potion_discards']=False
        self.assertFalse(show_potion_discards(f,meta))
        meta['show_potion_discards']=True;self.assertTrue(show_potion_discards(f,meta))

    def test_held_potions_and_event_payment_tips_do_not_count_as_rewards(self):
        f,meta,_=potion_case(self.k);f.glob[0]=6
        self.assertFalse(show_potion_discards(f,meta))
        f.glob[0]=4;f.tables[12][0][8]=0
        self.assertFalse(show_potion_discards(f,meta))


if __name__=='__main__':unittest.main()
