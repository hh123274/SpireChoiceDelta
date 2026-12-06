import base64
import copy
import itertools
import math
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from test_effect_coverage import knowledge,own
from test_ancients import ancient_frame
from test_rest_previews import encoded,card,relic_offers
from test_followups import request
from frame import Frame,Projection
from choices import Unsupported,project_choice
from public_items import PublicItems
from outcome_rules import relic_steps,event_steps,random_items,select,fixed,gift,reward,transform,FIXED_CARDS
from outcomes import OutcomeEvaluator
from worker import assess


def public_case(k,names=('DOWSING_ROD',),full=False):
    f=ancient_frame(k,list(names));f.tables[1]=[];f.tables[2]=[]
    for name,count in [('ANTICIPATE',2),('BLADE_DANCE',1),('POISONED_STAB',1)]:card(f,k,name,count=count)
    f.tables[0][0][18]=4
    card_names=set(FIXED_CARDS.values())|{'ANTICIPATE','BLADE_DANCE','POISONED_STAB','GUILTY','RELAX','GREED','WISH','FOLLY','APPARITION','CURSE_OF_THE_BELL','INJURY','WRITHE','DOUBT','REGRET','MAUL'}
    if full:card_names.update(k.name('card',int(i)) for i,levels in k.catalog['card'].items() if levels[0].get('pool') in ('SILENT_CARD_POOL','COLORLESS_CARD_POOL','CURSE_CARD_POOL'))
    else:
        for rarity in ('Common','Uncommon','Rare'):
            card_names.update(k.name('card',int(i)) for i,levels in list(k.catalog['card'].items()) if levels[0].get('pool')=='SILENT_CARD_POOL' and levels[0].get('rarity')==rarity)
    pools={};cards=[]
    for name in sorted(card_names):
        info=k.catalog['card'][str(k.vocab['card']['entries'].index(name))][0]
        pools.setdefault(info['pool'],[]).append(name)
    for upgrade in (False,True):
        for start in range(0,len(card_names),24):
            child=f.clone();child.glob[:2]=[3,12];child.tables[15]=[]
            for pos,name in enumerate(sorted(card_names)[start:start+24]):
                levels=k.catalog['card'][str(k.vocab['card']['entries'].index(name))]
                level=1 if upgrade and any(r['level']==1 for r in levels) else 0
                i=card(child,k,name,level=level,zone=7);child.tables[15].append([7,0,1,i,-1,0,0])
            cards.append({'frame':encoded(child),'upgraded':upgrade})
    relic_names=['ANCHOR','BAG_OF_PREPARATION','GOLDEN_PEARL','POMANDER','WAR_PAINT','WHETSTONE','NEOWS_TALISMAN']
    relic_names+=list(names)
    if full:relic_names += [k.name('relic',int(i)) for i,r in k.catalog['relic'].items() if r.get('pool') in ('SHARED_RELIC_POOL','SILENT_RELIC_POOL') and r.get('rarity') in ('Common','Uncommon','Rare')]
    else:
        for rarity in ('Uncommon','Rare'):
            relic_names.append(next(k.name('relic',int(i)) for i,r in k.catalog['relic'].items() if r.get('rarity')==rarity and r.get('pool')=='SHARED_RELIC_POOL' and not r.get('has_upon_pickup_effect')))
    relic_names=list(dict.fromkeys(relic_names))
    pools['relics']=[n for n in relic_names if k.relic_meta(k.vocab['relic']['entries'].index(n)).get('rarity') in ('Common','Uncommon','Rare')]
    pools['neow']=['GOLDEN_PEARL','POMANDER','NEOWS_TALISMAN']
    pools['curses']=['INJURY','DOUBT','REGRET','WRITHE']
    relics=[relic_offers(f,k,relic_names[i:i+24]) for i in range(0,len(relic_names),24)]
    # Batch fixtures must not duplicate the parent's offered relic rows.
    for batch in relics:
        child=Frame(base64.b64decode(batch['frame']));n=len(names)
        child.tables[6]=child.tables[6][n:]
        child.tables[2]=[[v[0],v[1]-n,*v[2:]] if v[0]==6 else v for v in child.tables[2] if v[0]!=6 or v[1]>=n]
        child.tables[12]=[];child.tables[13]=[];child.tables[15]=[];batch['frame']=encoded(child)
    potion_names=[n for rarity in ('Common','Uncommon','Rare') for n in [k.name('potion',int(i)) for i,r in k.catalog['potion'].items() if r.get('rarity')==rarity and r.get('pool')=='SHARED_POTION_POOL'][:5]]
    pools['potions']=potion_names[:]
    potion_names.append('AMBERGRIS');potions=f.clone();potions.tables[7]=[]
    for pos,name in enumerate(potion_names):potions.tables[7].append([0,2,pos,k.vocab['potion']['entries'].index(name),0,-1,0])
    targets={}
    for key,sub in [('upgrade',7),('transform',8),('remove',10)]:
        child=f.clone();child.glob[:2]=[3,sub];child.glob[27:30]=[1,1,0];child.tables[15]=[];labels=[]
        for i,c in enumerate(f.tables[1]):
            name=k.name('card',c[4]);choice=card(child,k,name,count=c[3],zone=7,link=i);labels.append(name)
            if sub==7:card(child,k,name,level=1,zone=9,link=choice)
            child.tables[15].append([7,0,1,choice,-1,0,0])
        targets[key]={'frame':encoded(child),'labels':labels}
    targets['NEOWS_TALISMAN']=copy.deepcopy(targets['upgrade'])
    pub={'cards':cards,'relics':relics,'potions':[{'frame':encoded(potions)}],'pools':pools,'targets':targets,
         'character_pool':'SILENT_CARD_POOL','card_odds':{'Common':.6,'Uncommon':.37,'Rare':.03},
         'basis':'constructed public pool','potion_odds':{'Common':.65,'Uncommon':.25,'Rare':.10},'potion_can_procure':{n:True for n in potion_names},
         'transforms':{n:pools['SILENT_CARD_POOL'] for n in ('ANTICIPATE','BLADE_DANCE','POISONED_STAB')}}
    return f,{'public':pub}


