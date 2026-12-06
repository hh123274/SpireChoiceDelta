import copy
import base64
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge
from test_followups import request
from test_outcomes import public_case
from test_rest_previews import card,encoded
from frame import Frame
from worker import assess


def amalgamator_case(k,strike=True):
    f,meta=public_case(k);f.tables[1]=[];f.tables[2]=[v for v in f.tables[2] if v[0]!=1]
    base='STRIKE_SILENT' if strike else 'DEFEND_SILENT';other='DEFEND_SILENT' if strike else 'STRIKE_SILENT'
    card(f,k,base,count=2);card(f,k,base,level=1);card(f,k,other,count=2)
    f.tables[0][0][18]=5
    suffix='STRIKES' if strike else 'DEFENDS';gift='ULTIMATE_STRIKE' if strike else 'ULTIMATE_DEFEND'
    f.tables[12][0][3]=k.vocab['event_option_key']['entries'].index('AMALGAMATOR.pages.INITIAL.options.COMBINE_'+suffix)
    f.tables[12][0][7:9]=[-1,-1]
    child=f.clone();child.glob[:2]=[3,10];child.tables[15]=[]
    for i in (0,1):
        chosen=child.import_item(f,1,i);child.tables[1][chosen][0]=7;child.tables[1][chosen][22]=i
        child.tables[15].append([7,0,1,chosen,-1,0,0])
    meta['public']['targets']['AMALGAMATOR_'+suffix]={'frame':encoded(child),'labels':[base,base+'+']}
    template=f.clone();j=card(template,k,gift,zone=7);template.tables[15]=[[7,0,1,j,-1,0,0]]
    meta['public']['cards'].append({'frame':encoded(template),'upgraded':False})
    return f,meta,gift


def amalgamator_popup_case(k,strike=True):
    f,meta,gift=amalgamator_case(k,strike)
    key='AMALGAMATOR_STRIKES' if strike else 'AMALGAMATOR_DEFENDS'
    f=Frame(base64.b64decode(meta['public']['targets'][key]['frame']));f.glob[27:30]=[2,2,0]
    meta.update(selection_amalgamator=True,selection_followup_card=gift)
    return f,meta,gift


class MoreEventTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()

    def test_amalgamator_compares_valid_two_card_removals_then_adds_named_card(self):
        for strike in (True,False):
            with self.subTest(strike=strike):
                f,meta,gift=amalgamator_case(self.k,strike);before=f.encode(),copy.deepcopy(meta);states=[]
                class Scorer:
                    def evaluate(self,raw,*args):
                        state=Frame(raw);states.append(state)
                        return .1+.01*sum(c[3] for c in state.tables[1])+.1*sum(c[3]*c[5] for c in state.tables[1])
                row=assess(request(f,['combine'],meta),Scorer(),self.k)['rows'][0]
                self.assertIsNotNone(row['pwin'],row);self.assertAlmostEqual(.24,row['pwin'])
                self.assertAlmostEqual(-1,row['delta_pp'])
                for state in states[1:]:
                    self.assertEqual(4,sum(c[3] for c in state.tables[1]))
                    self.assertEqual(1,sum(c[3] for c in state.tables[1] if self.k.name('card',c[4])==gift))
                    other='DEFEND_SILENT' if strike else 'STRIKE_SILENT'
                    self.assertEqual(2,sum(c[3] for c in state.tables[1] if self.k.name('card',c[4])==other))
                self.assertEqual(before,(f.encode(),meta))

    def test_amalgamator_missing_target_metadata_does_not_gain_free_card(self):
        f,meta,_=amalgamator_case(self.k);del meta['public']['targets']['AMALGAMATOR_STRIKES']
        class Constant:
            def evaluate(self,*args):return .5
        row=assess(request(f,['combine'],meta),Constant(),self.k)['rows'][0]
        self.assertIsNone(row['pwin'])

    def test_architect_dialogue_requires_exact_structural_metadata(self):
        f,meta=public_case(self.k);f.tables[12][0][3]=1;f.tables[12][0][2]=3;f.tables[12][0][7:9]=[-1,-1]
        class Constant:
            def evaluate(self,*args):return .37
        for ids,supported in [([3],True),([0],False),([],False)]:
            meta['public']['architect_dialogue_options']=ids
            row=assess(request(f,['story dialogue'],meta),Constant(),self.k)['rows'][0]
            if supported:
                self.assertEqual(.37,row['pwin']);self.assertEqual(0,row['delta_pp']);self.assertIn('剧情对话',row['note'])
            else:self.assertIsNone(row['pwin'])
        f.tables[12][0][4]=1;meta['public']['architect_dialogue_options']=[3]
        self.assertIsNone(assess(request(f,['locked'],meta),Constant(),self.k)['rows'][0]['pwin'])

    def test_amalgamator_popup_first_target_compares_completion_and_full_pick_keeps_gift(self):
        for strike in (True,False):
            f,meta,gift=amalgamator_popup_case(self.k,strike);states=[]
            class Scorer:
                def evaluate(self,raw,*args):
                    state=Frame(raw);states.append(state)
                    return .1+.01*sum(c[3] for c in state.tables[1])+.1*sum(c[3]*c[5] for c in state.tables[1])
            rows=assess(request(f,['plain','upgraded'],meta),Scorer(),self.k)['rows']
            self.assertAlmostEqual(.24,rows[0]['pwin']);self.assertAlmostEqual(.14,rows[1]['pwin'])
            self.assertIn('剩余可选目标',rows[0]['note'])
            for state in states[1:]:self.assertEqual(1,sum(c[3] for c in state.tables[1] if self.k.name('card',c[4])==gift))
            plain=f.tables[15][0][3];f.tables[1][plain][24]=1
            rows=assess(request(f,['plain','upgraded'],meta),Scorer(),self.k)['rows']
            self.assertAlmostEqual(.24,rows[0]['pwin']);self.assertAlmostEqual(.14,rows[1]['pwin'])
            f.tables[1][plain][24]=2;f.tables[15]=[[8,0,-1,-1,-1,0,0]]
            row=assess(request(f,['confirm'],meta),Scorer(),self.k)['rows'][0]
            self.assertAlmostEqual(.24,row['pwin'])

    def test_amalgamator_popup_missing_gift_or_public_data_never_falls_back_to_only_removal(self):
        f,meta,_=amalgamator_popup_case(self.k)
        class Constant:
            def evaluate(self,*args):return .5
        for field in ('selection_followup_card','public'):
            broken=copy.deepcopy(meta);del broken[field]
            rows=assess(request(f,['plain','upgraded'],broken),Constant(),self.k)['rows']
            self.assertTrue(all(r['pwin'] is None for r in rows),rows)


if __name__=='__main__':unittest.main()
