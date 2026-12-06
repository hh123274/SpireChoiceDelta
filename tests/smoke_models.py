"""Integration smoke with installed model weights and upstream parser/engine.

Uses fabricated PUBLIC observations, not a live run; does not measure accuracy.
Reads installed files only. No model service is started and no game is changed.
"""
import argparse
import base64
import gc
import itertools
import json
import math
import pickle
import socketserver
import subprocess
import threading
import time
from pathlib import Path
import sys

parser=argparse.ArgumentParser()
parser.add_argument('--advisor',required=True)
parser.add_argument('--models',required=True)
parser.add_argument('--character',help='Only smoke this character, e.g. SILENT')
args=parser.parse_args()
root=Path(args.advisor)
sys.path.insert(0,str(root/'server'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_engine import fixture
from test_followups import parent_and_child,request
from test_ancients import ancient_frame,add_tip
from test_effect_coverage import shop_frame,rest_frame,own
from test_rest_previews import pet_case,dig_case,relic_offers,card,encoded
from test_outcomes import public_case
from test_requested_rules import duplicate_case,potion_case
from test_remaining_relics import mirror_case,fur_case
from test_selected_transform import selected_case
from test_potion_effects import held_potion,potion_trade_case
from test_more_pickups import enchant_shop_case
from test_more_events import amalgamator_case,amalgamator_popup_case
from test_enchant_projection import full_enchant_case
from test_event_item_names import fixed_event_smoke_cases
from test_doll_selection import doll_case,DOLLS
from test_potion_rewards import potion_courier_case
from test_wuppy_event import wuppy_case,KEYS as WUPPY_KEYS
from frame import Frame, Projection
from choices import Knowledge, project_choice, add_item
from plans import candidates_for
from worker import assess
from public_items import PublicItems
from outcome_rules import random_items
from outcomes import OutcomeEvaluator,assess_random_potions
from spire.proto import parse_frame
from infer import load_model, AdvisorEngine
from protocol import read_message, decode_request, encode_response, write_message
import torch
torch.set_num_threads(2)
v=json.loads((root/'vocab'/'vocab.json').read_text(encoding='utf-8'))['categories']
k=Knowledge(root/'vocab')
for path in sorted(Path(args.models).glob('*.pt')):
    if args.character and path.name.split('-')[0]!=args.character.upper():
        continue
    m=load_model(path,device=torch.device('cpu'),vocab_dir=root/'vocab')
    engine=AdvisorEngine.from_loaded_model(m,ux_guard=False)
    f=fixture()
    for tid in list(f.tables):
        if tid>=m.expected_n_tables:
            del f.tables[tid]
            del f.widths[tid]
    character=path.name.split('-')[0]
    f.tables[0][0][1]=v['character']['entries'].index(character)
    f.header[3],f.header[4]=m.vocab.hash,m.catalog.hash
    f.glob[9]=2
    if 21 in f.tables:
        # A public run row for the acting seat; no hidden information.
        f.tables[21]=[[0]*f.widths[21]]
    raw=f.encode()
    game='isolated-test'
    live=engine.handle_request({'op':'infer','id':0,'game':game,'prev_action':-1},raw)
    assert live['ok'], 'original observation rejected'
    state_before=pickle.dumps(engine.games[game])
    parse_frame(raw,verify_hashes=True)
    baseline=Projection(f).build().encode()
    after,_=project_choice(f,0,k)
    parse_frame(baseline,verify_hashes=True)
    parse_frame(after.encode(),verify_hashes=True)
    class LocalEvaluator:
        def evaluate(self, payload, game, expected):
            response=engine.handle_request({'op':'infer','id':1,'game':game,'peek':True,'prev_action':-1},payload)
            assert response['ok'], response
            assert not response['character_mismatch'], response
            p=response['pwin']
            assert 0<=p<=1
            return p
    query={'serial':1,'frame':base64.b64encode(raw).decode(),'game':'isolated-test',
             'labels':['test card','skip'],'model_file':path.name,'version':m.version}
    result=assess(query,LocalEvaluator(),k)
    assert result['rows'][0]['pwin'] is not None, result
    assert result['rows'][1]['delta_pp']==0, result
    assert raw==f.encode(), 'source frame mutated'
    assert state_before==pickle.dumps(engine.games[game]), 'peek changed original history/cycle/cache'
    rest,targets=parent_and_child()
    for probe in (rest,targets):
        for tid in list(probe.tables):
            if tid>=m.expected_n_tables:
                del probe.tables[tid];del probe.widths[tid]
        probe.header[3:5]=[m.vocab.hash,m.catalog.hash]
        probe.tables[0][0][1]=v['character']['entries'].index(character)
        probe.glob[9]=2
        if 21 in probe.tables:probe.tables[21]=[[0]*probe.widths[21]]
    rest.tables[12][0][3]=v['rest_option']['entries'].index('SMITH')
    parent_query=request(rest,['smith'],{'followups':{'upgrade':{'frame':base64.b64encode(targets.encode()).decode(),'labels':['first','second']}}})
    child_query=request(targets,['first','second'])
    for q in (parent_query,child_query):q.update(game=game,model_file=path.name,version=m.version)
    best=assess(parent_query,LocalEvaluator(),k)
    individual=assess(child_query,LocalEvaluator(),k)
    assert best['rows'][0]['pwin']==max(r['pwin'] for r in individual['rows']),best
    enchant=rest.clone();enchant.glob[0]=6;enchant.tables[12][0][2]=7
    enchant.tables[12][0][3]=v['event_option_key']['entries'].index('SELF_HELP_BOOK.pages.INITIAL.options.READ_THE_BACK')
    amount_id=v['var_name']['entries'].index('Enchantment1Amount')
    enchant.tables[2].append([12,0,-1,amount_id,2,2,2,2])
    enchant_targets=targets.clone();enchant_targets.glob[1]=9
    eid=v['enchantment']['entries'].index('SHARP');enchant_targets.glob[60:62]=[eid,2]
    for row in enchant_targets.tables[1]:
        if row[0]==9:row[5]=0;row[12:14]=[eid,2]
    eq=request(enchant,['enchant'],{'followups':{'enchant:7':{'frame':base64.b64encode(enchant_targets.encode()).decode(),'labels':['first','second']}}})
    iq=request(enchant_targets,['first','second'])
    for q in (eq,iq):q.update(game=game,model_file=path.name,version=m.version)
    eb=assess(eq,LocalEvaluator(),k);ei=assess(iq,LocalEvaluator(),k)
    assert eb['rows'][0]['pwin'] is not None,eb
    assert eb['rows'][0]['pwin']==max(r['pwin'] for r in ei['rows']),eb
    print(json.dumps({'event_best_enchant_equals_individual_max':'PASS','character':character}),flush=True)
    boundary=f.clone()
    for node in boundary.tables[10]:node[3]=0
    LocalEvaluator().evaluate(Projection(boundary).build().encode(),game,(path.name,m.version))
    assert state_before==pickle.dumps(engine.games[game]), 'nested previews changed original trackers'
    names=['VERY_HOT_COCOA','TOASTY_MITTENS','PUMPKIN_CANDLE','SILKEN_TRESS','NEOWS_TORMENT']
    ancient=ancient_frame(k,names)
    add_tip(ancient,k,4,'card','NEOWS_FURY')
    for tid in list(ancient.tables):
        if tid>=m.expected_n_tables:
            del ancient.tables[tid];del ancient.widths[tid]
    ancient.header[3:5]=[m.vocab.hash,m.catalog.hash]
    ancient.tables[0][0][1]=v['character']['entries'].index(character)
    ancient.glob[9]=2
    if 21 in ancient.tables:ancient.tables[21]=[[0]*ancient.widths[21]]
    ancient_raw=ancient.encode()
    ancient_query=request(ancient,names)
    ancient_query.update(game=game,model_file=path.name,version=m.version)
    ancient_result=assess(ancient_query,LocalEvaluator(),k)
    assert all(r['pwin'] is not None and r['delta_pp'] is not None for r in ancient_result['rows']),ancient_result
    for i in range(len(names)):
        projected,_=project_choice(ancient,i,k)
        parse_frame(projected.encode(),verify_hashes=True)
    assert ancient_raw==ancient.encode(), 'ancient previews changed source'
    assert state_before==pickle.dumps(engine.games[game]), 'ancient previews changed trackers'
    print(json.dumps({'ancient_relics':'PASS','character':character,'numeric_rows':len(names),
        'relics':names,'original_history_unchanged':True}),flush=True)
    probes=[('FAKE_MANGO',shop_frame(k,'FAKE_MANGO')),('MANGO',shop_frame(k,'MANGO'))]
    for action,relic,counter in [('KINDLE','PUMPKIN_CANDLE',0),('LIFT','GIRYA',1)]:
        probe=rest_frame(k,action);own(probe,k,relic,counter);probes.append((action,probe))
    probe=rest_frame(k,'HEAL',{'Heal':39});own(probe,k,'REGAL_PILLOW');own(probe,k,'STONE_HUMIDIFIER');probes.append(('HEAL',probe))
    probe=rest_frame(k,'COOK',{'Cards':2,'MaxHp':5});probe.tables[1][0][3]=2;probes.append(('COOK',probe))
    probe=rest_frame(k,'CLONE');probe.tables[1][0][12]=v['enchantment']['entries'].index('CLONE');probes.append(('CLONE',probe))
    probe=rest_frame(k,'RESTORE');ri=own(probe,k,'WUPPY',0)
    for key,val in [('CurrentHp',0),('MaxHp',30)]:
        probe.tables[2].append([6,ri,-1,v['var_name']['entries'].index(key),val,val,val,0])
    probes.append(('RESTORE',probe))
    for name,probe in probes:
        for tid in list(probe.tables):
            if tid>=m.expected_n_tables:del probe.tables[tid];del probe.widths[tid]
        probe.header[3:5]=[m.vocab.hash,m.catalog.hash]
        probe.tables[0][0][1]=v['character']['entries'].index(character)
        probe.glob[9]=2
        if 21 in probe.tables:probe.tables[21]=[[0]*probe.widths[21]]
        probe_raw=probe.encode()
        q=request(probe,[name]);q.update(game=game,model_file=path.name,version=m.version)
        response=assess(q,LocalEvaluator(),k)
        assert response['rows'][0]['pwin'] is not None,response
        assert probe.encode()==probe_raw,'effect preview mutated source'
        assert state_before==pickle.dumps(engine.games[game]),'effect preview mutated original trackers'
    print(json.dumps({'pickup_and_rest_effects':'PASS','character':character,'cases':[n for n,_ in probes],
        'original_history_unchanged':True}),flush=True)
    def adapt(probe):
        for tid in list(probe.tables):
            if tid>=m.expected_n_tables:del probe.tables[tid];del probe.widths[tid]
        probe.header[3:5]=[m.vocab.hash,m.catalog.hash]
        probe.tables[0][0][1]=v['character']['entries'].index(character)
        probe.glob[9]=2
        if 21 in probe.tables:probe.tables[21]=[[0]*probe.widths[21]]
        return probe
    def adapt_meta(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key=='frame':value[key]=encoded(adapt(Frame(base64.b64decode(item))))
                else:adapt_meta(item)
        elif isinstance(value,list):
            for item in value:adapt_meta(item)
    def potion_metadata(probe,meta=None,per_rarity=1):
        # Constructed three-rarity pool for exact integration comparisons.
        # The production bridge obtains the player's real unlocked pool.
        _,templates=public_case(k)
        target={} if meta is None else meta
        pub=target.setdefault('public',{})
        pub['potions']=templates['public']['potions']
        all_names=templates['public']['pools']['potions']
        names=[]
        for rarity in ('Common','Uncommon','Rare'):
            group=[n for n in all_names if k.catalog['potion'][str(k.vocab['potion']['entries'].index(n))]['rarity']==rarity]
            assert len(group)>=per_rarity
            names.extend(group[:per_rarity])
        pub.setdefault('pools',{})['potions']=names
        pub['potion_odds']={'Common':.65,'Uncommon':.25,'Rare':.10}
        pub['potion_can_procure']={n:True for n in names}
        adapt_meta(target)
        return target
    portfolio_scores={}
    def portfolio_score(state):
        payload=state.encode()
        if payload not in portfolio_scores:
            parse_frame(payload,verify_hashes=True)
            portfolio_scores[payload]=LocalEvaluator().evaluate(payload,game,(path.name,m.version))
        return portfolio_scores[payload]
    def independent_portfolio_value(state,meta,names):
        # Independent physical-bottle enumeration; old slots and attributes stay
        # intact, new bottles fill gaps. Do not call the production optimizer.
        bank=PublicItems(state,meta,k)
        old=[i for i,r in enumerate(state.tables[7]) if r[:2]==[state.seat,1]]
        bottles=[(True,state,i) for i in old]+[(False,*bank.get(7,n)) for n in names]
        count=min(state.tables[0][state.seat][9],len(bottles));values=[]
        for selected in itertools.combinations(range(len(bottles)),count):
            p=Projection(state.clone());p.potions=[i for i in p.potions if p.source.tables[7][i][0]!=state.seat]
            p.potions += [bottles[i][2] for i in selected if bottles[i][0]]
            for i in selected:
                was_held,source,index=bottles[i]
                if not was_held:add_item(p,7,p.source.import_item(source,7,index),k)
            values.append(portfolio_score(p.build()))
        return max(values)
    def potion_expectation(state,meta,count=1,replace=True,uniform=False):
        # Enumerate actual small distributions, independently of OutcomeEvaluator.
        bank=PublicItems(state,meta,k);values=[]
        def walk(pool,chosen,weight):
            if len(chosen)==count:
                values.append(weight*independent_portfolio_value(state,meta,chosen));return
            for name in pool:
                rarity=bank.info(7,name)['rarity']
                group_count=sum(bank.info(7,n)['rarity']==rarity for n in pool)
                chance=1/len(pool) if uniform else meta['public']['potion_odds'][rarity]/group_count
                walk(pool if replace else [n for n in pool if n!=name],chosen+[name],weight*chance)
        walk(meta['public']['pools']['potions'],[],1.)
        return math.fsum(values)
    wuppy,wuppy_meta=wuppy_case(k);adapt(wuppy);adapt_meta(wuppy_meta)
    before=wuppy.encode(),json.dumps(wuppy_meta,sort_keys=True)
    wq=request(wuppy,WUPPY_KEYS,wuppy_meta);wq.update(game=game,model_file=path.name,version=m.version)
    wr=assess(wq,LocalEvaluator(),k)
    assert len(wr['rows'])==3 and all(r['pwin'] is not None and not r.get('partial') for r in wr['rows']),wr
    assert before==(wuppy.encode(),json.dumps(wuppy_meta,sort_keys=True)),'Wuppy preview changed source'
    assert state_before==pickle.dumps(engine.games[game]),'Wuppy preview changed original history'
    print(json.dumps({'wuppy_event_initialized_options':'PASS','character':character,
        'rows':[{'label':r['label'],'delta_pp':r['delta_pp']} for r in wr['rows']],
        'source_and_history_unchanged':True}),flush=True)
    fixed_event_results=[]
    for name,probe,probe_meta in fixed_event_smoke_cases(k):
        adapt(probe);adapt_meta(probe_meta);before=probe.encode(),json.dumps(probe_meta,sort_keys=True)
        q=request(probe,[name],probe_meta);q.update(game=game,model_file=path.name,version=m.version)
        response=assess(q,LocalEvaluator(),k);row=response['rows'][0]
        assert row['pwin'] is not None and math.isfinite(row['delta_pp']),response
        if name!='BATH_DRINK':
            projected,_=project_choice(probe,0,k)
            parse_frame(projected.encode(),verify_hashes=True)
        assert before==(probe.encode(),json.dumps(probe_meta,sort_keys=True)),'Fixed event item preview changed its public source'
        assert state_before==pickle.dumps(engine.games[game]),'Fixed event item preview changed original history/cycle/cache'
        fixed_event_results.append({'name':name,'delta_pp':row['delta_pp']})
    print(json.dumps({'fixed_event_item_names':'PASS','character':character,'rows':fixed_event_results,
        'source_and_history_unchanged':True}),flush=True)
    dolls,doll_meta=doll_case(k);adapt(dolls);adapt_meta(doll_meta)
    before=dolls.encode(),json.dumps(doll_meta,sort_keys=True)
    q=request(dolls,list(DOLLS),doll_meta);q.update(game=game,model_file=path.name,version=m.version)
    doll_result=assess(q,LocalEvaluator(),k)
    assert len(doll_result['rows'])==3 and all(r['pwin'] is not None and math.isfinite(r['delta_pp']) and not r.get('partial')
        for r in doll_result['rows']),doll_result
    assert before==(dolls.encode(),json.dumps(doll_meta,sort_keys=True)),'Revealed doll preview changed public source'
    assert state_before==pickle.dumps(engine.games[game]),'Revealed doll preview changed original history/cycle/cache'
    print(json.dumps({'revealed_doll_relics':'PASS','character':character,'rows':[
        {'label':r['label'],'delta_pp':r['delta_pp']} for r in doll_result['rows']],
        'source_and_history_unchanged':True}),flush=True)
    courier_results=[]
    for name,held,can_procure in [('EMPTY',(),True),
            ('FULL',('FRUIT_JUICE','BLOOD_POTION','BLOCK_POTION'),True),
            ('BLOCKED',('FRUIT_JUICE','BLOOD_POTION','BLOCK_POTION'),False)]:
        courier,courier_meta=potion_courier_case(k,held=held,can_procure=can_procure)
        if not can_procure:own(courier,k,'SOZU')
        adapt(courier);before=courier.encode(),json.dumps(courier_meta,sort_keys=True)
        q=request(courier,[name],courier_meta);q.update(game=game,model_file=path.name,version=m.version)
        response=assess(q,LocalEvaluator(),k);row=response['rows'][0]
        assert row['pwin'] is not None and math.isfinite(row['delta_pp']) and not row.get('partial'),response
        assert 0<=row['potions_taken']<=3 and 'random_potion_rule' not in row,response
        if not can_procure:assert row['potions_taken']==0 and row['delta_pp']==0,response
        assert before==(courier.encode(),json.dumps(courier_meta,sort_keys=True)),'Courier preview changed public source'
        assert state_before==pickle.dumps(engine.games[game]),'Courier preview changed original history/cycle/cache'
        courier_results.append({'name':name,'delta_pp':row['delta_pp'],'potions_taken':row['potions_taken']})
    print(json.dumps({'known_potion_rewards':'PASS','character':character,'rows':courier_results,
        'source_and_history_unchanged':True}),flush=True)
    enchant_parent,enchant_meta,enchant_child,enchant_previews=full_enchant_case(k,hooks=True)
    adapt(enchant_parent);adapt(enchant_child);adapt_meta(enchant_meta)
    enchant_parent.tables[12][0][2:4]=[7,v['event_option_key']['entries'].index('SELF_HELP_BOOK.pages.INITIAL.options.READ_THE_BACK')]
    enchant_parent.tables[12][0][7:9]=[-1,-1]
    enchant_parent.tables[2].append([12,0,-1,v['var_name']['entries'].index('Enchantment1Amount'),2,2,2,2])
    enchant_meta['followups']={'enchant:7':{'frame':encoded(enchant_child),'labels':['first','second']}}
    immutable_enchant=(enchant_parent.encode(),enchant_child.encode(),json.dumps(enchant_meta,sort_keys=True))
    bank=PublicItems(enchant_parent,enchant_meta,k);enchant_state=Projection(enchant_parent).build()
    for i,target in enumerate(bank.targets(enchant_state,'GNARLED_HAMMER')):
        changed=bank.change(enchant_state,target,'enchant');direct,_=project_choice(enchant_child,i,k)
        parse_frame(changed.encode(),verify_hashes=True)
        assert changed.encode()==direct.encode(),'Parent and direct enchant projection differ'
        modified=[j for j,c in enumerate(changed.tables[1]) if c[12]>1]
        assert len(modified)==1 and changed.card_key(modified[0])==enchant_child.card_key(enchant_previews[i]),'Enchantment preview lost card properties'
        assert changed.tables[0][0][18]==3 and changed.tables[0][0][8]==100,'Enchant incorrectly triggered card-acquisition hooks'
        LocalEvaluator().evaluate(changed.encode(),game,(path.name,m.version))
    epq=request(enchant_parent,['event enchant'],enchant_meta);ecq=request(enchant_child,['first','second'])
    for query_enchant in (epq,ecq):query_enchant.update(game=game,model_file=path.name,version=m.version)
    eparent=assess(epq,LocalEvaluator(),k);eindividual=assess(ecq,LocalEvaluator(),k)
    assert all(r['pwin'] is not None for r in eindividual['rows']),eindividual
    assert eparent['rows'][0]['pwin']==max(r['pwin'] for r in eindividual['rows']),eparent
    assert immutable_enchant==(enchant_parent.encode(),enchant_child.encode(),json.dumps(enchant_meta,sort_keys=True)),'Enchantment preview mutated public source'
    assert state_before==pickle.dumps(engine.games[game]),'Enchantment preview changed history/cycle/cache'
    print(json.dumps({'full_enchanted_card_replacement':'PASS','character':character,'parent_equals_individual_max':True,
        'upgrade_cost_variables_and_enchantment_preserved':True,'no_acquisition_hooks':True,'source_and_history_unchanged':True}),flush=True)
    pet_values={}
    for option in ('HATCH','EVOLVE'):
        for egg in (False,True):
            probe,meta=pet_case(k,option,count=3,upgrade=option=='EVOLVE',egg=egg)
            adapt(probe);adapt_meta(meta)
            before=probe.encode(),json.dumps(meta,sort_keys=True)
            q=request(probe,[option],meta);q.update(game=game,model_file=path.name,version=m.version)
            response=assess(q,LocalEvaluator(),k);row=response['rows'][0]
            assert row['pwin'] is not None and math.isfinite(row['delta_pp']),response
            projected,_=project_choice(probe,0,k,meta);parse_frame(projected.encode(),verify_hashes=True)
            assert before==(probe.encode(),json.dumps(meta,sort_keys=True)),'pet preview mutated source or metadata'
            assert state_before==pickle.dumps(engine.games[game]),'pet preview changed trackers'
            pet_values[option+('_EGG' if egg else '')]=row['delta_pp']
    print(json.dumps({'pet_transformations':'PASS','character':character,'deltas':pet_values,
        'source_and_history_unchanged':True}),flush=True)
    dig,meta,names=dig_case(k)
    # Exercise a full public catalog pool on SILENT; other roles use a small
    # pool with an unequal rarity distribution, including random upgrades.
    if character=='SILENT':
        names=[k.name('relic',int(i)) for i,r in k.catalog['relic'].items()
               if r.get('pool') in ('SHARED_RELIC_POOL','SILENT_RELIC_POOL') and r.get('rarity') in ('Common','Uncommon','Rare')]
    else:names[0]='WAR_PAINT'
    dig.tables[1]=[];dig.tables[2]=[]
    cards=[('ANTICIPATE',2),('BLADE_DANCE',1),('POISONED_STAB',1)]
    for name,count in cards:card(dig,k,name,count=count)
    meta['rest']['DIG'].update(batches=[relic_offers(dig,k,names[i:i+24]) for i in range(0,len(names),24)],pool_count=len(names))
    upgrades=dig.clone();upgrades.glob[:2]=[3,7];upgrades.glob[27:30]=[1,1,0];upgrades.tables[15]=[]
    for i,(name,count) in enumerate(cards):
        choice=card(upgrades,k,name,count=count,zone=7,link=i)
        card(upgrades,k,name,level=1,zone=9,link=choice)
        upgrades.tables[15].append([7,0,1,choice,-1,0,0])
    meta['followups']={'upgrade':{'frame':encoded(upgrades),'labels':[name for name,_ in cards]}}
    adapt(dig);potion_metadata(dig,meta);adapt_meta(meta);before=dig.encode(),json.dumps(meta,sort_keys=True)
    q=request(dig,['DIG'],meta);q.update(game=game,model_file=path.name,version=m.version)
    response=assess(q,LocalEvaluator(),k);row=response['rows'][0]
    assert row['aggregation']=='mean' and row['pwin'] is not None,response
    assert not row['partial'] and math.isclose(row['coverage'],1),response
    outcomes=list(candidates_for(dig,0,k,meta));weighted=[]
    for candidate in outcomes:
        assert candidate.frame is not None,candidate.note
        payload=candidate.frame.encode();parse_frame(payload,verify_hashes=True)
        value=LocalEvaluator().evaluate(payload,game,(path.name,m.version))
        if candidate.random_potion_count:
            value=assess_random_potions(candidate.frame,candidate.random_potion_count,k,meta,
                lambda raw:LocalEvaluator().evaluate(raw,game,(path.name,m.version)),time.monotonic()+30,
                replace=candidate.random_potion_replace,reward_choice=candidate.random_potion_reward_choice).p
        weighted.append(value*candidate.weight)
    assert math.isclose(math.fsum(weighted),row['pwin'],abs_tol=1e-9),'Dig did not return expected probability-weighted mean'
    assert before==(dig.encode(),json.dumps(meta,sort_keys=True)),'Dig mutated source or metadata'
    assert state_before==pickle.dumps(engine.games[game]),'Dig changed original trackers'
    print(json.dumps({'dig_weighted_mean':'PASS','character':character,'relic_pool':len(names),'outcomes':len(outcomes),
        'coverage':row['coverage'],'delta_pp':row['delta_pp'],'elapsed_ms':response['elapsed_ms'],
        'source_and_history_unchanged':True}),flush=True)
    pickup_names=['DOWSING_ROD','LOST_COFFER','NEOWS_BONES','SAND_CASTLE','PAELS_HORN','SMALL_CAPSULE']
    probe,meta=public_case(k,pickup_names,full=True);adapt(probe);adapt_meta(meta)
    before=probe.encode(),json.dumps(meta,sort_keys=True)
    q=request(probe,pickup_names,meta);q.update(game=game,model_file=path.name,version=m.version)
    response=assess(q,LocalEvaluator(),k)
    assert all(r['pwin'] is not None and math.isfinite(r['delta_pp']) for r in response['rows']),response
    assert before==(probe.encode(),json.dumps(meta,sort_keys=True)),'new pickup source changed'
    assert state_before==pickle.dumps(engine.games[game]),'new pickup history changed'
    print(json.dumps({'ancient_random_and_fixed':'PASS','character':character,'rows':[
        {key:r.get(key) for key in ('label','pwin','aggregation','sampled','coverage','partial')} for r in response['rows']],
        'elapsed_ms':response['elapsed_ms'],'source_and_history_unchanged':True}),flush=True)
    remaining=[]
    for name,factory in [('DOLLYS_MIRROR',mirror_case),('FUR_COAT',fur_case)]:
        extra,extra_meta=factory(k);adapt(extra);adapt_meta(extra_meta)
        before=extra.encode(),json.dumps(extra_meta,sort_keys=True)
        xq=request(extra,[name],extra_meta);xq.update(game=game,model_file=path.name,version=m.version)
        xr=assess(xq,LocalEvaluator(),k);xrow=xr['rows'][0]
        assert xrow['pwin'] is not None and math.isfinite(xrow['delta_pp']),xr
        assert not xrow.get('partial'),xr
        if name=='FUR_COAT':assert xrow['aggregation']=='mean' and math.isclose(xrow['coverage'],1),xr
        assert before==(extra.encode(),json.dumps(extra_meta,sort_keys=True)),'Additional relic preview mutated source'
        remaining.append({'name':name,'delta_pp':xrow['delta_pp']})
    assert state_before==pickle.dumps(engine.games[game]),'Additional relic previews changed original history'
    print(json.dumps({'remaining_relic_effects':'PASS','character':character,'rows':remaining,'source_and_history_unchanged':True}),flush=True)
    selected,selection_meta=selected_case(k);adapt(selected);adapt_meta(selection_meta)
    before=selected.encode(),json.dumps(selection_meta,sort_keys=True)
    sq=request(selected,['anticipate','dance','stab'],selection_meta);sq.update(game=game,model_file=path.name,version=m.version)
    sr=assess(sq,LocalEvaluator(),k)
    assert all(r['pwin'] is not None and r['aggregation']=='mean' and math.isclose(r['coverage'],1) and not r['partial'] for r in sr['rows']),sr
    assert before==(selected.encode(),json.dumps(selection_meta,sort_keys=True)),'Selected transform mutated public source'
    assert state_before==pickle.dumps(engine.games[game]),'Selected transform changed original history'
    print(json.dumps({'selected_random_transform':'PASS','character':character,'rows':len(sr['rows']),'source_and_history_unchanged':True}),flush=True)
    potion_effects=[]
    for name in ('BLOOD_POTION','FRUIT_JUICE'):
        using=fixture(1);i=held_potion(using,k,name);using.tables[15]=[[4,0,7,i,-1,0,0]];adapt(using)
        before=using.encode();uq=request(using,[name]);uq.update(game=game,model_file=path.name,version=m.version)
        ur=assess(uq,LocalEvaluator(),k);assert ur['rows'][0]['pwin'] is not None,ur
        assert before==using.encode(),'Potion use preview mutated source'
        potion_effects.append(name)
    for stone in (False,True):
        trade,trade_meta=potion_trade_case(k,stone);adapt(trade);adapt_meta(trade_meta)
        before=trade.encode(),json.dumps(trade_meta,sort_keys=True)
        tq=request(trade,['trade potion'],trade_meta);tq.update(game=game,model_file=path.name,version=m.version)
        tr=assess(tq,LocalEvaluator(),k);assert tr['rows'][0]['pwin'] is not None and not tr['rows'][0]['partial'],tr
        assert before==(trade.encode(),json.dumps(trade_meta,sort_keys=True)),'Potion trade preview mutated source'
        potion_effects.append('STONE_OF_ALL_TIME' if stone else 'THE_FUTURE_OF_POTIONS')
    assert state_before==pickle.dumps(engine.games[game]),'Potion effects changed original history'
    print(json.dumps({'potion_use_and_event_payment':'PASS','character':character,'cases':potion_effects,'source_and_history_unchanged':True}),flush=True)
    for visible in (False,True):
        visible_frame,visible_meta,_=potion_case(k);visible_frame.tables[15].append([5,0,7,0,-1,0,0]);adapt(visible_frame)
        visible_meta['show_potion_discards']=visible;before=visible_frame.encode()
        vq=request(visible_frame,['leave','replace','discard'],visible_meta);vq.update(game=game,model_file=path.name,version=m.version)
        vr=assess(vq,LocalEvaluator(),k);discard=vr['rows'][2]
        assert discard['index']==2 and (discard['pwin'] is not None)==visible,vr
        assert bool(discard.get('hidden'))== (not visible),vr
        assert before==visible_frame.encode(),'Discard visibility mutated frame'
    more_pickups=[]
    for name in ('FRAGRANT_MUSHROOM','GNARLED_HAMMER','KIFUDA','PUNCH_DAGGER','ROYAL_STAMP'):
        extra,extra_meta=public_case(k,[name]) if name=='FRAGRANT_MUSHROOM' else enchant_shop_case(k,name)
        adapt(extra);adapt_meta(extra_meta);before=extra.encode(),json.dumps(extra_meta,sort_keys=True)
        xq=request(extra,[name],extra_meta);xq.update(game=game,model_file=path.name,version=m.version)
        xr=assess(xq,LocalEvaluator(),k);assert xr['rows'][0]['pwin'] is not None and not xr['rows'][0]['partial'],xr
        assert before==(extra.encode(),json.dumps(extra_meta,sort_keys=True)),'More pickups mutated source'
        more_pickups.append(name)
    assert state_before==pickle.dumps(engine.games[game]),'Visibility or pickup previews changed original history'
    print(json.dumps({'discard_visibility_and_more_pickups':'PASS','character':character,'pickups':more_pickups,'source_and_history_unchanged':True}),flush=True)
    event_rows=[]
    for strike in (True,False):
        merged,merge_meta,_=amalgamator_case(k,strike);adapt(merged);adapt_meta(merge_meta)
        before=merged.encode(),json.dumps(merge_meta,sort_keys=True)
        mq=request(merged,['merge'],merge_meta);mq.update(game=game,model_file=path.name,version=m.version)
        mr=assess(mq,LocalEvaluator(),k);assert mr['rows'][0]['pwin'] is not None and not mr['rows'][0]['partial'],mr
        assert before==(merged.encode(),json.dumps(merge_meta,sort_keys=True)),'Fusion preview mutated source'
        event_rows.append(mr['rows'][0]['delta_pp'])
        popup,popup_meta,_=amalgamator_popup_case(k,strike);adapt(popup);adapt_meta(popup_meta)
        before=popup.encode(),json.dumps(popup_meta,sort_keys=True)
        pq=request(popup,['base','upgraded'],popup_meta);pq.update(game=game,model_file=path.name,version=m.version)
        pr=assess(pq,LocalEvaluator(),k);assert all(r['pwin'] is not None and not r['partial'] for r in pr['rows']),pr
        assert before==(popup.encode(),json.dumps(popup_meta,sort_keys=True)),'Fusion popup mutated source'
    orrery,orrery_meta=public_case(k,['ORRERY']);orrery_meta['public']['pools']['SILENT_CARD_POOL']=['ANTICIPATE']
    adapt(orrery);adapt_meta(orrery_meta);before=orrery.encode(),json.dumps(orrery_meta,sort_keys=True)
    oq=request(orrery,['orrery'],orrery_meta);oq.update(game=game,model_file=path.name,version=m.version)
    ores=assess(oq,LocalEvaluator(),k);assert ores['rows'][0]['pwin'] is not None and not ores['rows'][0]['partial'],ores
    assert before==(orrery.encode(),json.dumps(orrery_meta,sort_keys=True)),'Orrery preview mutated source'
    dialogue,dialogue_meta=public_case(k);dialogue.tables[12][0][3]=1;dialogue.tables[12][0][2]=3;dialogue.tables[12][0][7:9]=[-1,-1]
    dialogue_meta['public']['architect_dialogue_options']=[3];adapt(dialogue);adapt_meta(dialogue_meta)
    dq=request(dialogue,['dialogue'],dialogue_meta);dq.update(game=game,model_file=path.name,version=m.version)
    dr=assess(dq,LocalEvaluator(),k);assert dr['rows'][0]['delta_pp']==0,dr
    assert state_before==pickle.dumps(engine.games[game]),'Fusion or Orrery or ending dialogue changed original history'
    print(json.dumps({'fusion_orrery_and_ending_dialogue':'PASS','character':character,'fusion_deltas':event_rows,'orrery_delta':ores['rows'][0]['delta_pp'],'source_and_history_unchanged':True}),flush=True)
    event=probe.clone();event.tables[12]=event.tables[12][:1];event.tables[15]=event.tables[15][:1]
    potion_metadata(event,meta)
    event.tables[12][0][3]=v['event_option_key']['entries'].index('ENDLESS_CONVEYOR.pages.ALL.options.SUSPICIOUS_CONDIMENT')
    event.tables[2].append([12,0,-1,v['var_name']['entries'].index('Gold'),20,20,20,2])
    eq=request(event,['pay and random potion'],meta);eq.update(game=game,model_file=path.name,version=m.version)
    er=assess(eq,LocalEvaluator(),k);assert er['rows'][0]['pwin'] is not None,er
    paid=Projection(event).build();paid.tables[0][0][8]-=20
    expected=potion_expectation(paid,meta,uniform=True)
    assert math.isclose(expected,er['rows'][0]['pwin'],abs_tol=1e-9),er
    parent=f.clone();parent.glob[:2]=[4,0]
    parent.tables[12]=[[3,0,0,v['enum:RewardType']['entries'].index('Card'),0,-1,-1,-1,-1,-1,-1,0,-1,0]]
    parent.tables[15]=[[11,0,12,0,-1,0,0]]
    rq=request(parent,['card reward'],{'rewards':{'0':{'frame':encoded(f),'labels':query['labels']}}})
    rq.update(game=game,model_file=path.name,version=m.version)
    rr=assess(rq,LocalEvaluator(),k)
    assert rr['rows'][0]['pwin']==max(r['pwin'] for r,a in zip(result['rows'],f.tables[15]) if a[:3]==[12,f.seat,1]),rr
    assert state_before==pickle.dumps(engine.games[game]),'reward entrance or random event changed history'
    print(json.dumps({'random_event_and_reward_entrance':'PASS','character':character,'source_and_history_unchanged':True}),flush=True)
    copied,copy_meta=duplicate_case(k,egg=True);adapt(copied);adapt_meta(copy_meta)
    before=copied.encode(),json.dumps(copy_meta,sort_keys=True)
    cq=request(copied,['duplicate deck and curse'],copy_meta);cq.update(game=game,model_file=path.name,version=m.version)
    cr=assess(cq,LocalEvaluator(),k);assert cr['rows'][0]['pwin'] is not None,cr
    assert before==(copied.encode(),json.dumps(copy_meta,sort_keys=True)),'duplication mutated public source'
    for shop in (False,True):
        potions,potion_meta,_=potion_case(k,shop=shop);adapt(potions);before=potions.encode()
        pq=request(potions,['leave','replace potion'],potion_meta);pq.update(game=game,model_file=path.name,version=m.version)
        pr=assess(pq,LocalEvaluator(),k);row=pr['rows'][1]
        assert row['pwin'] is not None and math.isfinite(row['delta_pp']),pr
        assert math.isclose(row['delta_pp'],sum(row[n] for n in ('cost_delta_pp','discard_delta_pp','gain_delta_pp')),abs_tol=1e-8),pr
        assert before==potions.encode(),'replacement mutated inventory'
    resting=rest_frame(k,'HEAL',{'Heal':24});own(resting,k,'TINY_MAILBOX');resting.tables[7]=potions.tables[7][:3];adapt(resting)
    rest_meta=potion_metadata(resting)
    restq=request(resting,['rest with mailbox'],rest_meta);restq.update(game=game,model_file=path.name,version=m.version)
    restr=assess(restq,LocalEvaluator(),k)
    assert restr['rows'][0]['pwin'] is not None and restr['rows'][0]['random_potion_rule'],restr
    healed,_=project_choice(resting,0,k)
    expected=potion_expectation(healed,rest_meta,count=2)
    assert math.isclose(expected,restr['rows'][0]['pwin'],abs_tol=1e-9),restr
    resting.tables[7]=resting.tables[7][:2];restq['frame']=encoded(resting)
    restr=assess(restq,LocalEvaluator(),k);healed,_=project_choice(resting,0,k)
    expected=potion_expectation(healed,rest_meta,count=2)
    assert math.isclose(expected,restr['rows'][0]['pwin'],abs_tol=1e-9),restr
    assert math.isclose(restr['rows'][0]['delta_pp'],sum(restr['rows'][0][name] for name in ('cost_delta_pp','discard_delta_pp','gain_delta_pp')),abs_tol=1e-8),restr
    potion_cases=[]
    for count,occupied,replace in [(1,2,True),(1,3,True),(2,3,True),(2,3,False)]:
        random_state=probe.clone();random_state.tables[7]=potions.tables[7][:occupied]
        random_meta=potion_metadata(random_state,per_rarity=2)
        raw=Projection(random_state).build().encode();before=random_state.encode()
        expected=potion_expectation(Frame(raw),random_meta,count=count,replace=replace)
        def evaluate_random(payload):
            parse_frame(payload,verify_hashes=True)
            return portfolio_score(Frame(payload))
        random_result=assess_random_potions(Frame(raw),count,k,random_meta,evaluate_random,time.monotonic()+30,replace=replace)
        assert math.isclose(expected,random_result.p,abs_tol=1e-9),(count,occupied,expected,random_result,random_state.tables[0][0][9])
        assert before==random_state.encode(),'Random estimate changed inventory'
        potion_cases.append({'count':count,'occupied':occupied,'replace':replace,'pwin':random_result.p})
    print(json.dumps({'random_potion_probability_weighting':'PASS','character':character,'cases':potion_cases,
        'mailbox_full_inventory_joint_optimization':'PASS'}),flush=True)
    assert state_before==pickle.dumps(engine.games[game]),'new user rules changed history'
    print(json.dumps({'deck_copy_potion_replacement_and_mailbox':'PASS','character':character,
        'duplicate_delta_pp':cr['rows'][0]['delta_pp'],'replacement_two_step_identity':True,'source_and_history_unchanged':True}),flush=True)
    if character=='SILENT':
        reward=f.clone()
        ring=v['relic']['entries'].index('RING_OF_THE_SNAKE')
        cards_var=v['var_name']['entries'].index('Cards')
        reward.tables[6]=[[0,1,0,ring,-1,0,0,0,1]]
        reward.tables[2]=[[6,0,-1,cards_var,2,2,2,0]]
        offer=reward.tables[1][1][:]
        card_names=['DEADLY_POISON','INFINITE_BLADES','PREPARED']
        reward.tables[1]=[reward.tables[1][0]]
        reward.tables[15]=[]
        for slot,name in enumerate(card_names):
            row=offer[:];row[2]=slot;row[4]=v['card']['entries'].index(name)
            reward.tables[1].append(row)
            reward.tables[15].append([12,0,1,slot+1,-1,0,0])
        reward_query=request(reward,card_names)
        reward_query.update(game=game,model_file=path.name,version=m.version)
        regression=assess(reward_query,LocalEvaluator(),k)
        assert all(r['pwin'] is not None and r['delta_pp'] is not None for r in regression['rows']),regression
        assert state_before==pickle.dumps(engine.games[game]), 'reward regression changed trackers'
        print(json.dumps({'snake_ring_card_reward':'PASS','numeric_rows':len(regression['rows']),
            'cards':card_names,'original_history_unchanged':True}),flush=True)
        for egg in ('TOXIC_EGG','MOLTEN_EGG'):
            reward.tables[6].append([0,1,len(reward.tables[6]),v['relic']['entries'].index(egg),-1,0,0,-1,0])
        egg_cards=['ANTICIPATE','BLADE_DANCE','POISONED_STAB']
        for row,name in zip(reward.tables[1][1:],egg_cards):
            row[4]=v['card']['entries'].index(name);row[5]=1
        egg_query=request(reward,egg_cards)
        egg_query.update(game=game,model_file=path.name,version=m.version)
        egg_result=assess(egg_query,LocalEvaluator(),k)
        assert all(r['pwin'] is not None for r in egg_result['rows']),egg_result
        assert state_before==pickle.dumps(engine.games[game]), 'egg preview changed trackers'
        print(json.dumps({'toxic_and_molten_egg_reward':'PASS','numeric_rows':3,
            'cards':egg_cards,'original_history_unchanged':True}),flush=True)
    if character=='DEFECT':
        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                while True:
                    payload=read_message(self.request)
                    if payload is None:
                        return
                    head,data=decode_request(payload)
                    response=engine.handle_request(head,data)
                    write_message(self.request,encode_response(response))
        with socketserver.ThreadingTCPServer(('127.0.0.1',0),Handler) as server:
            server.daemon_threads=True
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                run=subprocess.run([sys.executable,'-B','-X','utf8',str(Path(__file__).resolve().parents[1]/'engine'/'worker.py'),
                    '--vocab',str(root/'vocab'),'--port',str(server.server_address[1])],
                    input=json.dumps(parent_query)+'\n',capture_output=True,text=True,encoding='utf-8',timeout=40)
                assert run.returncode==0,run.stderr
                wire=json.loads(run.stdout)
                assert wire['ok'],wire
                assert wire['rows']==best['rows'], 'worker wire result differs from direct engine'
                assert state_before==pickle.dumps(engine.games[game]), 'wire peek mutated trackers'
                print('STDIO -> TCP -> original engine -> STDIO: PASS; original trackers unchanged',flush=True)
            finally:
                server.shutdown()
    print(json.dumps({'model':path.name,'tables':m.expected_n_tables,'baseline':result['baseline'],
                      'card_after':result['rows'][0]['pwin'],'delta_pp':result['rows'][0]['delta_pp'],
                      'parser_hashes':'PASS','source_unchanged':True,'history_unchanged':True,
                      'best_upgrade_equals_individual_max':True,'no_map_boundary':'PASS'},ensure_ascii=True),flush=True)
    del engine,m
    gc.collect()
