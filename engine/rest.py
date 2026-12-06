"""Public deterministic rest-site effects (game v0.114.0)."""
from effects import owned,relic_value,rest_heal


def apply_rest(p,option,values,k):
    from choices import Unsupported,add_item
    f=p.source
    if option=='HEAL':
        if 'Heal' not in values:raise Unsupported('未取得游戏计算的治疗量')
        rest_heal(p,values['Heal'],k)
        note='使用游戏已计入遗物加成的治疗量，并计入确定的休息联动'
        return note
    if option in ('KINDLE','LIFT'):
        wanted='PUMPKIN_CANDLE' if option=='KINDLE' else 'GIRYA'
        targets=[i for i,name in owned(p,k) if name==wanted]
        if len(targets)!=1:raise Unsupported('未找到对应的公开遗物状态')
        index=targets[0];count=f.tables[6][index][4]
        if count<0:raise Unsupported('未取得遗物的公开计数')
        gain=values.get('RekindleAmount',5) if option=='KINDLE' else 1
        if option=='LIFT' and count>=3:raise Unsupported('举重次数已用完')
        p.relic_counters[index]=count+gain
        if option=='KINDLE':
            entries=k.vocab.get('enum:RelicStatus',{}).get('entries',[])
            if 'Normal' not in entries:raise Unsupported('缺少遗物状态词表')
            p.relic_states[index]=(entries.index('Normal'),f.tables[6][index][6])
        return '增加南瓜蜡烛的可用战斗次数' if option=='KINDLE' else '增加举重次数和后续战斗力量'
    if option=='CLONE':
        targets=[(i,n) for i,n in p.cards if f.tables[1][i][1]==f.seat and k.name('enchantment',f.tables[1][i][12])=='CLONE']
        if not targets:raise Unsupported('没有带克隆附魔的卡牌')
        for index,count in targets:
            # Game passes clonedBy=null here; Bing Bong does trigger.
            for _ in range(count):add_item(p,1,index,k)
        return '复制所有带克隆附魔的牌，计入实际张数和拿牌联动'
    if option=='RESTORE':
        targets=[i for i,name in owned(p,k) if name=='WUPPY']
        if not targets:raise Unsupported('未找到 Wuppy 的公开状态')
        for index in targets:
            maximum=relic_value(p,index,k,'MaxHp')
            if maximum<=0:raise Unsupported('未取得 Wuppy 的公开生命上限')
            p.relic_counters[index]=maximum
            ids=[v[3] for v in f.variables(6,index) if k.name('var_name',v[3])=='CurrentHp']
            if len(ids)!=1:raise Unsupported('未取得 Wuppy 的公开生命值')
            p.relic_vars[(index,ids[0])]=maximum
            # Wuppy.CurrentHp also clears the Disabled status when revived.
            entries=k.vocab.get('enum:RelicStatus',{}).get('entries',[])
            if 'Normal' not in entries:raise Unsupported('缺少遗物状态词表')
            p.relic_states[index]=(entries.index('Normal'),f.tables[6][index][6])
        return '将 Wuppy 的公开生命值恢复至上限'
    if option=='DIG':raise Unsupported('挖掘需要对候选遗物进行加权平均')
    if option in ('HATCH','EVOLVE'):raise Unsupported('未取得定向变牌预览，请重启游戏加载新版模组')
    if option=='MEND':raise Unsupported('按设定不评估联机专用的疗养效果')
    if option in ('SMITH','COOK'):raise Unsupported('此入口需要比较后续选牌目标')
    raise Unsupported('待评估：此火堆选项的效果尚未建模')
