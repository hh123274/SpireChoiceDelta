using Godot;
using SpireAdvisor.Ui;

namespace SpireChoiceDelta;

// Shared by Shift+F3, F11 and BaseLib. Each live section owns its subscription.
internal static class DisplaySettings
{
    private const string BoxName = "WinRateDisplaySettings";

    internal static void Refresh(VBoxContainer parent, float scale)
    {
        var existing = parent.GetNodeOrNull<VBoxContainer>(BoxName);
        if (existing is not null) return; // DisplayChanged keeps it synchronized.
        var config = Entry.Sampling;
        var box = new VBoxContainer { Name = BoxName, MouseFilter = Control.MouseFilterEnum.Ignore };
        box.AddThemeConstantOverride("separation", Math.Max(3, (int)(4 * scale)));
        parent.AddChild(box);
        var row = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        row.AddThemeConstantOverride("separation", (int)(10 * scale));
        box.AddChild(row);
        var title = new Label { Text = "胜率显示", SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        Style(title, scale); row.AddChild(title);
        var mode = new OptionButton { CustomMinimumSize = new Vector2(160 * scale, 28 * scale) };
        mode.AddItem("胜率变化", (int)WinRateMode.Delta);
        mode.AddItem("选择后胜率", (int)WinRateMode.AfterChoice);
        mode.TooltipText = "胜率变化：相对当前胜率的百分点变化。\n选择后胜率：采取该选项后的具体概率。";
        Style(mode, scale); row.AddChild(mode);
        var method = new CheckButton { Text = "显示计算方式", TooltipText =
            "在胜率右侧显示（抽样）、（平均）、（最优）、（直算）等；叠加与部分结果另行标注。" };
        Style(method, scale); box.AddChild(method);
        var status = new Label { Visible = false, AutowrapMode = TextServer.AutowrapMode.WordSmart,
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        Style(status, scale); box.AddChild(status);
        void Sync()
        {
            mode.Select((int)config.DisplayMode);
            method.SetPressedNoSignal(config.ShowCalculationMethod);
        }
        void Save()
        {
            string? error = config.SetDisplay((WinRateMode)mode.GetSelectedId(), method.ButtonPressed);
            status.Text = error is null ? "" : "已生效，但配置保存失败：" + error;
            status.Visible = error is not null;
            status.AddThemeColorOverride("font_color", WinRateDisplay.Negative);
        }
        mode.ItemSelected += _ => Save();
        method.Toggled += _ => Save();
        config.DisplayChanged += Sync;
        box.TreeExiting += () => config.DisplayChanged -= Sync;
        Sync();
    }

    private static void Style(Control control, float scale)
    {
        control.AddThemeFontSizeOverride("font_size", Math.Max(10, (int)(13 * scale)));
        if (Hud.BodyFont is {} font) control.AddThemeFontOverride("font", font);
        if (control is OptionButton choice && Hud.BodyFont is {} popupFont)
        {
            choice.GetPopup().AddThemeFontOverride("font", popupFont);
            choice.GetPopup().AddThemeFontSizeOverride("font_size", Math.Max(10, (int)(13 * scale)));
        }
    }
}
