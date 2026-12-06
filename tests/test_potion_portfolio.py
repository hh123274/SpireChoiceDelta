import sys,time,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge,own
from test_requested_rules import potion_case
from frame import Frame,Projection
from potion_portfolio import optimize_potions,portfolio_candidates,cleared_potions
from evaluation_control import Cancelled,cancellation_scope


class PotionPortfolioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def case(self):
        f,_,ids=potion_case(self.k);f.tables[0][0][9]=2
        p=Projection(f);p.potions=p.potions[:2];state=p.build()
        return f,state,ids

    def test_joint_pair_synergy_beats_individual_greedy_and_telescopes(self):
        f,state,ids=self.case();before=state.encode()
        def score(raw):
            held={r[3] for r in Frame(raw).tables[7]}
            return .9 if held==set(ids[2:]) else .6 if held==set(ids[:2]) else .2 if not held else .4
        result=optimize_potions(state,[(f,2),(f,3)],self.k,score,time.monotonic()+5)
        self.assertEqual(set(ids[2:]),{r[3] for r in result.frame.tables[7]})
        self.assertAlmostEqual(.9,result.p);self.assertEqual(2,result.taken)
        fields=result.fields(.6)
        self.assertAlmostEqual(-40,fields['discard_delta_pp']);self.assertAlmostEqual(70,fields['gain_delta_pp'])
        self.assertAlmostEqual(30,sum(fields[x] for x in ('cost_delta_pp','discard_delta_pp','gain_delta_pp')))
        self.assertEqual(before,state.encode())

    def test_full_bar_retains_old_combination_if_all_new_choices_are_worse(self):
        f,state,ids=self.case()
        score=lambda raw:.8 if {r[3] for r in Frame(raw).tables[7]}==set(ids[:2]) else .3
        result=optimize_potions(state,[(f,3)],self.k,score,time.monotonic()+5)
        self.assertEqual(state.encode(),result.frame.encode());self.assertEqual(0,result.taken)

    def test_exact_fill_count_when_not_enough_candidates(self):
        f,state,ids=self.case();state.tables[0][0][9]=5
        result=optimize_potions(state,[(f,3)],self.k,lambda raw:1-.1*len(Frame(raw).tables[7]),time.monotonic()+5)
        self.assertEqual(3,len(result.frame.tables[7]));self.assertEqual(1,result.taken)

    def test_generated_A_B_A_retains_B_A_slot_sensitive_candidate(self):
        f,state,ids=self.case();state=cleared_potions(state)
        score=lambda raw:.9 if [r[3] for r in Frame(raw).tables[7]]==[ids[3],ids[2]] else .2
        result=optimize_potions(state,[(f,2),(f,3),(f,2)],self.k,score,time.monotonic()+5)
        self.assertAlmostEqual(.9,result.p)

    def test_duplicate_entities_fill_multiple_slots_and_do_not_become_one_bottle(self):
        f,state,ids=self.case();state=cleared_potions(state)
        result=optimize_potions(state,[(f,3)]*20,self.k,lambda raw:.5,time.monotonic()+5)
        self.assertEqual([ids[3]]*2,[r[3] for r in result.frame.tables[7]])
        self.assertEqual(1,result.candidates)

    def test_retained_bottle_keeps_slot_variables_and_extensions(self):
        f,state,ids=self.case();state.tables[0][0][9]=3
        state.tables[7][1][2]=2
        state.tables[2].append([7,1,-1,2,37,37,37,0])
        state.tables[20]=[[7,1,3,17]];state.widths[20]=4
        original=state.encode()
        # All three available bottles must survive, including the old slot 2.
        result=optimize_potions(state,[(f,3)],self.k,lambda raw:.5,time.monotonic()+5)
        retained=next(i for i,r in enumerate(result.frame.tables[7]) if r[3]==ids[1])
        self.assertEqual(2,result.frame.tables[7][retained][2])
        self.assertEqual(37,result.frame.variables(7,retained)[0][4])
        self.assertIn([7,retained,3,17],result.frame.tables[20])
        self.assertEqual(1,next(r[2] for r in result.frame.tables[7] if r[3]==ids[3]))
        self.assertEqual(original,state.encode())

    def test_sozu_rejects_new_bottles_but_does_not_reacquire_existing_ones(self):
        f,state,ids=self.case();own(state,self.k,'SOZU');state=Projection(state).build()
        result=optimize_potions(state,[(f,3)],self.k,lambda raw:.5,time.monotonic()+5)
        self.assertEqual(state.encode(),result.frame.encode());self.assertEqual(0,result.taken)

    def test_cancellation_is_not_converted_to_partial(self):
        f,state,ids=self.case()
        calls=0
        def cancel():
            nonlocal calls
            calls+=1
            if calls>1:raise Cancelled()
        with cancellation_scope(cancel):
            with self.assertRaises(Cancelled):optimize_potions(state,[(f,3)],self.k,lambda raw:.5,time.monotonic()+5)

if __name__=='__main__':unittest.main()
