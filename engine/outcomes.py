"""Choice maxima and chance expectations, without advancing any game RNG.

Small distributions are enumerated. Large joint distributions use reproducible
local Monte Carlo samples drawn with the public probabilities. Missing outcomes
are explicitly partial, never assigned zero probability or a zero win rate.
"""
import hashlib
import itertools
import math
import random
import time
from collections import Counter
from dataclasses import dataclass,replace
from choices import Unsupported
from frame import Projection
from events import apply_effects,option_items
from public_items import PublicItems,sampling_count
from outcome_rules import NEW_RELICS,relic_steps,event_steps,reward,select,gift
from candidate_reuse import bounded_combinations
from evaluation_control import check_cancelled
from potion_portfolio import cleared_potions,portfolio_candidates,optimize_potions,potion_key


@dataclass
class Result:
    p:float
    coverage:float=1.
    partial:bool=False
    sampled:bool=False
    target:str=''
    note:str=''
    average:bool=False
    random_potion_rule:bool=False
    potion_before_p:float|None=None
    potion_clear_p:float|None=None
    additive_transform:bool=False


def portfolio_fields(result,baseline=None):
    if result.potion_before_p is None:return {}
    out=dict(discard_delta_pp=100*(result.potion_clear_p-result.potion_before_p),
             gain_delta_pp=100*(result.p-result.potion_clear_p),
             potion_delta_pp=100*(result.p-result.potion_before_p))
    if baseline is not None:out['cost_delta_pp']=100*(result.potion_before_p-baseline)
    return out


def gain_potion(state,source,index,k,evaluate,deadline):
    """Compatibility adapter returning the optimal bar and cleared midpoint."""
    result=optimize_potions(state,[(source,index)],k,evaluate,deadline)
    if result.partial:raise Unsupported('尚未完成所有药水组合的比较')
    kept={(r[2],potion_key(result.frame,i)) for i,r in enumerate(result.frame.tables[7]) if r[:2]==[state.seat,1]}
    discarded=next((i for i,r in enumerate(state.tables[7]) if r[:2]==[state.seat,1] and (r[2],potion_key(state,i)) not in kept),None)
    return result.frame,result.cleared,discarded


def assess_full_potion(frame,index,k,evaluate,deadline,baseline,meta=None):
    a=frame.tables[15][index];verb,seat,table,row=a[:4]
    if frame.glob[0] not in (4,7,9) or verb!=11 or table!=12 or seat!=frame.seat:return None
    option=frame.tables[12][row]
    if option[7]!=7:return None
    if option[4]&1 and index not in (meta or {}).get('potion_replacements',[]):return None
    if not 0<=option[8]<len(frame.tables[7]):raise Unsupported('缺少具体药水信息')
    p=Projection(frame.clone())
    if frame.glob[0]==7:
        from effects import gold
        if option[5]<0:raise Unsupported('商品价格未知')
        gold(p,-option[5],k,shop=True)
    paid=p.build();result=optimize_potions(paid,[(frame,option[8])],k,evaluate,deadline)
    return dict(pwin=result.p,note='先计算清空药水栏，再从原有与新药水中选择容量允许的最优完整组合',
                partial=result.partial,candidates=result.candidates,potions_taken=result.taken,
                potion_replacements=result.replaced,**result.fields(baseline))


