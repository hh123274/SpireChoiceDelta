using Godot;
using HarmonyLib;
using SpireAdvisor.Advisor;
using SpireAdvisor.Ui;

namespace SpireChoiceDelta;

internal static class HotkeyHints
{
    private static AdvisorLoop? _loop;
    private static long _revision=-1;

    internal static void Refresh(AdvisorLoop loop)
    {
        if(ReferenceEquals(_loop,loop) && _revision==Entry.Sampling.HotkeyRevision) return;
        _loop=loop;_revision=Entry.Sampling.HotkeyRevision;
        var config=SpireAdvisor.Entry.Config;
        var hud=(Hud?)AccessTools.Field(typeof(AdvisorLoop),"_hud").GetValue(loop);
        string key=Entry.Sampling.SettingsHotkey;
        hud?.SetKeysHint(config.DetailKey,config.ToggleKey,key=="None"?"未绑定":key);
        if(AccessTools.Field(typeof(AdvisorLoop),"_settings").GetValue(loop) is SettingsPanel settings &&
            AccessTools.Field(typeof(SettingsPanel),"_panel").GetValue(settings) is Control panel)
            UpdateWindow(panel,key);
    }

    private static void UpdateWindow(Node root,string key)
    {
        foreach(var child in root.GetChildren())
        {
            if(child is Label label && (label.HasMeta("choice_settings_key_hint") || label.Text.EndsWith(" / Esc",StringComparison.Ordinal)))
            {
                label.SetMeta("choice_settings_key_hint",true);
                label.Text=key=="None"?"Esc":key+" / Esc";
            }
            UpdateWindow(child,key);
        }
    }
}
