using System.Text.Json.Nodes;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Relics;
using MegaCrit.Sts2.Core.Entities.Merchant;
using MegaCrit.Sts2.Core.Factories;
using MegaCrit.Sts2.Core.Hooks;
using MegaCrit.Sts2.Core.Map;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Models.Events;
using MegaCrit.Sts2.Core.Models.Relics;
using MegaCrit.Sts2.Core.Models.RelicPools;
using MegaCrit.Sts2.Core.Rewards;
using MegaCrit.Sts2.Core.Rooms;
using MegaCrit.Sts2.Core.Runs;
using MegaCrit.Sts2.Core.Odds;
using SpireAdvisor.Decisions;
using SpireHost.Driver;
using SpireHost.Obs.Encoding;

namespace SpireChoiceDelta;

// Only catalog/eligibility reads and temporary encoder previews. No Populate,
// reward generators, event callbacks, Obtain commands, or game RNG are called.
internal static class PublicPreviews
{
    internal static bool IsAmalgamatorSelection(Decision decision)=>decision.Kind==DecisionKind.CardSelect &&
        decision.Context is CardSelectContext { Kind:CardSelectKind.DeckRemoval } &&
        decision.Episode.Run.CurrentRoom is EventRoom { LocalMutableEvent:Amalgamator };

    internal static void Add(Decision parent, byte[] original, JsonObject meta, ObsEncoder encoder, ObsEncoder classes)
    { foreach(var _ in Steps(parent,original,meta,encoder,classes)) { } }

