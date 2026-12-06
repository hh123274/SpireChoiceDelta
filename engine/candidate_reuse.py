"""Exact bounded multisets and conservative within-snapshot card action keys."""
from evaluation_control import check_cancelled


def bounded_combinations(capacities,count,checkpoint=check_cancelled):
    """The old filtered combinations_with_replacement order, without rejects.

    Largest counts for the earliest key come first, preserving branch order,
    seeded sampling downstream, and deterministic tie-breaking.
    """
    items=list(capacities.items());suffix=[0]*(len(items)+1)
    for i in range(len(items)-1,-1,-1):
        checkpoint()
        if items[i][1]<0:raise ValueError('negative item capacity')
        suffix[i]=suffix[i+1]+items[i][1]
    if count<0 or count>suffix[0]:return
    prefix=[]
    def visit(i,remaining):
        checkpoint()
        if remaining==0:
            yield tuple(prefix);return
        if remaining==suffix[i]:
            yield tuple(prefix)+tuple(key for key,n in items[i:] for _ in range(n));return
        key,amount=items[i]
        for n in range(min(amount,remaining),max(0,remaining-suffix[i+1])-1,-1):
            checkpoint();prefix.extend([key]*n)
            yield from visit(i+1,remaining-n)
            if n:del prefix[-n:]
    yield from visit(0,count)


def card_action_key(frame,index,meta=None):
    """Reuse only equivalent card operations in this exact, immutable snapshot.

    Keep full card properties, count/selection state, linked deck entity,
    concrete transformation preview, variables and both row-bound extension
    tables. Only UI position and relocated reference offsets are normalized.
    Unsupported/dynamic extra references deliberately opt out of row reuse.
    """
    action=frame.tables[15][index];kind,sub=frame.glob[:2]
    if action[2]!=1 or not 0<=action[3]<len(frame.tables[1]):return None
    if not (kind==5 and action[0]==12 or kind==3 and action[0]==7):return None
    # These branches use action-index seeded random trees. Keep their original
    # sampling behavior; exact final payloads can still hit the model cache.
    meta=meta or {}
    if meta.get('selection_random_transform') or meta.get('selection_amalgamator'):return None
    if kind==3 and sub not in (2,7,8,9,10,11,12):return None
    target=action[3]

    def signature(index,link_allowed=True):
        check_cancelled()
        card=frame.tables[1][index];row=card[:]
        row[2]=-1;row[20:22]=[-1,0];row[22]=-1
        # AUX may be an opaque reference; preserving its value is intentionally
        # conservative instead of guessing that different ordinals are equal.
        variables=tuple(tuple(v[2:]) for v in frame.variables(1,index))
        extra=(tuple(tuple(r[2:]) for r in frame.tables.get(20,[]) if r[:2]==[1,index]),
               tuple(tuple(r[1:]) for r in frame.tables.get(24,[]) if r[0]==index))
        link=card[22]
        if link>=0 and link_allowed:
            if link>=len(frame.tables[1]) or frame.tables[1][link][0]!=6:return None
            linked=signature(link,False)
            if linked is None:return None
        elif link>=0 and card[0]!=9:return None
        else:linked=None
        return tuple(row),variables,extra,linked

    own=signature(target)
    if own is None:return None
    previews=[]
    for i,card in enumerate(frame.tables[1]):
        if card[0]==9 and card[22]==target:
            preview=signature(i,False)
            if preview is None:return None
            previews.append(preview)
    return kind,sub,tuple(action[:3]+action[4:]),own,tuple(previews)
