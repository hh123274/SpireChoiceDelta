using System.Text.Json;
using System.Text.Json.Nodes;

namespace SpireChoiceDelta;

/// <summary>Separate settings: never writes SpireAdvisor's configuration.</summary>
internal sealed class SamplingConfig
{
    internal const int DefaultCount = 16, MinimumCount = 1, MaximumCount = 256;
    internal const string DefaultToggleHotkey = "F3", DefaultDetailsHotkey = "Shift+F3", DefaultSettingsHotkey = "F11";
    internal int Count { get; private set; } = DefaultCount;
    internal long Revision { get; private set; }
    internal event Action<int>? Changed;
    internal string ToggleHotkey { get; private set; } = DefaultToggleHotkey;
    internal string DetailsHotkey { get; private set; } = DefaultDetailsHotkey;
    internal string SettingsHotkey { get; private set; } = DefaultSettingsHotkey;
    internal long HotkeyRevision { get; private set; }
    internal event Action? HotkeysChanged;
    internal WinRateMode DisplayMode { get; private set; } = WinRateMode.Delta;
    internal bool ShowCalculationMethod { get; private set; }
    internal long DisplayRevision { get; private set; }
    internal event Action? DisplayChanged;
    internal string Path { get; }
    private JsonObject _document = new();
    private readonly Action<string> _log;

    internal SamplingConfig(string path, Action<string> log)
    {
        Path = path;
        _log = log;
        if (File.Exists(path)) Reload();
        else Save();
    }

    internal static int Normalize(int count) => Math.Clamp(count, MinimumCount, MaximumCount);

    // Reload when the settings panel opens, so editing the file is supported
    // without polling the filesystem in the game's frame callback.
    internal void Reload()
    {
        try
        {
            if (!File.Exists(Path)) return;
            var document = JsonNode.Parse(File.ReadAllText(Path)) as JsonObject
                ?? throw new InvalidDataException("配置必须为 JSON 对象");
            int value = DefaultCount;
            if (document["sampling_count"] is JsonNode node &&
                (node is not JsonValue json || !json.TryGetValue<int>(out value)))
                throw new InvalidDataException("sampling_count 必须为整数");
            string toggle = ReadHotkey(document, "toggle_hotkey", DefaultToggleHotkey);
            string details = ReadHotkey(document, "details_hotkey", DefaultDetailsHotkey);
            string settings = ReadHotkey(document, "settings_hotkey", DefaultSettingsHotkey);
            if (Conflict(toggle, details, settings) is {} conflict) throw new InvalidDataException(conflict);
            WinRateMode mode = WinRateMode.Delta;
            if (document.TryGetPropertyValue("win_rate_display", out JsonNode? modeNode))
            {
                if (modeNode is not JsonValue modeValue || !modeValue.TryGetValue<string>(out string? text) ||
                    text is not ("delta" or "after_choice"))
                    throw new InvalidDataException("win_rate_display 必须为 delta 或 after_choice");
                mode = text == "after_choice" ? WinRateMode.AfterChoice : WinRateMode.Delta;
            }
            bool showMethod = false;
            if (document.TryGetPropertyValue("show_calculation_method", out JsonNode? methodNode) &&
                (methodNode is not JsonValue methodValue || !methodValue.TryGetValue<bool>(out showMethod)))
                throw new InvalidDataException("show_calculation_method 必须为布尔值");
            _document = document;
            ApplyHotkeys(toggle, details, settings);
            ApplyDisplay(mode, showMethod);
            Apply(value);
        }
        catch (Exception e) { _log("Sampling config load: " + e.Message); }
    }

    internal string? SetCount(int count)
    {
        Apply(count);
        return Save();
    }

    internal string? SetHotkey(string action, string value)
    {
        if (!HotkeyBinding.TryParse(value, out var binding, out string? error)) return error;
        string toggle = ToggleHotkey, details = DetailsHotkey, settings = SettingsHotkey;
        switch (action)
        {
            case "toggle_hotkey": toggle = binding.Text; break;
            case "details_hotkey": details = binding.Text; break;
            case "settings_hotkey": settings = binding.Text; break;
            default: return "未知快捷键配置项。";
        }
        if (Conflict(toggle, details, settings) is {} conflict) return conflict;
        ApplyHotkeys(toggle, details, settings);
        return Save();
    }

    internal string? ResetHotkeys()
    {
        ApplyHotkeys(DefaultToggleHotkey, DefaultDetailsHotkey, DefaultSettingsHotkey);
        return Save();
    }

    internal string? SetDisplay(WinRateMode mode, bool showMethod)
    {
        if (!Enum.IsDefined(mode)) return "未知胜率显示方式。";
        ApplyDisplay(mode, showMethod);
        return Save();
    }

    private void ApplyDisplay(WinRateMode mode, bool showMethod)
    {
        if (mode == DisplayMode && showMethod == ShowCalculationMethod) return;
        DisplayMode = mode; ShowCalculationMethod = showMethod;
        DisplayRevision++;
        try { DisplayChanged?.Invoke(); }
        catch (Exception e) { _log("Display config synchronization: " + e.Message); }
    }

    private static string ReadHotkey(JsonObject document, string name, string fallback)
    {
        if (!document.TryGetPropertyValue(name, out JsonNode? node)) return fallback;
        if (node is not JsonValue value || !value.TryGetValue<string>(out string? text) ||
            !HotkeyBinding.TryParse(text, out var binding, out _))
            throw new InvalidDataException(name + " 必须是有效快捷键，例如 F3、Shift+F3 或 None。");
        return binding.Text;
    }

    private static string? Conflict(params string[] values) =>
        values.Where(value => value != "None").Distinct(StringComparer.Ordinal).Count() != values.Count(value => value != "None")
            ? "三个功能不能使用相同的快捷键；可用 None 取消某项绑定。" : null;

    private void ApplyHotkeys(string toggle, string details, string settings)
    {
        if (toggle == ToggleHotkey && details == DetailsHotkey && settings == SettingsHotkey) return;
        ToggleHotkey = toggle; DetailsHotkey = details; SettingsHotkey = settings;
        HotkeyRevision++;
        try { HotkeysChanged?.Invoke(); }
        catch (Exception e) { _log("Hotkey config synchronization: " + e.Message); }
    }

    private void Apply(int count)
    {
        count = Normalize(count);
        if (count == Count) return;
        Count = count;
        Revision++;
        try { Changed?.Invoke(count); }
        catch (Exception e) { _log("Sampling config synchronization: " + e.Message); }
    }

    private string? Save()
    {
        try
        {
            _document["sampling_count"] = Count;
            _document["toggle_hotkey"] = ToggleHotkey;
            _document["details_hotkey"] = DetailsHotkey;
            _document["settings_hotkey"] = SettingsHotkey;
            _document["win_rate_display"] = DisplayMode == WinRateMode.AfterChoice ? "after_choice" : "delta";
            _document["show_calculation_method"] = ShowCalculationMethod;
            string? directory = System.IO.Path.GetDirectoryName(Path);
            if (!string.IsNullOrEmpty(directory)) Directory.CreateDirectory(directory);
            string temporary = Path + ".tmp";
            File.WriteAllText(temporary, _document.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
            File.Move(temporary, Path, true);
            return null;
        }
        catch (Exception e)
        {
            _log("Sampling config save: " + e.Message);
            return e.Message;
        }
    }
}
