"""Expand visible parent choices into all known eligible follow-up targets."""
import base64
from dataclasses import dataclass
from frame import Frame,Projection
from choices import project_choice,apply_selected,Unsupported
from events import describe_event,apply_effects
from candidate_reuse import bounded_combinations
from evaluation_control import check_cancelled


@dataclass
class Candidate:
    frame: Frame | None
    note: str
    target: str | None = None
    weight: float = 1.0
    aggregation: str = 'max'
    random_potion_count: int = 0
    random_potion_replace: bool = False
    random_potion_reward_choice: bool = False
    random_potion_result: object = None


def removal_targets(frame,knowledge):
    """CardModel.IsRemovable is !Keywords.Contains(Unremovable).

    OBS KeywordBits encodes game keyword 7 as bit 6, so the public deck
    already contains the complete target list even before a Cook popup.
    """
    child=frame.clone();child.glob[:2]=[3,10];child.glob[27:30]=[1,1,0]
    child.tables[15]=[];labels=[]
    for i,c in enumerate(frame.tables[1]):
        check_cancelled()
        if c[0]!=6 or c[1]!=frame.seat or c[11]&64:continue
        row=c[:];row[0]=7;row[22]=i;row[24]=0
        index=len(child.tables[1]);child.tables[1].append(row)
        for v in frame.variables(1,i):
            rowv=v[:];rowv[1]=index;child.tables[2].append(rowv)
        child.tables[15].append([7,frame.seat,1,index,-1,0,0])
        name=knowledge.name('card',c[4])
        labels.append(knowledge.texts.get('cards',{}).get(name+'.title',name)+('+' if c[5] else ''))
    return child,labels


def candidates_for(frame,index,knowledge,meta=None):
    check_cancelled()
    meta=meta or {}
    action=frame.tables[15][index]
    verb,seat,table,row=action[:4]
    if seat!=frame.seat:raise Unsupported('非本座位选项')
    if table==12 and frame.tables[12][row][4]&1:raise Unsupported('此选项当前不可选择')
    kind=frame.glob[0]
    if kind==4 and verb==11 and table==12 and knowledge.name('enum:RewardType',frame.tables[12][row][3])=='Card':
        source=meta.get('rewards',{}).get(str(index))
        if not source:raise Unsupported('卡牌奖励尚未生成，等待游戏生成本组卡牌后预估')
        from rest_previews import decoded
        child=decoded(frame,source);labels=source.get('labels',[])
        if child.glob[0]!=5 or len(labels)!=len(child.tables[15]):raise Unsupported('卡牌奖励预览不匹配')
        picks=[(j,label) for j,label in enumerate(labels)
               if child.tables[15][j][:3]==[12,child.seat,1]]
        if not picks:raise Unsupported('卡牌奖励预览中没有可选择的卡牌')
        for j,label in picks:
            check_cancelled()
            try:
                projected,note=project_choice(child,j,knowledge)
                yield Candidate(projected,'仅比较本组卡牌，取最高胜率，不计跳过或其他替代奖励；'+note,label)
            except (ValueError,IndexError,KeyError) as exc:yield Candidate(None,str(exc),label)
        return
    branch=None; effects=[]
    if table==12 and verb==11:
        option=frame.tables[12][row]
        rest_name=knowledge.name('rest_option',option[3]) if kind==8 else ''
        if rest_name in ('HATCH','EVOLVE'):
            from rest_previews import pet_projection
            projected,note=pet_projection(frame,rest_name,knowledge,meta)
            yield Candidate(projected,note);return
        if rest_name=='DIG':
            from rest_previews import dig_candidates
            yield from dig_candidates(frame,knowledge,meta);return
        if rest_name=='HEAL':
            from effects import owned
            projected,note=project_choice(frame,index,knowledge,meta)
            count=2 if any(name=='TINY_MAILBOX' for _,name in owned(Projection(frame),knowledge)) else 0
            yield Candidate(projected,note,random_potion_count=count,random_potion_replace=True,random_potion_reward_choice=True);return
        if kind==8 and knowledge.name('rest_option',option[3])=='SMITH':
            branch='upgrade'
        elif kind==8 and knowledge.name('rest_option',option[3])=='COOK':
            values=knowledge.printed_vars(frame,row)
            branch=('remove',values.get('Cards',2))
            effects=[('max_hp',values.get('MaxHp',5))]
        elif kind==7 and knowledge.name('shop_section',option[3])=='CARD_REMOVAL':
            branch='remove'
            effects=[('shop_gold',-option[5])]
            if option[5]<0: raise Unsupported('删牌价格未知')
        elif kind==7 and option[7]==6:
            from relics import relic_effects
            effects,branch=relic_effects(frame,option[8],knowledge)
            if option[5]<0: raise Unsupported('商品价格未知')
            effects=[('shop_gold',-option[5])]+effects
            if branch is None:
                p=Projection(frame);apply_effects(p,effects,knowledge)
                yield Candidate(p.build(),'含商品价格与遗物获得效果；随后离店')
                return
        elif kind==6:
            effects,branch=describe_event(frame,row,knowledge)
            if branch is None:
                p=Projection(frame)
                apply_effects(p,effects,knowledge)
                yield Candidate(p.build(),'公开事件效果；随后离开页面')
                return
    if branch is None:
        projected,note=project_choice(frame,index,knowledge,meta)
        yield Candidate(projected,note)
        return
    branch,count=branch if isinstance(branch,tuple) else (branch,1)
    source=meta.get('followups',{}).get(branch)
    if not source and branch=='remove':
        child,labels=removal_targets(frame,knowledge)
        source={}
    elif not source:
        raise Unsupported('未取得后续目标预览，请等待刷新或进入选牌界面')
    else:
        child=Frame(base64.b64decode(source['frame'],validate=True))
        labels=source['labels']
    if child.header[3:7]!=frame.header[3:7] or child.seat!=seat or child.glob[11]!=frame.glob[11]:
        raise Unsupported('后续目标预览已过期')
    if source.get('empty') and branch.startswith('enchant:'):
        if labels:raise Unsupported('空附魔预览包含了目标标签')
        p=Projection(frame.clone());apply_effects(p,effects,knowledge)
        yield Candidate(p.build(),'公开预览确认没有可附魔的牌；保留该选项其他效果与代价')
        return
    if len(labels)!=len(child.tables[15]): raise Unsupported('后续选项数量不匹配')
    targets=[i for i,a in enumerate(child.tables[15]) if a[0]==7 and a[2]==1]
    available={i:max(1,child.tables[1][child.tables[15][i][3]][3]) for i in targets}
    count=sum(available.values()) if count==-1 else min(count,sum(available.values()))
    if not targets or count<1: raise Unsupported('没有可选择的后续目标')
    # These are player-chosen targets. A prefix of the combinations can miss
    # the optimum, so enumerate every valid scheme; the worker owns the time
    # budget and cancellation and marks an interrupted comparison as partial.
    for combo in bounded_combinations(available,count):
        check_cancelled()
        target=' + '.join(labels[i] for i in combo)
        try:
            p=Projection(child)
            for i in combo:
                check_cancelled()
                apply_selected(p,child.tables[15][i][3],child.glob[1],knowledge,source.get('meta') or {})
            projected=p.build()
            p=Projection(projected)
            apply_effects(p,effects,knowledge,frame)
            note='比较已知后续目标组合，取最高预测胜率；包含公开的获得效果和代价'
            yield Candidate(p.build(),note,target)
        except (ValueError,IndexError,KeyError) as exc:
            yield Candidate(None,str(exc),target)