class OutcomeEvaluator:
    def __init__(self,bank,evaluate,deadline,samples=None):
        self.bank=bank;self.k=bank.k;self.evaluate=evaluate;self.deadline=deadline
        self.samples=sampling_count(getattr(bank,'sample_count',16) if samples is None else samples)
        self.leaves=0;self.errors=[];self._transform_gains={}

    def checkpoint(self,deadline=None):
        check_cancelled()
        if time.monotonic()>min(self.deadline,self.deadline if deadline is None else deadline):
            raise Unsupported('计算超时，部分结果尚未完成')

    def leaf(self,state,deadline,potion_state):
        check_cancelled()
        if time.monotonic()>min(self.deadline,deadline):raise Unsupported('计算超时，部分结果尚未完成')
        value=self.evaluate(state.encode());self.leaves+=1
        check_cancelled()
        if not math.isfinite(value) or not 0<=value<=1:raise Unsupported('模型胜率无效')
        return Result(value,random_potion_rule=potion_state[2])

    def combine(self,mode,branches,state,rest,seed,sampling,deadline,sampled=False,potion_state=(0,0.,False)):
        check_cancelled()
        # Player target choices are streamed, so large exact searches can keep
        # completed results when the deadline arrives instead of spending the
        # entire budget materializing combinations (or silently capping them).
        if mode!='max':branches=list(branches)
        branch_count=len(branches) if hasattr(branches,'__len__') else None
        iterator=iter(branches)
        scores=[];failed=[]
        i=0
        while True:
            check_cancelled()
            try:steps,weight,label=next(iterator)
            except StopIteration:break
            except (ValueError,IndexError,KeyError) as exc:failed.append(str(exc));break
            now=time.monotonic()
            if now>min(deadline,self.deadline):failed.append('计算超时');break
            # Deep reward/choice trees otherwise divide the same budget until
            # every deadline expires before any leaf reaches the model. Finish
            # one full outcome within the option's original deadline first;
            # then resume fair slicing. Unfinished branches remain partial.
            share=min(deadline,self.deadline) if self.leaves==0 or branch_count is None else now+(min(deadline,self.deadline)-now)/(branch_count-i)
            try:
                result=self.run(state,steps+rest,seed+i*104729 if mode=='mean' else seed,sampling or sampled,share,potion_state=potion_state)
                scores.append((result,weight,label))
            except (ValueError,IndexError,KeyError) as exc:failed.append(str(exc))
            i+=1
        if not scores:raise Unsupported(failed[0] if failed else '没有可评估的结果')
        if failed:self.errors.extend(failed[:1])
        if mode=='max':
            best,_,label=max(scores,key=lambda v:v[0].p)
            return Result(best.p,best.coverage,bool(failed) or any(r.partial for r,_,_ in scores),best.sampled,
                          label or best.target,best.note,best.average,best.random_potion_rule,best.potion_before_p,best.potion_clear_p,best.additive_transform)
        mass=math.fsum(w*r.coverage for r,w,_ in scores)
        if not 0<mass<=1+1e-7:raise Unsupported('平均估计的概率总量无效')
        value=math.fsum(r.p*w*r.coverage for r,w,_ in scores)/mass
        has_portfolio=any(r.potion_before_p is not None for r,_,_ in scores)
        before=math.fsum(w*r.coverage*(r.p if r.potion_before_p is None else r.potion_before_p) for r,w,_ in scores)/mass if has_portfolio else None
        clear=math.fsum(w*r.coverage*(r.p if r.potion_clear_p is None else r.potion_clear_p) for r,w,_ in scores)/mass if has_portfolio else None
        return Result(value,min(1,mass),bool(failed) or mass<1-1e-7 or any(r.partial for r,_,_ in scores),
                      sampled or any(r.sampled for r,_,_ in scores),note='公开候选池概率加权平均',average=True,
                      random_potion_rule=any(r.random_potion_rule for r,_,_ in scores),potion_before_p=before,potion_clear_p=clear,
                      additive_transform=any(r.additive_transform for r,_,_ in scores))

    def random_potions(self,state,rule,rest,seed,sampling,deadline,potion_state):
        count=rule['count'];bank=self.bank
        if type(count) is not int or not 0<=count<=99:raise Unsupported('随机药水数量无效')
        if state.glob[2]!=1:raise Unsupported('按设定不评估联机药水奖励')
        marker=(0,0.,True)
        if count==0 or state.tables[0][state.seat][9]==0:return self.run(state,rest,seed,sampling,deadline,potion_state=marker)
        names=bank.pool(7,rule.get('pool'),rule.get('rarity'))
        allowed={n:bank.can_procure_potion(n) for n in names}
        if any(r[:2]==[state.seat,1] and self.k.name('relic',r[3])=='SOZU' and not r[6]&5 for r in state.tables[6]):
            allowed={n:False for n in names}
        if not any(allowed.values()):return self.portfolio(state,[],rest,seed,sampling,deadline,marker)
        replace=rule.get('replace',False);optional=rule.get('reward_choice',False)
        space=len(names)**count if replace else math.prod(max(1,len(names)-i) for i in range(count))
        sampled=count>1 and (sampling or space>128)
        outcomes={};rng=random.Random(seed)
        def save(chosen,weight):
            # Preserve generated order: potion slots are encoded model inputs.
            key=tuple(chosen)
            outcomes[key]=outcomes.get(key,0)+weight
        def distribution(pool):return bank.potion_distribution(pool,rule.get('uniform',False),rule.get('rarity')) if pool else [(None,1.)]
        if sampled:
            number=1 if sampling else self.samples
            for _ in range(number):
                self.checkpoint(deadline);pool=names[:];chosen=[]
                for _ in range(count):
                    dist=distribution(pool);name=rng.choices([n for n,w in dist],weights=[w for n,w in dist],k=1)[0]
                    chosen.append(name)
                    if name is None:break
                    if not replace:pool.remove(name)
                save(chosen,1/number)
        else:
            def expand(pool,chosen,weight):
                self.checkpoint(deadline)
                if len(chosen)==count or chosen and chosen[-1] is None:save(chosen,weight);return
                for name,chance in distribution(pool):
                    if chance<=0:continue
                    expand(pool if replace or name is None else [n for n in pool if n!=name],chosen+[name],weight*chance)
            expand(names,[],1.)
        branches=[]
        for chosen,weight in outcomes.items():
            if None in chosen:
                actions=[('unsupported','随机药水抽中了没有剩余候选的稀有度')]
            else:
                actions=[('potion_offer',dict(names=chosen,allowed=allowed,optional=optional,slot_start=rule.get('slot_start')))]
            branches.append((actions,weight,''))
        result=self.combine('mean',branches,state,rest,seed,sampling,deadline,sampled,marker)
        result.random_potion_rule=True
        return result

    def draw(self,names,weights,count,rng,replace=False,table=None,uniform=False,rarity=None):
        names=list(names);weights=list(weights);chosen=[]
        for _ in range(min(count,len(names)) if not replace else count):
            check_cancelled()
            if table is not None:weights=self.bank.weights(table,names,uniform,rarity)
            index=rng.choices(range(len(names)),weights=weights,k=1)[0];chosen.append(names[index])
            if not replace:names.pop(index);weights.pop(index)
        return chosen

    def portfolio(self,state,offers,rest,seed,sampling,deadline,potion_state):
        self.checkpoint(deadline)
        before=self.evaluate(state.encode());clear=self.evaluate(cleared_potions(state).encode())
        if any(not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1 for v in (before,clear)):
            raise Unsupported('模型胜率无效')
        best=None;failed=[]
        try:
            for candidate,_,_ in portfolio_candidates(state,offers,self.k,min(deadline,self.deadline)):
                try:
                    value=self.run(candidate,rest,seed,sampling,deadline,potion_state=potion_state)
                    if best is None or value.p>best.p:best=value
                except (ValueError,KeyError,IndexError) as exc:failed.append(str(exc))
        except (ValueError,KeyError,IndexError) as exc:failed.append(str(exc))
        if best is None:raise Unsupported(failed[0] if failed else '没有可评估的药水组合')
        best.partial|=bool(failed)
        if failed:self.errors.extend(failed[:1])
        best.potion_before_p=before;best.potion_clear_p=clear
        return best

    def run(self,state,steps,seed=0,sampling=False,deadline=None,depth=0,potion_state=(0,0.,False)):
        check_cancelled()
        deadline=self.deadline if deadline is None else deadline
        if depth>20:raise Unsupported('后续效果连锁过深')
        if not steps:return self.leaf(state,deadline,potion_state)
        if time.monotonic()>min(deadline,self.deadline):raise Unsupported('计算超时，部分结果尚未完成')
        step,*rest=steps;kind=step[0];bank=self.bank;rng=random.Random(seed)
        if kind=='fixed':
            p=Projection(state.clone());apply_effects(p,step[1],self.k)
            return self.run(p.build(),rest,seed,sampling,deadline,depth+1,potion_state)
        if kind=='inventory':
            return self.run(bank.add(state,6,step[1],inventory=True,wax=step[2]),rest,seed,sampling,deadline,depth+1,potion_state)
        if kind=='remove_relic':
            p=Projection(state.clone());matches=[i for i in p.relics if p.source.tables[6][i][0]==state.seat and self.k.name('relic',p.source.tables[6][i][3])==step[1]]
            if len(matches)!=1:raise Unsupported('不能唯一对应事件支付的遗物')
            p.relics.remove(matches[0])
            return self.run(p.build(),rest,seed,sampling,deadline,depth+1,potion_state)
        if kind=='replace_relic':
            p=Projection(state.clone());matches=[i for i in p.relics if p.source.tables[6][i][0]==state.seat and self.k.name('relic',p.source.tables[6][i][3])==step[1]['old']]
            if len(matches)!=1:raise Unsupported('不能唯一对应待替换的初始遗物')
            position=p.relics.index(matches[0]);p.relics.remove(matches[0])
            new=bank.add(p.build(),6,step[1]['new'],inventory=True);p=Projection(new)
            item=next(i for i in p.relics if self.k.name('relic',p.source.tables[6][i][3])==step[1]['new'])
            p.relics.remove(item);p.relics.insert(position,item)
            # Positions must reflect the replacement slot, not an appended offer.
            for n,i in enumerate(p.relics):
                if p.source.tables[6][i][0]==state.seat:p.source.tables[6][i][2]=n
            return self.run(p.build(),rest,seed,sampling,deadline,depth+1,potion_state)
        if kind=='gift':
            _,table,name,count,upgraded=step
            if table==7:
                offers=[bank.get(7,name)]*count
                while rest and rest[0][0]=='gift' and rest[0][1]==7:
                    following,*rest=rest;offers.extend([bank.get(7,following[2])]*following[3])
                return self.portfolio(state,offers,rest,seed,sampling,deadline,potion_state)
            for _ in range(count):
                check_cancelled()
                state=bank.add(state,table,name,upgraded)
            result=self.run(state,rest,seed,sampling,deadline,depth+1,potion_state)
            return result
        if kind=='potion_offer':
            info=step[1]
            offers=[bank.get(7,n) for n in info['names'] if info['allowed'][n]]
            return self.portfolio(state,offers,rest,seed,sampling,deadline,potion_state)
        if kind=='potion_grant':
            from choices import add_item
            names,grants=step[1]
            for name,slot in grants if grants is not None else ((n,None) for n in names):
                self.checkpoint(deadline)
                held=[r[2] for r in state.tables[7] if r[:2]==[state.seat,1]]
                if len(held)>=state.tables[0][state.seat][9]:break
                if slot is not None and (slot in held or not 0<=slot<state.tables[0][state.seat][9]):raise Unsupported('随机药水指定栏位不可用')
                source,index=bank.get(7,name);p=Projection(state.clone());item=p.source.import_item(source,7,index)
                add_item(p,7,item,self.k)
                if slot is not None:p.source.tables[7][item][1:3]=[1,slot]
                state=p.build()
            return self.run(state,rest,seed,sampling,deadline,depth+1,potion_state)
        if kind=='duplicate_deck':
            from choices import add_item
            targets=bank.targets(state,'duplicate')
            if sum(t[3] for t in targets)!=sum(c[3] for c in state.tables[1] if c[0]==6 and c[1]==state.seat):
                raise Unsupported('复制预览未覆盖当前全部牌组')
            p=Projection(state.clone())
            # Snapshot the original deck. Newly acquired copies and acquisition
            # hook copies are not themselves duplicated a second time.
            for source,index,preview,count in targets:
                check_cancelled()
                if preview is None:raise Unsupported('缺少复制后的卡牌预览')
                item=p.source.import_item(source,1,preview)
                for _ in range(count):
                    check_cancelled();add_item(p,1,item,self.k)
            return self.run(p.build(),rest,seed,sampling,deadline,depth+1,potion_state)
        if kind=='apply_targets':
            for target,operation,replacement,upgraded in step[1]:
                check_cancelled();state=bank.change(state,target,operation,replacement,upgraded)
            return self.run(state,rest,seed,sampling,deadline,depth+1,potion_state)
        if kind=='selected_transform':
            targets=step[1];space=math.prod(len(pool) for _,pool in targets)
            if not space:raise Unsupported('转化候选池为空')
            # The requested estimate adds two independent deltas against the
            # same current deck: remove the selected cards, and gain replacement
            # cards. Do not run acquisition on the removal projection.
            removed=state;original_pools=[]
            for target,_ in targets:
                info=bank.info(1,self.k.name('card',target[0].tables[1][target[1]][4]))
                if info.get('type')=='Curse':
                    raise Unsupported('普通随机变牌不计入诅咒牌')
                if not info.get('pool'):raise Unsupported('原牌所属牌池未知')
                original_pools.append(info['pool'])
                removed=bank.change(removed,target,'remove')
            upgraded=bool(step[2]) if len(step)>2 else False
            sampled=space>128
            number=1 if sampling else self.samples
            before=self.leaf(state,deadline,potion_state).p
            removal=self.leaf(removed,deadline,potion_state).p
            # Same output pools use the same draws across target schemes. The
            # cache includes followups, so no downstream cost or effect is lost.
            pools=tuple(tuple(pool) for _,pool in targets)
            cache_key=(state.encode(),pools,tuple(original_pools),upgraded,repr(rest),sampling,potion_state)
            if cache_key in self._transform_gains:
                result=replace(self._transform_gains[cache_key])
                result.p+=removal-before
                result.additive_transform=True
                return result
            draw_seed=int.from_bytes(hashlib.sha256(state.encode()+repr((pools,upgraded)).encode()).digest()[:8],'little')
            rng=random.Random(draw_seed)
            combos=([rng.choice(pool) for _,pool in targets] for _ in range(number)) if sampled else itertools.product(*(pool for _,pool in targets))
            branches=[]
            for combo in combos:
                check_cancelled()
                try:
                    for name,original_pool in zip(combo,original_pools):
                        info=bank.info(1,name)
                        if info.get('pool')!=original_pool or info.get('type')=='Curse':
                            raise Unsupported('随机变牌候选不属于原牌的非诅咒牌池：'+name)
                    actions=[('gift',1,name,1,upgraded) for name in combo]
                except (ValueError,IndexError,KeyError) as exc:actions=[('unsupported',str(exc))]
                branches.append((actions,1/(number if sampled else space),''))
            result=self.combine('mean',branches,state,rest,draw_seed,sampling,deadline,sampled,potion_state)
            result.note='移除指定牌与随机获得对应牌分别对比当前牌组，两项胜率变化相加'
            if not result.partial:self._transform_gains[cache_key]=replace(result)
            result.p+=removal-before
            result.additive_transform=True
            return result
        if kind=='mark_map':
            changed=state.clone()
            for index in step[1]:changed.tables[10][index][5]|=1
            return self.run(changed,rest,seed,sampling,deadline,depth+1,potion_state)
        if kind=='fur_coat':
            branches,sampled=bank.fur_coat_branches(state,step[1],rng,1 if sampling else self.samples)
            return self.combine('mean',branches,state,rest,seed,sampling,deadline,sampled,potion_state)
        if kind=='select':
            rule=step[1];key=rule['key'];targets=bank.targets(state,key)
            if rule.get('card_type'):targets=[t for t in targets if bank.info(1,self.k.name('card',t[0].tables[1][t[1]][4])).get('type')==rule['card_type']]
            amounts={i:t[3] for i,t in enumerate(targets)};total=sum(amounts.values())
            count=total if rule['count']==-1 else min(total,rule['count'])
            minimum=count if rule['minimum']<0 else min(count,rule['minimum'])
            operation='remove' if key in ('remove','AMALGAMATOR_STRIKES','AMALGAMATOR_DEFENDS') else 'upgrade' if key in ('upgrade','NEOWS_TALISMAN') else 'transform' if key in ('CLAWS','ARCHAIC_TOOTH') else 'downgrade' if key=='downgrade' else 'clone' if key=='clone' else 'enchant'
            if not count:return self.run(state,rest,seed,sampling,deadline,depth+1,potion_state)
            space=math.comb(total,count) if rule['random'] else sum(math.comb(total,n) for n in range(minimum,count+1))
            sampled=rule['random'] and (space>128 or sampling);combos=[]
            if sampled:
                physical=[i for i,n in amounts.items() for _ in range(n)]
                for _ in range(1 if sampling and rule['random'] else self.samples):
                    self.checkpoint(deadline)
                    n=count if rule['random'] else rng.randint(minimum,count)
                    combos.append(tuple(sorted(rng.sample(physical,n))))
            else:
                combos=itertools.chain.from_iterable(bounded_combinations(amounts,n,lambda:self.checkpoint(deadline)) for n in range(minimum,count+1))
            def branches():
                for combo in combos:
                    check_cancelled()
                    weight=(1/len(combos) if sampled else math.prod(math.comb(amounts[i],v) for i,v in Counter(combo).items())/math.comb(total,count)) if rule['random'] else 1
                    changed=[(targets[i],operation,None,False) for i in combo]
                    label=' + '.join(self.k.name('card',targets[i][0].tables[1][targets[i][1]][4]) for i in combo) or '不选牌'
                    yield ([('apply_targets',changed)],weight,label)
            result=self.combine('mean' if rule['random'] else 'max',branches(),state,rest,seed,sampling,deadline,sampled=sampled,potion_state=potion_state)
            return result
        if kind=='random_items':
            rule=step[1];table=rule['table']
            if table==7:
                return self.random_potions(state,rule,rest,seed,sampling,deadline,potion_state)
            names=bank.pool(table,rule['pool'],rule['rarity'],rule['card_type'],rule['cost'])
            if table==6 and rule['pool'] not in ('dolls','forgotten_relics'):
                owned={self.k.name('relic',r[3]) for r in state.tables[6] if r[1]==1 and r[0]==state.seat}
                names=[n for n in names if n not in owned]
            if not names:raise Unsupported('没有剩余的公开候选物品')
            weights=bank.weights(table,names,rule['uniform'],rule['rarity']);count=rule['count']
            sampled=sampling or count!=1 or bool(rest)
            if not sampled and len(names)<=128:outcomes=[([n],w) for n,w in zip(names,weights)]
            else:
                sampled=True;number=1 if sampling else self.samples
                outcomes=[(self.draw(names,weights,count,rng,table=table,uniform=rule['uniform'],rarity=rule['rarity']),1/number) for _ in range(number)]
            branches=[]
            for chosen,weight in outcomes:
                check_cancelled()
                actions=[]
                try:
                    for name in chosen:
                        if table==6:
                            recipe=relic_steps(name,bank)
                            if rule['wax']:recipe=[('inventory',s[1],True) if s[0]=='inventory' else s for s in recipe]
                            actions+=recipe
                        else:actions.append(('gift',table,name,1,False))
                    branches.append((actions,weight,''))
                except (ValueError,IndexError,KeyError) as exc:branches.append(([('unsupported',str(exc))],weight,''))
            return self.combine('mean',branches,state,rest,seed+65537,sampling,deadline,sampled,potion_state)
        if kind=='tinker_time':
            # User-requested proxy for the custom Mad Science card: gaining
            # one ordinary card from the current character/type pool. Public
            # rider text is deliberately not applied as an immediate effect.
            types=(step[1],) if step[1] is not None else ('Attack','Skill','Power')
            scores={};failures=[]
            for position,card_type in enumerate(types):
                try:
                    self.checkpoint(deadline)
                    names=bank.pool(1,card_type=card_type)
                    weights=bank.weights(1,names)
                    sampled=len(names)>128
                    draw_seed=int.from_bytes(hashlib.sha256(state.encode()+card_type.encode()).digest()[:8],'little')
                    if sampled:
                        choices=random.Random(draw_seed).choices(names,weights=weights,k=self.samples)
                        distribution=[(name,1/self.samples) for name in choices]
                    else:distribution=zip(names,weights)
                    now=time.monotonic();share=now+(min(deadline,self.deadline)-now)/(len(types)-position)
                    branches=[([gift(name)],weight,'') for name,weight in distribution]
                    scores[card_type]=self.combine('mean',branches,state,rest,draw_seed,False,share,sampled,potion_state)
                except (ValueError,IndexError,KeyError) as exc:
                    failures.append(str(exc))
            note='按用户规则，以对应类型的当前角色牌池获得一张牌计算；未把定制卡牌的战斗词条当作即时局外效果'
            if len(types)==1:
                if not scores:raise Unsupported(failures[0] if failures else '没有可评估的打造牌池')
                result=scores[types[0]];result.note=note
                return result
            pairs=list(itertools.combinations(types,2));results=[]
            for first,second in pairs:
                if first not in scores or second not in scores:continue
                a,b=scores[first],scores[second]
                best=a if a.p>=b.p else b
                # Incomplete evaluation of the losing type also means the
                # pair's optimum is not yet established.
                results.append((best,min(a.coverage,b.coverage),a.partial or b.partial))
            mass=math.fsum(coverage/len(pairs) for _,coverage,_ in results)
            if mass<=0:raise Unsupported(failures[0] if failures else '打造类型组合尚未完成')
            value=math.fsum(result.p*coverage/len(pairs) for result,coverage,_ in results)/mass
            if failures:self.errors.extend(failures[:1])
            return Result(value,coverage=mass,partial=bool(failures) or mass<1-1e-8 or any(partial for _,_,partial in results),
                sampled=any(r.sampled for r in scores.values()),average=True,
                note=note+'；三种等概率类型对子内先比较类型期望，取较高值后加权')
        if kind=='sea_glass':
            rule=step[1];branches=[];number=1 if sampling else self.samples
            for _ in range(number):
                check_cancelled()
                chosen=[]
                for rarity in ('Common','Uncommon','Rare'):
                    names=bank.pool(1,rule['pool'],rarity);chosen+=rng.sample(names,min(rule['count'],len(names)))
                # Exhaustive subset search is 2^15; include skip/all/singletons
                # plus independently sampled subsets and explicitly mark partial.
                combos=[(),tuple(chosen)]+[(n,) for n in chosen]
                combos+=[tuple(n for n in chosen if rng.random()<.5) for _ in range(number)]
                inner=[([gift(n) for n in combo],1,' + '.join(combo) or '跳过') for combo in dict.fromkeys(combos)]
                branches.append(([('choices',inner)],1/number,''))
            result=self.combine('mean',branches,state,rest,seed,sampling,deadline,True,potion_state)
            result.partial=True;result.note+='；任选牌子集只比较部分组合';return result
        if kind=='relic_reward':
            rule=step[1];names=bank.pool(6,rule['pool']);count=min(rule['offered'],len(names))
            offers=list(itertools.combinations(names,count));branches=[]
            for offer in offers:
                check_cancelled()
                inner=[(relic_steps(name,bank),1,name) for name in offer]
                branches.append(([('choices',inner)],1/len(offers),''))
            return self.combine('mean',branches,state,rest,seed,sampling,deadline,potion_state=potion_state)
        if kind in ('reward','other_reward','bundles'):
            if kind in ('reward','other_reward'):
                # These templates describe ordinary candidate cards. Reward
                # generation modifiers need their own real enchanted variants
                # (and Wing Charm's extra random choice), not naked-card scores.
                from effects import owned
                modifiers=[name for _,name in owned(Projection(state),self.k)
                           if name in ('GLITTER','WING_CHARM','SILKEN_TRESS')]
                if modifiers:raise Unsupported('随机卡牌奖励的附魔生成效果尚未取得完整预览：'+', '.join(modifiers)+'；奖励揭示后按实际附魔牌评估')
            number=1 if sampling else self.samples;branches=[]
            for _ in range(number):
                check_cancelled()
                if kind=='bundles':
                    pool=bank.data.get('character_pool');common=bank.pool(1,pool,'Common');uncommon=bank.pool(1,pool,'Uncommon')
                    bundles=[];used=set()
                    for _ in range(2):
                        if pool=='DEFECT_CARD_POOL' and rng.random()<.01:chosen=['CLAW']*3
                        else:chosen=rng.sample([n for n in common if n not in used],2)+[rng.choice([n for n in uncommon if n not in used])]
                        bundles.append(chosen);used.update(chosen)
                    inner=[([gift(n) for n in bundle],1,' + '.join(bundle)) for bundle in bundles]
                else:
                    if kind=='other_reward':
                        pools=bank.data.get('other_character_pools',[])
                        if not pools:raise Unsupported('没有已解锁的其他角色卡池')
                        chosen=[]
                        for pool in rng.sample(pools,min(3,len(pools))):
                            names=bank.pool(1,pool);chosen+=self.draw(names,bank.weights(1,names),1,rng)
                        picked=1
                    else:
                        rule=step[1];names=bank.pool(1,rule['pool'],rule['rarity'],card_type=rule.get('card_type'));weights=bank.weights(1,names,uniform=rule.get('uniform',False),rarity=rule['rarity'])
                        chosen=self.draw(names,weights,rule['offered'],rng,table=1,uniform=rule.get('uniform',False),rarity=rule['rarity']);picked=min(rule['picked'],len(chosen))
                    upgraded={n:True for n in chosen} if kind=='reward' and rule.get('upgraded') else {}
                    if kind=='reward' and rule.get('roll_upgrade'):
                        for name in chosen:
                            # CardFactory.RollForUpgrade: no base rare upgrade;
                            # other rarities scale by act and ascension 7.
                            odds=0 if bank.info(1,name).get('rarity')=='Rare' else state.glob[8]*(.125 if state.glob[6]>=7 else .25)
                            upgraded[name]=rng.random()<min(1,odds)
                    inner=[([('gift',1,n,1,upgraded.get(n,False)) for n in combo],1,' + '.join(combo)) for combo in itertools.combinations(chosen,picked)]
                    if kind!='reward' or rule.get('can_skip',True):inner.append(([],1,'跳过'))
                branches.append(([('choices',inner)],1/number,''))
            return self.combine('mean',branches,state,rest,seed+8191,sampling,deadline,True,potion_state)
        if kind=='choices':return self.combine('max',step[1],state,rest,seed,sampling,deadline,potion_state=potion_state)
        if kind=='transform':
            rule=step[1];group=rule['group'];targets=bank.targets(state,'LEAFY_POULTICE' if group=='LEAFY_POULTICE' else 'transform')
            targets=[t for t in targets if bank.info(1,self.k.name('card',t[0].tables[1][t[1]][4])).get('type')!='Curse']
            if group and group!='LEAFY_POULTICE':
                def match(t):
                    info=bank.info(1,self.k.name('card',t[0].tables[1][t[1]][4]));tags=info.get('tags',[])
                    return info.get('rarity')=='Basic' and (bool(set(tags)&{'Strike','Defend'}) if group=='basic' else group.capitalize() in tags)
                targets=[t for t in targets if match(t)]
            count=sum(t[3] for t in targets) if rule['count']==-1 else min(rule['count'],sum(t[3] for t in targets))
            if count==0:return self.run(state,rest,seed,sampling,deadline,depth+1,potion_state)
            def choices():
                for combo in bounded_combinations({i:t[3] for i,t in enumerate(targets)},count,lambda:self.checkpoint(deadline)):
                    chosen=[]
                    for i in combo:
                        target=targets[i];name=self.k.name('card',target[0].tables[1][target[1]][4]);pool=bank.data.get('transforms',{}).get(name)
                        if not pool:
                            yield ([('unsupported','缺少转化候选池：'+name)],1,name)
                            break
                        chosen.append((target,list(dict.fromkeys(pool))))
                    else:
                        label=' + '.join(self.k.name('card',targets[i][0].tables[1][targets[i][1]][4]) for i in combo)
                        yield ([('selected_transform',chosen,rule['upgraded'])],1,label)
            return self.combine('max',choices(),state,rest,seed,sampling,deadline,potion_state=potion_state)
        if kind=='chance':return self.combine('mean',step[1],state,rest,seed,sampling,deadline,True,potion_state)
        if kind=='unsupported':raise Unsupported(step[1])
        raise Unsupported('未识别的结果类型：'+kind)


