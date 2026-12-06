"""One private stdin/stdout worker; reuses SpireAdvisor's existing model server.

The worker owns no model and starts no TCP server. Its requests are peek=True,
with the original game/history key, and never send an action to the game.
"""
from __future__ import annotations
import argparse
import base64
import copy
import json
import math
import socket
import struct
import sys
import time
import threading
from pathlib import Path
# SpireAdvisor uses the Windows embeddable runtime with an isolated ._pth.
# Explicitly add our own module directory; do not change that shared runtime.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from frame import Frame, Projection, MAX_BYTES
from choices import Knowledge, project_choice, ENGINE_VERSION
from plans import candidates_for
from evaluation_control import Cancelled,LatestJobs,cancellation_scope,check_cancelled
from candidate_reuse import card_action_key


class Advisor:
    def __init__(self, host, port):
        if host not in ('127.0.0.1', 'localhost', '::1'):
            raise ValueError('only local SpireAdvisor servers are supported')
        self.host, self.port = host, port
        self.sock = None
        self.seq = 0

    def close(self):
        if self.sock:
            self.sock.close()
            self.sock = None

    def exact(self, n):
        b = bytearray()
        while len(b) < n:
            part = self.sock.recv(n-len(b))
            if not part:
                raise ConnectionError('AI 服务连接已关闭')
            b.extend(part)
        return b

    def call(self, header, frame=b''):
        check_cancelled()
        if self.sock is None:
            self.sock = socket.create_connection((self.host, self.port), timeout=3)
            self.sock.settimeout(8)
        j = json.dumps(header, separators=(',', ':')).encode()
        body = struct.pack('<I', len(j)) + j + frame
        if len(body) > MAX_BYTES:
            raise ValueError('request too large')
        self.sock.sendall(struct.pack('<I', len(body)) + body)
        size, = struct.unpack('<I', self.exact(4))
        if not 0 < size <= MAX_BYTES:
            raise ValueError('invalid response size')
        response = json.loads(self.exact(size))
        check_cancelled()
        if not response.get('ok'):
            raise RuntimeError(response.get('error', 'AI 评估失败'))
        return response

    def evaluate(self, raw, game, expected):
        check_cancelled()
        # Fail early on model changes instead of knowingly asking an old
        # character's frame to trigger the original server's auto-switch.
        hello = self.call({'op':'hello'})
        check_cancelled()
        if hello.get('model_file') != expected[0]:
            raise RuntimeError('AI 已切换模型，请等待当前局面刷新')
        self.seq += 1
        r = self.call({'op':'infer', 'id':self.seq, 'game':game, 'peek':True, 'prev_action':-1}, raw)
        check_cancelled()
        if r.get('character_mismatch') or r.get('auto_switch_error'):
            raise RuntimeError('AI 模型与角色不匹配')
        if (r.get('model_file'), r.get('version')) != expected:
            raise RuntimeError('评估过程中模型已切换，请等待刷新')
        p = r.get('pwin')
        if not isinstance(p, (float, int)) or not math.isfinite(p) or not 0 <= p <= 1:
            raise RuntimeError('模型未返回有效胜率')
        return float(p)


def assess(request, advisor, knowledge,cancel_check=None):
    with cancellation_scope(cancel_check):
        return _assess(request,advisor,knowledge)