    internal static IEnumerable<int> Steps(Decision parent, byte[] original, JsonObject meta, ObsEncoder encoder, ObsEncoder classes)
    {
        bool randomTransform=parent.Kind==DecisionKind.CardSelect && parent.Context is CardSelectContext { Kind:CardSelectKind.DeckTransform,CardToTransformation:null };
        bool amalgamatorSelection=IsAmalgamatorSelection(parent);
        if(parent.Kind is not (DecisionKind.Event or DecisionKind.Shop or DecisionKind.Reward or DecisionKind.Treasure) && !randomTransform && !amalgamatorSelection) yield break;
        if(parent.Context is RewardContext rewardOnly && !rewardOnly.Set.Rewards.OfType<RelicReward>().Any()) yield break;
        var player=parent.Episode.Run.Players[parent.ActingSeat];
        var run=parent.Episode.Run;
        var deck=PileType.Deck.GetPile(player).Cards;
        int seat=parent.ActingSeat;
        JsonObject data=new(),pools=new();
        data["pools"]=pools;meta["public"]=data;
        if(amalgamatorSelection && parent.Context is CardSelectContext selection)
        {
            meta["selection_amalgamator"]=true;
            // The game's two methods use this exact removal prompt/count and
            // filter Basic removable Strike/Defend cards. SourceModel is null
            // in the native FromDeckForRemoval wrapper, so do not infer it.
            if(selection.PromptTable=="card_selection" && selection.PromptKey=="TO_REMOVE" && selection.RawMin==2 && selection.RawMax==2 && selection.Options.Count>0)
            {
                bool Match(CardTag tag)=>selection.Options.All(c=>c.Rarity==CardRarity.Basic&&c.Tags.Contains(tag)&&c.IsRemovable);
                if(Match(CardTag.Strike)) meta["selection_followup_card"]="ULTIMATE_STRIKE";
                else if(Match(CardTag.Defend)) meta["selection_followup_card"]="ULTIMATE_DEFEND";
            }
        }
        if(parent.Context is EventContext { Event:TheArchitect } endingDialogue)
            data["architect_dialogue_options"]=new JsonArray(endingDialogue.Options
                .Where(o=>o.TextKey.StartsWith("THE_ARCHITECT.dialogue.",StringComparison.Ordinal))
                .Select(o=>(JsonNode?)JsonValue.Create(o.Index)).ToArray());
        if(randomTransform)
        {
            meta["selection_random_transform"]=true;
            meta["selection_transform_upgraded"]=TransformContext.UpgradesRandomResult((CardSelectContext)parent.Context!);
        }
        string Encode(Decision decision)
        {
            decision.SealForTest();
            encoder.EncodeDecision(decision,BitConverter.ToInt32(original,20),BitConverter.ToInt32(original,24),BitConverter.ToInt32(original,52));
            return Convert.ToBase64String(encoder.Payload.ToArray());
        }
        JsonArray Names(IEnumerable<AbstractModel> models)=>new(models.Select(m=>(JsonNode?)JsonValue.Create(m.Id.Entry)).ToArray());
        List<CardModel> Unlocked(CardPoolModel pool)=>((IEnumerable<CardModel>)HarmonyLib.AccessTools.Method(typeof(CardFactory),"FilterForRun").Invoke(null,
            new object[]{run,pool.GetUnlockedCards(player.UnlockState,((IRunState)run).CardMultiplayerConstraint)})!).DistinctBy(c=>c.Id).ToList();
        var offered=new List<RelicModel>();
        if(parent.Context is EventContext eventContext)
        {
            // Actual option relics carry initialized ancient choices; hover tips
            // often contain only their canonical template (or omit it entirely).
            offered.AddRange(eventContext.Options.Select(o=>o.Relic).OfType<RelicModel>());
            offered.AddRange(eventContext.Options.SelectMany(o=>o.Models).OfType<RelicModel>());
        }
        if(parent.Context is RewardContext rewardContext) offered.AddRange(rewardContext.Set.Rewards.OfType<RelicReward>().Select(r=>r.Relic).OfType<RelicModel>());
        if(parent.Context is TreasureContext treasureContext) offered.AddRange(treasureContext.Relics);
        if(parent.Context is ShopContext shopContext) offered.AddRange(shopContext.Inventory.AllEntries.OfType<MerchantRelicEntry>().Where(e=>e.IsStocked).Select(e=>e.Model).OfType<RelicModel>());
        offered=offered.DistinctBy(r=>r.Id).ToList();
        // Events retain the complete catalog until their full compound recipe
        // is known. Unknown pickup overrides and random relic children do too.
        var needs=parent.Kind==DecisionKind.Event ? PreviewNeeds.Everything() :
            randomTransform ? PreviewNeeds.RandomTransform() :
            amalgamatorSelection ? PreviewNeeds.Amalgamator() :
            PreviewNeeds.ForRelics(offered.Select(r=>(r.Id.Entry,
                r.GetType().GetMethod("AfterObtained",Type.EmptyTypes)?.DeclaringType!=typeof(RelicModel))));
        var available=new List<CardModel>();
        if(needs.CardPools) foreach(var pool in player.UnlockState.CharacterCardPools.Append(player.Character.CardPool).Concat(ModelDb.AllSharedCardPools).DistinctBy(p=>p.Id))
        {
            var cards=Unlocked(pool);
            pools[pool.Id.Entry]=Names(cards);
            available.AddRange(cards.Where(c=>c.Rarity is CardRarity.Basic or CardRarity.Common or CardRarity.Uncommon or CardRarity.Rare || c.Type==CardType.Curse));
            yield return 0;
        }
        data["character_pool"]=player.Character.CardPool.Id.Entry;
        data["other_character_pools"]=new JsonArray(player.UnlockState.CharacterCardPools.Where(p=>p.Id!=player.Character.CardPool.Id).Select(p=>(JsonNode?)JsonValue.Create(p.Id.Entry)).ToArray());
        data["starting_strikes"]=Names(player.Character.StartingDeck.Where(c=>c.Tags.Contains(CardTag.Strike)));
        data["starting_defends"]=Names(player.Character.StartingDeck.Where(c=>c.Tags.Contains(CardTag.Defend)));
        pools["curses"]=Names(available.Where(c=>c.Type==CardType.Curse&&c.CanBeGeneratedByModifiers));
        pools["MULTIPLAYER_CARD_POOL"]=Names(available.Where(c=>(c.Pool.Id==player.Character.CardPool.Id||c.Pool.Id.Entry=="COLORLESS_CARD_POOL")&&c.MultiplayerConstraint==CardMultiplayerConstraint.MultiplayerOnly));
        data["character_relic_pool"]=player.Character.RelicPool.Id.Entry;
        JsonObject odds=new();
        foreach(var rarity in new[]{CardRarity.Common,CardRarity.Uncommon,CardRarity.Rare})
            odds[rarity.ToString()]=(float)HarmonyLib.AccessTools.Method(typeof(CardRarityOdds),"GetBaseOdds").Invoke(null,new object[]{CardRarityOddsType.RegularEncounter,rarity})!;
        data["card_odds"]=odds;
        var eventRelics=new List<RelicModel>();
        if(parent.Kind==DecisionKind.Event)
        {
            // These are fixed public catalogs, not the event's hidden rolls.
            var forgottenCards=(CardModel[])HarmonyLib.AccessTools.Property(typeof(TrashHeap),"Cards").GetValue(null)!;
            var forgottenRelics=(RelicModel[])HarmonyLib.AccessTools.Property(typeof(TrashHeap),"Relics").GetValue(null)!;
            var dolls=((System.Collections.IEnumerable)HarmonyLib.AccessTools.Field(typeof(DollRoom),"_dolls").GetValue(null)!).Cast<object>()
                .Select(d=>(RelicModel)HarmonyLib.AccessTools.Field(d.GetType(),"relic").GetValue(d)!).ToList();
            available.AddRange(forgottenCards);
            pools["forgotten_cards"]=Names(forgottenCards);
            pools["forgotten_relics"]=Names(forgottenRelics);
            pools["dolls"]=Names(dolls);
            eventRelics.AddRange(forgottenRelics);eventRelics.AddRange(dolls);
        }
        if(parent.Context is EventContext courierContext && PotionCourierInfo(courierContext,p=>Hook.ShouldProcurePotion(run,null,p,player)) is {} courierInfo)
            data["potion_courier"]=courierInfo;
        if(parent.Context is EventContext { Event:TinkerTime tinker })
            // This getter only reads the type the player already selected.
            // Rider text describes the crafted card, not immediate player buffs.
            data["tinker_time"]=new JsonObject { ["chosen_card_type"]=
                ((CardType)HarmonyLib.AccessTools.Property(typeof(TinkerTime),"ChosenCardType").GetValue(tinker)!).ToString() };
        if(parent.Context is EventContext { Event:WuppyInTrouble wuppyEvent } wuppyContext)
        {
            JsonObject gifts=new();data["event_relics"]=gifts;
            foreach(var option in wuppyContext.Options.Where(o=>o.Index>=0&&!o.IsLocked))
            {
                string? hpVar=WuppyHpVariable(option.TextKey);
                if(hpVar is null) continue;
                int hp=wuppyEvent.DynamicVars[hpVar].IntValue;
                var wuppy=InitializedWuppy(hp);wuppy.Owner=player;
                // Both buttons have the same relic ID but different initialized
                // HP. Keep per-option frames instead of the name-keyed catalog.
                TreasureContext context=new() { Relics=new List<RelicModel>{wuppy} };
                Decision child=new(DecisionKind.Treasure,null,seat,(int)TreasurePhase.Relic,context) { Episode=parent.Episode };
                child.Add(Verb.ChooseOption,seat,GameRef.OfTreasureRelic(wuppy,0));
                gifts[option.Index.ToString()]=new JsonObject { ["key"]=option.TextKey,["relic"]="WUPPY",
                    ["hp"]=hp,["frame"]=Encode(child) };
                yield return 0;
            }
        }
        if(offered.Any(r=>r is FurCoat))
            data["fur_coat_nodes"]=new JsonArray(run.Map.GetAllMapPoints()
                .Where(p=>p.PointType is MapPointType.Monster or MapPointType.Elite && !p.Quests.Any(q=>q is FurCoat))
                .Select(p=>(JsonNode?)new JsonArray(p.coord.row,p.coord.col)).ToArray());
        if(parent.Context is EventContext { Event:TheFutureOfPotions future } futureContext)
        {
            JsonObject rewards=new();data["future_potions"]=rewards;
            // Read only the map already used to draw the buttons. The game's
            // PotionToCardType accessor would consume RNG if a key were missing.
            var types=(Dictionary<PotionModel,CardType>?)HarmonyLib.AccessTools.Field(typeof(TheFutureOfPotions),"_cardTypes").GetValue(future);
            if(types is not null) foreach(var option in futureContext.Options)
            {
                if(option.Index<0 || option.TextKey!="THE_FUTURE_OF_POTIONS.pages.INITIAL.options.POTION") continue;
                var potion=player.Potions.ElementAtOrDefault(option.Index);
                if(potion is null || !types.TryGetValue(potion,out var cardType) || cardType==CardType.None) continue;
                int slot=Enumerable.Range(0,player.PotionSlots.Count).FirstOrDefault(i=>ReferenceEquals(player.PotionSlots[i],potion),-1);
                if(slot<0) continue;
                var rarity=HarmonyLib.AccessTools.Method(typeof(TheFutureOfPotions),"GetCardRarity").Invoke(future,new object[]{potion});
                rewards[option.Index.ToString()]=new JsonObject { ["slot"]=slot,["potion"]=potion.Id.Entry,["card_type"]=cardType.ToString(),["rarity"]=rarity!.ToString() };
            }
        }
        if(parent.Context is EventContext { Event:StoneOfAllTime stone } stoneContext)
        {
            // This property only returns the potion already chosen for the
            // visible option. Do not regenerate options or reroll its choice.
            var potion=(PotionModel?)HarmonyLib.AccessTools.Property(typeof(StoneOfAllTime),"DrinkAndLiftPotion").GetValue(stone);
            if(potion is not null)
            {
                int slot=Enumerable.Range(0,player.PotionSlots.Count).FirstOrDefault(i=>ReferenceEquals(player.PotionSlots[i],potion),-1);
                if(slot>=0)
                {
                    JsonObject payments=new();data["potion_payments"]=payments;
                    foreach(var option in stoneContext.Options.Where(o=>o.TextKey=="STONE_OF_ALL_TIME.pages.INITIAL.options.LIFT"))
                        payments[option.Index.ToString()]=new JsonObject { ["slot"]=slot,["potion"]=potion.Id.Entry };
                }
            }
        }
        JsonObject specified=new();data["specified"]=specified;
        foreach(var item in offered)
        {
            if(item is DustyTome tome && tome.AncientCard is {} id)
            { available.Add(ModelDb.GetById<CardModel>(id));specified[item.Id.Entry]=new JsonObject { ["card"]=id.Entry }; }
            if(item is SeaGlass glass && glass.CharacterId is not null)
                specified[item.Id.Entry]=new JsonObject { ["pool"]=ModelDb.GetById<CharacterModel>(glass.CharacterId).CardPool.Id.Entry };
            if(item is TouchOfOrobas touch && touch.StarterRelic is {} oldId && touch.UpgradedRelic is {} newId)
                specified[item.Id.Entry]=new JsonObject { ["old"]=oldId.Entry,["new"]=newId.Entry };
        }
        // Named gifts are allowed regardless of unlock status: the effect itself
        // explicitly grants them. They are not added to random reward pools.
        var fixedNames=new HashSet<string>(new[]{"NEOWS_FURY","APOTHEOSIS","DOWSING","ENTHRALLED","BRIGHTEST_FLAME","WHISTLE",
            "RELAX","GUILTY","WISH","GREED","FOLLY","APPARITION","CURSE_OF_THE_BELL","INJURY","WRITHE","DOUBT","REGRET","BAD_LUCK","MAUL","ULTIMATE_STRIKE","ULTIMATE_DEFEND"});
        available.AddRange(ModelDb.AllCards.Where(c=>(needs.Full?fixedNames:needs.Cards).Contains(c.Id.Entry)));
        if(needs.Full) available.AddRange(player.Character.StartingDeck);
        // Include named card hover tips from the actual buttons (e.g. Dusty Tome).
        if(parent.Context is EventContext ec) available.AddRange(ec.Options.SelectMany(o=>o.Cards));
        // Each removed card supplies its own pool for this valuation rule.
        // Keep the game's eligibility filters, without the special-card
        // fallback to a different colorless pool.
        JsonObject transforms=new();data["transforms"]=transforms;
        if(needs.TransformPools) foreach(var batch in deck.Where(c=>c.IsTransformable && c.Type!=CardType.Curse).DistinctBy(c=>c.Id).Chunk(PreviewBatches.Size))
        {
            foreach(var card in batch)
            {
                try
                {
                    var source=card.Pool.GetUnlockedCards(player.UnlockState,((IRunState)run).CardMultiplayerConstraint)
                        .Where(c=>c.Type!=CardType.Curse && c.Pool.Id==card.Pool.Id);
                    var candidates=((IEnumerable<CardModel>)HarmonyLib.AccessTools.Method(typeof(CardFactory),"GetFilteredTransformationOptions")
                        .Invoke(null,new object[]{card,source,false})!).ToList();
                    transforms[card.Id.Entry]=Names(candidates);
                    available.AddRange(candidates);
                }
                catch(Exception e)
                {
                    transforms[card.Id.Entry]=new JsonArray();
                    Entry.Log("Same-pool transform preview unavailable: "+card.Id.Entry+"; "+e.GetBaseException().Message);
                }
            }
            yield return 0;
        }
        var unique=available.DistinctBy(c=>c.Id).OrderBy(c=>c.Id.Entry,StringComparer.Ordinal).ToList();
        JsonArray cardsData=new();data["cards"]=cardsData;
        void CardBatch(IEnumerable<CardModel> chunk,bool upgraded)
        {
            var copies=new List<CardModel>();
            try
            {
                foreach(var canonical in chunk)
                {
                    // These are base catalog templates. Event card tips may be
                    // mutable instances, while CreateCard requires canonical.
                    var card=run.CreateCard(ModelDb.GetById<CardModel>(canonical.Id),player);copies.Add(card);
                    if(upgraded && card.IsUpgradable) card.UpgradeInternal();
                    ApplyEggs(card,player.Relics);
                }
                CardSelectContext context=new() { Kind=CardSelectKind.ChooseACard,Player=player,Options=copies,
                    MinSelect=1,MaxSelect=1,RawMin=1,RawMax=1,InstanceCount=copies.Count,OptionPicked=new int[copies.Count] };
                Decision child=new(DecisionKind.CardSelect,null,seat,(int)CardSelectKind.ChooseACard,context) { Episode=parent.Episode };
                for(int i=0;i<copies.Count;i++) child.Add(Verb.SelectCard,seat,GameRef.OfCard(copies[i],i));
                cardsData.Add(new JsonObject { ["frame"]=Encode(child),["upgraded"]=upgraded });
            }
            finally { foreach(var card in copies) run.RemoveCard(card); }
        }
        foreach(bool upgraded in new[]{false,true})
            foreach(var step in PreviewBatches.Steps(unique,PreviewBatches.Size,chunk=>CardBatch(chunk,upgraded),
                (card,error)=>Entry.Log("Public card preview unavailable: "+card.Id.Entry+"; "+error.Message))) yield return step;
        var owned=player.Relics.Select(r=>r.Id).ToHashSet();
        var regular=needs.Full ? ModelDb.RelicPool<SharedRelicPool>().GetUnlockedRelics(player.UnlockState)
            .Concat(player.Character.RelicPool.GetUnlockedRelics(player.UnlockState))
            .Where(r=>r.Rarity is RelicRarity.Common or RelicRarity.Uncommon or RelicRarity.Rare)
            .Where(r=>!owned.Contains(r.Id)&&r.IsAllowed(run)).DistinctBy(r=>r.Id).ToList() : new List<RelicModel>();
        pools["relics"]=Names(regular);
        var neow=needs.Full ? (IEnumerable<RelicModel>)HarmonyLib.AccessTools.Method(typeof(NeowsBones),"GetValidRelics").Invoke(null,new object[]{player})! : Enumerable.Empty<RelicModel>();
        var neowList=neow.Where(r=>!owned.Contains(r.Id)).DistinctBy(r=>r.Id).ToList();
        pools["neow"]=Names(neowList);
        var extra=offered.OfType<TouchOfOrobas>().Where(r=>r.UpgradedRelic is not null).Select(r=>ModelDb.GetById<RelicModel>(r.UpgradedRelic!));
        var relics=offered.Concat(regular).Concat(neowList).Concat(extra).Concat(eventRelics).DistinctBy(r=>r.Id).ToList();
        JsonArray relicData=new();data["relics"]=relicData;
        int room=160-run.Players.Sum(p=>p.Relics.Count);
        void RelicBatch(IEnumerable<RelicModel> chunk)
        {
            var copies=chunk.Select(CloneRelic).ToList();JsonObject counters=new();
            foreach(var relic in copies) { relic.Owner=player;counters[relic.Id.Entry]=relic.ShowCounter?relic.DisplayAmount:-1; }
            TreasureContext context=new() { Relics=copies };
            Decision child=new(DecisionKind.Treasure,null,seat,(int)TreasurePhase.Relic,context) { Episode=parent.Episode };
            for(int i=0;i<copies.Count;i++) child.Add(Verb.ChooseOption,seat,GameRef.OfTreasureRelic(copies[i],i));
            relicData.Add(new JsonObject { ["frame"]=Encode(child),["counters"]=counters });
        }
        if(room>0) foreach(var step in PreviewBatches.Steps(relics,Math.Min(PreviewBatches.Size,room),RelicBatch,
            (relic,error)=>Entry.Log("Public relic preview unavailable: "+relic.Id.Entry+"; "+error.Message))) yield return step;
        foreach(var step in PotionPreviews.Steps(parent,original,data,encoder,needs.PotionPool,
            ModelDb.AllPotions.Where(p=>needs.Full ? p.Id.Entry=="AMBERGRIS" : needs.Potions.Contains(p.Id.Entry)))) yield return step;
        JsonObject targets=new();data["targets"]=targets;
        List<Action> targetJobs=new();
        void Target(string key,CardSelectKind kind,IEnumerable<CardModel> source,EnchantmentModel? enchant=null,int amount=0,Func<CardModel,CardTransformation>? transform=null)
        {
            if(!needs.WantsTarget(key)) return;
            // Reuse the same capture's identical upgrade/removal child frame.
            if((key=="upgrade" || key=="remove") && meta["followups"]?[key] is {} ready)
            { targets[key]=ready.DeepClone();return; }
            targetJobs.Add(()=>
            {
            var list=source.ToList();
            if(list.Count==0) { targets[key]=new JsonObject { ["frame"]=Convert.ToBase64String(original),["labels"]=new JsonArray(),["empty"]=true };return; }
            Classes.Build(classes,parent.Episode,list,PileType.Deck,seat,false,out List<CardModel> choices,out List<int>? counts,out List<List<CardModel>> members);
            CardSelectContext context=new() { Kind=kind,Player=player,Options=choices,OptionCounts=counts,MinSelect=1,MaxSelect=1,RawMin=1,RawMax=1,
                InstanceCount=list.Count,OptionPicked=new int[choices.Count],Pile=PileType.Deck,Merged=true,Enchantment=enchant,EnchantmentAmount=amount,CardToTransformation=transform };
            Decision child=new(DecisionKind.CardSelect,null,seat,(int)kind,context) { Episode=parent.Episode };
            for(int i=0;i<choices.Count;i++) child.Add(Verb.SelectCard,seat,GameRef.OfCard(choices[i],i));
            targets[key]=new JsonObject { ["frame"]=Encode(child),["labels"]=new JsonArray(Enumerable.Range(0,child.Actions.Count).Select(i=>(JsonNode?)JsonValue.Create(Labels.Of(child,i))).ToArray()) };
            });
        }
        Target("upgrade",CardSelectKind.DeckUpgrade,deck.Where(c=>c.IsUpgradable));
        Target("remove",CardSelectKind.DeckRemoval,deck.Where(c=>c.IsRemovable));
        if(parent.Context is EventContext { Event:Amalgamator } || amalgamatorSelection)
        {
            Target("AMALGAMATOR_STRIKES",CardSelectKind.DeckRemoval,deck.Where(c=>c.Rarity==CardRarity.Basic&&c.Tags.Contains(CardTag.Strike)&&c.IsRemovable));
            Target("AMALGAMATOR_DEFENDS",CardSelectKind.DeckRemoval,deck.Where(c=>c.Rarity==CardRarity.Basic&&c.Tags.Contains(CardTag.Defend)&&c.IsRemovable));
        }
        Target("transform",CardSelectKind.DeckTransform,deck.Where(c=>c.IsTransformable && c.Type!=CardType.Curse));
        if(offered.Any(r=>r is DollysMirror))
            Target("clone",CardSelectKind.DeckTransform,deck.Where(c=>c.Type!=CardType.Quest),transform:card=>
            {
                var clone=card.CardScope!.CloneCard(card);
                try { ApplyEggs(clone,player.Relics);return new CardTransformation(card,clone); }
                catch { card.CardScope.RemoveCard(clone);throw; }
            });
        if(parent.Context is EventContext copyEvent && copyEvent.Options.Any(o=>o.TextKey=="REFLECTIONS.pages.INITIAL.options.SHATTER"))
            Target("duplicate",CardSelectKind.DeckTransform,deck,transform:card=>
            {
                var clone=card.CardScope!.CloneCard(card);
                try { ApplyEggs(clone,player.Relics);return new CardTransformation(card,clone); }
                catch { card.CardScope.RemoveCard(clone);throw; }
            });
        Target("downgrade",CardSelectKind.DeckTransform,deck.Where(c=>c.IsUpgraded),transform:card=>
        { var clone=card.CardScope!.CloneCard(card);try { clone.DowngradeInternal(1);return new CardTransformation(card,clone); } catch { card.CardScope.RemoveCard(clone);throw; } });
        var talisman=deck.Where(c=>c.Rarity==CardRarity.Basic).ToList();
        Target("NEOWS_TALISMAN",CardSelectKind.DeckUpgrade,new[]{talisman.LastOrDefault(c=>c.Tags.Contains(CardTag.Strike)),talisman.LastOrDefault(c=>c.Tags.Contains(CardTag.Defend))}.OfType<CardModel>().Where(c=>c.IsUpgradable));
        Target("LEAFY_POULTICE",CardSelectKind.DeckTransform,new[]{talisman.FirstOrDefault(c=>c.Tags.Contains(CardTag.Strike)),talisman.FirstOrDefault(c=>c.Tags.Contains(CardTag.Defend))}.OfType<CardModel>().Where(c=>c.IsTransformable));
        if(offered.Any(r=>r is ArchaicTooth))
        {
            var upgrades=(Dictionary<ModelId,CardModel>)HarmonyLib.AccessTools.Property(typeof(ArchaicTooth),"TranscendenceUpgrades").GetValue(null)!;
            var originalCard=deck.FirstOrDefault(c=>upgrades.ContainsKey(c.Id));
            Target("ARCHAIC_TOOTH",CardSelectKind.DeckTransform,new[]{originalCard}.OfType<CardModel>(),transform:card=>
            {
                var replacement=run.CreateCard(upgrades[card.Id],player);
                try
                {
                    if(card.IsUpgraded&&replacement.IsUpgradable) replacement.UpgradeInternal();
                    if(card.Enchantment is {} enchant) { var copy=(EnchantmentModel)enchant.MutableClone();replacement.EnchantInternal(copy,enchant.Amount);copy.ModifyCard(); }
                    ApplyEggs(replacement,player.Relics);return new CardTransformation(card,replacement);
                }
                catch { run.RemoveCard(replacement);throw; }
            });
        }
        foreach(var rule in new[]{("TRI_BOOMERANG","INSTINCT",1),("PAELS_GROWTH","CLONE",1),("PAELS_CLAW","GOOPY",1),
            ("NUTRITIOUS_SOUP","TEZCATARAS_EMBER",1),("ELECTRIC_SHRYMP","IMBUED",1),("BEAUTIFUL_BRACELET","SWIFT",2),
            ("GNARLED_HAMMER","SHARP",3),("KIFUDA","ADROIT",3),("PUNCH_DAGGER","MOMENTUM",5),("ROYAL_STAMP","ROYALLY_APPROVED",1)})
        {
            if(!needs.WantsTarget(rule.Item1))continue;
            var enchant=ModelDb.DebugEnchantments.First(e=>e.Id.Entry==rule.Item2);
            var list=deck.Where(c=>enchant.CanEnchant(c));
            if(rule.Item1=="NUTRITIOUS_SOUP") list=list.Where(c=>c.Rarity==CardRarity.Basic&&c.Tags.Contains(CardTag.Strike));
            int amount=rule.Item3;
            if(offered.FirstOrDefault(r=>r.Id.Entry==rule.Item1) is {} actual)
            {
                if(rule.Item1=="GNARLED_HAMMER") amount=actual.DynamicVars["SharpAmount"].IntValue;
                if(rule.Item1=="PUNCH_DAGGER") amount=actual.DynamicVars["Momentum"].IntValue;
                if(rule.Item1=="BEAUTIFUL_BRACELET") amount=actual.DynamicVars["Swift"].IntValue;
            }
            Target(rule.Item1,CardSelectKind.DeckEnchant,list,enchant,amount);
        }
        if(needs.WantsTarget("CLAWS"))
        {
        var maul=ModelDb.AllCards.First(c=>c.Id.Entry=="MAUL");
        Target("CLAWS",CardSelectKind.DeckTransform,deck.Where(c=>c.IsTransformable),transform:card=>
        {
            var replacement=run.CreateCard(maul,player);
            try
            {
                if(card.IsUpgraded&&replacement.IsUpgradable) replacement.UpgradeInternal();
                if(card.Enchantment is {} old && old.CanEnchant(replacement))
                { var copy=(EnchantmentModel)old.MutableClone();replacement.EnchantInternal(copy,old.Amount);copy.ModifyCard(); }
                ApplyEggs(replacement,player.Relics);
                return new CardTransformation(card,replacement);
            }
            catch { run.RemoveCard(replacement);throw; }
        });
        }
        foreach(var job in targetJobs) { job();yield return 0; }
        data["basis"]="按角色、解锁条件和公开可用条件筛选候选池；不读取游戏随机种子或隐藏遗物袋";
    }

