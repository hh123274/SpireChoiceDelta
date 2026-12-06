import base64
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from test_effect_coverage import knowledge,own,rest_frame
from test_followups import request
from frame import Frame,Projection
from choices import project_choice,Unsupported
from plans import candidates_for
from worker import assess


def encoded(f):return base64.b64encode(f.encode()).decode()


def card(f,k,name,level=0,count=1,zone=6,link=-1):
    row=fixture().tables[1][0][:];row[0]=zone;row[1]=f.seat;row[3]=count
    row[4]=k.vocab['card']['entries'].index(name);row[5]=level;row[22]=link
    info=next(c for c in k.catalog['card'][str(row[4])] if c['level']==level)
    row[6]=info['energy_cost'];index=len(f.tables[1]);f.tables[1].append(row)
    for name,value in info.get('vars',{}).items():
        amount=value['base']
        if isinstance(amount,(float,int)) and int(amount)==amount:
            f.tables[2].append([1,index,-1,k.vocab['var_name']['entries'].index(name),int(amount),int(amount),int(amount),0])
    return index


def relic_offers(f,k,names):
    source=f.clone();source.glob[:2]=[9,2];source.tables[12]=[];source.tables[13]=[];source.tables[15]=[]
    counters={}
    for pos,name in enumerate(names):
        rid=k.vocab['relic']['entries'].index(name);index=len(source.tables[6])
        source.tables[6].append([f.seat,2,pos,rid,-1,2,0,-1,0]);counters[name]=0
        source.tables[12].append([6,f.seat,pos,0,0,-1,-1,6,index,-1,-1,0,-1,0])
        source.tables[15].append([11,f.seat,12,pos,-1,0,0])
        for key,value in k.relic_meta(rid).get('vars',{}).items():
            val=value['base']
            if isinstance(val,(int,float)) and int(val)==val:
                source.tables[2].append([6,index,-1,k.vocab['var_name']['entries'].index(key),int(val),int(val),int(val),0])
    return {'frame':encoded(source),'counters':counters}


def pet_case(k,option,count=2,upgrade=False,egg=False,bing=False,other_pet=False):
    f=rest_frame(k,option);f.tables[1]=[];f.tables[2]=[]
    evolve=option=='EVOLVE';original='BYRD_SWOOP' if evolve else 'BYRDONIS_EGG'
    replacement='GOD_BYRD' if evolve else 'BYRD_SWOOP';pet='BYRDINE' if evolve else 'BYRDPIP'
    if count:card(f,k,original,int(upgrade),count)
    if evolve:own(f,k,'ANCHOR');own(f,k,'BYRDPIP',6);own(f,k,'ICE_CREAM')
    if egg:own(f,k,'TOXIC_EGG' if evolve else 'MOLTEN_EGG')
    if bing:own(f,k,'BING_BONG')
    if other_pet:
        seat=f.tables[0][0][:];seat[0]=1;f.tables[0].append(seat);f.glob[2]=2
        i=own(f,k,'BYRDPIP',3);f.tables[6][i][0]=1
    child=f.clone()
    if count:
        child.glob[:2]=[3,8];child.glob[27:30]=[1,1,0]
        child.tables[12]=[];child.tables[15]=[]
        choice=card(child,k,original,int(upgrade),count,7,0)
        card(child,k,replacement,int((evolve and upgrade) or egg),1,9,choice)
        child.tables[15].append([7,f.seat,1,choice,-1,0,0])
    source={'frame':encoded(child),'target_count':count,'relics':relic_offers(f,k,[pet])}
    return f,{'rest':{option:source}}


def dig_case(k,names=None):
    if names is None:
        uncommon=next(k.name('relic',int(i)) for i,r in k.catalog['relic'].items()
                      if r.get('rarity')=='Uncommon' and r.get('pool')=='SHARED_RELIC_POOL' and not r.get('has_upon_pickup_effect'))
        names=['ANCHOR','BAG_OF_PREPARATION',uncommon,'ICE_CREAM']
    f=rest_frame(k,'DIG')
    return f,{'rest':{'DIG':{'batches':[relic_offers(f,k,names)],'pool_count':len(names),'pool_basis':'test public pool'}}},names


