using System.Reflection;
using System.Text.Json.Nodes;
using HarmonyLib;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Merchant;
using MegaCrit.Sts2.Core.Hooks;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Rewards;
using SpireAdvisor.Advisor;
using SpireAdvisor.Decisions;
using SpireHost.Driver;
using SpireHost.Obs.Encoding;
using SpireHost.Obs.Vocab;

namespace SpireChoiceDelta;

internal static class FollowupPreviews
{
    private static readonly FieldInfo FramesField = AccessTools.Field(typeof(AdvisorLoop), "_frames");
    private static ObsEncoder? _encoder;
    private static ObsEncoder? _classEncoder;
    private static FrameSource? _source;
    private static int _flags;

    private static void Prepare(AdvisorLoop loop)
    {
        FrameSource source = (FrameSource)FramesField.GetValue(loop)!;
        if (_encoder == null || _source != source || _flags != source.EffectiveResetFlags)
        {
            _source = source; _flags = source.EffectiveResetFlags;
            _encoder = new ObsEncoder(source.Vocab,new Templates()) { CatalogHash=source.CatalogHash,
                Options=EncoderOptions.FromResetFlags(_flags,0,-1) };
            _classEncoder = new ObsEncoder(source.Vocab,new Templates()) { CatalogHash=source.CatalogHash };
        }
    }

    // Full potion slots remove these actions from the original legal-action
    // list. Add hypothetical replacement rows only to our detached preview.
    internal static (Decision Decision,byte[] Bytes) ExpandPotions(Decision parent,byte[] original,JsonObject meta,AdvisorLoop loop)
    {
        if(parent.Kind is not (DecisionKind.Shop or DecisionKind.Reward) || parent.Episode.Run.Players.Count!=1)
            return (parent,original);
        var run=parent.Episode.Run;var player=run.Players[parent.ActingSeat];
        if(player.HasOpenPotionSlots) return (parent,original);
        List<GameRef> offers=new();
        if(parent.Context is ShopContext shop)
            for(int i=0;i<shop.Inventory.AllEntries.Count;i++)
                if(shop.Inventory.AllEntries[i] is MerchantPotionEntry entry && entry.IsStocked && entry.EnoughGold && entry.Model is {} potion &&
                    Hook.ShouldProcurePotion(run,player.Creature.CombatState,potion,player)) offers.Add(GameRef.OfShopEntry(entry,i));
        if(parent.Context is RewardContext rewards)
            for(int i=0;i<rewards.Set.Rewards.Count;i++)
                if(rewards.Set.Rewards[i] is PotionReward reward && !reward.SuccessfullySelected && reward.ParentRewardSet==null && reward.Potion is {} potion &&
                    Hook.ShouldProcurePotion(run,player.Creature.CombatState,potion,player)) offers.Add(GameRef.OfReward(reward,i));
        if(offers.Count==0) return (parent,original);
        bool Same(GameRef a,GameRef b)=>a.Kind==b.Kind&&a.Index==b.Index&&ReferenceEquals(a.Object,b.Object);
        var extra=offers.Where(o=>!parent.Actions.Any(a=>Same(a.Source,o))).ToList();
        Decision preview=parent;byte[] bytes=original;
        if(extra.Count>0)
        {
            preview=new Decision(parent.Kind,null,parent.ActingSeat,parent.SubKind,parent.Context)
                { Episode=parent.Episode,SeatMask=parent.SeatMask,VerbMask=parent.VerbMask|(1<<(int)Verb.ChooseOption) };
            foreach(var action in parent.Actions) preview.Add(action);
            foreach(var source in extra) preview.Add(Verb.ChooseOption,parent.ActingSeat,source);
            // Do not canonical-sort the detached list: original action IDs must
            // keep matching the advisor's policy rows. Encoder preserves order.
            Prepare(loop);
            _encoder!.EncodeDecision(preview,BitConverter.ToInt32(original,20),BitConverter.ToInt32(original,24),BitConverter.ToInt32(original,52));
            bytes=_encoder.Payload.ToArray();
        }
        meta["potion_replacements"]=new JsonArray(Enumerable.Range(0,preview.Actions.Count)
            .Where(i=>offers.Any(o=>Same(preview.Actions[i].Source,o))).Select(i=>(JsonNode?)JsonValue.Create(i)).ToArray());
        return (preview,bytes);
    }

