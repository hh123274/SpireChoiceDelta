"""Public event item names: dynamic titles, articles, typed placeholders and refs."""
from pathlib import Path
import copy
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from test_effect_coverage import knowledge,own
from test_followups import request,Scorer
from test_rest_previews import card
from test_outcomes import public_case
from test_remaining_relics import fur_case
from test_enchant_projection import full_enchant_case
from choices import Unsupported,project_choice
from events import describe_event
from frame import Frame
from worker import assess


DAGGER='WATERFALL_OF_OBVIOUS_SECRETS.pages.ENTER.options.BE_NICE'
CHEESE='ROOM_FULL_OF_CHEESE.pages.INITIAL.options.SEARCH'
SHRINE='SHRINE_OF_THE_WARLORD.pages.INITIAL.options.'
BATH='THERMAE_NONUPEIPE.pages.INITIAL.options.DRINK_WATERS'
COURIER='POTION_COURIER.pages.INITIAL.options.GRAB_POTIONS'
BATH_RELICS=('BLESSED_ANTLER','BRILLIANT_SCARF','DELICATE_FROND','DIAMOND_DIADEM',
    'FUR_COAT','GLITTER','JEWELRY_BOX','SIGNET_RING','BEAUTIFUL_BRACELET')


def fixed_event_case(k,key,items,values=None):
    """One event with public, option-owned item refs and explicit printed values.

    items are (category, name[, upgrade level]); these are revealed entities,
    never inferred rewards from a similarly named card elsewhere in the frame.
    """
    # The compact test fixture omits relic localization. These exact titles
    # were checked in the installed game's English localization; full model
    # smoke knowledge already contains them.
    relic_titles={'CHOSEN_CHEESE':'The Chosen Cheese','MIGHTY_WINGS':'Mighty Wings','ANCHOR':'Anchor'}
    for name,title in relic_titles.items():
        k.texts.setdefault('relics',{}).setdefault(name+'.title',title)
    f=fixture(6)
    for table in (1,2,6,7,13,19):f.tables[table]=[]
    card(f,k,'STRIKE_SILENT')
    f.tables[12]=[[1,f.seat,0,k.vocab['event_option_key']['entries'].index(key),0,-1,-1,-1,-1,-1,-1,0,0,0]]
    f.tables[15]=[[11,f.seat,12,0,-1,0,0]]
    for item in items:
        category,name=item[:2];level=item[2] if len(item)>2 else 0
        cid=k.vocab[category]['entries'].index(name)
        table={'card':1,'relic':6,'potion':7}[category]
        index=len(f.tables[table])
        if table==1:card(f,k,name,level=level,zone=8)
        elif table==6:f.tables[6].append([f.seat,2,index,cid,-1,2,0,-1,0])
        else:f.tables[7].append([f.seat,2,index,cid,0,-1,0])
        f.tables[13].append([12,0,{'card':1,'relic':2,'potion':3}[category],cid,table,index])
    f.tables[12][0][13]=len(f.tables[13])
    for name,value in (values or {}).items():
        f.tables[2].append([12,0,-1,k.vocab['var_name']['entries'].index(name),value,value,value,2])
    return f


def bath_event_case(k,relic='BLESSED_ANTLER'):
    """Actual DrinkRelic pool item, with required public pickup previews."""
    if relic=='FUR_COAT':f,meta=fur_case(k,count=8,nodes=4)
    elif relic=='BEAUTIFUL_BRACELET':
        f,meta,_,_=full_enchant_case(k,relic=relic,enchantment='SWIFT',
            cards=[('STRIKE_SILENT',1,3),('POISONED_STAB',0,2)])
    else:f,meta=public_case(k,[relic])
    f.glob[33]=0
    f.tables[12][0][3]=k.vocab['event_option_key']['entries'].index(BATH)
    f.tables[12][0][7:9]=[-1,-1]
    curse=card(f,k,'GUILTY',zone=8)
    f.tables[13].append([12,0,1,k.vocab['card']['entries'].index('GUILTY'),1,curse])
    f.tables[12][0][13]=len(f.tables[13])
    for name,value in [('DrinkHpLoss',9),('DrinkGuiltyCount',2)]:
        f.tables[2].append([12,0,-1,k.vocab['var_name']['entries'].index(name),value,value,value,2])
    return f,meta


def fixed_event_smoke_cases(k):
    bath,bath_meta=bath_event_case(k)
    return [
        ('DINGY_DAGGER',fixed_event_case(k,DAGGER,[('card','DINGY_DAGGER')]),{}),
        ('CHOSEN_CHEESE',fixed_event_case(k,CHEESE,[('relic','CHOSEN_CHEESE')],{'Damage':14}),{}),
        ('MIGHTY_WINGS',fixed_event_case(k,SHRINE+'TAKE_WINGS',[('card','CLUMSY'),('relic','MIGHTY_WINGS')]),{}),
        ('BATH_DRINK',bath,bath_meta),
    ]


