using SpireHost.Driver;

namespace SpireChoiceDelta;

// Copy scanner-owned lists before deferring preparation across game frames.
// Live models stay on the game thread; the next verified scan must still match
// the captured observation before any prepared metadata may be submitted.
internal static class DecisionSnapshots
{
    internal static Decision Copy(Decision source)
    {
        var copy=new Decision(source.Kind,source.Source,source.ActingSeat,source.SubKind,CopyContext(source.Context))
        { Episode=source.Episode,SeatMask=source.SeatMask,VerbMask=source.VerbMask,Sequence=source.Sequence,Nested=source.Nested };
        copy.Actions.AddRange(source.Actions);
        return copy;
    }

    private static object? CopyContext(object? value)
    {
        switch(value)
        {
            case ShopContext s: return new ShopContext { Inventory=s.Inventory,FakeMerchant=s.FakeMerchant };
            case RewardContext r: return new RewardContext { Set=r.Set,Terminal=r.Terminal };
            case CardRewardContext r: return new CardRewardContext { Reward=r.Reward,Options=r.Options.ToArray(),Alternatives=r.Alternatives.ToArray() };
            case RestContext r: return new RestContext { Options=r.Options.ToArray(),Successes=r.Successes };
            case TreasureContext t:
                var treasure=new TreasureContext { Room=t.Room,Relics=t.Relics.ToArray(),Awarded=t.Awarded.ToArray(),
                    GoldGained=t.GoldGained,Finished=t.Finished,Empty=t.Empty };
                treasure.SeatVotes.AddRange(t.SeatVotes);
                return treasure;
            case MapContext m:
                var map=new MapContext { Map=m.Map };
                map.Travelable.AddRange(m.Travelable);map.SeatVotes.AddRange(m.SeatVotes);
                return map;
            case CardSelectContext c:
                var cards=new CardSelectContext { Kind=c.Kind,Player=c.Player,Options=c.Options.ToArray(),OptionCounts=c.OptionCounts?.ToArray(),
                    MinSelect=c.MinSelect,MaxSelect=c.MaxSelect,Cancelable=c.Cancelable,CanSkip=c.CanSkip,
                    RequireManualConfirmation=c.RequireManualConfirmation,Prefs=c.Prefs,SourceModel=c.SourceModel,Pile=c.Pile,
                    InCombat=c.InCombat,Entry=c.Entry,ContextKind=c.ContextKind,RawMin=c.RawMin,RawMax=c.RawMax,
                    InstanceCount=c.InstanceCount,Merged=c.Merged,OptionPicked=c.OptionPicked.ToArray(),
                    Enchantment=c.Enchantment,EnchantmentAmount=c.EnchantmentAmount,CardToTransformation=c.CardToTransformation,
                    PromptTable=c.PromptTable,PromptKey=c.PromptKey,SortedByComparison=c.SortedByComparison,
                    OutsidePlayPhase=c.OutsidePlayPhase,DuringEnemyTurn=c.DuringEnemyTurn };
                cards.Picked.AddRange(c.Picked);cards.PickedOrdinals.AddRange(c.PickedOrdinals);
                return cards;
            case EventContext e:
                var events=new EventContext { Event=e.Event,Finished=e.Finished,EventId=e.EventId,PageKey=e.PageKey,
                    IsShared=e.IsShared,IsAncient=e.IsAncient };
                events.PageVars.AddRange(e.PageVars);events.SeatVotes.AddRange(e.SeatVotes);
                foreach(var o in e.Options)
                {
                    var option=new EventOptionInfo { Index=o.Index,Option=o.Option,TextKey=o.TextKey,IsLocked=o.IsLocked,
                        IsProceed=o.IsProceed,WasChosen=o.WasChosen,WillKillPlayer=o.WillKillPlayer,Legal=o.Legal,
                        Synthesized=o.Synthesized,Relic=o.Relic };
                    option.Vars.AddRange(o.Vars);option.Cards.AddRange(o.Cards);option.Models.AddRange(o.Models);
                    events.Options.Add(option);
                }
                return events;
            default:return value;
        }
    }
}
