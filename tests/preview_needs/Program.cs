using SpireChoiceDelta;

void Check(bool ok,string message) { if(!ok)throw new Exception(message); }
PreviewNeeds Relics(params string[] names)=>PreviewNeeds.ForRelics(names.Select(n=>(n,true)));

var basic=Relics("MANGO","POTION_BELT","OLD_COIN");
Check(!basic.Full&&!basic.CardPools&&!basic.TransformPools&&!basic.PotionPool&&basic.Cards.Count==0&&basic.Targets.Count==0,
    "Ordinary immediate pickups must not request unrelated catalogs");
Check(!Relics("PAELS_TOOTH").WantsTarget("remove"),"Pael's Tooth stores cards temporarily");
Check(Relics("PAELS_TOOTH","EMPTY_CAGE").WantsTarget("remove"),"Keep removal targets for other offers");
var compound=Relics("NEOWS_SACRIFICE","PRESERVED_FOG","BEAUTIFUL_BRACELET","DOLLYS_MIRROR");
Check(!compound.Full&&compound.Cards.SetEquals(new[]{"GUILTY","FOLLY"})&&compound.Potions.SetEquals(new[]{"AMBERGRIS"})&&
    compound.Targets.SetEquals(new[]{"remove","BEAUTIFUL_BRACELET","clone"}),"Compound dependency union lost a future gift or selection");
foreach(string name in new[]{"SMALL_CAPSULE","LARGE_CAPSULE","NEOWS_BONES","CALLING_BELL","TOY_BOX","SCROLL_BOXES","FUTURE_PICKUP"})
{
    var needs=Relics("MANGO",name);
    Check(needs.Full&&needs.CardPools&&needs.TransformPools&&needs.PotionPool&&needs.WantsTarget("future_target"),"Unknown/random child chain must retain everything: "+name);
}
Check(!PreviewNeeds.ForRelics(new[]{("PASSIVE",false)}).Full,"Verified inherited no-op should stay small");
foreach(string name in new[]{"NEW_LEAF","ASTROLABE","PANDORAS_BOX","LEAFY_POULTICE"})
{
    var needs=Relics(name);
    Check(!needs.Full&&needs.TransformPools&&!needs.CardPools&&needs.WantsTarget("transform"),"Transformation needs its exact outcome union: "+name);
    Check(name!="LEAFY_POULTICE"||needs.WantsTarget(name),"Leafy Poultice also needs its specific targets");
}
var selection=PreviewNeeds.RandomTransform();
Check(selection.TransformPools&&!selection.CardPools&&!selection.Full&&selection.Targets.Count==0,"Already open transform screen has its targets in the parent frame");
var amalgamator=PreviewNeeds.Amalgamator();
Check(amalgamator.Cards.SetEquals(new[]{"ULTIMATE_STRIKE","ULTIMATE_DEFEND"})&&amalgamator.Targets.Count==2&&!amalgamator.Full,"Amalgamator requires both exact followup gifts");
foreach(string name in new[]{"FRAGRANT_MUSHROOM","WAR_PAINT","WHETSTONE","POMANDER","YUMMY_COOKIE","SAND_CASTLE"})
{
    var needs=Relics(name);
    Check(needs.WantsTarget("upgrade")&&needs.WantsTarget("downgrade"),"Upgrade dependency must retain the reverse preview for changed states: "+name);
}
foreach(string name in new[]{"ORRERY","ARCANE_SCROLL","LOST_COFFER","LEAD_PAPERWEIGHT","MASSIVE_SCROLL","GLASS_EYE","KALEIDOSCOPE","SEA_GLASS","HEFTY_TABLET","DISTINGUISHED_CAPE"})
    Check(Relics(name).CardPools,"Random card reward lost its complete public card pools: "+name);
Check(Relics("HEFTY_TABLET").Cards.Contains("INJURY")&&Relics("DISTINGUISHED_CAPE").Cards.Contains("APPARITION"),"Random reward's fixed secondary gift lost");
foreach(string name in new[]{"CAULDRON","PHIAL_HOLSTER","ALCHEMICAL_COFFER"})
{
    var needs=Relics(name);
    Check(needs.PotionPool&&!needs.Full&&!needs.CardPools&&!needs.TransformPools,"Random potion pickup needs potion templates without unrelated catalogs: "+name);
}
Check(Relics("LOST_COFFER").PotionPool&&Relics("LOST_COFFER").CardPools,"Lost Coffer must prepare both reward types");
Check(!compound.PotionPool,"A specifically named Ambergris gift must not expand random potion candidates");
Console.WriteLine("PASS: exact pickup dependencies, compound gifts/targets, random and unknown full fallback, transform union, upgrade reverse previews");

int calls=0,live=0;var visited=new List<int>();
void Work(int[] batch)
{
    calls++;live+=batch.Length;
    try { Check(batch.Length<=6,"Oversized work chunk");visited.AddRange(batch); }
    finally { live-=batch.Length; }
}
using(var steps=PreviewBatches.Steps(Enumerable.Range(0,19),6,Work,(_,_)=>throw new Exception("Unexpected failure")).GetEnumerator())
{
    Check(calls==0,"Constructing iterator must not do work");
    Check(steps.MoveNext()&&calls==1&&live==0&&visited.SequenceEqual(Enumerable.Range(0,6)),"First step must do one closed-lifetime batch");
}
Check(calls==1&&live==0,"Cancellation must not finish remaining batches or retain temporary models");
calls=0;visited.Clear();
foreach(var _ in PreviewBatches.Steps(Enumerable.Range(0,19),6,Work,(_,_)=>throw new Exception("Unexpected failure"))) Check(live==0,"Work leaked across yield");
Check(calls==4&&visited.SequenceEqual(Enumerable.Range(0,19)),"Chunking lost, duplicated or reordered candidates");

calls=0;var failures=new List<int>();visited.Clear();
void FailingWork(int[] batch)
{
    calls++;live+=batch.Length;
    try { if(batch.Contains(2))throw new InvalidOperationException("incompatible template");visited.AddRange(batch); }
    finally { live-=batch.Length; }
}
using(var steps=PreviewBatches.Steps(Enumerable.Range(0,4),6,FailingWork,(item,_)=>failures.Add(item)).GetEnumerator())
{
    Check(steps.MoveNext()&&calls==1&&live==0,"Failed batch must yield after cleanup before per-item fallback");
    while(steps.MoveNext())Check(live==0,"Fallback leaked temporary model");
}
Check(calls==5&&visited.SequenceEqual(new[]{0,1,3})&&failures.SequenceEqual(new[]{2}),"One incompatible item must not hide later valid templates");
Console.WriteLine("PASS: lazy stepping, six-item batches, no duplicates, cancellation at clean yield, isolated failure fallback");
