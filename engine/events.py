"""Full-description public event effects; choice branches are evaluated separately."""
import re


def option_items(frame, option):
    # REFS is [OwnerTable, OwnerRow, Category, VocabId, EntTable, EntRow].
    result=[(r[4],r[5]) for r in frame.tables[13]
            if r[0]==12 and r[1]==option and r[4] in (1,6,7) and 0<=r[5]<len(frame.tables[r[4]])]
    row=frame.tables[12][option]
    if row[7] in (1,6,7) and 0<=row[8]<len(frame.tables[row[7]]):
        result.append((row[7],row[8]))
    return list(dict.fromkeys(result))


def normalized_item_title(text):
    text=re.sub(r'\[[^]]*\]','',text)
    text=re.sub(r'\s+',' ',text).strip().casefold().replace('\u2019',"'")
    return re.sub(r'^(?:a|an|the)\s+','',text)


def item_title_matches(knowledge,table,vocab_id,text,count=1):
    """Match names only within the caller's verified category/offer scope.

    Dingy Dagger has title.dingy/fine/pristine, not a plain title. Relic
    descriptions may omit the leading 'The' present in the actual title.
    Neither variation justifies choosing an unrelated or ambiguous tooltip.
    """
    category={1:'card',6:'relic',7:'potion'}[table]
    key=knowledge.name(category,vocab_id)+'.title'
    titles=knowledge.texts.get(category+'s',{})
    # Ordinary titles are a direct lookup, also on the random-event path that
    # checks the whole public card vocabulary. Only dynamic-title cards need
    # the small alias scan (Dingy Dagger has no plain title).
    plain=titles.get(key)
    names=[plain] if plain else [value for name,value in titles.items() if name.startswith(key+'.')]
    wanted=normalized_item_title(text)
    if table==7 and count>1 and wanted.endswith(' potions'):
        wanted=wanted[:-1]  # Foul Potions; never strip arbitrary noun endings.
    return any(normalized_item_title(name)==wanted for name in names)


def placeholder_table(key,text):
    if re.fullmatch(r'\{(?:Card\d*|Curse|ResistCurse|CurseTitle)\}',text):return 1
    if text in ('{Relic}','{RandomRelic}'):return 6
    if text=='{Potion}':return 7
    # These event-owned string variables identify a publicly displayed item,
    # not a generic permission to take whichever tooltip happens to be present.
    scoped={
        ('SHRINE_OF_THE_WARLORD.pages.INITIAL.options.TAKE_WEAPON','{WeaponTitle}'):1,
        ('SHRINE_OF_THE_WARLORD.pages.INITIAL.options.TAKE_SHIELD','{ShieldTitle}'):1,
        ('SHRINE_OF_THE_WARLORD.pages.INITIAL.options.TAKE_WINGS','{WingsTitle}'):6,
        ('THERMAE_NONUPEIPE.pages.INITIAL.options.DRINK_WATERS','{DrinkRelicName}'):6,
        ('DOLL_ROOM.pages.TAKE.options.TAKE','{RelicName}'):6,
    }
    return scoped.get((key,text))


