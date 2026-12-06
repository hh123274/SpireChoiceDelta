"""Regression from the user's CardReward log: RING_OF_THE_SNAKE blocked every pick."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from choices import Knowledge,project_choice,Unsupported

# Exact English catalog descriptions from the installed SpireAdvisor v1.7.3.
TEXTS={
    'RING_OF_THE_SNAKE':'At the start of each combat, draw [blue]{Cards}[/blue] additional {Cards:plural:card|cards}.',
    'BOOK_OF_FIVE_RINGS':'Every [blue]{Cards}[/blue] {Cards:plural:card|cards} you add to your [gold]Deck[/gold], heal [green]{Heal}[/green] HP.',
    'LUCKY_FYSH':'Whenever you add a card to your [gold]Deck[/gold], gain [blue]{Gold}[/blue] [gold]Gold[/gold].',
    'FROZEN_EGG':'Whenever you add a Power into your [gold]Deck[/gold], [gold]Upgrade[/gold] it.',
    'MOLTEN_EGG':'Whenever you add an Attack card to your [gold]Deck[/gold], [gold]Upgrade[/gold] it.',
    'TOXIC_EGG':'Whenever you add a Skill into your [gold]Deck[/gold], [gold]Upgrade[/gold] it.',
    'BING_BONG':'Whenever you add a card to your [gold]Deck[/gold], add one additional copy.',
    'FRESNEL_LENS':'Whenever you add a card that gains [gold]Block[/gold] to your [gold]Deck[/gold], [gold]Enchant[/gold] it with [purple]Nimble[/purple] [blue]{NimbleAmount}[/blue].',
}


def knowledge_and_frame(name,text=None):
    k=object.__new__(Knowledge)
    k.catalog={'relic':{'2':{'text':text or TEXTS[name]}}}
    k.vocab={'relic':{'entries':['<PAD>','<UNK>',name]}}
    k.texts={}
    f=fixture();f.tables[6]=[[0,1,0,2,-1,0,0,-1,0]]
    return k,f


class RelicHookTests(unittest.TestCase):
    def test_already_upgraded_cards_are_not_blocked_or_upgraded_twice_by_eggs(self):
        for name,card_type in (('TOXIC_EGG','Skill'),('MOLTEN_EGG','Attack'),('FROZEN_EGG','Power')):
            with self.subTest(name=name):
                k,f=knowledge_and_frame(name)
                f.tables[1][1][5]=1
                k.catalog['card']={'11':[{'level':1,'type':card_type,'max_upgrade_level':1}]}
                out,_=project_choice(f,0,k)
                self.assertEqual(1,next(c for c in out.tables[1] if c[4]==11)[5])

    def test_egg_does_not_block_different_card_type(self):
        k,f=knowledge_and_frame('TOXIC_EGG')
        k.catalog['card']={'11':[{'level':0,'type':'Attack','max_upgrade_level':1}]}
        project_choice(f,0,k)

    def test_egg_upgrade_needed_without_public_preview_is_still_rejected(self):
        k,f=knowledge_and_frame('TOXIC_EGG')
        k.catalog['card']={'11':[{'level':0,'type':'Skill','max_upgrade_level':1}]}
        with self.assertRaises(Unsupported):project_choice(f,0,k)

    def test_multi_upgrade_power_is_not_assumed_finished(self):
        k,f=knowledge_and_frame('FROZEN_EGG');f.tables[1][1][5]=1
        k.catalog['card']={'11':[{'level':1,'type':'Power','max_upgrade_level':3}]}
        with self.assertRaises(Unsupported):project_choice(f,0,k)

    def test_snake_ring_allows_card_reward_and_preserves_relic(self):
        k,f=knowledge_and_frame('RING_OF_THE_SNAKE')
        before=f.encode()
        after,_=project_choice(f,0,k)
        self.assertEqual(2,after.tables[0][0][18])
        self.assertEqual(f.tables[6],after.tables[6])
        self.assertEqual(before,f.encode())

    def test_additional_draw_wording_is_not_deck_acquisition(self):
        for text in (
            'At the start of each combat, draw {Cards} additional cards.',
            'Draw an additional card at the start of combat.',
            'When you draw a card, gain additional Block.',
            'At combat start, add a card to your hand.',
        ):
            with self.subTest(text=text):
                k,f=knowledge_and_frame('DRAW_ONLY',text)
                project_choice(f,0,k)

    def test_actual_deck_acquisition_hooks_remain_detected(self):
        for name in TEXTS:
            if name=='RING_OF_THE_SNAKE':continue
            with self.subTest(name=name):
                k,f=knowledge_and_frame(name)
                with self.assertRaises(Unsupported):k.guard_hooks(f,'add',card_index=1)


if __name__=='__main__':unittest.main()
