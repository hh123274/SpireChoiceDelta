"""Known deterministic relic pickup effects, based on public STS2 v0.114 data.

has_upon_pickup_effect is a UI-animation flag, NOT a reliable effects flag:
Scroll Boxes and Silken Tress both have AfterObtained despite it being false.
Never use that flag alone to treat an ancient relic as passive.
"""
import re


def relic_effects(frame,index,k):
    from choices import PAELS_TOOTH_NOTE, Unsupported
    from events import option_items
    relic=frame.tables[6][index]
    name=k.name('relic',relic[3])
    if name=='PAELS_TOOTH':raise Unsupported(PAELS_TOOTH_NOTE)
    meta=k.relic_meta(relic[3])
    if relic[3]<=1 or not meta: raise Unsupported('未知遗物')
    if meta.get('adds_pet') or meta.get('spawns_pets'):
        raise Unsupported('获得宠物的效果尚未建模')
    text=re.sub(r'\[[^]]*\]','',meta.get('text',''))
    values={k.name('var_name',v[3]):v[4] for v in frame.variables(6,index)}

    def value(key):
        if key in values: return values[key]
        raw=meta.get('vars',{}).get(key,{}).get('base')
        if not isinstance(raw,(int,float)) or int(raw)!=raw:
            raise Unsupported('遗物缺少公开数值：'+key)
        return int(raw)

    def item(category,item_name,count=1):
        tid={'card':1,'relic':6,'potion':7}[category]
        # Match only this relic option's public tips, not a different button.
        owners=[i for i in range(len(frame.tables[12])) if (6,index) in option_items(frame,i)]
        refs=[r for owner in owners for r in option_items(frame,owner) if r[0]==tid]
        matches=[row for table,row in refs
                 if k.name(category,frame.tables[table][row][4 if table==1 else 3])==item_name]
        matches=list(dict.fromkeys(matches))
        if len(matches)!=1:
            raise Unsupported('缺少指定赠品的公开预览：'+item_name)
        return [('item',(tid,matches[0]))]*count

    effects=[('relic_inventory',(6,index))]
    branch=None
    fixed_cards={
        'NEOWS_TORMENT':'NEOWS_FURY','JEWELRY_BOX':'APOTHEOSIS',
        'DOWSING_ROD':'DOWSING','BLOOD_SOAKED_ROSE':'ENTHRALLED',
        'STORYBOOK':'BRIGHTEST_FLAME','TANXS_WHISTLE':'WHISTLE',
    }
    if name in fixed_cards:
        effects+=item('card',fixed_cards[name])
    elif name=='PAELS_HORN': effects+=item('card','RELAX',2)
    elif name=='NEOWS_SACRIFICE':
        effects+=item('potion','AMBERGRIS')+item('card','GUILTY')
    elif name=='SERE_TALON':
        effects += [('max_hp',-9)]+item('card','WISH',value('Wishes'))
    elif name=='SILKEN_TRESS': effects.append(('gold_all',0))
    elif name in ('GOLDEN_PEARL','SIGNET_RING','OLD_COIN'):
        effects.append(('gold',value('Gold')))
    elif name=='CURSED_PEARL':
        effects+=item('card','GREED')+[('gold',value('Gold'))]
    elif name in ('NUTRITIOUS_OYSTER','LOOMING_FRUIT','MANGO','FAKE_MANGO','PEAR','STRAWBERRY','BIG_MUSHROOM'):
        effects.append(('max_hp',value('MaxHp')))
    elif name=='LEES_WAFFLE':
        effects += [('max_hp',value('MaxHp')),('heal_full',0)]
    elif name=='FAKE_LEES_WAFFLE':
        effects.append(('heal_percent',value('Heal')))
    elif name=='POTION_BELT':
        effects.append(('potion_slots',value('PotionSlots')))
    elif name=='CAULDRON':pass # The preview evaluator integrates the random potion rewards.
    elif name in ('POMANDER','YUMMY_COOKIE','PRECISE_SCISSORS','PRECARIOUS_SHEARS','EMPTY_CAGE','BIIIG_HUG','PRESERVED_FOG'):
        count=value('Cards')
        if count<1: raise Unsupported('后续选牌数量无效')
        branch=('upgrade' if name in ('POMANDER','YUMMY_COOKIE') else 'remove',count)
        if name=='PRECARIOUS_SHEARS': effects.append(('damage',-value('Damage')))
        if name=='PRESERVED_FOG': effects+=item('card','FOLLY')
    elif name=='SCROLL_BOXES':
        raise Unsupported('待揭示：两组随机卡包尚未生成；进入卡包选择后逐组显示胜率变化')
    elif name=='GOLDEN_COMPASS':
        raise Unsupported('重建第二幕地图的随机路径尚无可核对的公开结果')
    elif meta.get('has_upon_pickup_effect',True) or re.search(r'\bupon pickup\b|^\s*(?:transform|choose)\b',text,re.I):
        raise Unsupported('待评估：该遗物的随机奖励或获得时改牌效果尚未完整建模')
    return effects,branch
