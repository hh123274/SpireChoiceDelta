using System.Reflection;
using System.Reflection.Emit;
using Godot;
using HarmonyLib;
using SpireAdvisor.Advisor;

namespace SpireChoiceDelta;

// Own bindings replace only the input checks in AdvisorLoop.Keys. Its normal
// settings toggle/edge handling remains authoritative; no second toggle path
// and no writes to SpireAdvisor's configuration or readonly key fields.
internal static class HotkeyRuntime
{
    private static readonly HotkeyInputState State = new();
    private static readonly Func<Key,bool> Pressed = Input.IsKeyPressed;
    private static ulong _frame = ulong.MaxValue;
    private static long _revision = -1;
    private static HotkeyInputState.Sample _sample;

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(AccessTools.Method(typeof(AdvisorLoop), "Keys"),
            transpiler: new HarmonyMethod(typeof(HotkeyRuntime), nameof(ReplaceAdvisorChecks)));
    }

    internal static (bool Toggle, bool Details) Poll()
    {
        var sample = Current();
        return (sample.Toggle, sample.Details);
    }

    private static HotkeyInputState.Sample Current()
    {
        var config = Entry.Sampling;
        ulong frame = Engine.GetProcessFrames();
        if (_frame == frame && _revision == config.HotkeyRevision) return _sample;
        _frame = frame; _revision = config.HotkeyRevision;
        _sample = State.Read(config.ToggleHotkey, config.DetailsHotkey, config.SettingsHotkey,
            config.HotkeyRevision, Pressed, IsEditing());
        return _sample;
    }

    internal static bool IsEditing()
    {
        if (Engine.GetMainLoop() is not SceneTree tree) return false;
        return tree.Root.GuiGetFocusOwner() is LineEdit or TextEdit;
    }

    private static bool SettingsPressed(Key original) => Current().SettingsDown;

    private static bool AdvisorPressed(Key original)
    {
        var sample = Current();
        return State.AdvisorPressed(original, Input.IsKeyPressed(original), sample.Editing);
    }

    // Match the exact field + call pair, never replace unrelated Input calls.
    // Require all six known fields so an incompatible future advisor fails
    // without installing a partially rewritten hotkey method.
    internal static IEnumerable<CodeInstruction> ReplaceAdvisorChecks(IEnumerable<CodeInstruction> instructions)
    {
        var code = instructions.Select(i => new CodeInstruction(i)).ToList();
        var input = AccessTools.Method(typeof(Input), nameof(Input.IsKeyPressed), new[] { typeof(Key) });
        var settings = AccessTools.Method(typeof(HotkeyRuntime), nameof(SettingsPressed));
        var advisor = AccessTools.Method(typeof(HotkeyRuntime), nameof(AdvisorPressed));
        string[] fields = { "_highlightKey", "_detailKey", "_toggleKey", "_assistKey", "_autoplayKey", "_settingsKey" };
        var matched = new HashSet<string>();
        for (int i = 1; i < code.Count; i++)
        {
            if (!code[i].Calls(input) || code[i - 1].opcode != OpCodes.Ldfld ||
                code[i - 1].operand is not FieldInfo field || field.DeclaringType != typeof(AdvisorLoop) ||
                !fields.Contains(field.Name)) continue;
            if (!matched.Add(field.Name)) throw new InvalidOperationException("Repeated advisor hotkey input: " + field.Name);
            code[i].operand = field.Name == "_settingsKey" ? settings : advisor;
        }
        if (matched.Count != fields.Length)
            throw new InvalidOperationException("Advisor hotkey API changed; expected six isolated key checks.");
        return code;
    }
}

// Independent of the scene tree: one press produces one action. A key held
// during editing/rebinding remains inactive until it is released, and dropping
// Shift while F3 remains held cannot accidentally toggle the plain F3 action.
internal sealed class HotkeyInputState
{
    internal readonly record struct Sample(bool Toggle, bool Details, bool SettingsDown, bool Editing,
        IReadOnlyList<Key> ClaimedKeys)
    {
        internal bool Claims(Key key)
        {
            if (key == Key.None) return false;
            for (int i = 0; i < ClaimedKeys.Count; i++) if (ClaimedKeys[i] == key) return true;
            return false;
        }
    }

    private long _revision = -1;
    private HotkeyBinding[] _bindings = Array.Empty<HotkeyBinding>();
    private readonly bool[] _wasDown = new bool[3], _accepted = new bool[3];
    // Keys claimed by an addon chord (or pressed while typing) cannot fall
    // through to the original AI when modifiers, focus or bindings change.
    // Keep the small list across revisions and clear only on physical key-up.
    private readonly List<Key> _claimedKeys = new();

    private void Claim(Key key)
    {
        if (key != Key.None && !_claimedKeys.Contains(key)) _claimedKeys.Add(key);
    }

    internal bool AdvisorPressed(Key key, bool held, bool editing)
    {
        if (held && editing) Claim(key);
        return held && !editing && !_claimedKeys.Contains(key);
    }

    internal Sample Read(string toggle, string details, string settings, long revision, Func<Key,bool> down, bool editing)
    {
        for (int i = _claimedKeys.Count - 1; i >= 0; i--)
            if (!down(_claimedKeys[i])) _claimedKeys.RemoveAt(i);
        if (_revision != revision)
        {
            bool changed = _revision >= 0;
            string[] text = { toggle, details, settings };
            _bindings = new HotkeyBinding[3];
            for (int i = 0; i < text.Length; i++)
            {
                if (!HotkeyBinding.TryParse(text[i], out var binding, out var error))
                    throw new InvalidOperationException("Invalid stored hotkey: " + error);
                _bindings[i] = binding;
                _accepted[i] = false;
                _wasDown[i] = changed && binding.Key != Key.None && down(binding.Key);
            }
            _revision = revision;
        }
        Span<bool> pulse = stackalloc bool[3];
        for (int i = 0; i < 3; i++)
        {
            var binding = _bindings[i];
            bool held = binding.Key != Key.None && down(binding.Key);
            bool match = held && binding.Matches(down);
            bool active = !editing && match && (!_wasDown[i] || _accepted[i]);
            pulse[i] = active && !_accepted[i];
            if (match) Claim(binding.Key);
            _accepted[i] = active;
            _wasDown[i] = held;
        }
        return new Sample(pulse[0], pulse[1], _accepted[2], editing, _claimedKeys);
    }
}