    // Neow's public option list includes initialized mutable relics. ToMutable
    // asserts canonical; clone mutable inputs instead, preserving their public
    // fields while keeping the real event relic and its owner untouched.
    internal static RelicModel CloneRelic(RelicModel relic)=>relic.IsMutable?(RelicModel)relic.MutableClone():relic.ToMutable();

    internal static string? WuppyHpVariable(string key)=>key switch
    {
        "WUPPY_IN_TROUBLE.pages.INITIAL.options.HELP_IMMEDIATELY"=>"ImmediateWuppyHp",
        "WUPPY_IN_TROUBLE.pages.INITIAL.options.BE_CAUTIOUS"=>"CautiousWuppyHp",
        _=>null
    };

    internal static Wuppy InitializedWuppy(int hp)
    {
        if(hp<=0) throw new ArgumentOutOfRangeException(nameof(hp));
        var wuppy=(Wuppy)ModelDb.Relic<Wuppy>().ToMutable();
        // WuppyInTrouble sets MaxHp before Obtain. Outside combat the only
        // AfterObtained work is initializing CurrentHp to MaxHp (and status).
        // Reproduce that on a detached template, never call Obtain/AfterObtained.
        wuppy.MaxHp=hp;wuppy.CurrentHp=hp;
        return wuppy;
    }