def assess_random_potions(state,count,k,meta,evaluate,deadline,bank=None,seed=0,replace=False,reward_choice=False,slot_start=None):
    """Shared weighted path for legacy rest/dig/pickup candidates."""
    from outcome_rules import random_items
    bank=bank or PublicItems(state,meta,k)
    return OutcomeEvaluator(bank,evaluate,deadline).run(state,
        [random_items(7,count,replace=replace,reward_choice=reward_choice,slot_start=slot_start)],seed)


def selected_transform_steps(frame,index,k,meta,bank):
    """A visible random-transform target is an expectation, never a target max.

    Only the producer-confirmed default transformation context uses this path.
    Custom deterministic transformations keep their exact encoded previews.
    """
    a=frame.tables[15][index];verb,seat,table,row=a[:4]
    if frame.glob[:2]!=[3,8] or verb not in (7,8) or seat!=frame.seat or not (meta or {}).get('selection_random_transform'):
        return None
    selected=[i for i,c in enumerate(frame.tables[1]) if c[0]==7 and c[1]==seat for _ in range(max(0,c[24]))]
    if verb==7:
        if table!=1 or frame.tables[1][row][0]!=7:raise Unsupported('没有对应的变牌目标')
        selected.append(row)
    if not selected:return None
    if len(selected)>frame.glob[28]:raise Unsupported('已超过选牌上限')
    if any(n>frame.tables[1][i][3] for i,n in Counter(selected).items()):raise Unsupported('所选数量超过当前目标牌数量')
    targets=[]
    for i in selected:
        previews=[j for j,c in enumerate(frame.tables[1]) if c[0]==9 and c[22]==i]
        if previews:raise Unsupported('变牌上下文与公开随机候选不一致')
        name=k.name('card',frame.tables[1][i][4])
        if bank.info(1,name).get('type')=='Curse':raise Unsupported('普通随机变牌不计入诅咒牌')
        pool=bank.data.get('transforms',{}).get(name)
        if not pool:raise Unsupported('缺少转化候选池：'+name)
        targets.append(((frame,i,None,1),list(dict.fromkeys(pool))))
    return [('selected_transform',targets,bool((meta or {}).get('selection_transform_upgraded')))],len(selected)<frame.glob[27]