    // Encode the same public card previews the original advisor uses once the
    // target screen is open. No choice callbacks, UI clicks, RNG or game actions.
    internal static void Add(Decision parent, byte[] original, JsonObject meta, AdvisorLoop loop)
    { foreach(var _ in Steps(parent,original,meta,loop)) { } }

    internal static IEnumerable<int> Steps(Decision parent, byte[] original, JsonObject meta, AdvisorLoop loop)
    {
        if (parent.Kind == DecisionKind.CardSelect)
        {
            bool amalgamator=PublicPreviews.IsAmalgamatorSelection(parent);
            if(amalgamator) meta["selection_amalgamator"]=true;
            if (!amalgamator && parent.Context is not CardSelectContext { Kind: CardSelectKind.DeckTransform, CardToTransformation: null }) yield break;
            Prepare(loop);
            foreach(var step in PublicPreviews.Steps(parent,original,meta,_encoder!,_classEncoder!)) yield return step;
            yield break;
        }
        if (parent.Kind is not (DecisionKind.Rest or DecisionKind.Shop or DecisionKind.Event or DecisionKind.Reward or DecisionKind.Treasure)) yield break;
        bool upgrade = parent.Kind == DecisionKind.Event || (parent.Kind == DecisionKind.Rest &&
            parent.Actions.Any(a => a.Source.Kind == RefKind.RestOption && a.Source.RestOption.OptionId is "SMITH" or "DIG"));
        bool remove = parent.Kind is DecisionKind.Event or DecisionKind.Shop;
        Prepare(loop);
        int seat=parent.ActingSeat;
        if (seat < 0 || seat >= parent.Episode.Run.Players.Count) yield break;
        var player=parent.Episode.Run.Players[seat];
        var deck=PileType.Deck.GetPile(player).Cards;
        JsonObject followups=new();
        void Encode(string name, CardSelectKind kind, List<CardModel> cards, EnchantmentModel? enchantment=null, int amount=0)
        {
            if (cards.Count==0)
            {
                if(kind==CardSelectKind.DeckEnchant)
                    followups[name]=new JsonObject { ["frame"]=Convert.ToBase64String(original),["labels"]=new JsonArray(),["empty"]=true };
                return;
            }
            Classes.Build(_classEncoder!,parent.Episode,cards,PileType.Deck,seat,false,
                out List<CardModel> options,out List<int>? counts,out List<List<CardModel>> members);
            CardSelectContext context=new() { Kind=kind,Player=player,Options=options,OptionCounts=counts,MinSelect=1,MaxSelect=1,
                RawMin=1,RawMax=1,InstanceCount=cards.Count,OptionPicked=new int[options.Count],Pile=PileType.Deck,Merged=true,
                Enchantment=enchantment,EnchantmentAmount=amount };
            Decision child=new(DecisionKind.CardSelect,null,seat,(int)kind,context) { Episode=parent.Episode };
            for(int i=0;i<options.Count;i++) child.Add(Verb.SelectCard,seat,GameRef.OfCard(options[i],i));
            child.SealForTest();
            _encoder!.EncodeDecision(child,BitConverter.ToInt32(original,20),BitConverter.ToInt32(original,24),BitConverter.ToInt32(original,52));
            byte[] bytes=_encoder.Payload.ToArray();
            followups[name]=new JsonObject { ["frame"]=Convert.ToBase64String(bytes),
                ["labels"]=new JsonArray(Enumerable.Range(0,child.Actions.Count).Select(i=>(JsonNode?)JsonValue.Create(Labels.Of(child,i))).ToArray()) };
        }
        if (upgrade)
        {
            var cards=deck.Where(c=>c.IsUpgradable).ToList();
            Encode("upgrade",CardSelectKind.DeckUpgrade,cards);
            if(cards.Count==0) followups["upgrade"]=new JsonObject { ["frame"]=Convert.ToBase64String(original),["labels"]=new JsonArray(),["empty"]=true };
        }
        if (upgrade) yield return 0;
        if (remove) { Encode("remove",CardSelectKind.DeckRemoval,deck.Where(c=>c.IsRemovable).ToList());yield return 0; }
        if (parent.Context is EventContext ec)
        {
            foreach (EventOptionInfo button in ec.Options)
            {
                if (!button.Legal || button.IsLocked || button.WasChosen || button.Synthesized) continue;
                var rule=EnchantRule(button.TextKey);
                if (rule == null) continue;
                var (expected,amountKey,fixedAmount,type)=rule.Value;
                EnchantmentModel? enchantment=ResolveEventEnchantment(button.TextKey,button.Models);
                if (enchantment==null) continue;
                int amount=fixedAmount;
                if (amountKey != null)
                {
                    var values=button.Vars.Concat(ec.PageVars).Where(v=>v.Key==amountKey).ToList();
                    if (values.Count==0 || values.Select(v=>v.Value).Distinct().Count()!=1) continue;
                    amount=values[0].Value;
                }
                if (amount<=0) continue;
                // A curse granted before selection must not introduce another
                // eligible target that is absent from the current public deck.
                if (ec.EventId=="GRAVE_OF_THE_FORGOTTEN" && button.Cards.Any(c=>enchantment.CanEnchant(c))) continue;
                var cards=deck.Where(c=>(type==null || c.Type==type) && enchantment.CanEnchant(c)).ToList();
                Encode("enchant:"+button.Index,CardSelectKind.DeckEnchant,cards,enchantment,amount);
                yield return 0;
            }
        }
        meta["followups"]=followups;
        foreach(var step in RestPreviews.Steps(parent,original,meta,_encoder!,_classEncoder!)) yield return step;
        foreach(var step in RewardPreviews.Steps(parent,original,meta,_encoder!)) yield return step;
        foreach(var step in PublicPreviews.Steps(parent,original,meta,_encoder!,_classEncoder!)) yield return step;
    }

