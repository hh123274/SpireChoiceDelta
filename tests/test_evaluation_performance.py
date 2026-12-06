"""Exact reuse, bounded combinations and cancellation without loading a model."""
import copy
import io
import itertools
import json
import math
import sys
import threading
import time
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture,FakeKnowledge
from test_effect_coverage import knowledge
from test_followups import request
from test_rest_previews import card
from test_enchant_projection import full_enchant_case
from candidate_reuse import bounded_combinations,card_action_key
from evaluation_control import Cancelled,LatestJobs,cancellation_scope
from frame import Frame,Projection
from outcome_rules import select,transform
from outcomes import OutcomeEvaluator
from plans import candidates_for,Candidate
from public_items import PublicItems
from worker import assess,read_commands,execute_jobs,Advisor


def reward_duplicates(k,count=2):
    f=fixture(5);f.tables[1]=[];f.tables[2]=[];f.tables[15]=[]
    card(f,k,'STRIKE_SILENT')
    for position in range(count):
        i=card(f,k,'POISONED_STAB',zone=8);f.tables[1][i][2]=position
        f.tables[15].append([12,f.seat,1,i,-1,0,0])
    return f


class Capture:
    def __init__(self):self.payloads=[]
    def evaluate(self,raw,*args):
        self.payloads.append(raw)
        return .4+.01*sum(c[3]*c[5] for c in Frame(raw).tables[1])
    def close(self):pass


class BoundedCombinationTests(unittest.TestCase):
    def test_same_valid_order_as_legacy_enumerator(self):
        for capacities in itertools.product(range(3),repeat=4):
            amounts=dict(enumerate(capacities))
            for count in range(sum(capacities)+2):
                legacy=[c for c in itertools.combinations_with_replacement(amounts,count)
                    if all(n<=amounts[i] for i,n in Counter(c).items())]
                self.assertEqual(legacy,list(bounded_combinations(amounts,count)))
        self.assertEqual([()],list(bounded_combinations({},0)))
        self.assertEqual([],list(bounded_combinations({},1)))

    def test_all_twenty_cards_has_one_result_and_linear_work(self):
        calls=[0]
        def checkpoint():calls[0]+=1
        out=list(bounded_combinations(dict.fromkeys(range(20),1),20,checkpoint))
        self.assertEqual([tuple(range(20))],out)
        self.assertLessEqual(calls[0],22)
        self.assertEqual(68923264410,math.comb(39,20)) # Old rejected-search size, never executed.

    def test_combination_loop_is_cooperatively_cancellable(self):
        calls=[0]
        def stop():
            calls[0]+=1
            if calls[0]>=10:raise Cancelled()
        with self.assertRaises(Cancelled):list(bounded_combinations(dict.fromkeys(range(40),1),20,stop))
        self.assertEqual(10,calls[0]);self.assertFalse(issubclass(Cancelled,ValueError))

    def test_full_enchant_real_outcome_and_plan_finish_one_combination(self):
        k=knowledge()
        names=[k.name('card',int(cid)) for cid,levels in k.catalog['card'].items()
            if levels[0].get('type')=='Attack' and levels[0].get('rarity')=='Common'][:20]
        self.assertEqual(20,len(names))
        f,meta,child,_=full_enchant_case(k,cards=[(name,0,1) for name in names])
        bank=PublicItems(f,meta,k);states=[]
        evaluator=OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+5)
        result=evaluator.run(Projection(f).build(),[select('GNARLED_HAMMER',-1)])
        self.assertEqual(1,len(states));self.assertFalse(result.partial)
        self.assertEqual(20,sum(c[3] for c in states[0].tables[1] if c[12]>1))
        key='SELF_HELP_BOOK.pages.INITIAL.options.READ_THE_BACK'
        f.tables[12][0][3]=k.vocab['event_option_key']['entries'].index(key)
        k.texts['events'][key+'.description']='Enchant 20 cards with Sharp.'
        follow={'followups':{'enchant:0':{'frame':meta['public']['targets']['GNARLED_HAMMER']['frame'],'labels':names}}}
        out=list(candidates_for(f,0,k,follow))
        self.assertEqual(1,len(out));self.assertIsNotNone(out[0].frame)
        self.assertEqual(20,sum(c[3] for c in out[0].frame.tables[1] if c[12]>1))

    def test_all_target_transform_keeps_sample_count(self):
        f=fixture();f.tables[1]=[f.tables[1][0][:] for _ in range(20)]
        class Bank:
            k=FakeKnowledge();data={'transforms':{'X':['A','B']}}
            def targets(self,state,key):return [(f,i,None,1) for i in range(20)]
            def change(self,state,*args):return state
            def info(self,table,name):return {'type':'Attack','pool':'TEST_CARD_POOL'}
            def add(self,state,*args):return state
        for setting,expected in ((None,16),(3,3)):
            bank=Bank()
            if setting is not None:bank.sample_count=setting
            evaluator=OutcomeEvaluator(bank,lambda raw:.5,time.monotonic()+2)
            result=evaluator.run(Projection(f).build(),[transform(-1)])
            # Independent deletion/acquisition also evaluate two baselines.
            self.assertEqual(expected+2,evaluator.leaves);self.assertFalse(result.partial)
            self.assertTrue(result.sampled);self.assertEqual(1,result.coverage)

    def test_random_selection_keeps_physical_copy_weights(self):
        f=fixture();f.tables[1]=[f.tables[1][0][:],f.tables[1][0][:]];f.tables[1][0][3]=2
        class Bank:
            k=FakeKnowledge()
            def targets(self,state,key):return [(f,0,None,2),(f,1,None,1)]
            def change(self,state,target,*args):
                out=state.clone();out.tables[0][0][8]+=target[1];return out
        result=OutcomeEvaluator(Bank(),lambda raw:Frame(raw).tables[0][0][8]/1000,time.monotonic()+2).run(
            Projection(f).build(),[select('ANY',2,random=True)])
        self.assertAlmostEqual((.1+2*.101)/3,result.p);self.assertFalse(result.partial)