def assess_outcome(frame,index,k,meta,evaluate,deadline,public=None):
    a=frame.tables[15][index];verb,seat,table,row=a[:4]
    if frame.glob[:2]==[3,10] and (meta or {}).get('selection_amalgamator'):
        if verb not in (7,8) or seat!=frame.seat:return None
        card=(meta or {}).get('selection_followup_card')
        if card not in ('ULTIMATE_STRIKE','ULTIMATE_DEFEND'):raise Unsupported('未取得融合事件的后续赠牌预览')
        selected=[i for i,c in enumerate(frame.tables[1]) if c[0]==7 and c[1]==seat for _ in range(max(0,c[24]))]
        if verb==7:
            if table!=1 or frame.tables[1][row][0]!=7:raise Unsupported('没有对应的融合目标')
            selected.append(row)
        if not selected:return None
        if frame.glob[27:29]!=[2,2] or len(selected)>2 or any(n>frame.tables[1][i][3] for i,n in Counter(selected).items()):
            raise Unsupported('融合事件的选牌数量与公开目标不一致')
        bank=public or PublicItems(frame,meta,k)
        key='AMALGAMATOR_STRIKES' if card=='ULTIMATE_STRIKE' else 'AMALGAMATOR_DEFENDS'
        tag='Strike' if card=='ULTIMATE_STRIKE' else 'Defend'
        for i in selected:
            info=bank.info(1,k.name('card',frame.tables[1][i][4]))
            if info.get('rarity')!='Basic' or tag not in info.get('tags',[]) or frame.tables[1][i][11]&64:
                raise Unsupported('融合事件选牌与已确认的基础牌过滤条件不一致')
        if sum(t[3] for t in bank.targets(Projection(frame).build(),key))<2:
            raise Unsupported('融合事件缺少完整的两张可移除目标')
        changes=[((frame,i,None,1),'remove',None,False) for i in selected]
        steps=[('apply_targets',changes)]
        if len(selected)<2:steps.append(select(key,2-len(selected)))
        steps.append(gift(card))
        evaluator=OutcomeEvaluator(bank,evaluate,deadline);result=evaluator.run(Projection(frame).build(),steps)
        note='移除选定两张牌后，计入融合事件赠送的终极牌及已支持的拿牌联动'
        if len(selected)<2:note+='；当前目标加上剩余可选目标的最高估计'
        if result.partial:note+='；部分后续目标尚未完成'
        out=dict(pwin=result.p,note=note,partial=result.partial,candidates=evaluator.leaves)
        if result.additive_transform:out['additive_transform']=True
        if result.target:out['best_followup']=result.target
        return out
    if frame.glob[:2]==[3,8] and (meta or {}).get('selection_random_transform'):
        bank=public or PublicItems(frame,meta,k)
        selection=selected_transform_steps(frame,index,k,meta,bank)
        if selection is None:return None
        steps,incomplete=selection
        seed=int.from_bytes(hashlib.sha256(frame.encode()+str(index).encode()).digest()[:8],'little')
        evaluator=OutcomeEvaluator(bank,evaluate,deadline)
        result=evaluator.run(Projection(frame).build(),steps,seed)
        note='移除已选卡牌与当前目标、从各自原牌池随机获得相同数量的牌，分别对比当前牌组后将两项胜率变化相加'
        if result.sampled:note+='；组合较多，使用固定本地抽样'
        if incomplete:note+='；其余待选牌尚未计入'
        if result.partial:note+='；部分随机结果未完成'+('：'+evaluator.errors[0] if evaluator.errors else '')
        return dict(pwin=result.p,note=note,partial=result.partial or incomplete,candidates=evaluator.leaves,
                    aggregation='mean',coverage=result.coverage,sampled=result.sampled,additive_transform=True)
    if verb!=11 or table!=12 or seat!=frame.seat:return None
    option=frame.tables[12][row]
    if option[4]&1:return None
    kind=frame.glob[0];steps=None;bank=None
    if kind==6 and public is not None and option[2] in public.data.get('architect_dialogue_options',[]):
        return dict(pwin=evaluate(Projection(frame).build().encode()),note='结局剧情对话，无新的局外选项效果；保持同一比较基线',partial=False,candidates=1)
    is_relic=option[7]==6 and (kind in (4,7,9) or kind==6 and k.name('event_option_key',option[3])=='RELIC_OPTION')
    if kind==6 and k.name('event',frame.glob[31])=='DOLL_ROOM' and k.name('event_page',frame.glob[32]) in (
            'DOLL_ROOM.pages.TAKE_SOME_TIME.description','DOLL_ROOM.pages.EXAMINE.description'):
        # OptionFromChoice uses the localized relic title as TextKey. Its sole
        # relic hover-tip REFS is the public identity; no description-key guess
        # is needed. The HP cost was paid before this revealed-choice page.
        bank=public or PublicItems(frame,meta,k);items=option_items(frame,row)
        if len(items)!=1 or items[0][0]!=6:raise Unsupported('玩偶选项缺少唯一公开遗物')
        relic=frame.tables[6][items[0][1]];name=k.name('relic',relic[3])
        if relic[:2]!=[frame.seat,2] or name not in bank.pools.get('dolls',[]):
            raise Unsupported('玩偶选项与公开候选池不一致')
        steps=relic_steps(name,bank)
    elif is_relic:
        name=k.name('relic',frame.tables[6][option[8]][3])
        if name not in NEW_RELICS:return None
        bank=public or PublicItems(frame,meta,k);steps=relic_steps(name,bank)
        if kind==7:
            if option[5]<0:raise Unsupported('商品价格未知')
            steps=[('fixed',[('shop_gold',-option[5])])]+steps
    elif kind==6:
        key=k.name('event_option_key',option[3]);text=k.texts.get('events',{}).get(key+'.description','')
        if not __import__('re').search(r'\brandom\b|\bTransform\b',text,__import__('re').I) and not key.startswith(('DOLL_ROOM.pages.INITIAL.','WUPPY_IN_TROUBLE.pages.INITIAL.','TINKER_TIME.','COLORFUL_PHILOSOPHERS.')) and not any(t==7 for t,_ in option_items(frame,row)) and key not in ('REFLECTIONS.pages.INITIAL.options.SHATTER','THE_FUTURE_OF_POTIONS.pages.INITIAL.options.POTION','STONE_OF_ALL_TIME.pages.INITIAL.options.LIFT','AMALGAMATOR.pages.INITIAL.options.COMBINE_STRIKES','AMALGAMATOR.pages.INITIAL.options.COMBINE_DEFENDS','THERMAE_NONUPEIPE.pages.INITIAL.options.DRINK_WATERS'):return None
        bank=public or PublicItems(frame,meta,k);steps=event_steps(frame,row,k,bank)
    if steps is None:return None
    seed=int.from_bytes(hashlib.sha256(frame.encode()+str(index).encode()).digest()[:8],'little')
    evaluator=OutcomeEvaluator(bank,evaluate,deadline)
    result=evaluator.run(Projection(frame).build(),steps,seed)
    note=result.note or '按公开效果计算；可选目标取最高预测值'
    if result.average:note+='；'+bank.data.get('basis','公开候选池')
    if result.sampled:note+='；复杂随机结果按公开概率抽样，非穷举；卡牌奖励采用基础稀有度概率，未模拟隐藏保底计数'
    if result.partial:note+='；部分结果未完成'+('：'+evaluator.errors[0] if evaluator.errors else '')
    if result.random_potion_rule:note+='；随机药水按实际概率计算；原有与新药水联合选择最优栏位组合'
    row={'pwin':result.p,'note':note,'partial':result.partial,'candidates':evaluator.leaves}
    if result.additive_transform:row['additive_transform']=True
    if result.random_potion_rule:row.update(random_potion_rule=True)
    if result.potion_before_p is not None:row.update(portfolio_fields(result,evaluate(Projection(frame).build().encode())))
    if result.potion_before_p is not None:row['note']+='；清空后阶段包含后续效果，两阶段与其他成本合计为总变化'
    if result.average:row.update(aggregation='mean',coverage=result.coverage,sampled=result.sampled)
    if result.target:row['best_followup']=result.target
    return row
