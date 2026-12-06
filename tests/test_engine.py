import base64
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'engine'))
from frame import Frame, Projection, BASE_WIDTHS
from choices import project_choice, Knowledge, Unsupported
from worker import assess


def fixture(kind=5, extensions=True):
    f = object.__new__(Frame)
    f.header = [0x424F5053,1,1,-2099757099,-1799481386,1,1,0,16,64,0,0,0,0,0,0]
    f.glob = [0]*64
    f.glob[0], f.glob[2], f.glob[5], f.glob[6], f.glob[10], f.glob[11] = kind,1,0,10,4,4
    f.glob[13], f.glob[14] = 3,0
    f.tables = {i: [] for i in range(16)}
    f.widths = dict(enumerate(BASE_WIDTHS))
    seat = [0]*32
    seat[0:7] = [0,2,0,1,1,40,80]
    seat[8], seat[9], seat[18] = 100,3,1
    f.tables[0] = [seat]
    creature = [0]*16
    creature[0:6] = [1,0,0,0,40,80]
    creature[8], creature[9], creature[11], creature[13] = 1,1,-1,-1
    f.tables[3] = [creature]
    def card(zone, cid, upgrade=0):
        r=[0]*25
        r[0:7]=[zone,0,-1,1,cid,upgrade,1]
        r[9]=-1
        r[20],r[22],r[23]=-1,-1,-1
        return r
    f.tables[1] = [card(6,10),card(8,11)]
    f.tables[10] = [[3,0,6,3,0,0],[4,0,6,1,0,0],[4,1,4,1,0,0],[5,0,9,0,0,2]]
    f.tables[11] = [[0,1],[0,2],[1,3],[2,3]]
    f.tables[15] = [[12,0,1,1,-1,0,0],[10,0,-1,-1,-1,0,0]]
    if extensions:
        for tid,nc in ((16,17),(17,11),(18,5),(19,12),(20,7),(21,12),(22,13),(23,5),(24,6),(25,7),(26,8)):
            f.widths[tid]=nc
            f.tables[tid]=[]
        f.tables[19] = [[1,1,0,1,0,0,0,0,1,0,0,0],[2,1,-1,0,0,0,0,0,0,1,0,0]]
    return Frame(f.encode())


class FakeKnowledge:
    texts={'events':{}}
    def name(self, cat, i):
        return {('rest_option',2):'HEAL',('shop_section',2):'CHARACTER_CARD',('event_option_key',2):'TEST',('var_name',2):'Heal'}.get((cat,i),'X')
    def printed_vars(self, f, i):
        return {'Heal':24}
    def guard_hooks(self, f, operation, card_index=None, **kwargs):
        pass
    def relic_meta(self, i):
        return {'has_upon_pickup_effect': i==99}