class ExactReuseTests(unittest.TestCase):
    def setUp(self):self.k=knowledge()

    def test_identical_card_rows_reuse_projection_and_model_value(self):
        f=reward_duplicates(self.k,20);before=f.encode();scorer=Capture()
        with patch('worker.candidates_for',wraps=candidates_for) as projections:
            result=assess(request(f,[str(i) for i in range(20)]),scorer,self.k)
        self.assertEqual(1,projections.call_count);self.assertEqual(19,result['rows_reused'])
        self.assertEqual(2,result['model_calls']);self.assertEqual(2,len(scorer.payloads))
        self.assertEqual(list(range(20)),[r['index'] for r in result['rows']])
        self.assertEqual([str(i) for i in range(20)],[r['label'] for r in result['rows']])
        self.assertEqual(1,len({r['pwin'] for r in result['rows']}));self.assertEqual(before,f.encode())

    def test_actual_enchant_selection_reuses_only_identical_after_cards(self):
        _,_,child,_=full_enchant_case(self.k,cards=[('STRIKE_SILENT',0,1),('STRIKE_SILENT',0,1)])
        result=assess(request(child,['first','second']),Capture(),self.k)
        self.assertEqual(1,result['rows_reused']);self.assertEqual(result['rows'][0]['pwin'],result['rows'][1]['pwin'])
        second=child.tables[15][1][3]
        preview=next(i for i,c in enumerate(child.tables[1]) if c[0]==9 and c[22]==second)
        child.tables[1][preview][13]+=1
        result=assess(request(child,['first','second']),Capture(),self.k)
        self.assertEqual(0,result['rows_reused']);self.assertEqual(3,result['model_calls'])

    def test_full_properties_variables_extra_tables_and_selected_counts_separate_keys(self):
        for change in ('upgrade','cost','enchant','keyword','variable','extra20','extra24','selected','count','aux'):
            with self.subTest(change=change):
                f=reward_duplicates(self.k);first,second=f.tables[15][0][3],f.tables[15][1][3]
                self.assertEqual(card_action_key(f,0),card_action_key(f,1))
                field={'upgrade':5,'cost':6,'enchant':13,'keyword':11,'selected':24,'count':3,'aux':23}.get(change)
                if field is not None:f.tables[1][second][field]+=1
                elif change=='variable':f.variables(1,second)[0][4]+=1
                elif change=='extra20':f.tables[20]=[[1,second,7,8,9,10,11]]
                else:f.tables[24]=[[second,0,1,2,1,1]]
                self.assertNotEqual(card_action_key(f,0),card_action_key(f,1))

    def test_same_name_but_different_properties_never_reuses_win_value(self):
        for change in ('cost','variable','extra20'):
            with self.subTest(change=change):
                f=reward_duplicates(self.k);second=f.tables[15][1][3]
                if change=='cost':f.tables[1][second][6]+=1
                elif change=='variable':f.variables(1,second)[0][4]+=1
                else:f.tables[20]=[[1,second,7,8,9,10,11]]
                result=assess(request(f,['first','second']),Capture(),self.k)
                self.assertEqual(0,result['rows_reused']);self.assertEqual(3,result['model_calls'])

    def test_linked_deck_and_selected_state_are_part_of_selection_key(self):
        _,_,child,_=full_enchant_case(self.k,cards=[('STRIKE_SILENT',0,1),('STRIKE_SILENT',0,1)])
        self.assertEqual(card_action_key(child,0),card_action_key(child,1))
        target=child.tables[15][1][3];linked=child.tables[1][target][22]
        child.tables[20]=[[1,linked,3,4,5,6,7]]
        self.assertNotEqual(card_action_key(child,0),card_action_key(child,1))
        child.tables[20]=[];child.tables[1][target][24]=1
        self.assertNotEqual(card_action_key(child,0),card_action_key(child,1))

    def test_raw_payload_cache_remains_available_without_row_reuse(self):
        f=reward_duplicates(self.k);scorer=Capture()
        with patch('worker.card_action_key',return_value=None):result=assess(request(f,['a','b']),scorer,self.k)
        self.assertEqual(0,result['rows_reused']);self.assertEqual(1,result['cache_hits'])
        self.assertEqual(2,result['model_calls'])

    def test_no_reuse_across_assessments_or_random_action_index_seeds(self):
        f=reward_duplicates(self.k);scorer=Capture();q=request(f,['a','b'])
        for _ in range(2):self.assertEqual(2,assess(q,scorer,self.k)['model_calls'])
        self.assertEqual(4,len(scorer.payloads))
        self.assertIsNone(card_action_key(f,0,{'selection_random_transform':True}))
        self.assertIsNone(card_action_key(f,0,{'selection_amalgamator':True}))


