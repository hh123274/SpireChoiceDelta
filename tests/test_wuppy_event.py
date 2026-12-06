"""Wuppy event buttons expose text-only tips and different initialized pets."""
import copy
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_effect_coverage import knowledge
from test_followups import request
from test_outcomes import public_case
from test_rest_previews import encoded
from choices import Unsupported
from frame import Frame,Projection
from outcome_rules import event_steps
from outcomes import OutcomeEvaluator
from public_items import PublicItems
from worker import assess

PREFIX='WUPPY_IN_TROUBLE.pages.INITIAL.options.'
KEYS=['HELP_IMMEDIATELY','BE_CAUTIOUS','IGNORE']

def wuppy_case(k,hp_loss=11,immediate_hp=60,cautious_hp=30):
    f,meta=public_case(k,['WUPPY'])
    f.tables[6]=[];f.tables[13]=[];f.tables[15]=[];f.tables[12]=[]
    f.tables[2]=[v for v in f.tables[2] if v[0] not in (6,12)]
    for slot,category,name in ((31,'event','WUPPY_IN_TROUBLE'),(32,'event_page','WUPPY_IN_TROUBLE.pages.INITIAL.description')):
        entries=k.vocab.get(category,{}).get('entries',[])
        f.glob[slot]=entries.index(name) if name in entries else 0
    for index,key in enumerate(KEYS):
        f.tables[12].append([1,f.seat,index,k.vocab['event_option_key']['entries'].index(PREFIX+key),0,-1,-1,-1,-1,-1,-1,0,0,0])
        f.tables[15].append([11,f.seat,12,index,-1,0,0])
        for name,value in [('ImmediateWuppyHp',immediate_hp),('CautiousWuppyHp',cautious_hp),('HpLoss',hp_loss)]:
            vid=k.vocab['var_name']['entries'].index(name)
            f.tables[2].append([12,index,-1,vid,value,value,value,2])
    gifts={};meta['public']['event_relics']=gifts
    for index,hp in enumerate((immediate_hp,cautious_hp)):
        child=f.clone();child.glob[:2]=[9,2];child.tables[12]=[];child.tables[13]=[];child.tables[15]=[[11,f.seat,6,0,-1,0,0]]
        child.tables[2]=[v for v in child.tables[2] if v[0]!=12]
        child.tables[6]=[[f.seat,2,0,k.vocab['relic']['entries'].index('WUPPY'),hp,k.vocab['enum:RelicStatus']['entries'].index('Normal'),0,-1,0]]
        for name in ('MaxHp','CurrentHp'):
            vid=k.vocab['var_name']['entries'].index(name)
            child.tables[2].append([6,0,-1,vid,hp,hp,hp,0])
        gifts[str(index)]={'key':PREFIX+KEYS[index],'relic':'WUPPY','hp':hp,'frame':encoded(child)}
    return f,meta

class WuppyEventTests(unittest.TestCase):
    def setUp(self):self.k=knowledge()
    def result(self,f,meta,index):
        states=[]
        bank=PublicItems(f,meta,self.k)
        result=OutcomeEvaluator(bank,lambda raw:states.append(Frame(raw)) or .5,time.monotonic()+5).run(Projection(f).build(),event_steps(f,index,self.k,bank))
        return result,states
    def test_two_same_id_pets_keep_option_specific_hp_and_costs(self):
        f,meta=wuppy_case(self.k);before=f.encode(),copy.deepcopy(meta)
        for index,hp in enumerate((60,30)):
            _,states=self.result(f,meta,index);out=states[-1]
            self.assertEqual(1,len(out.tables[6]));self.assertEqual(hp,out.tables[6][0][4])
            vars={self.k.name('var_name',v[3]):v[4] for v in out.variables(6,0)}
            self.assertEqual({'MaxHp':hp,'CurrentHp':hp},vars)
            self.assertEqual('Normal',self.k.name('enum:RelicStatus',out.tables[6][0][5]))
            injury=sum(c[3] for c in out.tables[1] if self.k.name('card',c[4])=='INJURY')
            self.assertEqual(1 if index==0 else 0,injury)
            self.assertEqual(f.tables[0][0][5]-(11 if index==1 else 0),out.tables[0][0][5])
        self.assertEqual(before,(f.encode(),meta))
    def test_public_custom_hp_used_without_hardcoded_60_or_30(self):
        f,meta=wuppy_case(self.k,immediate_hp=74,cautious_hp=41)
        self.assertEqual(74,self.result(f,meta,0)[1][-1].tables[6][0][4])
        self.assertEqual(41,self.result(f,meta,1)[1][-1].tables[6][0][4])
    def test_all_three_worker_rows_numeric_without_relic_tip_refs(self):
        f,meta=wuppy_case(self.k)
        class Score:
            def evaluate(self,raw,*args):
                state=Frame(raw)
                return .2+.001*state.tables[0][0][5]+sum(.001*r[4] for r in state.tables[6])
        rows=assess(request(f,KEYS,meta),Score(),self.k)['rows']
        self.assertEqual(3,len(rows));self.assertTrue(all(r['pwin'] is not None for r in rows),rows)
        self.assertNotEqual(rows[0]['pwin'],rows[1]['pwin'])
    def test_swapped_or_uninitialized_preview_rejected(self):
        for changed in ('swap','stats','status'):
            f,meta=wuppy_case(self.k);data=meta['public']['event_relics']['0']
            if changed=='swap':meta['public']['event_relics']['0']=meta['public']['event_relics']['1']
            else:
                import base64
                child=Frame(base64.b64decode(data['frame']))
                if changed=='stats':child.tables[6][0][4]=0
                else:child.tables[6][0][5]=self.k.vocab['enum:RelicStatus']['entries'].index('Disabled')
                data['frame']=encoded(child)
            with self.assertRaises(Unsupported):self.result(f,meta,0)
    def test_missing_option_preview_never_uses_name_keyed_canonical(self):
        f,meta=wuppy_case(self.k);del meta['public']['event_relics']['1']
        with self.assertRaises(Unsupported):self.result(f,meta,1)
    def test_multiplayer_keeps_requested_exclusion(self):
        f,meta=wuppy_case(self.k);f.glob[2]=2
        with self.assertRaises(Unsupported):self.result(f,meta,0)

if __name__=='__main__':unittest.main()
