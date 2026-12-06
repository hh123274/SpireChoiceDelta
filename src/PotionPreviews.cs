using System.Text.Json.Nodes;
using MegaCrit.Sts2.Core.Factories;
using MegaCrit.Sts2.Core.Hooks;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Rewards;
using SpireAdvisor.Decisions;
using SpireHost.Driver;
using SpireHost.Obs.Encoding;

namespace SpireChoiceDelta;

// Read the public unlocked catalog only. Never call CreateRandomPotion(s),
// Populate, TryToProcure, or any game's RNG. A blocked acquisition stays in
// the random pool: drawing it has no gain, rather than rerolling its mass.
internal static class PotionPreviews
{
    internal static bool NeededAtRest(IReadOnlySet<string> options,bool activeMailbox) =>
        options.Contains("DIG") || (options.Contains("HEAL") && activeMailbox);

    internal static JsonObject Odds() => new()
    {
        // PotionFactory.CreateRandomPotions in sts2 0.114.0 rolls Rare at
        // <= 0.10, Uncommon at <= 0.35 and Common otherwise; uniformly within
        // the chosen rarity. Batch creation removes each chosen model.
        ["Common"]=0.65,["Uncommon"]=0.25,["Rare"]=0.10
    };

    internal static JsonObject Permissions(IEnumerable<PotionModel> options,Func<PotionModel,bool> canProcure)
    {
        JsonObject permissions=new();
        foreach(var potion in options.DistinctBy(p=>p.Id))
        {
            // The actual game passes a mutable candidate to the hook. Keep
            // this read compatible without exposing catalog/source instances.
            var copy=potion.IsMutable?(PotionModel)potion.MutableClone():potion.ToMutable();
            permissions[potion.Id.Entry]=canProcure(copy);
        }
        return permissions;
    }

    internal static IEnumerable<int> Steps(Decision parent,byte[] original,JsonObject data,ObsEncoder encoder,
        bool random,IEnumerable<PotionModel> named)
    {
        var run=parent.Episode.Run;
        var player=run.Players[parent.ActingSeat];
        var potions=random ? PotionFactory.GetPotionOptions(player).DistinctBy(p=>p.Id).ToList() : new List<PotionModel>();
        var pools=(JsonObject)data["pools"]!;
        pools["potions"]=new JsonArray(potions.Select(p=>(JsonNode?)JsonValue.Create(p.Id.Entry)).ToArray());
        if(random)
        {
            data["potion_odds"]=Odds();
            data["potion_can_procure"]=Permissions(potions,p=>Hook.ShouldProcurePotion(run,null,p,player));
        }
        potions.AddRange(named);
        JsonArray batches=new();data["potions"]=batches;
        void Encode(IEnumerable<PotionModel> chunk)
        {
            var rewards=chunk.Select(p=>(Reward)new PotionReward(p.IsMutable?(PotionModel)p.MutableClone():p.ToMutable(),player)).ToList();
            RewardContext context=new() { Set=new RewardsSet(player,null).WithCustomRewards(rewards) };
            Decision child=new(DecisionKind.Reward,null,parent.ActingSeat,0,context) { Episode=parent.Episode };
            for(int i=0;i<rewards.Count;i++) child.Add(Verb.ChooseOption,parent.ActingSeat,GameRef.OfReward(rewards[i],i));
            child.SealForTest();
            encoder.EncodeDecision(child,BitConverter.ToInt32(original,20),BitConverter.ToInt32(original,24),BitConverter.ToInt32(original,52));
            batches.Add(new JsonObject { ["frame"]=Convert.ToBase64String(encoder.Payload.ToArray()) });
        }
        foreach(var step in PreviewBatches.Steps(potions.DistinctBy(p=>p.Id),PreviewBatches.Size,Encode,
            (potion,error)=>Entry.Log("Public potion preview unavailable: "+potion.Id.Entry+"; "+error.Message))) yield return step;
    }
}