class RelicScorer:
    def __init__(self,k,names):self.values={k.vocab['relic']['entries'].index(n):v for n,v in zip(names,[.2,.4,.6,.9])}
    def evaluate(self,raw,*args):
        f=Frame(raw)
        return next((self.values[r[3]] for r in f.tables[6] if r[3] in self.values),.4)


class RestPreviewTests(unittest.TestCase):
    def test_hatch_transforms_every_copy_and_adds_companion(self):
        k=knowledge();f,meta=pet_case(k,'HATCH',count=3);before=f.encode()
        out,_=project_choice(f,0,k,meta)
        self.assertEqual([('BYRD_SWOOP',3)],[(k.name('card',c[4]),c[3]) for c in out.tables[1]])
        self.assertEqual('BYRDPIP',k.name('relic',out.tables[6][0][3]));self.assertEqual(0,out.tables[6][0][4])
        self.assertEqual(before,f.encode())

    def test_evolve_preserves_upgrade_and_replaces_companion_in_same_slot(self):
        k=knowledge();f,meta=pet_case(k,'EVOLVE',upgrade=True)
        out,_=project_choice(f,0,k,meta)
        self.assertEqual([('GOD_BYRD',1,2)],[(k.name('card',c[4]),c[5],c[3]) for c in out.tables[1]])
        self.assertEqual(['ANCHOR','BYRDINE','ICE_CREAM'],[k.name('relic',r[3]) for r in out.tables[6]])
        self.assertEqual([0,1,2],[r[2] for r in out.tables[6]])

    def test_hatch_and_evolve_accept_egg_modified_previews(self):
        k=knowledge()
        for option in ('HATCH','EVOLVE'):
            with self.subTest(option=option):
                f,meta=pet_case(k,option,egg=True);out,_=project_choice(f,0,k,meta)
                self.assertEqual(1,out.tables[1][0][5])

    def test_transform_triggers_card_acquisition_copy_hook(self):
        k=knowledge();f,meta=pet_case(k,'HATCH',count=2,bing=True)
        out,_=project_choice(f,0,k,meta);self.assertEqual(4,out.tables[0][0][18])

    def test_other_players_pet_is_not_a_duplicate_and_is_unchanged(self):
        k=knowledge();f,meta=pet_case(k,'HATCH',other_pet=True)
        out,_=project_choice(f,0,k,meta)
        self.assertEqual([(1,3),(0,0)],[(r[0],r[4]) for r in out.tables[6]])

    def test_hatch_without_eggs_still_models_obtaining_the_companion(self):
        k=knowledge();f,meta=pet_case(k,'HATCH',count=0)
        out,_=project_choice(f,0,k,meta);self.assertEqual(0,len(out.tables[1]));self.assertEqual(1,len(out.tables[6]))

    def test_stale_or_incomplete_transforms_do_not_report_a_partial_pet_effect(self):
        k=knowledge();f,meta=pet_case(k,'HATCH');source=meta['rest']['HATCH']
        source['target_count']=1
        with self.assertRaisesRegex(Unsupported,'数量'):project_choice(f,0,k,meta)
        source['target_count']=2;child=Frame(base64.b64decode(source['frame']));child.header[6]+=1;source['frame']=encoded(child)
        with self.assertRaisesRegex(Unsupported,'过期'):project_choice(f,0,k,meta)

    def test_dig_uses_rarity_weighted_mean_not_max_or_flat_mean(self):
        k=knowledge();f,meta,names=dig_case(k);before=f.encode()
        row=assess(request(f,['dig'],meta),RelicScorer(k,names),k)['rows'][0]
        self.assertAlmostEqual(.5*(.2+.4)/2+.33*.6+.17*.9,row['pwin'])
        self.assertAlmostEqual(10.1,row['delta_pp']);self.assertEqual('mean',row['aggregation'])
        self.assertEqual(1,row['coverage']);self.assertFalse(row['partial']);self.assertNotIn('best_followup',row)
        self.assertEqual(before,f.encode())

    def test_dig_missing_effect_is_not_filled_as_zero_or_hidden(self):
        k=knowledge();f,meta,names=dig_case(k)
        names[1]='WAR_PAINT';meta['rest']['DIG']['batches']=[relic_offers(f,k,names)]
        row=assess(request(f,['dig'],meta),RelicScorer(k,names),k)['rows'][0]
        self.assertAlmostEqual(.75,row['coverage']);self.assertTrue(row['partial'])
        self.assertAlmostEqual((.25*.2+.33*.6+.17*.9)/.75,row['pwin'])
        self.assertIn('未计入',row['note'])

    def test_dig_rejects_duplicate_pool_members(self):
        k=knowledge();f,meta,names=dig_case(k);meta['rest']['DIG']['batches']*=2
        with self.assertRaisesRegex(Unsupported,'重复'):list(candidates_for(f,0,k,meta))

    def test_dig_timeout_reports_probability_coverage(self):
        k=knowledge();f,meta,names=dig_case(k);clock=[0.0];scorer=RelicScorer(k,names)
        class Slow:
            def evaluate(self,*args):clock[0]+=8;return scorer.evaluate(*args)
        with patch('worker.time.monotonic',side_effect=lambda:clock[0]):
            row=assess(request(f,['dig'],meta),Slow(),k)['rows'][0]
        self.assertTrue(row['partial']);self.assertLess(row['coverage'],1)

    def test_random_upgrades_weight_physical_copies_without_replacement(self):
        k=knowledge();f,meta,names=dig_case(k);names[0]='WAR_PAINT'
        f.tables[1]=[];f.tables[2]=[]
        card(f,k,'ANTICIPATE',count=2);card(f,k,'BLADE_DANCE')
        meta['rest']['DIG']['batches']=[relic_offers(f,k,names)]
        child=f.clone();child.glob[:2]=[3,7];child.glob[27:30]=[1,1,0];child.tables[15]=[]
        for i,(name,count) in enumerate([('ANTICIPATE',2),('BLADE_DANCE',1)]):
            choice=card(child,k,name,count=count,zone=7,link=i)
            card(child,k,name,level=1,zone=9,link=choice)
            child.tables[15].append([7,0,1,choice,-1,0,0])
        meta['followups']={'upgrade':{'frame':encoded(child),'labels':['anticipate','blade']}}
        candidates=list(candidates_for(f,0,k,meta));war=k.vocab['relic']['entries'].index('WAR_PAINT')
        war_results=[c for c in candidates if c.frame and any(r[3]==war for r in c.frame.tables[6])]
        self.assertEqual(2,len(war_results))
        self.assertAlmostEqual(.25/3,war_results[0].weight);self.assertAlmostEqual(.25*2/3,war_results[1].weight)
        self.assertAlmostEqual(1,sum(c.weight for c in candidates))
        self.assertEqual([2,2],[sum(c[3] for c in r.frame.tables[1] if c[5]==1) for r in war_results])

    def test_random_upgrade_with_no_eligible_cards_still_has_inventory_value(self):
        k=knowledge();f,meta,names=dig_case(k);names[1]='WAR_PAINT'
        meta['rest']['DIG']['batches']=[relic_offers(f,k,names)]
        meta['followups']={'upgrade':{'frame':encoded(f),'labels':[],'empty':True}}
        row=assess(request(f,['dig'],meta),RelicScorer(k,names),k)['rows'][0]
        self.assertFalse(row['partial']);self.assertEqual(1,row['coverage'])


if __name__=='__main__':unittest.main()