class ProjectionTests(unittest.TestCase):
    def test_roundtrip_checksums_and_trailers(self):
        f=fixture()
        self.assertEqual(f.encode(),Frame(f.encode()).encode())
        b=bytearray(f.encode()); b[700]^=1
        with self.assertRaises(ValueError): Frame(bytes(b))

    def test_invalid_frame_flags_rejected(self):
        for flag in (1, 2, 4):
            f=fixture(); f.header[10]=flag
            with self.assertRaises(ValueError): Frame(f.encode())

    def test_preview_highlights_not_counted_as_card_identity(self):
        f=fixture(); f.tables[1][1][4]=10; f.tables[1][1][7]=10
        f.header[10]=64; f.glob[60:62]=[5,6]
        out,_=project_choice(f,0,FakeKnowledge())
        self.assertEqual(1,len(out.tables[1])); self.assertEqual(2,out.tables[1][0][3])
        self.assertEqual(0,out.tables[1][0][7]); self.assertEqual(0,out.header[10])
        self.assertEqual([0,0],out.glob[60:62])

    def test_mixed_instance_metadata_not_silently_reused(self):
        f=fixture(); f.tables[1][1][4]=10
        f.tables[24]=[[0,0,1,2,1,2]]
        with self.assertRaises(ValueError): project_choice(f,0,FakeKnowledge())

    def test_source_immutable_and_baseline_menu_removed(self):
        f=fixture(); before=f.encode()
        out=Projection(f).build()
        self.assertEqual(before,f.encode())
        self.assertEqual(1,out.glob[0])
        self.assertEqual([6],[c[0] for c in out.tables[1]])
        self.assertEqual([],out.tables[12])
        self.assertEqual([],out.tables[26])
        self.assertEqual(2,len(out.tables[15]))

    def test_card_add_count_and_variable_references(self):
        f=fixture()
        f.tables[2]=[[1,1,-1,2,6,6,6,0]]
        f.tables[1][1][20:22]=[0,1]
        f.tables[24]=[[1,0,0,0,0,0]]
        out,_=project_choice(f,0,FakeKnowledge())
        self.assertEqual(2,out.tables[0][0][18])
        self.assertEqual(6,out.tables[1][1][0])
        self.assertEqual(1,out.tables[2][0][1])
        self.assertEqual([0,1],out.tables[1][1][20:22])
        self.assertEqual(1,out.tables[24][0][0])
        Frame(out.encode())

    def test_duplicate_cards_merged(self):
        f=fixture(); f.tables[1][1][4]=10
        out,_=project_choice(f,0,FakeKnowledge())
        self.assertEqual(1,len(out.tables[1]))
        self.assertEqual(2,out.tables[1][0][3])

    def test_heal_capped_and_creature_synchronized(self):
        f=fixture(8)
        f.tables[0][0][5]=70
        f.tables[12]=[[2,0,0,2,0,-1,-1,-1,-1,-1,-1,0,-1,0]]
        f.tables[15]=[[11,0,12,0,-1,0,0]]
        out,_=project_choice(f,0,FakeKnowledge())
        self.assertEqual(80,out.tables[0][0][5])
        self.assertEqual(80,out.tables[3][0][4])

    def test_shop_price_included(self):
        f=fixture(7)
        f.tables[12]=[[4,0,0,2,0,75,-1,1,1,-1,-1,0,-1,0]]
        f.tables[15]=[[11,0,12,0,-1,0,0]]
        out,_=project_choice(f,0,FakeKnowledge())
        self.assertEqual(25,out.tables[0][0][8])
        f.tables[12][0][5]=101
        with self.assertRaises(ValueError): project_choice(f,0,FakeKnowledge())

    def test_unknown_pickup_effect_not_ignored(self):
        f=fixture(7)
        f.tables[6]=[[0,2,0,99,0,0,0,-1,0]]
        f.tables[12]=[[4,0,0,2,0,75,-1,6,0,-1,-1,0,-1,0]]
        f.tables[15]=[[11,0,12,0,-1,0,0]]
        with self.assertRaises(Unsupported): project_choice(f,0,FakeKnowledge())

    def test_route_does_not_advance_or_resolve_room(self):
        f=fixture(1); f.tables[15]=[[6,0,10,1,-1,0,0],[6,0,10,2,-1,0,0]]
        out,_=project_choice(f,0,FakeKnowledge())
        self.assertEqual(f.glob[10:15],out.glob[10:15])
        self.assertEqual(40,out.tables[0][0][5])
        self.assertEqual([1],[i for i,n in enumerate(out.tables[10]) if n[3]==1])
        self.assertNotIn([0,2],out.tables[11])
        self.assertEqual([1],[r[0] for r in out.tables[19]])

    def test_removal_preview_and_pending_price(self):
        f=fixture(3); f.glob[1],f.glob[27],f.glob[28]=10,1,1
        f.tables[1][1]=f.tables[1][0][:]; f.tables[1][1][0]=7
        f.tables[15]=[[7,0,1,1,-1,0,0]]
        out,_=project_choice(f,0,FakeKnowledge(),{'shop_removal':True,'pending_price':75})
        self.assertEqual([],out.tables[1]); self.assertEqual(25,out.tables[0][0][8])
        with self.assertRaises(Unsupported): project_choice(f,0,FakeKnowledge(),{'shop_removal':True})

    def test_upgrade_uses_actual_preview(self):
        f=fixture(3); f.glob[1],f.glob[27],f.glob[28]=7,1,1
        f.tables[1][1]=f.tables[1][0][:]; f.tables[1][1][0]=7
        p=f.tables[1][1][:]; p[0],p[5],p[6],p[22]=9,1,0,1
        f.tables[1].append(p); f.tables[15]=[[7,0,1,1,-1,0,0]]
        out,_=project_choice(f,0,FakeKnowledge())
        self.assertEqual(1,len(out.tables[1])); self.assertEqual([1,0],out.tables[1][0][5:7])
        self.assertEqual(-1,out.tables[1][0][22])

    def test_event_unknown_reward_never_partially_priced(self):
        f=fixture(6); f.tables[12]=[[1,0,0,2,0,-1,-1,-1,-1,-1,-1,0,-1,0]]
        f.tables[15]=[[11,0,12,0,-1,0,0]]
        k=FakeKnowledge(); k.texts={'events':{'TEST.description':'Lose [red]6[/red] HP. Gain [blue]50[/blue] Gold.'}}
        out,_=project_choice(f,0,k)
        self.assertEqual((34,150),(out.tables[0][0][5],out.tables[0][0][8]))
        k.texts={'events':{'TEST.description':'Lose 6 HP. Obtain a random relic.'}}
        with self.assertRaises(Unsupported): project_choice(f,0,k)

    def test_no_policy_probabilities_in_delta(self):
        f=fixture()
        class Evaluator:
            def evaluate(self, raw, game, expected):
                return .4 + .05*Frame(raw).tables[0][0][18]
        req={'serial':1,'frame':base64.b64encode(f.encode()).decode(),'game':'test','labels':['pick','skip'],'model_file':'test.pt','version':1}
        r=assess(req,Evaluator(),FakeKnowledge())
        self.assertAlmostEqual(.45,r['baseline'])
        self.assertAlmostEqual(5,r['rows'][0]['delta_pp'])
        self.assertEqual(0,r['rows'][1]['delta_pp'])


if __name__=='__main__': unittest.main()