def _assess(request, advisor, knowledge):
    start = time.monotonic()
    raw = base64.b64decode(request['frame'], validate=True)
    frame = Frame(raw)
    labels = request['labels']
    if len(labels) != len(frame.tables[15]) or len(labels) > 256:
        raise ValueError('选项与局面不匹配')
    expected = (request['model_file'], request['version'])
    # A stable, normalized reference prevents "closing a menu" from counting as
    # the benefit of every option. Never anchor these scores to menu P(win).
    baseline_raw = Projection(frame).build().encode()
    cache={};row_cache={};stats=dict(model_calls=0,cache_hits=0,rows_reused=0)
    def evaluate_cached(payload):
        check_cancelled()
        if payload not in cache:
            stats['model_calls']+=1
            value=advisor.evaluate(payload,request['game'],expected)
            check_cancelled()
            cache[payload]=value
        else:stats['cache_hits']+=1
        return cache[payload]
    baseline=evaluate_cached(baseline_raw)
    public=None
    if (request.get('meta') or {}).get('public'):
        from public_items import PublicItems
        public=PublicItems(frame,request['meta'],knowledge)
    rows = []
    def emit(row,key):
        rows.append(row)
        if key is not None and row.get('pwin') is not None and not row.get('partial'):
            row_cache[key]=copy.deepcopy(row)
    for i, label in enumerate(labels):
        check_cancelled()
        row_key=card_action_key(frame,i,request.get('meta'))
        if row_key is not None and row_key in row_cache:
            row=copy.deepcopy(row_cache[row_key]);row.update(index=i,label=label)
            stats['rows_reused']+=1;rows.append(row);continue
        row = {'index': i, 'label': label, 'pwin': None, 'delta_pp': None}
        if frame.tables[15][i][0]==5 and not show_potion_discards(frame,request.get('meta')):
            row.update(hidden=True,note='当前没有可领取或购买的药水')
            rows.append(row);continue
        try:
            scored=[]; unavailable=[]; aggregation=None
            remaining=max(0,25-(time.monotonic()-start))
            deadline=time.monotonic()+remaining/max(1,len(labels)-i)
            from outcomes import assess_full_potion
            potion=assess_full_potion(frame,i,knowledge,evaluate_cached,deadline,baseline,request.get('meta'))
            if potion is not None:
                row.update(potion);row['delta_pp']=100*(row['pwin']-baseline)
                emit(row,row_key);continue
            from potion_rewards import assess_potion_courier
            potion_rewards=assess_potion_courier(frame,i,knowledge,request.get('meta'),evaluate_cached,deadline,baseline)
            if potion_rewards is not None:
                row.update(potion_rewards);row['delta_pp']=100*(row['pwin']-baseline)
                emit(row,row_key);continue
            if public is not None:
                from outcomes import assess_outcome
                outcome=assess_outcome(frame,i,knowledge,request.get('meta'),evaluate_cached,deadline,public)
                if outcome is not None:
                    row.update(outcome);row['delta_pp']=100*(row['pwin']-baseline)
                    if row.get('additive_transform'):
                        # The requested two independent deltas may exceed a
                        # probability boundary. Keep their sum for comparison,
                        # while never presenting >100% as a model probability.
                        row['additive_score']=row['pwin']
                        row['pwin']=min(1.,max(0.,row['pwin']))
                    emit(row,row_key);continue
            for candidate in candidates_for(frame,i,knowledge,request.get('meta')):
                check_cancelled()
                if aggregation is None:aggregation=candidate.aggregation
                if candidate.aggregation!=aggregation or aggregation not in ('max','mean'):
                    raise ValueError('候选的统计方式不一致')
                if not math.isfinite(candidate.weight) or candidate.weight<0:raise ValueError('候选概率无效')
                if (scored and time.monotonic()>deadline) or time.monotonic()-start>25:
                    unavailable.append('评估超时，部分目标尚未完成');break
                if candidate.frame is None:
                    unavailable.append(candidate.note);continue
                candidate_raw=candidate.frame.encode()
                if not candidate.random_potion_count:
                    old={r[3] for r in frame.tables[6] if r[0]==frame.seat and r[1]==1}
                    for j,r in enumerate(candidate.frame.tables[6]):
                        if r[0]==frame.seat and r[3] not in old and knowledge.name('relic',r[3])=='CAULDRON':
                            from effects import relic_value
                            candidate.random_potion_count=relic_value(Projection(candidate.frame),j,knowledge,'Potions')
                            candidate.random_potion_replace=True;candidate.random_potion_reward_choice=True
                if candidate.random_potion_count:
                    from outcomes import assess_random_potions
                    try:
                        result=assess_random_potions(candidate.frame,candidate.random_potion_count,knowledge,request.get('meta'),evaluate_cached,deadline,public,
                            replace=candidate.random_potion_replace,reward_choice=candidate.random_potion_reward_choice)
                    except (ValueError,IndexError,KeyError) as exc:
                        unavailable.append(str(exc));continue
                    candidate.random_potion_result=result
                    value=result.p
                else:value=evaluate_cached(candidate_raw)
                scored.append((value,candidate))
            if not scored: raise ValueError(unavailable[0] if unavailable else '没有可评估的目标')
            if aggregation=='mean':
                mass=math.fsum(c.weight*(c.random_potion_result.coverage if c.random_potion_result else 1) for _,c in scored)
                if not 0<mass<=1+1e-8:raise ValueError('平均估计的概率总量无效')
                p=math.fsum(p*c.weight*(c.random_potion_result.coverage if c.random_potion_result else 1) for p,c in scored)/mass
                partial=bool(unavailable) or mass<1-1e-8 or any(c.random_potion_result and c.random_potion_result.partial for _,c in scored)
                basis=(request.get('meta') or {}).get('rest',{}).get('DIG',{}).get('pool_basis','公开候选池')
                note='按遗物稀有度和随机效果概率加权平均；'+basis+f'；已计入概率 {mass:.1%}'
                if unavailable:note+='；未计入：'+unavailable[0]
                row.update(pwin=p,delta_pp=100*(p-baseline),note=note,aggregation='mean',
                           coverage=min(1,mass),candidates=len(scored),partial=partial)
                if any(c.random_potion_count for _,c in scored):
                    row.update(random_potion_rule=True,sampled=any(c.random_potion_result and c.random_potion_result.sampled for _,c in scored))
                    before=math.fsum(c.weight*(c.random_potion_result.coverage if c.random_potion_result else 1)*
                        (c.random_potion_result.potion_before_p if c.random_potion_result and c.random_potion_result.potion_before_p is not None else value) for value,c in scored)/mass
                    clear=math.fsum(c.weight*(c.random_potion_result.coverage if c.random_potion_result else 1)*
                        (c.random_potion_result.potion_clear_p if c.random_potion_result and c.random_potion_result.potion_clear_p is not None else value) for value,c in scored)/mass
                    row.update(discard_delta_pp=100*(clear-before),gain_delta_pp=100*(p-clear),cost_delta_pp=100*(before-baseline),potion_delta_pp=100*(p-before))
                    row['note']+='；随机药水按实际公开候选概率计算；原有与新药水联合选择最优栏位组合'
                emit(row,row_key);continue
            p,best=max(scored,key=lambda pair:pair[0])
            note=best.note
            if unavailable: note+='；仅比较已完成的目标：'+unavailable[0]
            row.update(pwin=p,delta_pp=100*(p-baseline),note=note)
            if best.random_potion_count:
                result=best.random_potion_result
                row.update(random_potion_rule=True,partial=bool(unavailable) or result.partial,coverage=result.coverage,
                           sampled=result.sampled,aggregation='mean' if result.average else 'max')
                from outcomes import portfolio_fields
                row.update(portfolio_fields(result,baseline))
                row['note']+='；随机药水按实际公开候选概率计算；原有与新药水联合选择最优栏位组合'
            if best.target is not None:
                row.update(best_followup=best.target,candidates=len(scored),partial=bool(unavailable) or bool(best.random_potion_result and best.random_potion_result.partial))
        except (ValueError, IndexError, KeyError) as exc:
            row['note'] = str(exc)
        emit(row,row_key)
    check_cancelled()
    return {'ok':True, 'serial':request['serial'], 'baseline':baseline,
            'rows':rows, 'model_file':expected[0], 'version':expected[1],
            'elapsed_ms':round((time.monotonic()-start)*1000), 'seats':frame.glob[2],
            **stats,'payload_cache_entries':len(cache),
            'performance':{**stats,'payload_cache_entries':len(cache)}}


