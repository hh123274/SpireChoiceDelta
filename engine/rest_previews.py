"""Deterministic pet transformations and probability-weighted public Dig pool."""
import base64
import math
from collections import Counter,deque
from itertools import combinations_with_replacement

from frame import Frame,Projection
from choices import Unsupported,add_relic_inventory,apply_selected
from relics import relic_effects
from events import apply_effects


def decoded(parent,source):
    if not source or not source.get('frame'):raise Unsupported('未取得火堆效果预览，请重启游戏加载新版模组')
    child=Frame(base64.b64decode(source['frame'],validate=True))
    if child.header[3:7]!=parent.header[3:7] or child.seat!=parent.seat or child.glob[11]!=parent.glob[11]:
        raise Unsupported('火堆预览已过期')
    return child


def add_public_relic(p,source,index,k,counters):
    index=p.source.import_item(source,6,index)
    name=k.name('relic',p.source.tables[6][index][3])
    if name in counters:p.source.tables[6][index][4]=int(counters[name])
    effects,branch=relic_effects(p.source,index,k)
    if branch:raise Unsupported('此遗物还需要后续选择')
    apply_effects(p,effects,k)
    return index


def pet_projection(frame,option,k,meta):
    source=(meta or {}).get('rest',{}).get(option)
    child=decoded(frame,source)
    old_card,new_card,old_pet,new_pet=(('BYRDONIS_EGG','BYRD_SWOOP',None,'BYRDPIP') if option=='HATCH'
                                     else ('BYRD_SWOOP','GOD_BYRD','BYRDPIP','BYRDINE'))
    total=sum(c[3] for c in frame.tables[1] if c[0]==6 and c[1]==frame.seat and k.name('card',c[4])==old_card)
    if source.get('target_count')!=total:raise Unsupported('定向变牌数量与当前牌组不一致')
    p=Projection(child.clone())
    # Replace the companion before its pickup transformations, matching RelicCmd.
    insertion=None
    if old_pet:
        matches=[i for i in p.relics if p.source.tables[6][i][0]==frame.seat and k.name('relic',p.source.tables[6][i][3])==old_pet]
        if len(matches)!=1:raise Unsupported('未找到进化前的唯一宠物遗物')
        insertion=p.relics.index(matches[0]);p.relics.remove(matches[0])
    relic_source=source.get('relics') or {}
    relic_frame=decoded(frame,relic_source)
    offered=[i for i,r in enumerate(relic_frame.tables[6]) if r[0]==frame.seat and r[1]==2 and k.name('relic',r[3])==new_pet]
    if len(offered)!=1:raise Unsupported('缺少变牌后的宠物遗物预览')
    item=p.source.import_item(relic_frame,6,offered[0])
    add_relic_inventory(p,item,k)
    p.relic_counters[item]=int(relic_source.get('counters',{}).get(new_pet,0 if option=='HATCH' else -1))
    if insertion is not None:p.relics.remove(item);p.relics.insert(insertion,item)
    selected=[]
    if total:
        if child.glob[:2]!=[3,8]:raise Unsupported('定向变牌预览类型不匹配')
        for action in child.tables[15]:
            if action[0]!=7 or action[2]!=1:continue
            index=action[3];card=child.tables[1][index]
            if card[1]!=frame.seat or k.name('card',card[4])!=old_card:raise Unsupported('定向变牌目标不匹配')
            previews=[c for c in child.tables[1] if c[0]==9 and c[22]==index]
            if len(previews)!=1 or k.name('card',previews[0][4])!=new_card:raise Unsupported('定向变牌结果不匹配')
            selected.extend([index]*max(1,card[3]))
        if len(selected)!=total:raise Unsupported('未取得全部定向变牌预览')
        for index in selected:apply_selected(p,index,8,k,{})
    return p.build(),('孵化：鸟蛋全部定向变为俯冲牌，并获得幼鸟遗物' if option=='HATCH'
                      else '进化：全部俯冲牌定向变为神鸟牌，保留升级状态并替换宠物遗物')