def describe_event(frame, option, knowledge):
    from choices import Unsupported
    row=frame.tables[12][option]
    key=knowledge.name('event_option_key',row[3])
    if row[4]&32:
        return [],None
    # Ancient relic buttons use a structural vocabulary key, not an events
    # localization entry. A normal event with a relic tooltip is NOT equivalent.
    if key=='RELIC_OPTION' and row[7]==6 and 0<=row[8]<len(frame.tables[6]):
        from relics import relic_effects
        return relic_effects(frame,row[8],knowledge)
    template=knowledge.texts.get('events',{}).get(key+'.description')
    if template is None:
        raise Unsupported('事件缺少可核对的公开效果描述')
    text=re.sub(r'\[[^]]*\]','',template)
    for name,value in knowledge.printed_vars(frame,option).items():
        text=text.replace('{'+name+'}',str(value))
        text=re.sub(r'\{'+re.escape(name)+r':plural:([^|{}]*)\|([^{}]*)\}',
                    lambda m:m[1] if value==1 else m[2],text)
    text=re.sub(r'\s+',' ',text).strip()
    if not text:
        if row[7] in (1,6,7) and row[8]>=0:
            return [('item',(row[7],row[8]))],None
        if key.rsplit('.',1)[-1] in ('LEAVE','EXIT','EXIT_BATHS','PROCEED'):
            return [],None
        raise Unsupported('此按钮没有公开的效果说明')
    effects=[]; branch=None
    for clause in (s.strip() for s in re.split(r'[.!]\s*',text) if s.strip()):
        if re.fullmatch(r'(?:Leave|Continue|Nothing happens|Continue feasting|LUCKY WINNER)',clause,re.I):
            continue
        if m:=re.fullmatch(r'(Gain|Obtain|Pay|Lose) (\d+) Gold',clause,re.I):
            effects.append(('gold',int(m[2])*(-1 if m[1].lower() in ('pay','lose') else 1)))
        elif re.fullmatch(r'Lose (?:ALL|all of your) Gold',clause,re.I):
            effects.append(('gold_all',0))
        elif m:=re.fullmatch(r'Heal (\d+) HP',clause,re.I):
            effects.append(('heal',int(m[1])))
        elif re.fullmatch(r'Heal to full HP',clause,re.I):
            effects.append(('heal_full',0))
        elif m:=re.fullmatch(r'Lose (\d+) HP|Take (\d+) damage',clause,re.I):
            effects.append(('damage',-int(m[1] or m[2])))
        elif m:=re.fullmatch(r'(Gain|Lose) (\d+) Max HP',clause,re.I):
            effects.append(('max_hp',int(m[2])*(-1 if m[1].lower()=='lose' else 1)))
        elif m:=re.fullmatch(r'Upgrade (a|\d+) cards?(?: in your Deck)?',clause,re.I):
            if branch: raise Unsupported('需要联合比较多个后续选择')
            branch=('upgrade',1 if m[1].lower()=='a' else int(m[1]))
        elif re.fullmatch(r'Upgrade ALL (?:of )?your cards',clause,re.I):
            if branch:raise Unsupported('需要联合比较多个后续选择')
            branch=('upgrade',-1)
        elif m:=re.fullmatch(r'Remove (a|\d+) cards?(?: from your Deck)?',clause,re.I):
            if branch: raise Unsupported('需要联合比较多个后续选择')
            branch=('remove',1 if m[1].lower()=='a' else int(m[1]))
        elif re.fullmatch(r'Choose an? (?:Attack|Skill|Power) to Enchant with .+',clause,re.I) or re.fullmatch(
                r'Enchant (?:an? (?:card|Attack)|\d+ cards?|a card that Exhausts|a Basic Strike or Defend) with .+',clause,re.I):
            if branch:raise Unsupported('需要联合比较多个后续选择')
            count_match=re.match(r'Enchant (\d+)',clause,re.I)
            # C# provides verified, option-specific CanEnchant filters and real
            # cloned previews. No inferred enchantment stats in Python.
            branch=('enchant:'+str(row[2]),int(count_match[1]) if count_match else 1)
        elif re.search(r'\brandom\b|\bchance\b',clause,re.I):
            raise Unsupported('待揭示：随机结果尚未公开，进入具体选项后再比较')
        elif m:=re.fullmatch(r'(?:Obtain|Gain|Receive|Procure) (?:the )?(.+)|Add (.+) to your Deck',clause,re.I):
            name=m[1] or m[2]
            number=re.match(r'^(\d+)\s+',name)
            count=int(number[1]) if number else 1
            name=name[number.end():] if number else re.sub(r'^(?:a|an|the)\s+','',name,flags=re.I)
            if re.search(r'\brandom\b|\breward\b|\bchance\b|\bcards\b',name,re.I):
                raise Unsupported('随机奖励尚未揭示，不能当作可自由选择的结果')
            candidates=option_items(frame,option)
            if m[2]: candidates=[x for x in candidates if x[0]==1]
            hint=placeholder_table(key,name)
            if hint is not None:
                candidates=[x for x in candidates if x[0]==hint]
            else:
                candidates=[(tid,idx) for tid,idx in candidates if item_title_matches(
                    knowledge,tid,frame.tables[tid][idx][4 if tid==1 else 3],name,count)]
            candidates=list(dict.fromkeys(candidates))
            if len(candidates)!=1:
                raise Unsupported('未能唯一对应事件显示的具体物品')
            if not 1<=count<=99:raise Unsupported('物品数量无效')
            if candidates[0][0]==6:
                if count!=1:raise Unsupported('多件遗物需要逐件公开详情')
                from relics import relic_effects
                extra,nested=relic_effects(frame,candidates[0][1],knowledge)
                if branch and nested: raise Unsupported('需要联合比较多个后续选择')
                branch=branch or nested
                effects.extend(extra)
            else:
                effects.extend([('item',candidates[0])]*count)
        else:
            raise Unsupported('未支持的事件效果：'+clause[:75])
    return effects,branch


def apply_effects(projection,effects,knowledge,public_source=None):
    from choices import add_item,add_relic_inventory
    from effects import gold,heal,damage,max_hp
    for kind,value in effects:
        f=projection.source
        if kind=='public_relic':
            source,index=value
            # Option-specific initialized relics must not be replaced by a
            # same-name canonical template or another button's instance.
            index=f.import_item(source,6,index)
            add_relic_inventory(projection,index,knowledge)
            continue
        if kind in ('item','relic_inventory'):
            table,index=value
            if public_source is not None and public_source is not f:
                index=f.import_item(public_source,table,index)
            if kind=='relic_inventory': add_relic_inventory(projection,index,knowledge)
            else: add_item(projection,table,index,knowledge)
            continue
        if kind=='discard_potion_slot':
            matches=[i for i in projection.potions if f.tables[7][i][0]==f.seat and f.tables[7][i][2]==value]
            if len(matches)!=1:raise ValueError('无法唯一对应事件支付的药水栏位')
            projection.potions.remove(matches[0])
        elif kind in ('gold','shop_gold'):gold(projection,value,knowledge,shop=kind=='shop_gold')
        elif kind=='gold_all':gold(projection,-projection.gold,knowledge)
        elif kind=='heal':heal(projection,value,knowledge)
        elif kind=='heal_full':heal(projection,projection.max_hp-projection.hp,knowledge)
        elif kind=='heal_percent':heal(projection,projection.max_hp*value/100,knowledge)
        elif kind=='damage':damage(projection,-value,knowledge)
        elif kind=='max_hp':max_hp(projection,value,knowledge)
        elif kind=='potion_slots':projection.potion_slots+=value
        else:raise ValueError('未识别的效果：'+kind)
