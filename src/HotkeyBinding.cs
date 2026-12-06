using GodotKey = Godot.Key;

namespace SpireChoiceDelta;

// Parsing and matching use only enum values and a caller-supplied key state;
// tests never need a Godot window or native input state.
internal readonly record struct HotkeyBinding(GodotKey Key, bool Ctrl, bool Alt, bool Shift, bool Meta)
{
    private static readonly Dictionary<string, GodotKey> Names = Enum.GetValues<GodotKey>()
        .ToDictionary(key => key.ToString(), StringComparer.OrdinalIgnoreCase);

    internal bool Enabled => Key != GodotKey.None;
    internal string Text
    {
        get
        {
            if (!Enabled) return "None";
            string key = Key.ToString();
            if (key.Length == 4 && key.StartsWith("Key", StringComparison.Ordinal) && char.IsDigit(key[3])) key = key[3..];
            return (Ctrl ? "Ctrl+" : "") + (Alt ? "Alt+" : "") + (Shift ? "Shift+" : "") + (Meta ? "Meta+" : "") + key;
        }
    }

    internal bool Matches(Func<GodotKey, bool> pressed) => Enabled && pressed(Key) &&
        pressed(GodotKey.Ctrl) == Ctrl && pressed(GodotKey.Alt) == Alt &&
        pressed(GodotKey.Shift) == Shift && pressed(GodotKey.Meta) == Meta;

    internal static bool TryParse(string? text, out HotkeyBinding binding, out string? error)
    {
        binding = default;
        error = null;
        if (string.Equals(text?.Trim(), "None", StringComparison.OrdinalIgnoreCase)) return true;
        if (string.IsNullOrWhiteSpace(text) || text.Length > 80)
        { error = "请输入按键，例如 F3、Shift+F3、Ctrl+H；None 表示不绑定。"; return false; }
        bool ctrl = false, alt = false, shift = false, meta = false;
        GodotKey key = GodotKey.None;
        foreach (string part in text.Split('+'))
        {
            string token = part.Trim();
            switch (token.ToUpperInvariant())
            {
                case "CTRL": case "CONTROL":
                    if (ctrl) { error = "Ctrl 重复。"; return false; } ctrl = true; continue;
                case "ALT":
                    if (alt) { error = "Alt 重复。"; return false; } alt = true; continue;
                case "SHIFT":
                    if (shift) { error = "Shift 重复。"; return false; } shift = true; continue;
                case "META": case "CMD": case "COMMAND": case "WIN":
                    if (meta) { error = "Meta 重复。"; return false; } meta = true; continue;
            }
            if (token.Length == 1 && token[0] is >= '0' and <= '9') token = "Key" + token;
            if (token.Equals("Return", StringComparison.OrdinalIgnoreCase)) token = "Enter";
            if (token.Equals("Esc", StringComparison.OrdinalIgnoreCase)) token = "Escape";
            if (token.Equals("Escape", StringComparison.OrdinalIgnoreCase))
            { error = "Esc 保留用于关闭窗口和返回，请使用其他快捷键。"; return false; }
            if (key != GodotKey.None || !Names.TryGetValue(token, out key) ||
                key is GodotKey.None or GodotKey.Unknown or GodotKey.Special)
            { error = "快捷键需要一个有效主键，可加 Ctrl、Alt、Shift、Meta；例如 Ctrl+F3。"; return false; }
        }
        if (key == GodotKey.None)
        { error = "不能只使用修饰键，请加一个主键，例如 Shift+F3。"; return false; }
        binding = new HotkeyBinding(key, ctrl, alt, shift, meta);
        return true;
    }
}
