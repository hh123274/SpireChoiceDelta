"""Verified pickup recipes and bounded full-clause event effect parsing.

Random pools are explicit. Unknown clauses abort the whole recipe; they are
never dropped while a misleading numeric result is shown for the rest.
"""
import re
from choices import Unsupported

FIXED_CARDS={'NEOWS_TORMENT':'NEOWS_FURY','JEWELRY_BOX':'APOTHEOSIS','DOWSING_ROD':'DOWSING',
 'BLOOD_SOAKED_ROSE':'ENTHRALLED','STORYBOOK':'BRIGHTEST_FLAME','TANXS_WHISTLE':'WHISTLE'}
ENCHANTS={'TRI_BOOMERANG':3,'PAELS_GROWTH':1,'ELECTRIC_SHRYMP':1,'PAELS_CLAW':-1,'NUTRITIOUS_SOUP':-1}
NEW_RELICS=set(FIXED_CARDS)|set(ENCHANTS)|set('PAELS_HORN NEOWS_SACRIFICE SERE_TALON CURSED_PEARL PRESERVED_FOG SAND_CASTLE BEAUTIFUL_BRACELET NEOWS_TALISMAN CLAWS PAELS_TOOTH PAELS_LEGION SMALL_CAPSULE LARGE_CAPSULE NEOWS_BONES PHIAL_HOLSTER ALCHEMICAL_COFFER ARCANE_SCROLL LOST_COFFER LEAD_PAPERWEIGHT MASSIVE_SCROLL HEFTY_TABLET GLASS_EYE DISTINGUISHED_CAPE CALLING_BELL TOY_BOX SCROLL_BOXES NEW_LEAF ASTROLABE PANDORAS_BOX LEAFY_POULTICE KALEIDOSCOPE WAR_PAINT WHETSTONE'.split())
NEW_RELICS.update(('DUSTY_TOME','ARCHAIC_TOOTH','TOUCH_OF_OROBAS','SEA_GLASS','CAULDRON'))
NEW_RELICS.update(('DOLLYS_MIRROR','FUR_COAT'))
NEW_RELICS.update(('FRAGRANT_MUSHROOM','ORRERY','GNARLED_HAMMER','KIFUDA','PUNCH_DAGGER','ROYAL_STAMP'))

def fixed(kind,value):return ('fixed',[(kind,value)])
def gift(name,count=1):return ('gift',1,name,count,False)
def random_items(table,count=1,pool=None,rarity=None,uniform=False,wax=False,card_type=None,cost=None,replace=False,reward_choice=False,slot_start=None):
    return ('random_items',dict(table=table,count=count,pool=pool,rarity=rarity,uniform=uniform,wax=wax,card_type=card_type,cost=cost,replace=replace,reward_choice=reward_choice,slot_start=slot_start))
def reward(pool=None,offered=3,picked=1,rarity=None,can_skip=True,roll_upgrade=False,card_type=None,upgraded=False,uniform=False):return ('reward',dict(pool=pool,offered=offered,picked=picked,rarity=rarity,can_skip=can_skip,roll_upgrade=roll_upgrade,card_type=card_type,upgraded=upgraded,uniform=uniform))
def select(key,count=1,minimum=None,random=False,card_type=None):return ('select',dict(key=key,count=count,minimum=count if minimum is None else minimum,random=random,card_type=card_type))
def transform(count=1,upgraded=False,group=None):return ('transform',dict(count=count,upgraded=upgraded,group=group))

