"""Shared deterministic out-of-combat effects and verified relic hooks."""


def owned(p,k):
    for index in p.relics:
        row=p.source.tables[6][index]
        flags=p.relic_states.get(index,(row[5],row[6]))[1]
        if row[0]==p.source.seat and not flags&5:
            yield index,k.name('relic',row[3])


def relic_value(p,index,k,name):
    from choices import Unsupported
    for v in p.source.variables(6,index):
        if k.name('var_name',v[3])==name:return v[4]
    raw=k.relic_meta(p.source.tables[6][index][3]).get('vars',{}).get(name,{}).get('base')
    if not isinstance(raw,(int,float)) or int(raw)!=raw:
        raise Unsupported('遗物缺少公开数值：'+name)
    return int(raw)


def heal(p,amount,k):
    if amount<=0:return
    k.guard_hooks(p.source,'heal')
    # Creature.SetCurrentHpInternal casts decimal to int (truncates).
    p.hp=min(p.max_hp,int(p.hp+amount))


def max_hp(p,amount,k):
    if not amount:return
    k.guard_hooks(p.source,'max_hp')
    p.max_hp+=amount
    if amount>0:heal(p,amount,k)
    elif p.hp>p.max_hp:
        # A max-HP loss caps HP; it is not a separately reducible damage hit.
        k.guard_hooks(p.source,'damage',handled=('TUNGSTEN_ROD',))
        p.hp=p.max_hp


def gold(p,amount,k,shop=False):
    if not amount:return
    k.guard_hooks(p.source,'gold',amount=amount,shop=shop,handled=('DRAGON_FRUIT','MAW_BANK'))
    relics=list(owned(p,k))
    if amount>0 and any(n=='ECTOPLASM' for _,n in relics):return
    p.gold+=amount
    if amount>0:
        for index,name in relics:
            if name=='DRAGON_FRUIT':max_hp(p,relic_value(p,index,k,'MaxHp'),k)
    elif shop:
        for index,name in relics:
            if name=='MAW_BANK':
                row=p.source.tables[6][index]
                entries=k.vocab.get('enum:RelicStatus',{}).get('entries',[])
                if 'Disabled' not in entries:raise ValueError('缺少遗物停用状态词表')
                p.relic_states[index]=(entries.index('Disabled'),row[6]|1)


def damage(p,amount,k):
    if amount<=0:return
    k.guard_hooks(p.source,'damage',handled=('TUNGSTEN_ROD',))
    for index,name in owned(p,k):
        if name=='TUNGSTEN_ROD':amount=max(0,amount-relic_value(p,index,k,'HpLossReduction'))
    p.hp-=amount


def add_card(p,index,k,cloned=False):
    k.guard_hooks(p.source,'add',card_index=index,handled=('BING_BONG','LUCKY_FYSH','BOOK_OF_FIVE_RINGS'))
    p.add_card(index)
    # Game hook order follows the owned relic order. A Bing Bong copy triggers
    # ordinary acquisition hooks, with clonedBy set to prevent recursive copies.
    for relic,name in list(owned(p,k)):
        if name=='BING_BONG' and not cloned:
            add_card(p,index,k,cloned=True)
        elif name=='LUCKY_FYSH':gold(p,relic_value(p,relic,k,'Gold'),k)
        elif name=='BOOK_OF_FIVE_RINGS':
            period=relic_value(p,relic,k,'Cards')
            count=p.relic_counters.get(relic,p.source.tables[6][relic][4])
            if count<0 or period<=0:raise ValueError('未取得五轮之书的公开计数')
            count=(count+1)%period;p.relic_counters[relic]=count
            if count==0:heal(p,relic_value(p,relic,k,'Heal'),k)


def rest_heal(p,amount,k):
    # HealRestSiteOption.GetHealAmount already includes Regal Pillow.
    k.guard_hooks(p.source,'rest',handled=('REGAL_PILLOW','STONE_HUMIDIFIER','TINY_MAILBOX'))
    heal(p,amount,k)
    for index,name in owned(p,k):
        if name=='STONE_HUMIDIFIER':max_hp(p,relic_value(p,index,k,'MaxHp'),k)
