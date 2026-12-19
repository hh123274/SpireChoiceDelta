namespace SpireChoiceDelta;

// Explicit dependencies of the supported pickup recipes. Unknown pickup
// callbacks and random relic chains retain the complete public catalog: their
// possible children can introduce any of these requirements.
internal sealed class PreviewNeeds
{
    internal bool Full { get; private set; }
    internal bool CardPools { get; private set; }
    internal bool TransformPools { get; private set; }
    internal bool PotionPool { get; private set; }
    internal HashSet<string> Cards { get; } = new(StringComparer.Ordinal);
    internal HashSet<string> Potions { get; } = new(StringComparer.Ordinal);
    internal HashSet<string> Targets { get; } = new(StringComparer.Ordinal);
    internal bool WantsTarget(string key) => Full || Targets.Contains(key);
    internal static PreviewNeeds Everything() => new() { Full=true,CardPools=true,TransformPools=true,PotionPool=true };
    internal static PreviewNeeds RandomTransform() => new() { TransformPools=true };
    internal static PreviewNeeds Amalgamator()
    {
        var needs=new PreviewNeeds();
        needs.Cards.UnionWith(new[]{"ULTIMATE_STRIKE","ULTIMATE_DEFEND"});
        needs.Targets.UnionWith(new[]{"AMALGAMATOR_STRIKES","AMALGAMATOR_DEFENDS"});
        return needs;
    }

    internal static PreviewNeeds ForRelics(IEnumerable<(string Name,bool HasPickup)> relics)
    {
        var needs=new PreviewNeeds();
        foreach(var (name,hasPickup) in relics)
        {
            switch(name)
            {
                case "NEOWS_TORMENT": needs.Cards.Add("NEOWS_FURY");break;
                case "JEWELRY_BOX": needs.Cards.Add("APOTHEOSIS");break;
                case "DOWSING_ROD": needs.Cards.Add("DOWSING");break;
                case "BLOOD_SOAKED_ROSE": needs.Cards.Add("ENTHRALLED");break;
                case "STORYBOOK": needs.Cards.Add("BRIGHTEST_FLAME");break;
                case "TANXS_WHISTLE": needs.Cards.Add("WHISTLE");break;
                case "PAELS_HORN": needs.Cards.Add("RELAX");break;
                case "NEOWS_SACRIFICE": needs.Cards.Add("GUILTY");needs.Potions.Add("AMBERGRIS");break;
                case "SERE_TALON": needs.Cards.Add("WISH");break;
                case "CURSED_PEARL": needs.Cards.Add("GREED");break;
                case "PRESERVED_FOG": needs.Cards.Add("FOLLY");needs.Targets.Add("remove");break;
                case "BIIIG_HUG":case "EMPTY_CAGE":case "PRECISE_SCISSORS":case "PRECARIOUS_SHEARS":
                    needs.Targets.Add("remove");break;
                case "PAELS_TOOTH":break; // Temporary storage has no permanent removal targets.
                case "WAR_PAINT":case "WHETSTONE":case "SAND_CASTLE":case "POMANDER":case "YUMMY_COOKIE":case "FRAGRANT_MUSHROOM":
                    needs.Targets.Add("upgrade");needs.Targets.Add("downgrade");break;
                case "DOLLYS_MIRROR":needs.Targets.Add("clone");break;
                case "TRI_BOOMERANG":case "PAELS_GROWTH":case "PAELS_CLAW":case "NUTRITIOUS_SOUP":case "ELECTRIC_SHRYMP":
                case "BEAUTIFUL_BRACELET":case "GNARLED_HAMMER":case "KIFUDA":case "PUNCH_DAGGER":case "ROYAL_STAMP":
                case "NEOWS_TALISMAN":case "ARCHAIC_TOOTH":case "CLAWS":needs.Targets.Add(name);break;
                case "LEAFY_POULTICE":needs.Targets.Add(name);goto case "NEW_LEAF";
                case "NEW_LEAF":case "ASTROLABE":case "PANDORAS_BOX":
                    needs.TransformPools=true;needs.Targets.Add("transform");break;
                case "HEFTY_TABLET":needs.Cards.Add("INJURY");needs.CardPools=true;break;
                case "CAULDRON":case "PHIAL_HOLSTER":case "ALCHEMICAL_COFFER":needs.PotionPool=true;break;
                case "DISTINGUISHED_CAPE":needs.Cards.Add("APPARITION");needs.CardPools=true;break;
                case "LOST_COFFER":needs.CardPools=true;needs.PotionPool=true;break;
                case "ORRERY":case "ARCANE_SCROLL":case "LEAD_PAPERWEIGHT":case "MASSIVE_SCROLL":
                case "GLASS_EYE":case "KALEIDOSCOPE":case "SEA_GLASS":needs.CardPools=true;break;
                // These consume only the offered item's public state, or add a
                // specifically initialized model collected by PublicPreviews.
                case "DUSTY_TOME":case "TOUCH_OF_OROBAS":case "FUR_COAT":case "PAELS_LEGION":
                case "SILKEN_TRESS":case "GOLDEN_PEARL":case "SIGNET_RING":case "OLD_COIN":
                case "NUTRITIOUS_OYSTER":case "LOOMING_FRUIT":case "MANGO":case "FAKE_MANGO":case "PEAR":case "STRAWBERRY":
                case "BIG_MUSHROOM":case "LEES_WAFFLE":case "FAKE_LEES_WAFFLE":case "POTION_BELT":break;
                case "SMALL_CAPSULE":case "LARGE_CAPSULE":case "NEOWS_BONES":case "CALLING_BELL":case "TOY_BOX":
                case "SCROLL_BOXES":return Everything();
                default:if(hasPickup)return Everything();break;
            }
        }
        return needs;
    }
}
