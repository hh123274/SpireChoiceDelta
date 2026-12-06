using Godot;
using SpireAdvisor.Ui;

namespace SpireChoiceDelta;

/// <summary>Extends the existing F11 settings overlay with this mod's own section.</summary>
internal static class SamplingSettings
{
    private const string SectionName = "SpireChoiceDeltaSampling";

    // Harmony passes existing panel fields. This also runs at Show(), covering
    // panels constructed before our patch and keeping the section idempotent.
    internal static void Refresh(ScrollContainer ____scroll, float ____scale)
    {
        try
        {
            var config = Entry.Sampling;
            config.Reload();
            var body = ____scroll.GetChildren().OfType<VBoxContainer>().FirstOrDefault();
            if (body is null) return;
            var section = body.GetNodeOrNull<VBoxContainer>(SectionName);
            if (section is not null)
            {
                section.GetNode<SpinBox>("CountRow/SamplingCount").SetValueNoSignal(config.Count);
                DisplaySettings.Refresh(section, Math.Clamp(____scale, .65f, 1.8f));
                HotkeySettings.Refresh(section, Math.Clamp(____scale, .65f, 1.8f));
                return;
            }
            float scale = Math.Clamp(____scale, .65f, 1.8f);
            section = new VBoxContainer {
                Name = SectionName, SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
                MouseFilter = Control.MouseFilterEnum.Ignore
            };
            section.AddThemeConstantOverride("separation", (int)(6 * scale));
            body.AddChild(section);
            body.MoveChild(section, 0);
            Label title = Label(section, "SpireChoiceDelta 胜率预览", 14, scale);
            title.AddThemeColorOverride("font_color", new Color(.90f, .73f, .36f));
            var row = new HBoxContainer { Name = "CountRow", MouseFilter = Control.MouseFilterEnum.Ignore };
            row.AddThemeConstantOverride("separation", (int)(10 * scale));
            section.AddChild(row);
            Label(row, "抽样数量", 13, scale).SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
            var input = new SpinBox {
                Name = "SamplingCount", MinValue = SamplingConfig.MinimumCount,
                MaxValue = SamplingConfig.MaximumCount, Step = 1, Rounded = true,
                Value = config.Count, CustomMinimumSize = new Vector2(120 * scale, 28 * scale),
                TooltipText = $"默认 {SamplingConfig.DefaultCount}；范围 {SamplingConfig.MinimumCount}–{SamplingConfig.MaximumCount}"
            };
            input.AddThemeFontSizeOverride("font_size", (int)(13 * scale));
            if (Hud.BodyFont is {} inputFont)
            {
                input.AddThemeFontOverride("font", inputFont);
                input.GetLineEdit().AddThemeFontOverride("font", inputFont);
            }
            row.AddChild(input);
            var reset = new Button { Text = "恢复 16", FocusMode = Control.FocusModeEnum.All };
            reset.AddThemeFontSizeOverride("font_size", (int)(13 * scale));
            if (Hud.BodyFont is {} buttonFont) reset.AddThemeFontOverride("font", buttonFont);
            row.AddChild(reset);
            var status = Label(section, "修改后自动保存并重新计算当前胜率。", 12, scale);
            status.AutowrapMode = TextServer.AutowrapMode.WordSmart;
            Label(section, "数量越高，随机结果越稳定，计算耗时也越长。", 12, scale);
            status.TooltipText = config.Path;
            input.ValueChanged += value => {
                string? error = config.SetCount((int)value);
                status.Text = error is null ? "已保存，当前胜率将重新计算。" : "已生效，但配置保存失败：" + error;
            };
            reset.Pressed += () => input.Value = SamplingConfig.DefaultCount;
            DisplaySettings.Refresh(section,scale);
            HotkeySettings.Refresh(section,scale);
            section.AddChild(new HSeparator());
        }
        catch (Exception e) { Entry.Log("Sampling settings: " + e); }
    }

    private static Label Label(Node parent, string text, int size, float scale)
    {
        var label = new Label { Text = text, MouseFilter = Control.MouseFilterEnum.Ignore };
        label.AddThemeFontSizeOverride("font_size", Math.Max(10, (int)(size * scale)));
        if (Hud.BodyFont is {} font) label.AddThemeFontOverride("font", font);
        parent.AddChild(label);
        return label;
    }
}
