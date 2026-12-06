using System.Text.Json.Nodes;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Relics;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Models.Cards;
using MegaCrit.Sts2.Core.Models.RelicPools;
using MegaCrit.Sts2.Core.Models.Relics;
using SpireAdvisor.Decisions;
using SpireHost.Driver;
using SpireHost.Obs.Encoding;

namespace SpireChoiceDelta;

// Public hypothetical previews only. Never pull a relic, roll game RNG, obtain
// a pet or execute an event/rest callback. Temporary cards follow the original
// encoder's create/encode/remove lifecycle.
internal static class RestPreviews
{
    internal static void Add(Decision parent, byte[] original, JsonObject meta, ObsEncoder encoder, ObsEncoder classes)
    { foreach(var _ in Steps(parent,original,meta,encoder,classes)) { } }

    internal static IEnumerable<int> Steps(Decision parent, byte[] original, JsonObject meta, ObsEncoder encoder, ObsEncoder classes)
    {
        if (parent.Kind!=DecisionKind.Rest) yield break;
        var player=parent.Episode.Run.Players[parent.ActingSeat];
        var deck=PileType.Deck.GetPile(player).Cards;
        var options=parent.Actions.Where(a=>a.Source.Kind==RefKind.RestOption)
            .Select(a=>a.Source.RestOption.OptionId).ToHashSet();
        // Dig may grant a potion-producing relic; Tiny Mailbox generates one
        // random potion on Rest. This needs only potions, not the full catalog.
        if(PotionPreviews.NeededAtRest(options,player.Relics.Any(r=>r.Id.Entry=="TINY_MAILBOX"&&!r.IsUsedUp&&!r.IsMelted)))
        {
            JsonObject potionPublic=new() { ["pools"]=new JsonObject() };
            meta["public"]=potionPublic;
            foreach(var step in PotionPreviews.Steps(parent,original,potionPublic,encoder,true,Enumerable.Empty<PotionModel>())) yield return step;
        }
        JsonObject rest=new();
        byte[] Encode(Decision decision)
        {
            decision.SealForTest();
            encoder.EncodeDecision(decision,BitConverter.ToInt32(original,20),BitConverter.ToInt32(original,24),BitConverter.ToInt32(original,52));
            return encoder.Payload.ToArray();
        }
        JsonObject Relics(IEnumerable<RelicModel> originals)
        {
            var copies=originals.Select(r=>r.ToMutable()).ToList();
            JsonObject counters=new();
            foreach(var relic in copies)
            {
                relic.Owner=player; // detached mutable copy; no Obtain hooks
                counters[relic.Id.Entry]=relic.ShowCounter ? relic.DisplayAmount : -1;
            }
            TreasureContext context=new() { Relics=copies };
            Decision child=new(DecisionKind.Treasure,null,parent.ActingSeat,(int)TreasurePhase.Relic,context) { Episode=parent.Episode };
            for(int i=0;i<copies.Count;i++) child.Add(Verb.ChooseOption,parent.ActingSeat,GameRef.OfTreasureRelic(copies[i],i));
            return new JsonObject { ["frame"]=Convert.ToBase64String(Encode(child)),["counters"]=counters };
        }
        foreach(string option in new[]{"HATCH","EVOLVE"})
        {
            if(!options.Contains(option)) continue;
            bool evolve=option=="EVOLVE";
            var targets=deck.Where(c=>evolve ? c is ByrdSwoop : c is ByrdonisEgg).ToList();
            JsonObject preview=new() { ["target_count"]=targets.Count };
            byte[] frame=original;
            if(targets.Count>0)
            {
                // The game transforms every instance, including enchanted and
                // upgraded copies. Refuse to silently omit any blocked instance.
                if(targets.Any(c=>!c.IsTransformable)) continue;
                Classes.Build(classes,parent.Episode,targets,PileType.Deck,parent.ActingSeat,false,
                    out List<CardModel> choices,out List<int>? counts,out List<List<CardModel>> members);
                CardSelectContext context=new() { Kind=CardSelectKind.DeckTransform,Player=player,Options=choices,OptionCounts=counts,
                    MinSelect=1,MaxSelect=1,RawMin=1,RawMax=1,InstanceCount=targets.Count,OptionPicked=new int[choices.Count],
                    Pile=PileType.Deck,Merged=true,CardToTransformation=card=>
                    {
                        var scope=card.CardScope!;
                        CardModel replacement=evolve ? scope.CreateCard<GodByrd>(player) : scope.CreateCard<ByrdSwoop>(player);
                        try
                        {
                            // Byrdine preserves IsUpgraded; Byrdpip's TransformTo
                            // creates a fresh, unupgraded ByrdSwoop.
                            if(evolve && card.IsUpgraded) replacement.UpgradeInternal();
                            // Verified deck-entry modifiers; mutate only the new
                            // preview card, never invoke the run's hook dispatcher.
                            if(replacement.IsUpgradable && player.Relics.Any(r=>!r.IsUsedUp && !r.IsMelted &&
                                ((r is MoltenEgg && replacement.Type==CardType.Attack && replacement.CurrentUpgradeLevel<1) ||
                                 (r is ToxicEgg && replacement.Type==CardType.Skill) ||
                                 (r is FrozenEgg && replacement.Type==CardType.Power)))) replacement.UpgradeInternal();
                            return new CardTransformation(card,replacement);
                        }
                        catch { scope.RemoveCard(replacement); throw; }
                    } };
                Decision child=new(DecisionKind.CardSelect,null,parent.ActingSeat,(int)CardSelectKind.DeckTransform,context) { Episode=parent.Episode };
                for(int i=0;i<choices.Count;i++) child.Add(Verb.SelectCard,parent.ActingSeat,GameRef.OfCard(choices[i],i));
                frame=Encode(child);
            }
            preview["frame"]=Convert.ToBase64String(frame);
            yield return 0;
            RelicModel companion=evolve ? ModelDb.Relic<Byrdine>() : ModelDb.Relic<Byrdpip>();
            preview["relics"]=Relics(new[]{companion});
            rest[option]=preview;
            yield return 0;
        }
        if(options.Contains("DIG"))
        {
            var owned=player.Relics.Select(r=>r.Id).ToHashSet();
            var pool=ModelDb.RelicPool<SharedRelicPool>().GetUnlockedRelics(player.UnlockState)
                .Concat(player.Character.RelicPool.GetUnlockedRelics(player.UnlockState))
                .Where(r=>r.Rarity is RelicRarity.Common or RelicRarity.Uncommon or RelicRarity.Rare)
                .Where(r=>!owned.Contains(r.Id) && r.IsAllowed(parent.Episode.Run))
                .DistinctBy(r=>r.Id).OrderBy(r=>r.Id.Entry,StringComparer.Ordinal).ToList();
            // Reading the hidden grab-bag order/membership would leak future
            // rewards. Use the unlocked public pool and label this assumption.
            int room=160-parent.Episode.Run.Players.Sum(p=>p.Relics.Count);
            if(room>0)
            {
                JsonArray batches=new();
                foreach(var batch in pool.Chunk(Math.Min(PreviewBatches.Size,room))) { batches.Add(Relics(batch));yield return 0; }
                rest["DIG"]=new JsonObject { ["batches"]=batches,["pool_count"]=pool.Count,
                    ["pool_basis"]="按角色、解锁条件、当前可用条件筛选且排除已持有遗物；同稀有度均匀估计，未按隐藏遗物袋剩余顺序预测" };
            }
        }
        meta["rest"]=rest;
    }
}