def show_potion_discards(frame,meta=None):
    meta=meta or {}
    if frame.glob[2]!=1:return False
    # Live C# metadata also checks actual availability/ShouldProcurePotion.
    if 'show_potion_discards' in meta:return meta['show_potion_discards'] is True
    # Older public snapshots can still identify legal concrete shop/reward
    # offers. Do not infer one from held bottles or unrelated hover tips.
    if frame.glob[0] not in (4,7):return False
    replacements=set(meta.get('potion_replacements',[]))
    for i,a in enumerate(frame.tables[15]):
        if a[0]!=11 or a[1]!=frame.seat or a[2]!=12:continue
        o=frame.tables[12][a[3]]
        if o[7]!=7 or not 0<=o[8]<len(frame.tables[7]):continue
        potion=frame.tables[7][o[8]]
        if potion[0]!=frame.seat or potion[1]!=2 or (o[4]&1 and i not in replacements):continue
        if frame.glob[0]==7 and (o[5]<0 or o[5]>frame.tables[0][frame.seat][8] or not o[4]&8):continue
        return True
    return False


def read_commands(stream,jobs):
    """The only stdin reader; never touches the model, sockets, or stdout."""
    try:
        while True:
            line=stream.readline(6*1024*1024)
            if not line:break
            try:
                if not line.endswith(b'\n'):raise ValueError('request line too long')
                request=json.loads(line)
                if not isinstance(request,dict):raise ValueError('request must be an object')
            except (ValueError,UnicodeError) as exc:
                request={'serial':-1,'_input_error':str(exc)}
            jobs.submit(request)
    finally:jobs.close()


def execute_jobs(jobs,advisor,knowledge,write):
    """Single model executor/output producer; injectable for protocol tests."""
    while True:
        job=jobs.take()
        if job is None:return
        request=job.request
        try:
            job.check()
            if '_input_error' in request:raise ValueError(request['_input_error'])
            result=assess(request,advisor,knowledge,job.check)
            job.check()
        except Cancelled:
            result={'ok':False,'serial':request.get('serial',-1),'cancelled':True}
        except Exception as exc:
            advisor.close()
            result=({'ok':False,'serial':request.get('serial',-1),'cancelled':True} if job.cancelled.is_set()
                else {'ok':False,'serial':request.get('serial',-1),'error':str(exc)})
        finally:jobs.finish(job)
        write(result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--vocab', required=True)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=47800)
    args = parser.parse_args()
    print('SpireChoiceDelta engine ' + ENGINE_VERSION, file=sys.stderr, flush=True)
    knowledge = Knowledge(args.vocab)
    advisor = Advisor(args.host, args.port)
    jobs=LatestJobs()
    threading.Thread(target=read_commands,args=(sys.stdin.buffer,jobs),daemon=True,name='preview-commands').start()
    try:
        execute_jobs(jobs,advisor,knowledge,
            lambda result:print(json.dumps(result,ensure_ascii=True,allow_nan=False),flush=True))
    finally:
        advisor.close()


if __name__ == '__main__':
    main()
