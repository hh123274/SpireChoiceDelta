"""Optional, revealed potion rewards; no hidden rolls or random-potion bonus."""
import math
import time

from choices import Unsupported
from events import option_items
from frame import Projection
from potion_portfolio import optimize_potions


COURIER_KEY='POTION_COURIER.pages.INITIAL.options.GRAB_POTIONS'


def assess_potion_courier(frame,index,k,meta,evaluate,deadline,baseline=None):
    """Optimize the full bar across held and publicly named Foul rewards.

    The cleared inventory is a mathematical midpoint only. The user's fixed
    fill count is min(capacity, all available held and newly offered bottles).
    """
    action=frame.tables[15][index]
    if frame.glob[0]!=6 or action[0]!=11 or action[1]!=frame.seat or action[2]!=12:
        return None
    option_index=action[3]
    if not 0<=option_index<len(frame.tables[12]):raise Unsupported('事件选项引用无效')
    option=frame.tables[12][option_index]
    if k.name('event_option_key',option[3])!=COURIER_KEY:return None
    if frame.glob[2]!=1:raise Unsupported('按设定不评估联机药水奖励')
    if option[4]&1:raise Unsupported('药水信使选项当前不可选择')

    # A known event key is not enough: the concrete current option must expose
    # the potion and its printed count, independently of catalog defaults.
    items=option_items(frame,option_index)
    if len(items)!=1 or items[0][0]!=7:raise Unsupported('药水信使缺少唯一公开药水奖励')
    potion_index=items[0][1];potion=frame.tables[7][potion_index]
    if potion[:2]!=[frame.seat,2] or k.name('potion',potion[3])!='FOUL_POTION':
        raise Unsupported('药水信使奖励与公开药水不一致')
    count=k.printed_vars(frame,option_index).get('FoulPotions')
    if type(count) is not int or not 1<=count<=99:
        raise Unsupported('药水信使缺少有效的公开药水数量')
    info=((meta or {}).get('public') or {}).get('potion_courier')
    if not isinstance(info,dict) or type(info.get('option_index')) is not int or info['option_index']!=option[2] or info.get('potion')!='FOUL_POTION' or type(info.get('count')) is not int or info['count']!=count or type(info.get('can_procure')) is not bool:
        raise Unsupported('尚未取得药水信使的公开获取许可，请刷新局面')

    def score(state):
        value=evaluate(state.encode())
        if not isinstance(value,(int,float)) or not math.isfinite(value) or not 0<=value<=1:
            raise Unsupported('模型胜率无效')
        return value

    state=Projection(frame.clone()).build()
    best=score(state) if baseline is None else baseline
    if not isinstance(best,(int,float)) or not math.isfinite(best) or not 0<=best<=1:
        raise Unsupported('模型胜率无效')
    if not info['can_procure']:
        return dict(pwin=best,note='当前公开效果禁止获得药水；不计入药水奖励收益',
                    partial=False,candidates=1,aggregation='max',potion_reward_count=count,potions_taken=0)

    result=optimize_potions(state,[(frame,potion_index)]*count,k,evaluate,deadline)
    note=f'清空药水栏作为中间状态；将原有药水与公开的 {count} 瓶腐臭药水合并，选择容量允许的最优完整组合'
    if result.partial:note+='；部分组合尚未完成'
    return dict(pwin=result.p,note=note,partial=result.partial,candidates=result.candidates,
                aggregation='max',potion_reward_count=count,potions_taken=result.taken,
                potion_replacements=result.replaced,**result.fields(best))
