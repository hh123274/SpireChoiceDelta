"""DollRoom's revealed choices use localized TextKey values, but exact REFS."""
import copy
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge
from test_outcomes import public_case
from test_followups import request
from choices import Unsupported
from frame import Frame
from outcomes import assess_outcome
from worker import assess


DOLLS=('DAUGHTER_OF_THE_WIND','BIIIG_HUG','STORYBOOK')
PAGES=('DOLL_ROOM.pages.TAKE_SOME_TIME.description','DOLL_ROOM.pages.EXAMINE.description')


def vocab_id(k,category,name):
    entries=k.vocab.setdefault(category,{'entries':['<PAD>','<UNK>']})['entries']
    if name not in entries:entries.append(name)
    return entries.index(name)


def doll_case(k,names=DOLLS,page=PAGES[1]):
    """Shared smoke fixture: public relic tooltip refs, never RELIC_OPTION."""
    f,meta=public_case(k,names)
    f.glob[31]=vocab_id(k,'event','DOLL_ROOM')
    f.glob[32]=vocab_id(k,'event_page',page)
    f.glob[33]=0
    for option in f.tables[12]:
        option[3]=1 # Localized title TextKey has no event_option_key vocabulary ID.
        option[7:9]=[-1,-1] # Native DollRoom offers have hover tips, no relic icon.
    meta['public']['pools']['dolls']=list(DOLLS)
    return f,meta


class DollScorer:
    def __init__(self,k):self.k=k;self.states=[]
    def evaluate(self,raw,*args):
        f=Frame(raw);self.states.append(f)
        values={'DAUGHTER_OF_THE_WIND':.08,'BIIIG_HUG':.12,'STORYBOOK':.15}
        cost={'ANTICIPATE':.01,'BLADE_DANCE':.02,'POISONED_STAB':.03}
        return .3+f.tables[0][0][5]/1000+sum(values.get(self.k.name('relic',r[3]),0) for r in f.tables[6])-sum(
            cost.get(self.k.name('card',c[4]),0)*c[3] for c in f.tables[1])


class DollSelectionTests(unittest.TestCase):
    def setUp(self):self.k=knowledge()

    def evaluate(self,f,meta,index=0):
        scorer=DollScorer(self.k)
        result=assess_outcome(f,index,self.k,meta,scorer.evaluate,time.monotonic()+10)
        return result,scorer.states

    def test_each_revealed_option_uses_its_own_relic_and_score(self):
        for page in PAGES:
            with self.subTest(page=page):
                f,meta=doll_case(self.k,page=page);before=f.encode(),copy.deepcopy(meta)
                result=assess(request(f,list(DOLLS),meta),DollScorer(self.k),self.k)
                self.assertTrue(all(row['pwin'] is not None for row in result['rows']),result)
                self.assertEqual(3,len({row['pwin'] for row in result['rows']}))
                for i,name in enumerate(DOLLS):
                    row,states=self.evaluate(f,meta,i)
                    self.assertFalse(row['partial'])
                    self.assertTrue(states)
                    for state in states:
                        self.assertEqual([name],[self.k.name('relic',r[3]) for r in state.tables[6]])
                        self.assertEqual(f.tables[0][0][5],state.tables[0][0][5])
                self.assertEqual(before,(f.encode(),meta))

    def test_hug_evaluates_best_complete_four_card_removal(self):
        f,meta=doll_case(self.k,('BIIIG_HUG',))
        f.tables[1][0][3]=4;f.tables[0][0][18]=6
        result,states=self.evaluate(f,meta)
        self.assertFalse(result['partial']);self.assertGreater(len(states),1)
        self.assertTrue(all(sum(c[3] for c in state.tables[1])==2 for state in states))
        scorer=DollScorer(self.k)
        self.assertAlmostEqual(max(scorer.evaluate(s.encode()) for s in states),result['pwin'])
        self.assertTrue(result.get('best_followup'))

    def test_storybook_includes_exact_granted_card(self):
        f,meta=doll_case(self.k,('STORYBOOK',));result,states=self.evaluate(f,meta)
        self.assertFalse(result['partial'])
        self.assertEqual(1,len(states))
        self.assertEqual(1,sum(c[3] for c in states[0].tables[1] if self.k.name('card',c[4])=='BRIGHTEST_FLAME'))

    def test_missing_or_ambiguous_current_option_refs_fail_closed(self):
        for failure in ('missing','other_option_only','ambiguous','wrong_zone','wrong_seat','outside_pool','missing_pool'):
            with self.subTest(failure=failure):
                f,meta=doll_case(self.k)
                if failure=='missing':f.tables[13]=[]
                elif failure=='other_option_only':f.tables[13]=f.tables[13][1:]
                elif failure=='ambiguous':f.tables[13].append([12,0,2,f.tables[6][1][3],6,1])
                elif failure=='wrong_zone':f.tables[6][0][1]=1
                elif failure=='wrong_seat':f.tables[6][0][0]=1
                elif failure=='outside_pool':meta['public']['pools']['dolls']=list(DOLLS[1:])
                else:del meta['public']['pools']['dolls']
                with self.assertRaises(Unsupported):self.evaluate(f,meta)

    def test_other_event_and_page_do_not_turn_unknown_key_into_free_relic(self):
        for category,position,value in (('event',31,'ROOM_FULL_OF_CHEESE'),
                ('event_page',32,'DOLL_ROOM.pages.INITIAL.description'),
                ('event_page',32,'DOLL_ROOM.pages.FABLE.description')):
            with self.subTest(value=value):
                f,meta=doll_case(self.k);f.glob[position]=vocab_id(self.k,category,value)
                result,states=self.evaluate(f,meta)
                self.assertIsNone(result);self.assertFalse(states)

    def test_initial_paid_choice_keeps_cost_and_unrevealed_choice_distribution(self):
        f,meta=doll_case(self.k,page='DOLL_ROOM.pages.INITIAL.description')
        key='DOLL_ROOM.pages.INITIAL.options.TAKE_SOME_TIME'
        f.tables[12][0][3]=vocab_id(self.k,'event_option_key',key)
        value=vocab_id(self.k,'var_name','TakeTimeHpLoss')
        f.tables[2].append([12,0,-1,value,13,13,13,2])
        # Initial buttons do not reveal any individual doll.
        f.tables[13]=[]
        result,states=self.evaluate(f,meta)
        self.assertIsNotNone(result);self.assertFalse(result['partial'])
        self.assertEqual('mean',result['aggregation'])
        self.assertTrue(states)
        self.assertTrue(all(state.tables[0][0][5]==27 for state in states))
        self.assertGreater(len({self.k.name('relic',s.tables[6][0][3]) for s in states}),1)


if __name__=='__main__':unittest.main()
