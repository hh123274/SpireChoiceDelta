"""Hypothetical clear-and-refill optimization; never executes gameplay actions."""
from dataclasses import dataclass
import math
import time

from choices import Unsupported,add_item
from frame import Projection
from candidate_reuse import bounded_combinations
from evaluation_control import check_cancelled


def cleared_potions(state):
    p=Projection(state.clone())
    p.potions=[i for i in p.potions if p.source.tables[7][i][0]!=state.seat]
    return p.build()


def acquisition_allowed(state,k):
    return not any(r[:2]==[state.seat,1] and k.name('relic',r[3])=='SOZU' and not r[6]&5 for r in state.tables[6])


def potion_key(source,index):
    row=source.tables[7][index]
    return (tuple(row[3:5]),tuple(tuple(v[2:]) for v in source.variables(7,index)),
            tuple(tuple(r[2:]) for r in source.tables.get(20,[]) if r[:2]==[7,index]))


def portfolio_candidates(state,offers,k,deadline):
    """Choose exactly min(capacity, available bottles), preserving retained slots.

    Adjacent identical new bottles share a counted group; existing bottles are distinct
    because their encoded slots can matter. Retaining never re-obtains a bottle.
    """
    if state.glob[2]!=1:raise Unsupported('按设定不评估联机药水组合')
    slots=state.tables[0][state.seat][9]
    old=[i for i,r in enumerate(state.tables[7]) if r[:2]==[state.seat,1]]
    if type(slots) is not int or slots<0 or len(old)>slots:raise Unsupported('药水栏容量不可用')
    if len({state.tables[7][i][2] for i in old})!=len(old) or any(not 0<=state.tables[7][i][2]<slots for i in old):
        raise Unsupported('现有药水栏位无效')
    groups=[[(state,i,False)] for i in old];previous=None
    if acquisition_allowed(state,k):
        for source,index in offers:
            check_cancelled()
            if source.tables[7][index][0]!=state.seat:raise Unsupported('药水候选座位不匹配')
            key=potion_key(source,index)
            # Merge only adjacent equal draws: A,B,A must still permit B,A
            # to occupy the free slots in its generated order.
            if key!=previous:groups.append([])
            groups[-1].append((source,index,True));previous=key
    count=min(slots,sum(map(len,groups)))
    capacities={i:len(g) for i,g in enumerate(groups)}
    combos=bounded_combinations(capacities,count)
    seen=set()
    # Try retaining the original complete bar first, guaranteeing a meaningful
    # partial result if later comparisons exceed the deadline.
    original=tuple(range(len(old))) if len(old)==count else None
    def ordered():
        if original is not None:yield original
        yield from combos
    for combo in ordered():
        check_cancelled()
        if time.monotonic()>deadline:raise Unsupported('尚未完成所有药水组合的比较')
        if combo in seen:continue
        seen.add(combo)
        picked=[];offsets={}
        for group in combo:
            offset=offsets.get(group,0);picked.append(groups[group][offset]);offsets[group]=offset+1
        kept={i for _,i,is_new in picked if not is_new}
        p=Projection(state.clone())
        p.potions=[i for i in p.potions if p.source.tables[7][i][0]!=state.seat or i in kept]
        taken=0
        for source,index,is_new in picked:
            if not is_new:continue
            item=p.source.import_item(source,7,index)
            add_item(p,7,item,k);taken+=1
        yield p.build(),taken,len(old)-len(kept)


@dataclass
class Portfolio:
    frame:object
    cleared:object
    before:float
    clear:float
    p:float
    candidates:int
    taken:int
    replaced:int
    partial:bool=False

    def fields(self,baseline=None):
        out=dict(discard_delta_pp=100*(self.clear-self.before),gain_delta_pp=100*(self.p-self.clear),
                 potion_delta_pp=100*(self.p-self.before))
        if baseline is not None:out['cost_delta_pp']=100*(self.before-baseline)
        return out


def optimize_potions(state,offers,k,evaluate,deadline):
    def score(frame):
        check_cancelled()
        if time.monotonic()>deadline:raise Unsupported('尚未完成药水组合比较')
        value=evaluate(frame.encode())
        if not isinstance(value,(int,float)) or not math.isfinite(value) or not 0<=value<=1:raise Unsupported('模型胜率无效')
        return value
    before=score(state);cleared=cleared_potions(state);clear=score(cleared)
    best=None;completed=0;partial=False
    try:
        for candidate,taken,replaced in portfolio_candidates(state,offers,k,deadline):
            value=score(candidate);completed+=1
            if best is None or value>best[0]:best=value,candidate,taken,replaced
    except (ValueError,KeyError,IndexError):
        if best is None:raise
        partial=True
    if best is None:raise Unsupported('没有可评估的药水组合')
    value,candidate,taken,replaced=best
    return Portfolio(candidate,cleared,before,clear,value,completed,taken,replaced,partial)
