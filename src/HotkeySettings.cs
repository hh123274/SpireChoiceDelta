using Godot;
using SpireAdvisor.Ui;

namespace SpireChoiceDelta;

// Node-owned callbacks disappear with the settings panel. There is no static
// configuration subscription retaining controls from an old game UI.
internal static class HotkeySettings
{
    private const string BoxName = "HotkeyConfiguration";
    private const string Dirty = "spire_choice_hotkey_dirty";
    private static readonly Color ErrorColor = new(.98f, .48f, .43f);
    private static readonly Color HelpColor = new(.72f, .75f, .77f);
    private static readonly Color SavedColor = new(.55f, .85f, .61f);

    internal static void Refresh(VBoxContainer section, float scale, bool force = false)
    {
        var box = section.GetNodeOrNull<VBoxContainer>(BoxName);
        if (box is null)
        {
            box = new VBoxContainer { Name = BoxName, MouseFilter = Control.MouseFilterEnum.Ignore };
            box.AddThemeConstantOverride("separation", Math.Max(3, (int)(5 * scale)));
            section.AddChild(box);
            Text(box, "快捷键", 13, scale);
            var help = Text(box, "输入键名，如 F3、Shift+F3、Ctrl+F11；None 表示关闭。\n按 Enter 或移开焦点后保存并生效；Esc 保留为关闭窗口。", 12, scale);
            help.AutowrapMode = TextServer.AutowrapMode.WordSmart;
            help.AddThemeColorOverride("font_color", HelpColor);
            AddBinding(box, "Toggle", "胜率显隐", "toggle_hotkey", () => Entry.Sampling.ToggleHotkey, scale);
            AddBinding(box, "Details", "详情显隐", "details_hotkey", () => Entry.Sampling.DetailsHotkey, scale);
            AddBinding(box, "Settings", "打开设置", "settings_hotkey", () => Entry.Sampling.SettingsHotkey, scale);
            var reset = new Button { Text = "恢复快捷键默认值", SizeFlagsHorizontal = Control.SizeFlags.ShrinkBegin };
            Style(reset, 12, scale);
            box.AddChild(reset);
            var resetStatus = Text(box, "", 12, scale);
            resetStatus.Name = "ResetStatus";
            resetStatus.AutowrapMode = TextServer.AutowrapMode.WordSmart;
            resetStatus.Visible = false;
            var controls = box;
            reset.Pressed += () =>
            {
                string? error = Entry.Sampling.ResetHotkeys();
                Update(controls, "Toggle", Entry.Sampling.ToggleHotkey, true);
                Update(controls, "Details", Entry.Sampling.DetailsHotkey, true);
                Update(controls, "Settings", Entry.Sampling.SettingsHotkey, true);
                resetStatus.Visible = true;
                resetStatus.Text = error is null ? "已恢复并保存：F3、Shift+F3、F11。" : error;
                resetStatus.AddThemeColorOverride("font_color", error is null ? SavedColor : ErrorColor);
            };
        }
        Update(box, "Toggle", Entry.Sampling.ToggleHotkey, force);
        Update(box, "Details", Entry.Sampling.DetailsHotkey, force);
        Update(box, "Settings", Entry.Sampling.SettingsHotkey, force);
    }

    private static void AddBinding(VBoxContainer box, string name, string title, string action, Func<string> current, float scale)
    {
        var group = new VBoxContainer { Name = name, MouseFilter = Control.MouseFilterEnum.Ignore };
        group.AddThemeConstantOverride("separation", Math.Max(2, (int)(2 * scale)));
        box.AddChild(group);
        var row = new HBoxContainer { Name = "Row", MouseFilter = Control.MouseFilterEnum.Ignore };
        row.AddThemeConstantOverride("separation", (int)(10 * scale));
        group.AddChild(row);
        Text(row, title, 13, scale).SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        var input = new LineEdit {
            Name = "Binding", Text = current(), MaxLength = 48,
            CustomMinimumSize = new Vector2(200 * scale, 28 * scale),
            TooltipText = "Ctrl / Alt / Shift / Meta + 键名；输入 None 关闭此快捷键。",
            SelectAllOnFocus = true
        };
        Style(input, 13, scale);
        input.SetMeta(Dirty, false);
        row.AddChild(input);
        var status = Text(group, "", 12, scale);
        status.Name = "Status";
        status.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        status.Visible = false;
        bool applying = false;
        void Submit()
        {
            if (applying || !input.GetMeta(Dirty, false).AsBool()) return;
            applying = true;
            try
            {
                string? error = Entry.Sampling.SetHotkey(action, input.Text);
                status.Visible = true;
                status.Text = error is null ? "已保存并生效：" + current() : error;
                status.AddThemeColorOverride("font_color", error is null ? SavedColor : ErrorColor);
                if (error is null)
                {
                    input.Text = current();
                    input.SetMeta(Dirty, false);
                }
            }
            finally { applying = false; }
        }
        input.TextChanged += value =>
        {
            if (applying) return;
            bool dirty = value != current();
            input.SetMeta(Dirty, dirty);
            status.Visible = dirty;
            status.Text = "编辑中，按 Enter 或移开焦点后保存。";
            status.AddThemeColorOverride("font_color", HelpColor);
            box.GetNode<Label>("ResetStatus").Visible = false;
        };
        input.TextSubmitted += _ =>
        {
            Submit();
            applying = true;
            try { input.ReleaseFocus(); }
            finally { applying = false; }
        };
        input.FocusExited += Submit;
    }

    private static void Update(VBoxContainer box, string name, string value, bool force = false)
    {
        var input = box.GetNode<LineEdit>(name + "/Row/Binding");
        if (!force && (input.HasFocus() || input.GetMeta(Dirty, false).AsBool())) return;
        if (input.Text != value) input.Text = value;
        input.SetMeta(Dirty, false);
        box.GetNode<Label>(name + "/Status").Visible = false;
    }

    private static Label Text(Node parent, string value, int size, float scale)
    {
        var label = new Label { Text = value, MouseFilter = Control.MouseFilterEnum.Ignore };
        Style(label, size, scale);
        parent.AddChild(label);
        return label;
    }

    private static void Style(Control control, int size, float scale)
    {
        control.AddThemeFontSizeOverride("font_size", Math.Max(10, (int)(size * scale)));
        if (Hud.BodyFont is {} font) control.AddThemeFontOverride("font", font);
    }
}