def relic_steps(name,bank,depth=0):
    if depth>5:raise Unsupported('遗物随机连锁超过计算深度')
    source,index=bank.get(6,name);meta=bank.info(6,name);k=bank.k
    values={k.name('var_name',v[3]):v[4] for v in source.variables(6,index)}
    def value(key,default=None):
        val=values.get(key,meta.get('vars',{}).get(key,{}).get('base',default))
        if not isinstance(val,(int,float)) or int(val)!=val:raise Unsupported('遗物缺少公开数值：'+key)
        return int(val)
    start=[('inventory',name,False)]
    if name=='DOLLYS_MIRROR':return start+[select('clone',1)]
    if name=='FUR_COAT':return start+[('fur_coat',value('Combats'))]
    if name=='FRAGRANT_MUSHROOM':return start+[fixed('damage',-value('HpLoss')),select('upgrade',value('Cards'),random=True)]
    if name=='ORRERY':return start+[reward(roll_upgrade=True)]*value('Cards')
    if name in ('GNARLED_HAMMER','KIFUDA'):return start+[select(name,value('Cards'),minimum=0)]
    if name in ('PUNCH_DAGGER','ROYAL_STAMP'):return start+[select(name,1)]
    specific=bank.data.get('specified',{}).get(name,{})
    if name=='DUSTY_TOME':
        if not specific.get('card'):raise Unsupported('尚未指定先古卡牌')
        return start+[gift(specific['card'])]
    if name=='ARCHAIC_TOOTH':return start+[select(name,-1)]
    if name=='TOUCH_OF_OROBAS':
        if not specific.get('new') or not specific.get('old'):raise Unsupported('缺少初始遗物替换预览')
        return start+[('replace_relic',specific)]
    if name=='SEA_GLASS':
        if not specific.get('pool'):raise Unsupported('海玻璃的角色卡池尚未确定')
        return start+[('sea_glass',dict(pool=specific['pool'],count=value('Cards')//3))]
    if name in FIXED_CARDS:return start+[gift(FIXED_CARDS[name])]
    if name=='PAELS_HORN':return start+[gift('RELAX',2)]
    if name=='NEOWS_SACRIFICE':return start+[('gift',7,'AMBERGRIS',1,False),gift('GUILTY')]
    if name=='CAULDRON':return start+[random_items(7,value('Potions'),replace=True,reward_choice=True)]
    if name=='SERE_TALON':return start+[fixed('max_hp',-value('HpLoss',9)),gift('WISH',value('Wishes'))]
    if name=='CURSED_PEARL':return start+[gift('GREED'),fixed('gold',value('Gold'))]
    if name=='PRESERVED_FOG':return start+[select('remove',value('Cards')),gift('FOLLY')]
    if name in ENCHANTS:return start+[select(name,-1 if ENCHANTS[name]==-1 else value('Cards',ENCHANTS[name]))]
    if name=='PAELS_TOOTH':return start+[select('remove',value('Cards'))]
    if name=='PAELS_LEGION':return start # Its companion is only spawned in combat.
    if name=='NEOWS_TALISMAN':return start+[select(name,-1)]
    if name=='CLAWS':return start+[select(name,value('Cards'),minimum=0)]
    if name=='SAND_CASTLE':return start+[select('upgrade',value('Cards'),random=True)]
    if name=='BEAUTIFUL_BRACELET':return start+[select(name,value('Cards'),random=True)]
    if name in ('WAR_PAINT','WHETSTONE'):return start+[select('upgrade',value('Cards'),random=True,card_type='Skill' if name=='WAR_PAINT' else 'Attack')]
    if name=='SMALL_CAPSULE':return start+[random_items(6)]
    if name=='LARGE_CAPSULE':
        strikes=bank.data.get('starting_strikes',[]);defends=bank.data.get('starting_defends',[])
        if not strikes or not defends:raise Unsupported('缺少角色初始攻击/防御牌预览')
        return start+[random_items(6,value('Relics')),gift(strikes[0]),gift(defends[0])]
    if name=='NEOWS_BONES':return start+[random_items(6,value('Relics'),'neow',uniform=True),random_items(1,value('Curses'),'curses',rarity='Curse',uniform=True)]
    if name in ('PHIAL_HOLSTER','ALCHEMICAL_COFFER'):
        slots=value('PotionSlots');return start+[fixed('potion_slots',slots),random_items(7,value('Potions',slots),slot_start=-slots if name=='ALCHEMICAL_COFFER' else None)]
    if name=='ARCANE_SCROLL':return start+[random_items(1,rarity='Rare')]
    if name=='LOST_COFFER':return start+[reward(roll_upgrade=True),random_items(7,replace=True,reward_choice=True)]
    if name=='LEAD_PAPERWEIGHT':return start+[reward('COLORLESS_CARD_POOL',2,roll_upgrade=True)]
    if name=='MASSIVE_SCROLL':return start+[reward('MULTIPLAYER_CARD_POOL',3,roll_upgrade=True)]
    if name=='HEFTY_TABLET':return start+[reward(rarity='Rare'),gift('INJURY')]
    if name=='GLASS_EYE':return start+[reward(rarity=r) for r in ('Common','Common','Uncommon','Uncommon','Rare')]
    if name=='DISTINGUISHED_CAPE':return start+[random_items(1,value('Curses'),'curses',rarity='Curse',uniform=True),gift('APPARITION',value('Cards'))]
    if name=='CALLING_BELL':return start+[gift('CURSE_OF_THE_BELL')]+[random_items(6,rarity=r) for r in ('Common','Uncommon','Rare')]
    if name=='TOY_BOX':return start+[random_items(6,value('Relics'),wax=True)]
    if name=='SCROLL_BOXES':return start+[('bundles',None)]
    if name=='KALEIDOSCOPE':return start+[('other_reward',None)]*value('Cards')
    if name in ('NEW_LEAF','ASTROLABE'):return start+[transform(value('Cards'),upgraded=name=='ASTROLABE')]
    if name=='PANDORAS_BOX':return start+[transform(-1,group='basic')]
    if name=='LEAFY_POULTICE':return start+[fixed('max_hp',-value('MaxHp')),transform(-1,group='LEAFY_POULTICE')]
    # Existing deterministic rules remain the authority for ordinary pickups.
    from relics import relic_effects
    effects,branch=relic_effects(source,index,k);steps=[]
    for kind,val in effects:
        if kind=='relic_inventory':steps.append(('inventory',name,False))
        elif kind=='item':
            table,row=val;category={1:'card',6:'relic',7:'potion'}[table]
            item=k.name(category,source.tables[table][row][4 if table==1 else 3]);steps.append(('gift',table,item,1,False))
        else:steps.append(fixed(kind,val))
    if branch:
        key,count=branch if isinstance(branch,tuple) else (branch,1);steps.append(select(key,count))
    return steps

def event_steps(frame,index,k,bank):
    option=frame.tables[12][index];key=k.name('event_option_key',option[3])
    if key.startswith('TINKER_TIME.'):
        if frame.glob[2]!=1:raise Unsupported('按设定不评估联机打造事件')
        if key=='TINKER_TIME.pages.INITIAL.options.CHOOSE_CARD_TYPE':
            # The game reveals a uniformly chosen pair out of three card
            # types. Compare each type's expectation before choosing a type;
            # choosing the best sampled card first would overstate the gain.
            return [('tinker_time',None)]
        types={'ATTACK':'Attack','SKILL':'Skill','POWER':'Power'}
        if key.startswith('TINKER_TIME.pages.CHOOSE_CARD_TYPE.options.'):
            card_type=types.get(key.rsplit('.',1)[-1])
        elif key.startswith('TINKER_TIME.pages.CHOOSE_RIDER.options.') and key.rsplit('.',1)[-1] in (
                'CHAOS','CHOKING','CURIOUS','ENERGIZED','EXPERTISE','IMPROVEMENT','SAPPING','VIOLENCE','WISDOM'):
            card_type=bank.data.get('tinker_time',{}).get('chosen_card_type')
        else:raise Unsupported('打造事件页面缺少已核对的选择规则')
        if card_type not in types.values():raise Unsupported('尚未取得打造事件已选择的卡牌类型')
        # The rider descriptions describe the resulting card in combat. They
        # must not grant run-level Strength, Energy, upgrades or extra cards.
        return [('tinker_time',card_type)]
    if key.startswith('COLORFUL_PHILOSOPHERS.pages.INITIAL.options.'):
        character=key.rsplit('.',1)[-1]
        if character in ('IRONCLAD','SILENT','DEFECT','NECROBINDER','REGENT','FOOL'):
            if frame.glob[2]!=1:raise Unsupported('按设定不评估联机色彩哲学家事件')
            count=k.printed_vars(frame,index).get('Cards')
            if type(count) is not int or not 1<=count<=99:raise Unsupported('未取得色彩哲学家的公开候选牌数量')
            pool=character+'_CARD_POOL'
            if not bank.pools.get(pool):raise Unsupported('未取得此角色已解锁的公开卡牌池')
            # OfferRewards creates three CardReward screens, one per rarity.
            # Flags17 = NoRarityModification | NoCardPoolModifications; upgrade
            # rolls and ordinary add-card hooks remain active.
            return [reward(pool,offered=count,rarity=rarity,can_skip=False,uniform=True,roll_upgrade=True)
                    for rarity in ('Common','Uncommon','Rare')]
    wuppy_vars={'WUPPY_IN_TROUBLE.pages.INITIAL.options.HELP_IMMEDIATELY':'ImmediateWuppyHp',
                'WUPPY_IN_TROUBLE.pages.INITIAL.options.BE_CAUTIOUS':'CautiousWuppyHp'}
    if key in wuppy_vars:
        if frame.glob[2]!=1:raise Unsupported('按设定不评估联机瓦皮事件')
        from rest_previews import decoded
        values=k.printed_vars(frame,index);hp=values.get(wuppy_vars[key])
        if type(hp) is not int or hp<=0:raise Unsupported('缺少此选项公开的瓦皮生命值')
        info=bank.data.get('event_relics',{}).get(str(option[2]),{})
        if info.get('key')!=key or info.get('relic')!='WUPPY' or info.get('hp')!=hp:
            raise Unsupported('缺少此选项对应的瓦皮初始化预览，请刷新局面')
        child=decoded(frame,info)
        matches=[i for i,r in enumerate(child.tables[6]) if r[:2]==[frame.seat,2] and k.name('relic',r[3])=='WUPPY']
        if len(matches)!=1:raise Unsupported('瓦皮预览未唯一对应当前选项')
        item=matches[0];relic=child.tables[6][item]
        stats={k.name('var_name',v[3]):v[4] for v in child.variables(6,item)}
        if stats.get('MaxHp')!=hp or stats.get('CurrentHp')!=hp or relic[4]!=hp or relic[6]&5:
            raise Unsupported('瓦皮预览的生命、计数或状态与公开选项不一致')
        if k.name('enum:RelicStatus',relic[5])!='Normal':raise Unsupported('瓦皮预览状态无效')
        if key.endswith('HELP_IMMEDIATELY'):cost=[gift('INJURY')]
        else:
            loss=values.get('HpLoss')
            if type(loss) is not int or loss<0:raise Unsupported('缺少谨慎救助的公开生命代价')
            cost=[fixed('damage',-loss)]
        return cost+[fixed('public_relic',(child,item))]
    if key=='THERMAE_NONUPEIPE.pages.INITIAL.options.DRINK_WATERS':
        from events import option_items
        values=k.printed_vars(frame,index)
        loss=values.get('DrinkHpLoss');count=values.get('DrinkGuiltyCount')
        if type(loss) is not int or loss<0 or type(count) is not int or not 0<=count<=99:
            raise Unsupported('浴场缺少公开的生命代价或诅咒数量')
        relics=[i for table,i in option_items(frame,index) if table==6]
        if len(relics)!=1:raise Unsupported('浴场缺少唯一公开的赠送遗物')
        relic=frame.tables[6][relics[0]]
        if relic[:2]!=[frame.seat,2]:raise Unsupported('浴场遗物不属于当前公开选项')
        # DrinkWaters loses HP, adds Guilty, then obtains the revealed relic.
        # Its pickup may grant a card or require random enchant/map previews;
        # use the complete relic recipe, never inventory-only approximation.
        return [fixed('damage',-loss),gift('GUILTY',count)]+relic_steps(k.name('relic',relic[3]),bank)
    if key=='REFLECTIONS.pages.INITIAL.options.SHATTER':
        return [('duplicate_deck',None),gift('BAD_LUCK')]
    if key in ('AMALGAMATOR.pages.INITIAL.options.COMBINE_STRIKES','AMALGAMATOR.pages.INITIAL.options.COMBINE_DEFENDS'):
        strike=key.endswith('COMBINE_STRIKES')
        return [select('AMALGAMATOR_STRIKES' if strike else 'AMALGAMATOR_DEFENDS',2),gift('ULTIMATE_STRIKE' if strike else 'ULTIMATE_DEFEND')]
    if key in ('THE_FUTURE_OF_POTIONS.pages.INITIAL.options.POTION','STONE_OF_ALL_TIME.pages.INITIAL.options.LIFT'):
        future=key.startswith('THE_FUTURE_OF_POTIONS.')
        info=bank.data.get('future_potions' if future else 'potion_payments',{}).get(str(option[2]),{})
        slot=info.get('slot');matches=[r for r in frame.tables[7] if r[0]==frame.seat and r[1]==1 and r[2]==slot]
        if not isinstance(slot,int) or len(matches)!=1 or (info.get('potion') and k.name('potion',matches[0][3])!=info['potion']):
            raise Unsupported('未取得事件实际支付的药水预览')
        if future:
            rarity=info.get('rarity');card_type=info.get('card_type')
            if rarity not in ('Common','Uncommon','Rare') or card_type not in ('Attack','Skill','Power'):
                raise Unsupported('未取得换药事件已公开的卡牌类型与稀有度')
            return [fixed('discard_potion_slot',slot),reward(rarity=rarity,card_type=card_type,upgraded=True,uniform=True)]
        value=k.printed_vars(frame,index).get('DrinkMaxHpGain')
        if not isinstance(value,int) or value<0:raise Unsupported('未取得举石事件公开的生命上限数值')
        return [fixed('discard_potion_slot',slot),fixed('max_hp',value)]
    template=k.texts.get('events',{}).get(key+'.description')
    if not template:return None
    text=re.sub(r'\[[^]]*\]','',template)
    for name,val in k.printed_vars(frame,index).items():
        text=text.replace('{'+name+'}',str(val))
        text=re.sub(r'\{'+re.escape(name)+r':plural:([^|{}]*)\|([^{}]*)\}',lambda m:m[1] if val==1 else m[2],text)
    if frame.glob[2]==1:text=re.sub(r'\{IsMultiplayer:[^{}|]*\|([^{}]*)\}',r'\1',text)
    if not re.search(r'\brandom\b|\bTransform\b',text,re.I) and not key.startswith('DOLL_ROOM.pages.INITIAL.'):return None
    # Some options have a preceding selection or a fight. Do not silently omit
    # that cost and evaluate their reward as though it were free.
    if key=='RANWID_THE_ELDER.pages.INITIAL.options.GOLD':
        amount=k.printed_vars(frame,index).get('Gold')
        if not isinstance(amount,int) or amount<0:raise Unsupported('未取得事件的公开金币支付数量')
        return [fixed('gold',-amount),random_items(6)]
    if key.startswith(('RANWID_THE_ELDER.','BATTLEWORN_DUMMY.','SLIPPERY_BRIDGE.')):raise Unsupported('此前置战斗或物品支付尚未取得完整公开结果')
    steps=[]
    for clause in (c.strip() for c in re.split(r'[.!]\s*',text) if c.strip()):
        if re.fullmatch(r'Continue feasting|Leave|Continue',clause,re.I):continue
        if m:=re.fullmatch(r'(Pay|Lose|Gain) (\d+) Gold',clause,re.I):steps.append(fixed('gold',int(m[2])*(-1 if m[1].lower()!='gain' else 1)))
        elif re.fullmatch(r'Lose ALL (?:of )?your Gold',clause,re.I):steps.append(fixed('gold_all',0))
        elif m:=re.fullmatch(r'Lose (\d+) HP',clause,re.I):steps.append(fixed('damage',-int(m[1])))
        elif m:=re.fullmatch(r'(Lose|Gain) (\d+) Max HP',clause,re.I):steps.append(fixed('max_hp',int(m[2])*(-1 if m[1].lower()=='lose' else 1)))
        elif m:=re.fullmatch(r'Upgrade (a|\d+) random cards?(?: in your Deck)?',clause,re.I):steps.append(select('upgrade',1 if m[1].lower()=='a' else int(m[1]),random=True))
        elif m:=re.fullmatch(r'Downgrade (a|\d+) random cards?',clause,re.I):steps.append(select('downgrade',1 if m[1].lower()=='a' else int(m[1]),random=True))
        elif m:=re.fullmatch(r'Transform (a|\d+) cards?(?: in your Deck)?|Choose a card to Transform',clause,re.I):steps.append(transform(1 if not m[1] or m[1].lower()=='a' else int(m[1])))
        elif re.fullmatch(r'Obtain a random Doll Relic',clause,re.I):steps.append(random_items(6,pool='dolls',uniform=True))
        elif m:=re.fullmatch(r'Choose 1 of (2|3) Doll Relics',clause,re.I):steps.append(('relic_reward',dict(pool='dolls',offered=int(m[1]))))
        elif re.fullmatch(r'Obtain a random forgotten (Relic|card) from the past',clause,re.I):
            table=6 if 'relic' in clause.lower() else 1
            steps.append(random_items(table,pool='forgotten_relics' if table==6 else 'forgotten_cards',uniform=True))
        elif re.fullmatch(r'Lose Lantern Key',clause,re.I):
            if frame.glob[2]!=1:raise Unsupported('联机钥匙支付需计算其他玩家的选择')
            steps.append(('remove_relic','LANTERN_KEY'))
        elif m:=re.fullmatch(r'(?:Obtain|Procure|Add) (a|an|\d+) random (?:(Common|Uncommon|Rare|Colorless) )?(Relics?|Potions?|Curses?|cards?|Power|0 cost card)(?: to your Deck)?',clause,re.I):
            count=1 if m[1].lower() in ('a','an') else int(m[1]);noun=m[3].lower();rarity=(m[2] or '').capitalize() or None
            table=6 if noun.startswith('relic') else 7 if noun.startswith('potion') else 1
            pool='COLORLESS_CARD_POOL' if rarity=='Colorless' else 'curses' if noun.startswith('curse') else None
            if rarity=='Colorless':rarity=None
            if pool=='curses':rarity='Curse'
            uniform=pool=='curses' or key=='ENDLESS_CONVEYOR.pages.ALL.options.SUSPICIOUS_CONDIMENT'
            if table==7:
                uniform_sources={('ENDLESS_CONVEYOR','SUSPICIOUS_CONDIMENT'),('THE_LEGENDS_WERE_TRUE','SLOWLY_FIND_AN_EXIT'),('WELLSPRING','BOTTLE'),('WUPPY_IN_TROUBLE','IGNORE')}
                source=(key.split('.')[0],key.rsplit('.',1)[-1])
                if source in uniform_sources:uniform=True
                elif source==('POTION_COURIER','RANSACK'):rarity='Uncommon';uniform=True
                elif source not in {('WAR_HISTORIAN_REPY','UNLOCK_CHEST'),('WHISPERING_HOLLOW','GOLD')}:
                    raise Unsupported('此事件的随机药水生成方式尚未核实')
                steps.append(random_items(7,count,pool,rarity,uniform=uniform,replace=True,reward_choice=True))
            else:steps.append(random_items(table,count,pool,rarity,uniform=uniform,card_type='Power' if noun=='power' else None,cost=0 if noun=='0 cost card' else None))
        elif m:=re.fullmatch(r'Choose (\d+) of (\d+) random (?:(Common|Uncommon|Rare) )?cards to add to your Deck',clause,re.I):steps.append(reward(offered=int(m[2]),picked=int(m[1]),rarity=m[3],can_skip=False))
        elif m:=re.fullmatch(r'Add (.+) to your Deck',clause,re.I):
            from events import option_items,item_title_matches,placeholder_table
            name=m[1];count=1;number=re.match(r'(\d+) (.+)',name)
            if number:count=int(number[1]);name=number[2]
            if name.startswith('{'):
                if placeholder_table(key,name)!=1:raise Unsupported('无法确认事件指定卡牌占位符：'+name)
                matches=[k.name('card',frame.tables[1][row][4]) for table,row in option_items(frame,index) if table==1]
            else:matches=[n for i,n in enumerate(k.vocab['card']['entries']) if item_title_matches(k,1,i,name,count)]
            if len(set(matches))!=1:raise Unsupported('无法确认事件指定卡牌：'+name)
            steps.append(gift(matches[0],count))
        elif re.fullmatch(r'Obtain \{Relic\}',clause,re.I):
            from events import option_items
            names=[k.name('relic',frame.tables[6][row][3]) for table,row in option_items(frame,index) if table==6]
            if len(set(names))!=1:raise Unsupported('无法确认事件指定遗物')
            steps+=relic_steps(names[0],bank)
        else:raise Unsupported('随机事件尚有未建模的效果：'+clause[:75])
    return steps