class Scorer:
    def __init__(self,k):self.k=k
    def evaluate(self,raw,*args):
        f=Frame(raw);p=.25+.0001*f.tables[0][0][8]
        for c in f.tables[1]:
            info=self.k.catalog['card'].get(str(c[4]),[{}])[0]
            p+=c[3]*(-.03 if info.get('type')=='Curse' else .015+.02*c[5])
        p+=sum(.0001*(r[3]%19) for r in f.tables[6]);p+=.008*len(f.tables[7])
        return min(.99,max(.01,p))


class OutcomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.k=knowledge()
    def evaluate(self,f,meta,steps):
        bank=PublicItems(f,meta,self.k);scorer=Scorer(self.k)
        return OutcomeEvaluator(bank,scorer.evaluate,time.monotonic()+20).run(Projection(f).build(),steps,19)

    def test_all_fixed_ancient_cards_work_without_hover_tip_refs(self):
        names=list(FIXED_CARDS)+['PAELS_HORN','SERE_TALON','CURSED_PEARL','NEOWS_SACRIFICE']
        f,meta=public_case(self.k,names);before=f.encode(),copy.deepcopy(meta)
        result=assess(request(f,names,meta),Scorer(self.k),self.k)
        self.assertTrue(all(r['pwin'] is not None for r in result['rows']),result)
        self.assertEqual(before,(f.encode(),meta))

    def test_fixed_gift_has_correct_count_and_exact_card(self):
        f,meta=public_case(self.k,['PAELS_HORN']);bank=PublicItems(f,meta,self.k);states=[]
        def score(raw):states.append(Frame(raw));return .5
        OutcomeEvaluator(bank,score,time.monotonic()+5).run(Projection(f).build(),relic_steps('PAELS_HORN',bank))
        self.assertEqual(2,sum(c[3] for c in states[0].tables[1] if self.k.name('card',c[4])=='RELAX'))
        self.assertEqual(1,len(states[0].tables[6]))

    def test_public_potion_weights_remain_available_for_future_statistics(self):
        f,meta=public_case(self.k);bank=PublicItems(f,meta,self.k)
        weights=bank.weights(7,bank.pools['potions'])
        for rarity,chance in [('Common',.65),('Uncommon',.25),('Rare',.10)]:
            self.assertAlmostEqual(chance,sum(w for n,w in zip(bank.pools['potions'],weights) if bank.info(7,n)['rarity']==rarity))

    def test_chance_and_choice_order_is_not_interchanged(self):
        f,meta=public_case(self.k);f.tables[0][0][8]=0;bank=PublicItems(f,meta,self.k)
        def payoff(n):return [fixed('gold',n)]
        chance_a=[('chance',[(payoff(900),.5,''),(payoff(100),.5,'')])]
        chance_b=[('chance',[(payoff(600),.5,''),(payoff(600),.5,'')])]
        ev=OutcomeEvaluator(bank,lambda raw:Frame(raw).tables[0][0][8]/1000,time.monotonic()+5)
        result=ev.run(Projection(f).build(),[('choices',[(chance_a,1,'A'),(chance_b,1,'B')])])
        self.assertAlmostEqual(.6,result.p);self.assertEqual('B',result.target)
        result=ev.run(Projection(f).build(),[('chance',[([('choices',[(payoff(900),1,'A'),(payoff(600),1,'B')])],.5,''),([('choices',[(payoff(100),1,'A'),(payoff(600),1,'B')])],.5,'')])])
        self.assertAlmostEqual(.75,result.p)

    def test_missing_random_potion_template_reports_partial_probability(self):
        f,meta=public_case(self.k);batch=meta['public']['potions'][0];child=Frame(base64.b64decode(batch['frame']));child.tables[7].pop(1);batch['frame']=encoded(child)
        result=self.evaluate(f,meta,[random_items(7)])
        self.assertTrue(result.partial);self.assertTrue(result.random_potion_rule)
        self.assertAlmostEqual(1-.65/5,result.coverage)
        self.assertAlmostEqual(Scorer(self.k).evaluate(Projection(f).build().encode())+.008,result.p)

    def test_random_upgrade_counts_copies_without_replacement(self):
        f,meta=public_case(self.k);states=[];bank=PublicItems(f,meta,self.k)
        ev=OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+10)
        result=ev.run(Projection(f).build(),[select('upgrade',2,random=True)])
        self.assertFalse(result.partial);self.assertFalse(result.sampled)
        self.assertEqual(4,len(states));self.assertTrue(all(sum(c[3] for c in s.tables[1] if c[5])==2 for s in states))

    def test_specified_single_copy_does_not_upgrade_whole_stack(self):
        f,meta=public_case(self.k);entry=meta['public']['targets']['NEOWS_TALISMAN'];child=Frame(base64.b64decode(entry['frame']))
        child.tables[15]=child.tables[15][:1];child.tables[1][child.tables[15][0][3]][3]=1;entry['frame']=encoded(child);entry['labels']=entry['labels'][:1]
        states=[];bank=PublicItems(f,meta,self.k)
        OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+5).run(Projection(f).build(),[select('NEOWS_TALISMAN',-1)])
        self.assertEqual(1,sum(c[3] for c in states[0].tables[1] if c[5]))

    def test_lost_coffer_includes_card_reward_and_weighted_potions(self):
        f,meta=public_case(self.k,['LOST_COFFER']);result=assess(request(f,['coffer'],meta),Scorer(self.k),self.k)['rows'][0]
        self.assertIsNotNone(result['pwin'],result);self.assertEqual('mean',result['aggregation']);self.assertTrue(result['sampled'])
        self.assertGreater(result['delta_pp'],1);self.assertTrue(result['random_potion_rule'])
        self.assertNotIn('random_potion_bonus_pp',result)

    def test_neows_bones_applies_nested_relic_effects_and_curse(self):
        f,meta=public_case(self.k,['NEOWS_BONES']);meta['public']['pools']['neow']=['GOLDEN_PEARL','ANCHOR'];meta['public']['pools']['curses']=['INJURY']
        states=[];bank=PublicItems(f,meta,self.k)
        result=OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+10,samples=3).run(Projection(f).build(),relic_steps('NEOWS_BONES',bank))
        self.assertTrue(result.sampled);self.assertFalse(result.partial)
        for s in states:
            self.assertEqual(f.tables[0][0][8]+150,s.tables[0][0][8]);self.assertEqual(3,len(s.tables[6]))
            self.assertEqual(1,sum(c[3] for c in s.tables[1] if self.k.name('card',c[4])=='INJURY'))

    def test_repeated_assessments_use_reproducible_local_sampling(self):
        f,meta=public_case(self.k,['LOST_COFFER']);q=request(f,['coffer'],meta)
        a=assess(q,Scorer(self.k),self.k);b=assess(q,Scorer(self.k),self.k)
        self.assertEqual(a['rows'],b['rows'])

    def test_event_random_reward_keeps_gold_cost(self):
        f,meta=public_case(self.k);key='ENDLESS_CONVEYOR.pages.ALL.options.SUSPICIOUS_CONDIMENT'
        f.tables[12][0][3]=self.k.vocab['event_option_key']['entries'].index(key)
        f.tables[2].append([12,0,-1,self.k.vocab['var_name']['entries'].index('Gold'),20,20,20,2])
        bank=PublicItems(f,meta,self.k);steps=event_steps(f,0,self.k,bank)
        self.assertEqual(fixed('gold',-20),steps[0]);self.assertTrue(steps[1][1]['uniform']);result=self.evaluate(f,meta,steps)
        self.assertAlmostEqual(Scorer(self.k).evaluate(Projection(f).build().encode())-.002+.008,result.p)
        self.assertTrue(result.random_potion_rule)

    def test_missing_card_rarity_wraps_upward_instead_of_renormalizing(self):
        f,meta=public_case(self.k,full=True);bank=PublicItems(f,meta,self.k)
        names=bank.pool(1,'COLORLESS_CARD_POOL');weights=bank.weights(1,names)
        rare=sum(w for n,w in zip(names,weights) if bank.info(1,n)['rarity']=='Rare')
        self.assertAlmostEqual(.03,rare)

    def test_special_event_pools_use_uniform_probabilities_and_keep_costs(self):
        for key,pool,table,variable in [
            ('DOLL_ROOM.pages.INITIAL.options.RANDOM','dolls',6,None),
            ('TRASH_HEAP.pages.INITIAL.options.DIVE_IN','forgotten_relics',6,'HpLoss'),
            ('TRASH_HEAP.pages.INITIAL.options.GRAB','forgotten_cards',1,'Gold')]:
            with self.subTest(key=key):
                f,meta=public_case(self.k);f.tables[12][0][3]=self.k.vocab['event_option_key']['entries'].index(key)
                if variable:f.tables[2].append([12,0,-1,self.k.vocab['var_name']['entries'].index(variable),10,10,10,2])
                meta['public']['pools'][pool]=['ANCHOR','BAG_OF_PREPARATION'] if table==6 else ['ANTICIPATE','BLADE_DANCE']
                bank=PublicItems(f,meta,self.k);steps=event_steps(f,0,self.k,bank)
                self.assertEqual(pool,steps[-1][1]['pool']);self.assertTrue(steps[-1][1]['uniform'])
                result=self.evaluate(f,meta,steps);self.assertFalse(result.partial);self.assertFalse(result.sampled)
                if variable:self.assertEqual(fixed('damage' if variable=='HpLoss' else 'gold',-10 if variable=='HpLoss' else 10),steps[0])

    def test_doll_choice_is_max_after_random_subset_not_best_of_whole_pool(self):
        f,meta=public_case(self.k);meta['public']['pools']['dolls']=['ANCHOR','BAG_OF_PREPARATION','GOLDEN_PEARL']
        bank=PublicItems(f,meta,self.k);score=Scorer(self.k);scores={}
        for name in bank.pools['dolls']:
            scores[name]=self.evaluate(f,meta,relic_steps(name,bank)).p
        result=self.evaluate(f,meta,[('relic_reward',dict(pool='dolls',offered=2))])
        expected=sum(max(scores[n] for n in pair) for pair in itertools.combinations(scores,2))/3
        self.assertAlmostEqual(expected,result.p);self.assertFalse(result.sampled)

    def test_mandatory_card_reward_cannot_invent_skip(self):
        f,meta=public_case(self.k);bank=PublicItems(f,meta,self.k)
        score=lambda raw:1-sum(c[3] for c in Frame(raw).tables[1])*.01
        ev=OutcomeEvaluator(bank,score,time.monotonic()+10,samples=2)
        state=Projection(f).build()
        forced=ev.run(state,[reward(offered=3,picked=2,can_skip=False)]).p
        optional=ev.run(state,[reward(offered=3,picked=2,can_skip=True)]).p
        self.assertAlmostEqual(optional-.02,forced)

    def test_roll_upgrade_respects_act_ascension_and_rare_exception(self):
        f,meta=public_case(self.k);bank=PublicItems(f,meta,self.k)
        common=bank.pool(1,rarity='Common')[0];rare=bank.pool(1,rarity='Rare')[0]
        def estimate(name,ascension):
            f.glob[8]=4;f.glob[6]=ascension;meta['public']['pools']['test_reward']=[name]
            bank=PublicItems(f,meta,self.k)
            score=lambda raw:sum(c[3] for c in Frame(raw).tables[1] if c[5])*.1
            return OutcomeEvaluator(bank,score,time.monotonic()+10,samples=80).run(Projection(f).build(),[reward('test_reward',1,can_skip=False,roll_upgrade=True)],seed=7).p
        self.assertAlmostEqual(.1,estimate(common,0))
        self.assertLess(estimate(common,7),.08)
        self.assertAlmostEqual(0,estimate(rare,0))

    def test_pandora_keeps_basic_cards_without_strike_or_defend_tag(self):
        f,meta=public_case(self.k);entry=meta['public']['targets']['transform'];child=Frame(base64.b64decode(entry['frame']))
        child.tables[1]=[];child.tables[15]=[];f.tables[1]=[]
        child.tables[2]=[v for v in child.tables[2] if v[0]!=1];f.tables[2]=[v for v in f.tables[2] if v[0]!=1]
        for name in ('STRIKE_SILENT','DEFEND_SILENT','NEUTRALIZE'):
            i=card(f,self.k,name);j=card(child,self.k,name,zone=7,link=i);child.tables[15].append([7,0,1,j,-1,0,0])
            meta['public']['transforms'][name]=['ANTICIPATE']
        child.tables[1]+=copy.deepcopy(f.tables[1]);entry['frame']=encoded(child)
        result=[];bank=PublicItems(f,meta,self.k)
        OutcomeEvaluator(bank,lambda raw:result.append(Frame(raw)) or .5,time.monotonic()+5).run(Projection(f).build(),[transform(-1,group='basic')])
        # The removal side retains Neutralize; the independent acquisition side
        # retains the entire original deck and adds two replacement cards.
        self.assertEqual(3,len(result))
        for state in result:
            names=[self.k.name('card',c[4]) for c in state.tables[1]]
            self.assertIn('NEUTRALIZE',names)
        names=[self.k.name('card',c[4]) for c in result[1].tables[1]]
        self.assertNotIn('STRIKE_SILENT',names);self.assertNotIn('DEFEND_SILENT',names)
        self.assertEqual(5,sum(c[3] for c in result[2].tables[1]))

    def test_downgraded_enchanted_card_can_be_randomly_upgraded_again(self):
        f,meta=public_case(self.k);f.tables[1]=[];f.tables[2]=[v for v in f.tables[2] if v[0]!=1]
        old=card(f,self.k,'ANTICIPATE',level=1)
        f.tables[1][old][12:14]=[2,3]
        child=f.clone();child.glob[:2]=[3,8]
        choice=card(child,self.k,'ANTICIPATE',level=1,zone=7,link=old)
        preview=card(child,self.k,'ANTICIPATE',zone=9,link=choice)
        child.tables[1][choice][12:14]=[2,3];child.tables[1][preview][12:14]=[2,3]
        child.tables[15]=[[7,0,1,choice,-1,0,0]]
        meta['public']['targets']['downgrade']={'frame':encoded(child),'labels':['down']}
        meta['public']['targets']['upgrade']={'frame':encoded(f),'empty':True}
        states=[];bank=PublicItems(f,meta,self.k)
        result=OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+5).run(Projection(f).build(),[select('downgrade',1,random=True),select('upgrade',1,random=True)])
        self.assertFalse(result.partial)
        self.assertEqual(1,len(states));self.assertEqual(1,states[0].tables[1][0][5]);self.assertEqual([2,3],states[0].tables[1][0][12:14])

    def test_unknown_random_event_clause_is_not_silently_skipped(self):
        f,meta=public_case(self.k);k=copy.deepcopy(self.k);key=k.name('event_option_key',f.tables[12][0][3])
        k.texts['events'][key+'.description']='Gain 20 Gold. Summon a random dragon.'
        with self.assertRaisesRegex(Unsupported,'未建模'):event_steps(f,0,k,PublicItems(f,meta,k))

    def test_stale_catalog_previews_are_rejected(self):
        f,meta=public_case(self.k);f.header[6]+=1
        with self.assertRaisesRegex(Unsupported,'过期'):PublicItems(f,meta,self.k)

    def test_reward_entrance_equals_best_generated_card_or_skip(self):
        f=fixture(4);f.tables[12]=[[3,0,0,self.k.vocab['enum:RewardType']['entries'].index('Card'),0,-1,-1,-1,-1,-1,-1,0,-1,0]];f.tables[15]=[[11,0,12,0,-1,0,0]]
        child=f.clone();child.glob[:2]=[5,0];child.tables[15]=[]
        for name in ('ANTICIPATE','BLADE_DANCE'):
            idx=card(child,self.k,name,zone=8);child.tables[15].append([12,0,1,idx,-1,0,0])
        child.tables[15].append([10,0,-1,-1,-1,0,0]);labels=['a','b','skip']
        meta={'rewards':{'0':{'frame':encoded(child),'labels':labels}}}
        scorer=Scorer(self.k);expected=assess(request(child,labels),scorer,self.k)
        actual=assess(request(f,['card reward'],meta),scorer,self.k)
        self.assertEqual(max(r['pwin'] for r in expected['rows']),actual['rows'][0]['pwin'])


if __name__=='__main__':unittest.main()