    internal static EnchantmentModel? ResolveEventEnchantment(string key,IEnumerable<AbstractModel> models)
    {
        var rule=EnchantRule(key);
        if(rule is null)return null;
        // EnchantmentModel.HoverTip is a text/icon HoverTip and usually has no
        // CanonicalModel, so the original EventOptionInfo.Models can be empty.
        // These exact event keys were checked against their game callbacks.
        // Use their known public enchantment, never guess from localized text.
        string expected=rule.Value.Enchantment;
        return models.OfType<EnchantmentModel>().FirstOrDefault(e=>e.Id.Entry==expected)
            ?? ModelDb.DebugEnchantments.FirstOrDefault(e=>e.Id.Entry==expected);
    }

    // Verified v0.114.0 event selection filters: these use CanEnchant; only
    // SelfHelpBook additionally restricts CardType. Never invoke event actions.
    private static (string Enchantment,string? AmountKey,int Amount,CardType? Type)? EnchantRule(string key) => key switch
    {
        "SELF_HELP_BOOK.pages.INITIAL.options.READ_THE_BACK" => ("SHARP","Enchantment1Amount",2,CardType.Attack),
        "SELF_HELP_BOOK.pages.INITIAL.options.READ_PASSAGE" => ("NIMBLE","Enchantment2Amount",2,CardType.Skill),
        "SELF_HELP_BOOK.pages.INITIAL.options.READ_ENTIRE_BOOK" => ("SWIFT","Enchantment3Amount",2,CardType.Power),
        "FIELD_OF_MAN_SIZED_HOLES.pages.INITIAL.options.ENTER_YOUR_HOLE" => ("PERFECT_FIT",null,1,null),
        "GRAVE_OF_THE_FORGOTTEN.pages.INITIAL.options.CONFRONT" => ("SOULS_POWER",null,1,null),
        "SAPPHIRE_SEED.pages.INITIAL.options.PLANT" => ("SOWN",null,1,null),
        "SPIRALING_WHIRLPOOL.pages.INITIAL.options.OBSERVE" => ("SPIRAL",null,1,null),
        "STONE_OF_ALL_TIME.pages.INITIAL.options.PUSH" => ("VIGOROUS","PushVigorousAmount",0,null),
        "SYMBIOTE.pages.INITIAL.options.APPROACH" => ("CORRUPTED",null,1,null),
        "WATERLOGGED_SCRIPTORIUM.pages.INITIAL.options.PRICKLY_SPONGE" => ("STEADY",null,1,null),
        "WATERLOGGED_SCRIPTORIUM.pages.INITIAL.options.TENTACLE_QUILL" => ("STEADY",null,1,null),
        "WOOD_CARVINGS.pages.INITIAL.options.SNAKE" => ("SLITHER",null,1,null),
        _ => null
    };
}
