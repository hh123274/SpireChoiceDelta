"""Explicit, conservative action-effect adapters for STS2 v0.114.0.

No strategy logits/probabilities enter this module. Unknown effects yield no
number. Returned deltas are relative to a matched post-room baseline, not to
the original menu's P(win). Closing a shop assumes no additional purchases.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from frame import Frame, Projection

ENGINE_VERSION = '0.2.24'
PAELS_TOOTH_NOTE = '佩尔之牙暂存所选的牌，每场战斗后随机升级并归还一张。暂不估算胜率。'


class Unsupported(ValueError):
    pass


class Knowledge:
    def __init__(self, vocab_dir):
        root = Path(vocab_dir)
        self.vocab = json.loads((root/'vocab.json').read_text(encoding='utf-8'))['categories']
        self.catalog = json.loads((root/'catalog.json').read_text(encoding='utf-8'))['categories']
        self.texts = json.loads((root/'fair-localization-eng.json').read_text(encoding='utf-8'))['tables']

    def name(self, category, index):
        entries = self.vocab.get(category, {}).get('entries', [])
        return entries[index] if 0 <= index < len(entries) else '<UNK>'

    def printed_vars(self, frame, option):
        return {self.name('var_name', v[3]): v[4] for v in frame.variables(12, option)}

    def relic_meta(self, index):
        return self.catalog.get('relic', {}).get(str(index), {})

    def guard_hooks(self, frame, operation, card_index=None, handled=(), amount=None, shop=False):
        """Reject visible relic interactions we cannot reproduce, rather than omit them."""
        triggers = {
            # Deck acquisition only. In particular, the "add" substring in
            # "{Cards} additional cards" is not an acquisition trigger.
            'add': (
                r'\b(?:add(?:s|ed|ing)?|obtain(?:s|ed|ing)?|gain(?:s|ed|ing)?|pick(?:s|ed|ing)? up)\b[^,.]{0,100}\b(?:cards?|attacks?|skills?|powers?)\b[^,.]{0,60}\bdeck\b',
                r'\bcards?\b[^,.]{0,80}\b(?:add(?:s|ed|ing)?|obtain(?:s|ed|ing)?)\b[^,.]{0,60}\bdeck\b',
            ),
            'remove': (r'remov.{0,50}card.{0,40}deck', r'card.{0,40}remov.{0,40}deck'),
            'upgrade': (r'(?:when|whenever|each time)[^,.]{0,70}(?:upgrad|smith)',),
            'enchant': (r'(?:when|whenever|each time)[^,.]{0,70}enchant',),
            'heal': (r'(?:when|whenever|each time)[^,.]{0,50}(?:heal|recover)', r'can no longer heal',r'healing[^,.]{0,40}(?:increased|doubled|reduced)'),
            'rest': (r'\b(?:when|whenever|each time)\s+you\s+rest\b', r'can no longer heal'),
            'gold': (r'(?:when|whenever|each time)[^,.]{0,40}(?:gain|lose|spend)[^,.]{0,30}gold', r'spend[^,.]{0,40}gold[^,.]{0,30}(?:shop|merchant)'),
            'max_hp': (r'(?:when|whenever|each time)[^,.]{0,50}max hp',),
            'relic': (r'(?:when|whenever|each time).{0,70}(?:obtain|gain|buy|purchase).{0,40}relic',),
            'potion': (r'(?:when|whenever|each time).{0,70}(?:obtain|gain|buy|purchase).{0,40}potion',),
            'potion_use': (r'(?:when|whenever|each time).{0,70}(?:use|drink|consume).{0,40}potion',),
            'damage': (r'(?:when|whenever|each time).{0,50}(?:lose.{0,10}hp|take.{0,10}damage)',),
        }
        for r in frame.tables[6]:
            if r[1] != 1 or r[0]!=frame.seat or r[6]&5:
                continue
            relic = self.relic_meta(r[3])
            if r[3] <= 1 or not relic:
                raise Unsupported('存在词表之外的遗物，不能核对其联动')
            name=self.name('relic',r[3])
            if name in handled:continue
            egg_types={'TOXIC_EGG':'Skill','MOLTEN_EGG':'Attack','FROZEN_EGG':'Power'}
            if operation=='add' and name in egg_types and card_index is not None:
                card=frame.tables[1][card_index]
                levels=self.catalog.get('card',{}).get(str(card[4]),[])
                info=next((c for c in levels if c.get('level')==card[5]),None)
                if info:
                    # Game TryModifyCardBeingAddedToDeck checks type and
                    # IsUpgradable. Reward/shop previews already include eggs.
                    if info.get('type') in ('Attack','Skill','Power','Curse','Status') and info['type']!=egg_types[name]:
                        continue
                    cap=info.get('max_upgrade_level')
                    if isinstance(cap,int) and cap>=0 and card[5]>=cap:
                        continue
                    if name=='MOLTEN_EGG' and card[5]>=1:
                        continue  # explicit extra guard in MoltenEgg's game IL
            if operation=='add' and name=='FRESNEL_LENS' and card_index is not None:
                card=frame.tables[1][card_index]
                levels=self.catalog.get('card',{}).get(str(card[4]),[])
                info=next((c for c in levels if c.get('level')==card[5]),{})
                # Nimble is not stackable; its CanEnchant also requires Block.
                if card[12]>1 or info.get('gains_block') is False:continue
            text = re.sub(r'\[[^]]*\]', '', relic.get('text', '')).lower()
            text = re.sub(r'upon pickup,[^.]*\.', '', text)
            if operation in ('add','remove','upgrade','enchant','gold','damage'):
                clauses=[s for s in text.split('.') if re.search(r'\b(?:when|whenever|every|each time)\b',s)]
                if operation=='damage':clauses=[s for s in clauses if not re.search(r'\bin combat\b|\bduring combat\b',s)]
                if operation=='gold' and amount is not None:
                    if amount<0:clauses=[s for s in clauses if re.search(r'\b(?:spend|lose)\b',s)]
                    if name=='MAW_BANK' and not shop:continue
                text='.'.join(s.split(',')[0] for s in clauses)
            # Present/future trigger wording. Pickup-only prose is irrelevant for owned relics.
            if any(re.search(p, text) for p in triggers.get(operation, ())):
                raise Unsupported('遗物联动尚未建模：' + self.name('relic', r[3]))


def add_relic_inventory(p,index,k):
    f=p.source
    k.guard_hooks(f,'relic')
    r=f.tables[6][index]
    meta=k.relic_meta(r[3])
    if r[3]<=1 or not meta: raise Unsupported('未知遗物')
    if not meta.get('is_stackable') and any(f.tables[6][i][0]==f.seat and f.tables[6][i][3]==r[3] for i in p.relics):
        raise Unsupported('重复遗物的处理尚未建模')
    p.relics.append(index)
    if k.name('relic',r[3])=='PUMPKIN_CANDLE':
        # AfterObtained -> Rekindle adds five to its public counter.
        p.relic_counters[index]=max(0,r[4])+5


def add_item(p: Projection, table: int, index: int, k: Knowledge, cloned=False):
    f = p.source
    if table not in (1, 6, 7) or not 0 <= index < len(f.tables[table]):
        raise Unsupported('缺少公开的物品详情')
    if table == 1:
        from effects import add_card
        add_card(p,index,k,cloned)
    elif table == 6:
        from relics import relic_effects
        from events import apply_effects
        effects,branch=relic_effects(f,index,k)
        if branch: raise Unsupported('此遗物需要后续目标比较')
        apply_effects(p,effects,k)
    else:
        k.guard_hooks(f, 'potion')
        if f.tables[7][index][3] <= 1:
            raise Unsupported('未知药水')
        owned = sum(f.tables[7][i][0] == f.seat for i in p.potions)
        if owned >= p.potion_slots:
            raise Unsupported('药水栏已满，需先处理药水')
        p.potions.append(index)


def use_known_potion(p,index,k):
    """Verified out-of-combat effects, including consuming the held bottle."""
    f=p.source
    if f.glob[2]!=1:raise Unsupported('按设定不评估联机药水使用')
    if index not in p.potions or f.tables[7][index][0]!=f.seat:
        raise Unsupported('未找到本座位的药水')
    name=k.name('potion',f.tables[7][index][3])
    if name not in ('BLOOD_POTION','FRUIT_JUICE'):
        raise Unsupported('此药水的局外使用效果尚未建模：'+name)
    # ReptileTrinket explicitly exits outside combat; BeltBuckle only resets
    # its display status. Neither applies a combat buff in these menu states.
    k.guard_hooks(f,'potion_use',handled=('REPTILE_TRINKET','BELT_BUCKLE'))
    key='HealPercent' if name=='BLOOD_POTION' else 'MaxHp'
    values={k.name('var_name',v[3]):v[5] for v in f.variables(7,index)}
    value=values.get(key,k.catalog['potion'].get(str(f.tables[7][index][3]),{}).get('vars',{}).get(key,{}).get('base'))
    if not isinstance(value,(int,float)) or value<0:raise Unsupported('药水缺少公开数值：'+key)
    p.potions.remove(index)
    from effects import heal,max_hp,owned
    if name=='BLOOD_POTION':heal(p,p.max_hp*value/100,k)
    else:max_hp(p,value,k)
    for relic,held in owned(p,k):
        if held=='BELT_BUCKLE':p.relic_states[relic]=(k.vocab['enum:RelicStatus']['entries'].index('Normal'),f.tables[6][relic][6])


def _paels_tooth_selection(frame, k, meta):
    # Some adapters omit the source. Ownership alone would also match a
    # later shop removal, so require the exact five-card prompt as well.
    source = meta.get('selection_source')
    if source:
        return source == 'PAELS_TOOTH'
    return frame.glob[27:29] == [5, 5] and any(
        r[0] == frame.seat and r[1] == 1 and k.name('relic', r[3]) == 'PAELS_TOOTH'
        for r in frame.tables[6]
    )


def project_choice(frame: Frame, action_index: int, k: Knowledge, meta=None):
    meta = meta or {}
    p = Projection(frame)
    a = frame.tables[15][action_index]
    verb, seat, table, index = a[:4]
    if seat != frame.seat:
        raise Unsupported('非本座位选项')
    kind, sub = frame.glob[:2]
    if kind==3 and sub==10 and meta.get('selection_amalgamator'):
        raise Unsupported('融合事件选牌的后续赠牌预览尚未完整取得，等待刷新')
    note = '单项效果；随后离开当前页面'
    if table==12 and 0<=index<len(frame.tables[12]) and frame.tables[12][index][4]&1:
        raise Unsupported('此选项当前不可选择')
    if verb==4 and table==7 and kind in (1,4,6,7,8,9):
        if a[4]>=0 and (a[4]>=len(frame.tables[3]) or frame.tables[3][a[4]][1]!=seat):
            raise Unsupported('药水目标不是本座位')
        use_known_potion(p,index,k)
        return p.build(),'消耗当前药水，计入回血或最大生命值变化'
    if verb==5 and table==7:
        if index not in p.potions or frame.tables[7][index][0]!=frame.seat:
            raise Unsupported('未找到本座位的药水')
        p.potions.remove(index)
        return p.build(),'丢弃该药水，空出一个药水栏'
    if verb in (9, 10, 13) and kind != 6:
        return p.build(), '保持现状的比较基线'
    if kind==6 and verb==13:
        return p.build(),'继续 / 离开的比较基线'
    if kind == 1 and verb == 6 and table == 10:
        p.route = index
        return p.build(), '路线约束估计；未模拟未来房间'
    if kind == 5 and verb == 12 and table == 1:
        add_item(p, 1, index, k)
    elif kind==5 and verb==11 and table==12:
        alternative=k.name('card_reward_alt',frame.tables[12][index][3])
        if alternative=='SKIP': return p.build(),'跳过卡牌奖励的比较基线'
        raise Unsupported('此奖励替代选项的效果尚未建模')
    elif kind == 7 and verb == 11 and table == 12:
        option = frame.tables[12][index]
        if option[5] < 0:
            raise Unsupported('商品价格未知')
        section = k.name('shop_section', option[3])
        if section == 'CARD_REMOVAL':
            raise Unsupported('进入删牌界面后逐张比较')
        from effects import gold
        gold(p,-option[5],k,shop=True)
        add_item(p, option[7], option[8], k)
        note = '含商品价格；假设买入后离店'
    elif kind == 8 and verb == 11 and table == 12:
        option = frame.tables[12][index]
        rest = k.name('rest_option', option[3])
        if rest in ('HATCH','EVOLVE'):
            from rest_previews import pet_projection
            return pet_projection(frame,rest,k,meta)
        from rest import apply_rest
        note=apply_rest(p,rest,k.printed_vars(frame,index),k)
    elif kind == 3 and verb in (7,8):
        if sub==10 and _paels_tooth_selection(frame,k,meta):
            raise Unsupported(PAELS_TOOTH_NOTE)
        selected=[i for i,c in enumerate(frame.tables[1]) if c[0]==7 for _ in range(max(0,c[24]))]
        if verb==7:
            if table!=1: raise Unsupported('没有对应卡牌')
            selected.append(index)
        if not selected: return p.build(),'保持现状的比较基线'
        if frame.glob[28]<len(selected): raise Unsupported('已超过选牌上限')
        for chosen in selected:
            apply_selected(p,chosen,sub,k,meta)
        if sub==10 and k.name('enum:RoomType',frame.glob[15])=='RestSite' and any(
            r[0]==frame.seat and r[1]==1 and k.name('relic',r[3])=='MEAT_CLEAVER' for r in frame.tables[6]):
            if len(selected)>=frame.glob[27]:
                from effects import max_hp
                max_hp(p,5,k)  # CookRestSiteOption.OnSelect's fixed public gain
        if sub==10 and meta.get('shop_removal'):
            if meta.get('pending_price') is None:
                raise Unsupported('删牌费用状态未确认，请从商店重新进入')
            from effects import gold
            gold(p,-int(meta['pending_price']),k,shop=True)
        note='使用已选卡牌与当前目标的公开效果'
        if len(selected)<frame.glob[27]: note+='；其余待选牌尚未计入'
        return p.build(),note
    elif kind == 6 and verb == 11 and table == 12:
        from events import describe_event,apply_effects
        effects,branch=describe_event(frame,index,k)
        if branch: raise Unsupported('此选项需要后续目标比较')
        apply_effects(p,effects,k)
        note='公开事件效果'
    elif kind==11 and verb==11 and table==12:
        from events import option_items
        cards=[row for tid,row in option_items(frame,index) if tid==1]
        if not cards: raise Unsupported('卡包缺少公开卡牌')
        for card in cards: add_item(p,1,card,k)
        note='将该卡包全部公开卡牌加入牌组'
    elif kind in (4, 9) and verb == 11 and table == 12:
        option = frame.tables[12][index]
        reward=k.name('enum:RewardType',option[3]) if kind==4 else ''
        if reward=='Gold':
            from effects import gold
            if option[6]<0:raise Unsupported('奖励金币数量未公开')
            gold(p,option[6],k)
        elif reward=='Card':raise Unsupported('待揭示：打开卡牌奖励后逐张显示胜率变化')
        else:add_item(p, option[7], option[8], k)
    elif kind==9 and verb==14:
        raise Unsupported('待揭示：打开宝箱后比较公开的遗物')
    else:
        raise Unsupported('此选项暂不可完整估算')
    return p.build(), note


def apply_selected(p,index,sub,k,meta):
    frame=p.source
    if sub == 10:
        k.guard_hooks(frame, 'remove')
        p.remove_card(index)
    elif sub in (7, 8, 9):
        if sub == 8:
            k.guard_hooks(frame, 'remove')
        else:
            k.guard_hooks(frame, 'upgrade' if sub == 7 else 'enchant')
        previews = [i for i,c in enumerate(frame.tables[1]) if c[0] == 9 and c[22] == index]
        if len(previews) != 1:
            raise Unsupported('没有唯一的确定性预览；随机转化不估算')
        p.remove_card(index)
        if sub==8:add_item(p,1,previews[0],k)
        else:p.add_card(previews[0])
    elif sub in (2,12):
        add_item(p,1,index,k)
    elif sub==11 and ('CLONE' in str(meta.get('selection_source','')).upper() or meta.get('selection_source')=='DOLLYS_MIRROR'):
        # Dolly's Mirror and the rest-site clone pass clonedBy=null to Add.
        add_item(p,1,index,k)
    else:
        raise Unsupported('此选牌上下文的获得 / 移除规则未知')
