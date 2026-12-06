"""Verified public templates, eligibility pools and immutable target operations."""
from collections import Counter
import itertools
import math
from choices import Unsupported,add_item,add_relic_inventory
from frame import Projection
from rest_previews import decoded


def sampling_count(value):
    """Match the persisted mod setting; reject booleans and malformed input."""
    return max(1,min(256,value)) if type(value) is int else 16


class PublicItems:
    def __init__(self,frame,meta,k):
        self.parent=frame;self.k=k;self.data=(meta or {}).get('public') or {}
        self.sample_count=sampling_count((meta or {}).get('sampling_count',16))
        self.pools=self.data.get('pools',{});self.items={};self.counters={};self._targets={}
        for key,table,zone in [('cards',1,7),('relics',6,2),('potions',7,2)]:
            for batch in self.data.get(key,[]):
                child=decoded(frame,batch)
                for i,row in enumerate(child.tables[table]):
                    if row[0 if table==1 else 1]!=zone or row[1 if table==1 else 0]!=frame.seat:continue
                    name=k.name({1:'card',6:'relic',7:'potion'}[table],row[4 if table==1 else 3])
                    self.items[(table,name,bool(batch.get('upgraded')))]=(child,i)
                self.counters.update(batch.get('counters',{}))
        # Actual offered items take precedence over default catalog templates.
        for table in (6,7):
            for i,row in enumerate(frame.tables[table]):
                if row[1]==2 and row[0]==frame.seat:
                    self.items[(table,k.name('relic' if table==6 else 'potion',row[3]),False)]=(frame,i)

    def get(self,table,name,upgraded=False):
        try:return self.items[(table,name,bool(upgraded))]
        except KeyError:raise Unsupported('未取得对应物品预览：'+name+'；请重启游戏加载新版') from None

    def info(self,table,name):
        category={1:'card',6:'relic',7:'potion'}[table]
        entries=self.k.vocab.get(category,{}).get('entries',[])
        if name not in entries:raise Unsupported('候选物品不在模型词表：'+name)
        info=self.k.catalog.get(category,{}).get(str(entries.index(name)),{})
        return next((r for r in info if r.get('level')==0),{}) if table==1 else info

    def pool(self,table,pool=None,rarity=None,card_type=None,cost=None):
        if table==1:
            pool=pool or self.data.get('character_pool')
            names=self.pools.get(pool,[])
            names=[n for n in names if self.info(1,n).get('rarity') in (('Common','Uncommon','Rare') if rarity is None else (rarity,))]
            if card_type:names=[n for n in names if self.info(1,n).get('type')==card_type]
            if cost is not None:names=[n for n in names if self.info(1,n).get('energy_cost')==cost]
        else:
            names=self.pools.get(pool or ('relics' if table==6 else 'potions'),[])
            if rarity:names=[n for n in names if self.info(table,n).get('rarity')==rarity]
        names=list(dict.fromkeys(names))
        if not names:raise Unsupported('公开候选池为空：'+str(pool or table))
        return names

    def weights(self,table,names,uniform=False,rarity=None):
        if table==7:
            distribution=self.potion_distribution(names,uniform,rarity)
            if any(name is None for name,_ in distribution):raise Unsupported('随机药水某稀有度候选池为空')
            lookup=dict(distribution)
            return [lookup[n] for n in names]
        if uniform or rarity:return [1/len(names)]*len(names)
        odds={6:{'Common':.5,'Uncommon':.33,'Rare':.17},7:{'Common':.65,'Uncommon':.25,'Rare':.10}}
        odds=odds.get(table,self.data.get('card_odds') or {'Common':.60,'Uncommon':.37,'Rare':.03})
        counts=Counter(self.info(table,n).get('rarity') for n in names)
        if table==1:
            # CardFactory.GetNextAllowedRarity moves upward with wrapping when
            # a rarity is absent (e.g. colorless rewards contain no Commons).
            order=['Common','Uncommon','Rare'];adjusted=Counter()
            for rarity_name,mass in odds.items():
                if rarity_name not in order:continue
                start=order.index(rarity_name)
                target=next((order[(start+n)%3] for n in range(3) if counts[order[(start+n)%3]]),None)
                if target:adjusted[target]+=mass
            odds=adjusted
        values=[odds.get(self.info(table,n).get('rarity'),0)/counts[self.info(table,n).get('rarity')] for n in names]
        total=sum(values)
        if total<=0:raise Unsupported('候选池概率未知')
        return [w/total for w in values]

    def potion_distribution(self,names,uniform=False,rarity=None):
        """Factory rarity roll followed by a uniform pick within that rarity.

        Empty rarities do not redistribute their probability: PotionFactory
        calls NextItem on that empty group. None keeps this missing mass visible.
        Procurement bans likewise do not alter the generation distribution.
        """
        names=list(dict.fromkeys(names))
        if not names:raise Unsupported('公开药水候选池为空')
        if uniform or rarity:return [(n,1/len(names)) for n in names]
        odds=self.data.get('potion_odds')
        if not isinstance(odds,dict) or set(odds)!={'Common','Uncommon','Rare'} or any(type(w) not in (int,float) or not math.isfinite(w) or w<0 for w in odds.values()) or not math.isclose(sum(odds.values()),1,abs_tol=1e-8):
            raise Unsupported('缺少有效的游戏随机药水稀有度概率，请刷新局面')
        groups={r:[n for n in names if self.info(7,n).get('rarity')==r] for r in odds}
        if sum(map(len,groups.values()))!=len(names):raise Unsupported('随机药水候选稀有度未知')
        return [(n,odds[r]/len(group)) for r,group in groups.items() for n in group] + [(None,odds[r]) for r,group in groups.items() if not group and odds[r]>0]

    def can_procure_potion(self,name):
        value=self.data.get('potion_can_procure',{}).get(name)
        if type(value) is not bool:raise Unsupported('缺少随机药水的公开获取许可：'+name)
        return value

    def add(self,state,table,name,upgraded=False,inventory=False,wax=False):
        source,index=self.get(table,name,upgraded)
        p=Projection(state.clone());item=p.source.import_item(source,table,index)
        if inventory:
            if name in self.counters:p.source.tables[table][item][4]=self.counters[name]
            if wax:p.source.tables[table][item][6]|=2
            add_relic_inventory(p,item,self.k)
        else:add_item(p,table,item,self.k)
        return p.build()

    def targets(self,state,key):
        if key=='remove':return [(state,i,None,max(1,c[3])) for i,c in enumerate(state.tables[1]) if c[0]==6 and c[1]==state.seat and not c[11]&64]
        source=self.data.get('targets',{}).get(key)
        if not source:raise Unsupported('缺少目标预览：'+key)
        if key not in self._targets:self._targets[key]=decoded(self.parent,source)
        child=self._targets[key];result=[]
        for a in child.tables[15] if not source.get('empty') else []:
            if a[0]!=7 or a[2]!=1:continue
            index=a[3];keycard=child.card_key(index)
            amount=sum(c[3] for i,c in enumerate(state.tables[1]) if c[0]==6 and c[1]==state.seat and state.card_key(i)==keycard)
            if key!='upgrade':amount=min(amount,max(1,child.tables[1][index][3]))
            if not amount:continue
            previews=[i for i,c in enumerate(child.tables[1]) if c[0]==9 and c[22]==index]
            result.append((child,index,previews[0] if len(previews)==1 else None,amount))
        if key=='upgrade':
            covered={source.card_key(i) for source,i,_,_ in result}
            downgrade=self.data.get('targets',{}).get('downgrade')
            if downgrade and not downgrade.get('empty'):
                down=decoded(self.parent,downgrade)
                for j,c in enumerate(down.tables[1]):
                    if c[0]!=9 or c[22]<0 or down.card_key(j) in covered:continue
                    before=down.tables[1][c[22]]
                    amount=sum(r[3] for i,r in enumerate(state.tables[1]) if r[0]==6 and r[1]==state.seat and state.card_key(i)==down.card_key(j))
                    if amount and before[5]>c[5]:
                        result.append((down,j,c[22],amount));covered.add(down.card_key(j))
            for i,c in enumerate(state.tables[1]):
                if c[0]!=6 or c[1]!=state.seat or state.card_key(i) in covered:continue
                name=self.k.name('card',c[4])
                try:base,bi=self.get(1,name);up,ui=self.get(1,name,True)
                except Unsupported:continue
                if state.card_key(i)==base.card_key(bi) and up.tables[1][ui][5]>c[5]:result.append((state,i,(up,ui),max(1,c[3])))
        return result

    def change(self,state,target,kind,replacement=None,upgraded=False):
        source,index,preview,_=target;p=Projection(state.clone())
        if kind=='clone':
            if self.info(1,self.k.name('card',source.tables[1][index][4])).get('type')=='Quest':
                raise Unsupported('多利之镜不能复制任务牌')
            if preview is None:raise Unsupported('缺少复制后的卡牌预览')
            if isinstance(preview,tuple):source,preview=preview
            after=p.source.import_item(source,1,preview)
            add_item(p,1,after,self.k)
            return p.build()
        item=p.source.import_item(source,1,index);p.source.tables[1][item][22]=-1
        self.k.guard_hooks(p.source,'remove' if kind in ('remove','transform') else 'upgrade' if kind in ('upgrade','downgrade') else 'enchant')
        p.remove_card(item)
        if kind=='remove':return p.build()
        if replacement is not None:
            source,preview=self.get(1,replacement,upgraded)
        if isinstance(preview,tuple):source,preview=preview
        if preview is None:raise Unsupported('缺少变更后的卡牌预览')
        after=p.source.import_item(source,1,preview)
        if kind=='transform':add_item(p,1,after,self.k)
        else:p.add_card(after)
        return p.build()

    def fur_coat_branches(self,state,count,rng,samples):
        """Uniform public map marks; never read or advance the game's relic RNG."""
        coords=self.data.get('fur_coat_nodes')
        if not isinstance(coords,list):raise Unsupported('未取得皮草大衣的公开战斗候选，请重启游戏加载新版')
        if not isinstance(count,int) or count<0:raise Unsupported('皮草大衣的标记数量无效')
        pool=[]
        for coord in coords:
            matches=[i for i,n in enumerate(state.tables[10]) if n[:2]==coord]
            if len(matches)!=1 or matches[0] in pool:raise Unsupported('皮草大衣候选与当前公开地图不一致')
            i=matches[0]
            if self.k.name('enum:MapPointType',state.tables[10][i][2]) not in ('Monster','Elite'):
                raise Unsupported('皮草大衣候选不是战斗房间')
            pool.append(i)
        count=min(count,len(pool));space=math.comb(len(pool),count)
        sampled=space>128
        combos=[rng.sample(pool,count) for _ in range(samples)] if sampled else list(itertools.combinations(pool,count))
        return [([('mark_map',list(combo))],1/len(combos),'') for combo in combos],sampled