def card_count(f,k,name):
    return sum(row[3] for row in f.tables[1] if k.name('card',row[4])==name)


class EventItemNameTests(unittest.TestCase):
    def setUp(self):self.k=knowledge()

    def project_immutable(self,f):
        before=f.encode();out,_=project_choice(f,0,self.k)
        self.assertEqual(before,f.encode())
        return out

    def test_dingy_dagger_dynamic_title_adds_one_and_preserves_damage(self):
        self.assertNotIn('DINGY_DAGGER.title',self.k.texts['cards'])
        self.assertEqual('Dingy Dagger',self.k.texts['cards']['DINGY_DAGGER.title.dingy'])
        f=fixed_event_case(self.k,DAGGER,[('card','DINGY_DAGGER'),('card','DAZED')])
        dagger=next(i for i,c in enumerate(f.tables[1]) if self.k.name('card',c[4])=='DINGY_DAGGER')
        damage=next(v[4:7] for v in f.variables(1,dagger) if self.k.name('var_name',v[3])=='Damage')
        out=self.project_immutable(f)
        self.assertEqual(1,card_count(out,self.k,'DINGY_DAGGER'))
        self.assertEqual(0,card_count(out,self.k,'DAZED'))
        self.assertEqual(2,out.tables[0][0][18])
        added=next(i for i,c in enumerate(out.tables[1]) if self.k.name('card',c[4])=='DINGY_DAGGER')
        self.assertEqual(damage,next(v[4:7] for v in out.variables(1,added) if self.k.name('var_name',v[3])=='Damage'))

    def test_dagger_public_egg_upgrade_and_acquisition_hooks_are_preserved(self):
        f=fixed_event_case(self.k,DAGGER,[('card','DINGY_DAGGER',1)])
        own(f,self.k,'MOLTEN_EGG');own(f,self.k,'LUCKY_FYSH');own(f,self.k,'BOOK_OF_FIVE_RINGS',4)
        out=self.project_immutable(f)
        added=next(i for i,c in enumerate(out.tables[1]) if self.k.name('card',c[4])=='DINGY_DAGGER')
        self.assertEqual(1,out.tables[1][added][5])
        self.assertEqual(1,card_count(out,self.k,'DINGY_DAGGER'))
        expected=self.k.catalog['card'][str(out.tables[1][added][4])][1]['vars']['Damage']['base']
        self.assertEqual(expected,next(v[4] for v in out.variables(1,added) if self.k.name('var_name',v[3])=='Damage'))
        self.assertEqual(115,out.tables[0][0][8]);self.assertEqual(60,out.tables[0][0][5])
        book=next(r for r in out.tables[6] if self.k.name('relic',r[3])=='BOOK_OF_FIVE_RINGS')
        self.assertEqual(0,book[4])

    def test_unupgraded_egg_card_is_not_fabricated_from_name(self):
        f=fixed_event_case(self.k,DAGGER,[('card','DINGY_DAGGER')]);own(f,self.k,'MOLTEN_EGG')
        with self.assertRaises(Unsupported):project_choice(f,0,self.k)

    def test_chosen_cheese_keeps_hp_cost_without_triggering_future_combat_gain(self):
        f=fixed_event_case(self.k,CHEESE,[('relic','CHOSEN_CHEESE')],{'Damage':14})
        out=self.project_immutable(f)
        self.assertEqual([26,80],out.tables[0][0][5:7])
        self.assertEqual(['CHOSEN_CHEESE'],[self.k.name('relic',r[3]) for r in out.tables[6]])
        self.assertEqual(1,out.tables[0][0][18])

    def test_shrine_weapon_and_shield_placeholders_select_the_exact_public_card(self):
        for option,name in [('TAKE_WEAPON','MIGHTY_WEAPON'),('TAKE_SHIELD','MIGHTY_SHIELD')]:
            with self.subTest(option=option):
                f=fixed_event_case(self.k,SHRINE+option,[('card',name),('relic','ANCHOR')])
                out=self.project_immutable(f)
                self.assertEqual(1,card_count(out,self.k,name));self.assertEqual([],out.tables[6])

    def test_shrine_wings_mixed_refs_add_both_curse_and_relic(self):
        f=fixed_event_case(self.k,SHRINE+'TAKE_WINGS',[('card','CLUMSY'),('relic','MIGHTY_WINGS')])
        out=self.project_immutable(f)
        self.assertEqual(1,card_count(out,self.k,'CLUMSY'))
        self.assertEqual(['MIGHTY_WINGS'],[self.k.name('relic',r[3]) for r in out.tables[6]])

    def test_bath_keeps_damage_multiple_curses_and_revealed_relic(self):
        f=fixed_event_case(self.k,BATH,[('relic','ANCHOR'),('card','GUILTY')],{'DrinkHpLoss':9,'DrinkGuiltyCount':2})
        out=self.project_immutable(f)
        self.assertEqual([31,80],out.tables[0][0][5:7]);self.assertEqual(2,card_count(out,self.k,'GUILTY'))
        self.assertEqual(3,out.tables[0][0][18])
        self.assertEqual(['ANCHOR'],[self.k.name('relic',r[3]) for r in out.tables[6]])

    def test_foul_potion_singular_and_plural_names_resolve_public_quantity(self):
        # This checks parsing only. The real courier offers skippable individual
        # rewards, so an entrance estimate must separately optimize taking them.
        for count in (1,2,3):
            with self.subTest(count=count):
                f=fixed_event_case(self.k,COURIER,[('potion','FOUL_POTION')],{'FoulPotions':count})
                before=f.encode();effects,branch=describe_event(f,0,self.k)
                self.assertEqual([('item',(7,0))]*count,effects);self.assertIsNone(branch)
                self.assertEqual(before,f.encode())

    def test_all_nine_actual_bath_relics_keep_full_cost_and_pickup_effects(self):
        for name in BATH_RELICS:
            with self.subTest(relic=name):
                f,meta=bath_event_case(self.k,name);before=f.encode(),copy.deepcopy(meta);states=[]
                deck_size=f.tables[0][0][18]
                class Capture:
                    def evaluate(self,raw,*args):
                        state=Frame(raw);states.append(state)
                        return .3+state.tables[0][0][5]/1000+sum(c[3] for c in state.tables[1] if c[12]>1)/100
                row=assess(request(f,[name],meta),Capture(),self.k)['rows'][0]
                self.assertIsNotNone(row['pwin'],row);self.assertFalse(row.get('partial'),row)
                self.assertGreater(len(states),1)
                for state in states[1:]:
                    self.assertEqual([31,80],state.tables[0][0][5:7])
                    self.assertEqual(2,card_count(state,self.k,'GUILTY'))
                    self.assertEqual([name],[self.k.name('relic',r[3]) for r in state.tables[6]])
                    self.assertEqual(deck_size+2+(name=='JEWELRY_BOX'),state.tables[0][0][18])
                    self.assertEqual(988 if name=='SIGNET_RING' else 100,state.tables[0][0][8])
                    if name=='JEWELRY_BOX':self.assertEqual(1,card_count(state,self.k,'APOTHEOSIS'))
                    if name=='FUR_COAT':self.assertEqual(4,sum(bool(r[5]&1) for r in state.tables[10]))
                    if name=='BEAUTIFUL_BRACELET':
                        self.assertEqual(4,sum(c[3] for c in state.tables[1] if c[12]>1))
                        self.assertTrue(all(c[12:14]==[self.k.vocab['enchantment']['entries'].index('SWIFT'),2]
                            for c in state.tables[1] if c[12]>1))
                        self.assertTrue(all(c[12]<=1 for c in state.tables[1] if self.k.name('card',c[4])=='GUILTY'))
                self.assertEqual(before,(f.encode(),meta))

    def test_unknown_placeholder_is_not_assumed_to_mean_the_only_ref(self):
        f=fixed_event_case(self.k,DAGGER,[('card','DINGY_DAGGER')])
        self.k.texts['events'][DAGGER+'.description']='Obtain {UnknownTitle}.'
        with self.assertRaises(Unsupported):project_choice(f,0,self.k)

    def test_multiple_matching_entities_remain_ambiguous(self):
        f=fixed_event_case(self.k,DAGGER,[('card','DINGY_DAGGER'),('card','DINGY_DAGGER',1)])
        with self.assertRaises(Unsupported):project_choice(f,0,self.k)

    def test_references_owned_by_another_option_are_not_acquired(self):
        f=fixed_event_case(self.k,DAGGER,[('card','DINGY_DAGGER')]);f.tables[13][0][1]=1
        with self.assertRaises(Unsupported):project_choice(f,0,self.k)

    def test_fixed_event_smoke_cases_are_numeric_without_mutating_the_frame(self):
        for name,f,meta in fixed_event_smoke_cases(self.k):
            with self.subTest(event=name):
                before=f.encode(),copy.deepcopy(meta);row=assess(request(f,[name],meta),Scorer(),self.k)['rows'][0]
                self.assertIsNotNone(row['pwin'],row);self.assertIsNotNone(row['delta_pp'],row)
                self.assertEqual(before,(f.encode(),meta))


if __name__=='__main__':unittest.main()
