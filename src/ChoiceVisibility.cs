using MegaCrit.Sts2.Core.Entities.Merchant;
using MegaCrit.Sts2.Core.Hooks;
using MegaCrit.Sts2.Core.Rewards;
using SpireHost.Driver;

namespace SpireChoiceDelta;

internal static class ChoiceVisibility
{
    // An actual, available offer makes discarding relevant, even with full
    // slots. Future random potion grants are not visible potion offers.
    internal static bool HasPotionOffer(Decision d)
    {
        if(d.Episode.Run.Players.Count!=1) return false;
        var run=d.Episode.Run;var player=run.Players[d.ActingSeat];
        if(d.Context is ShopContext shop)
            return shop.Inventory.AllEntries.OfType<MerchantPotionEntry>().Any(e=>
                e.IsStocked && e.EnoughGold && e.Model is {} potion &&
                Hook.ShouldProcurePotion(run,player.Creature.CombatState,potion,player));
        if(d.Context is RewardContext rewards)
            return rewards.Set.Rewards.OfType<PotionReward>().Any(r=>
                !r.SuccessfullySelected && r.ParentRewardSet==null && r.Potion is {} potion &&
                Hook.ShouldProcurePotion(run,player.Creature.CombatState,potion,player));
        return false;
    }

    internal static bool ShouldShow(Decision d,int actionIndex)
    {
        if(d.Actions[actionIndex].Verb!=Verb.DiscardPotion) return true;
        try { return HasPotionOffer(d); }
        catch { return false; } // An unavailable offer must not leave a stale badge.
    }
}