    internal static JsonObject? PotionCourierInfo(EventContext context,Func<PotionModel,bool> canProcure)
    {
        if(context.Event is not PotionCourier courier) return null;
        var options=context.Options.Where(o=>o.Index>=0 && !o.IsLocked &&
            o.TextKey=="POTION_COURIER.pages.INITIAL.options.GRAB_POTIONS").ToList();
        if(options.Count!=1) return null;
        var option=options[0];var potions=option.Models.OfType<PotionModel>().ToList();
        if(potions.Count!=1 || potions[0].Id.Entry!="FOUL_POTION") return null;
        int count=courier.DynamicVars["FoulPotions"].IntValue;
        if(count<0) return null;
        // The tooltip exposes this fixed potion. Use a detached instance for
        // the read-only eligibility hook; do not generate or populate rewards.
        var potion=potions[0].IsMutable?(PotionModel)potions[0].MutableClone():potions[0].ToMutable();
        return new JsonObject { ["option_index"]=option.Index,["potion"]=potion.Id.Entry,
            ["count"]=count,["can_procure"]=canProcure(potion) };
    }

    internal static void ApplyEggs(CardModel card,IEnumerable<RelicModel> relics)
    {
        if(card.IsUpgradable&&relics.Any(r=>!r.IsUsedUp&&!r.IsMelted&&
            ((r is MoltenEgg&&card.Type==CardType.Attack&&card.CurrentUpgradeLevel<1)||
             (r is ToxicEgg&&card.Type==CardType.Skill)||(r is FrozenEgg&&card.Type==CardType.Power)))) card.UpgradeInternal();
    }
}
