using System.Text.Json.Nodes;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Rewards;
using SpireAdvisor.Decisions;
using SpireHost.Driver;
using SpireHost.Obs.Encoding;

namespace SpireChoiceDelta;

internal static class RewardPreviews
{
    internal static void Add(Decision parent, byte[] original, JsonObject meta, ObsEncoder encoder)
    { foreach(var _ in Steps(parent,original,meta,encoder)) { } }

    internal static IEnumerable<int> Steps(Decision parent, byte[] original, JsonObject meta, ObsEncoder encoder)
    {
        if (parent.Kind!=DecisionKind.Reward) yield break;
        JsonObject rewards=new();
        for(int i=0;i<parent.Actions.Count;i++)
        {
            if(parent.Actions[i].Source.Object is not CardReward reward || !reward.IsPopulated) continue;
            // Cards were populated by the game before showing the reward list.
            // Reading them never calls Populate/Reroll or consumes game RNG.
            var cards=reward.Cards.Select(c=>new CardCreationResult(c)).ToList();
            if(cards.Count==0) continue;
            CardRewardContext context=new() { Reward=reward,Options=cards };
            Decision child=new(DecisionKind.CardReward,null,parent.ActingSeat,0,context) { Episode=parent.Episode };
            for(int j=0;j<cards.Count;j++) child.Add(Verb.PickOfferCard,parent.ActingSeat,GameRef.OfCard(cards[j].Card,j));
            // The collapsed reward badge compares cards only. The actual
            // opened reward screen still keeps its own skip/alternative actions.
            child.SealForTest();
            encoder.EncodeDecision(child,BitConverter.ToInt32(original,20),BitConverter.ToInt32(original,24),BitConverter.ToInt32(original,52));
            rewards[i.ToString()]=new JsonObject { ["frame"]=Convert.ToBase64String(encoder.Payload.ToArray()),
                ["labels"]=new JsonArray(Enumerable.Range(0,child.Actions.Count).Select(j=>(JsonNode?)JsonValue.Create(Labels.Of(child,j))).ToArray()) };
            yield return 0;
        }
        meta["rewards"]=rewards;
    }
}