def random_upgrades(frame,source,relic_index,counters,k,meta,weight):
    from plans import Candidate
    name=k.name('relic',source.tables[6][relic_index][3])
    wanted='Skill' if name=='WAR_PAINT' else 'Attack'
    count=k.relic_meta(source.tables[6][relic_index][3]).get('vars',{}).get('Cards',{}).get('base')
    if not isinstance(count,int) or count<1:raise Unsupported('随机升级数量未知')
    targets=(meta or {}).get('followups',{}).get('upgrade')
    if not targets:raise Unsupported('未取得随机升级的公开目标预览')
    child=decoded(frame,targets)
    if child.glob[:2]!=[3,7] and not (targets.get('empty') is True and targets.get('labels')==[]):
        raise Unsupported('随机升级预览类型不匹配')
    available={}
    for action in child.tables[15]:
        if action[0]!=7 or action[2]!=1:continue
        index=action[3];card=child.tables[1][index]
        levels=k.catalog.get('card',{}).get(str(card[4]),[])
        info=next((c for c in levels if c.get('level')==card[5]),None)
        if info is None:raise Unsupported('随机升级目标卡牌类型未知')
        if info.get('type')==wanted:available[index]=max(1,card[3])
    count=min(count,sum(available.values()))
    denominator=math.comb(sum(available.values()),count)
    completed=0
    for combo in combinations_with_replacement(available,count):
        chosen=Counter(combo)
        if any(n>available[i] for i,n in chosen.items()):continue
        chance=math.prod(math.comb(available[i],n) for i,n in chosen.items())/denominator
        if completed>=512:
            yield Candidate(None,'随机升级组合超过 512，仅完成部分结果',weight=0,aggregation='mean');return
        completed+=1
        try:
            p=Projection(child.clone())
            item=p.source.import_item(source,6,relic_index)
            add_relic_inventory(p,item,k)
            if name in counters:p.relic_counters[item]=int(counters[name])
            for index in combo:apply_selected(p,index,7,k,{})
            yield Candidate(p.build(),'挖掘：按遗物概率及随机升级组合概率求平均',weight=weight*chance,aggregation='mean')
        except (ValueError,IndexError,KeyError) as exc:
            yield Candidate(None,str(exc),weight=weight*chance,aggregation='mean')


def dig_candidates(frame,k,meta):
    from plans import Candidate
    source=(meta or {}).get('rest',{}).get('DIG')
    if not source:raise Unsupported('未取得挖掘候选池，请重启游戏加载新版模组')
    offers=[];seen=set();groups=Counter()
    for batch in source.get('batches',[]):
        child=decoded(frame,batch)
        for i,r in enumerate(child.tables[6]):
            if r[1]!=2 or r[0]!=frame.seat:continue
            if r[3] in seen:raise Unsupported('挖掘候选池存在重复遗物')
            seen.add(r[3]);rarity=k.relic_meta(r[3]).get('rarity')
            if rarity not in ('Common','Uncommon','Rare'):raise Unsupported('挖掘候选的稀有度未知')
            groups[rarity]+=1;offers.append((child,i,batch.get('counters',{}),rarity))
    if len(offers)!=source.get('pool_count') or not offers:raise Unsupported('挖掘候选池为空或不完整')
    if any(groups[r]==0 for r in ('Common','Uncommon','Rare')):raise Unsupported('某稀有度公开候选池为空，不能可靠估算替代抽取')
    # RelicFactory.RollRarity: Common <.50, Uncommon <.83, otherwise Rare.
    rarity_weight={'Common':.50,'Uncommon':.33,'Rare':.17}
    queues=deque()
    def outcomes(child,index,counters,weight):
        name=k.name('relic',child.tables[6][index][3])
        try:
            if name in ('WAR_PAINT','WHETSTONE'):
                yield from random_upgrades(frame,child,index,counters,k,meta,weight)
            else:
                p=Projection(frame.clone());item=add_public_relic(p,child,index,k,counters)
                from effects import relic_value
                count=relic_value(p,item,k,'Potions') if name=='CAULDRON' else 0
                yield Candidate(p.build(),'挖掘：普通 50% / 罕见 33% / 稀有 17%，同稀有度候选均匀平均',weight=weight,aggregation='mean',random_potion_count=count,random_potion_replace=True,random_potion_reward_choice=True)
        except (ValueError,IndexError,KeyError) as exc:
            yield Candidate(None,name+'：'+str(exc),weight=weight,aggregation='mean')
    # Round-robin prevents a large random-upgrade branch from starving all
    # other relics. Incomplete probability mass is reported, never filled as 0.
    for child,i,counters,rarity in offers:
        queues.append(iter(outcomes(child,i,counters,rarity_weight[rarity]/groups[rarity])))
    while queues:
        stream=queues.popleft()
        try:yield next(stream);queues.append(stream)
        except StopIteration:pass