class CancellationTests(unittest.TestCase):
    def setUp(self):self.k=knowledge()

    def test_cancel_before_baseline_sends_no_model_request(self):
        scorer=Capture();f=reward_duplicates(self.k)
        def stop():raise Cancelled()
        with self.assertRaises(Cancelled):assess(request(f,['a','b']),scorer,self.k,stop)
        self.assertEqual([],scorer.payloads)

    def test_cancel_after_model_response_stops_remaining_rows(self):
        stopped=threading.Event();f=reward_duplicates(self.k)
        class OneCall(Capture):
            def evaluate(self,*args):
                value=super().evaluate(*args);stopped.set();return value
        scorer=OneCall()
        def check():
            if stopped.is_set():raise Cancelled()
        with self.assertRaises(Cancelled):assess(request(f,['a','b']),scorer,self.k,check)
        self.assertEqual(1,len(scorer.payloads))

    def test_cancel_between_hello_and_infer_does_not_send_infer(self):
        stopped=threading.Event();advisor=Advisor('127.0.0.1',1);calls=[]
        def call(header,raw=b''):
            calls.append(header['op']);stopped.set();return {'model_file':'test.pt'}
        def check():
            if stopped.is_set():raise Cancelled()
        with patch.object(advisor,'call',side_effect=call),cancellation_scope(check):
            with self.assertRaises(Cancelled):advisor.evaluate(b'frame','game',('test.pt',1))
        self.assertEqual(['hello'],calls)

    def test_new_jobs_cancel_current_replace_pending_and_only_started_jobs_reply(self):
        f=reward_duplicates(self.k);jobs=LatestJobs();entered=threading.Event();release=threading.Event();answers=[]
        class Blocking(Capture):
            def evaluate(self,*args):
                if not self.payloads:
                    entered.set()
                    if not release.wait(3):raise RuntimeError('test release timed out')
                return super().evaluate(*args)
        scorer=Blocking()
        first=request(f,['a','b']);first['serial']=1;jobs.submit(first)
        thread=threading.Thread(target=execute_jobs,args=(jobs,scorer,self.k,answers.append),daemon=True);thread.start()
        try:
            self.assertTrue(entered.wait(3))
            for serial in (2,3):
                job=copy.deepcopy(first);job['serial']=serial;jobs.submit(job)
            jobs.submit({'op':'cancel','serial':1}) # Must not cancel newer pending 3.
        finally:jobs.close();release.set();thread.join(3)
        self.assertFalse(thread.is_alive());self.assertEqual([1,3],[r['serial'] for r in answers])
        self.assertTrue(answers[0]['cancelled']);self.assertTrue(answers[1]['ok'])
        self.assertEqual(3,len(scorer.payloads)) # One old response, then fresh baseline + one unique card.

    def test_exact_serial_cancel_removes_pending_without_output(self):
        jobs=LatestJobs();jobs.submit({'serial':4});jobs.submit({'op':'cancel','serial':3})
        job=jobs.take();self.assertEqual(4,job.request['serial']);job.check();jobs.finish(job)
        jobs.submit({'serial':5});jobs.submit({'op':'cancel','serial':5});jobs.close()
        self.assertIsNone(jobs.take())

    def test_reader_only_publishes_and_eof_drains_latest_job(self):
        jobs=LatestJobs();read_commands(io.BytesIO(b'{"serial":1}\n{"serial":2}\n'),jobs)
        job=jobs.take();self.assertEqual(2,job.request['serial']);job.check();jobs.finish(job)
        self.assertIsNone(jobs.take())


if __name__=='__main__':unittest.main()
