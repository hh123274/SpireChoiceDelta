"""Collapsed reward badges compare cards, even when skipping would be better."""
import base64
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture,FakeKnowledge
from test_followups import request
from frame import Frame
from worker import assess


class Names(FakeKnowledge):
    def name(self,category,index):
        return {('enum:RewardType',2):'Card',('card_reward_alt',4):'SKIP',
                ('card_reward_alt',5):'MAX_HP'}.get((category,index),super().name(category,index))


class DecliningScore:
    def evaluate(self,raw,*args):
        state=Frame(raw)
        return .6-sum({11:.1,12:.2}.get(c[4],0)*c[3] for c in state.tables[1])


def reward_case(real_alternatives=False):
    child=fixture();extra=child.tables[1][1][:];extra[4]=12;child.tables[1].append(extra)
    child.tables[15]=[[12,0,1,1,-1,0,0],[12,0,1,2,-1,0,0]]
    labels=['less harmful card','more harmful card']
    if real_alternatives:
        child.tables[12]=[[5,0,i,key,0,-1,-1,-1,-1,-1,-1,0,-1,0] for i,key in enumerate((4,5))]
        child.tables[15]+=[[11,0,12,i,-1,0,0] for i in range(2)]
        labels+=['skip','max HP alternative']
    else:
        child.tables[15].append([10,0,-1,-1,-1,0,0]);labels.append('skip')
    parent=fixture(4);parent.tables[12]=[[3,0,0,2,0,-1,-1,-1,-1,-1,-1,0,-1,0]]
    parent.tables[15]=[[11,0,12,0,-1,0,0]]
    return parent,child,labels


def entry(parent,child,labels):
    meta={'rewards':{'0':{'frame':base64.b64encode(child.encode()).decode(),'labels':labels}}}
    return assess(request(parent,['open reward'],meta),DecliningScore(),Names())['rows'][0]


class CardRewardEntryTests(unittest.TestCase):
    def test_negative_cards_remain_negative_despite_zero_skip(self):
        parent,child,labels=reward_case();before=parent.encode(),child.encode()
        row=entry(parent,child,labels)
        self.assertAlmostEqual(-10,row['delta_pp'])
        self.assertEqual('less harmful card',row['best_followup'])
        self.assertEqual(2,row['candidates']);self.assertFalse(row['partial'])
        self.assertEqual(before,(parent.encode(),child.encode()))

    def test_real_skip_and_other_alternatives_are_not_card_candidates(self):
        parent,child,labels=reward_case(True);row=entry(parent,child,labels)
        self.assertAlmostEqual(-10,row['delta_pp']);self.assertFalse(row['partial'])
        self.assertEqual(2,row['candidates'])
        opened=assess(request(child,labels),DecliningScore(),Names())['rows']
        self.assertEqual(0,opened[2]['delta_pp'])

    def test_no_card_candidates_does_not_fall_back_to_skip(self):
        parent,child,labels=reward_case(True)
        child.tables[15]=child.tables[15][2:];labels=labels[2:]
        row=entry(parent,child,labels)
        self.assertIsNone(row['pwin']);self.assertIsNone(row['delta_pp'])
        self.assertIn('没有可选择的卡牌',row['note'])

    def test_unknown_card_keeps_known_negative_result_partial(self):
        parent,child,labels=reward_case();child.tables[1][1][4]=1
        row=entry(parent,child,labels)
        self.assertAlmostEqual(-20,row['delta_pp']);self.assertTrue(row['partial'])
        self.assertEqual('more harmful card',row['best_followup'])


if __name__=='__main__':unittest.main()
