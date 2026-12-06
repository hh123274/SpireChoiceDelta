using System.Globalization;
using System.Text.Json.Nodes;
using Godot;

namespace SpireChoiceDelta;

internal enum WinRateMode { Delta, AfterChoice }

// One formatter for on-option badges and the detail window. In particular,
// absolute mode must use the bounded pwin, not baseline + an additive score.
internal static class WinRateDisplay
{
    internal static readonly Color Neutral = new(.70f, .73f, .76f);
    internal static readonly Color Positive = new(.48f, .90f, .57f);
    internal static readonly Color Negative = new(1f, .52f, .47f);

    internal static string Probability(double probability) =>
        (probability * 100).ToString("0.0", CultureInfo.InvariantCulture) + "%";

    internal static Color ProbabilityColor(double probability) =>
        probability < .5 ? Negative : probability > .5 ? Positive : Neutral;

    internal static string Value(JsonObject row, WinRateMode mode) =>
        row[mode == WinRateMode.AfterChoice ? "pwin" : "delta_pp"] is not {} value ? "胜率—" :
        mode == WinRateMode.AfterChoice ? "胜率" + Probability(value.GetValue<double>()) :
        "胜率" + value.GetValue<double>().ToString("+0.#;-0.#;0", CultureInfo.InvariantCulture) + "%";

    internal static Color ValueColor(JsonObject row, WinRateMode mode)
    {
        if (mode == WinRateMode.AfterChoice)
            return row["pwin"] is {} p ? ProbabilityColor(p.GetValue<double>()) : Neutral;
        double delta = row["delta_pp"]?.GetValue<double>() ?? 0;
        return delta > .05 ? Positive : delta < -.05 ? Negative : Neutral;
    }

    internal static string Method(JsonObject row)
    {
        if (row["pwin"] is null) return "";
        string method = row["sampled"]?.GetValue<bool>() == true ? "抽样" :
            row["aggregation"]?.ToString() == "mean" ? "平均" :
            row["best_followup"] is not null || row["aggregation"]?.ToString() == "max" ||
                row["random_potion_rule"]?.GetValue<bool>() == true ? "最优" : "直算";
        // Flags describe independent steps; do not lose the random method
        // when a transformation also adds two independently evaluated deltas.
        string text = "（" + method + "）";
        if (row["additive_transform"]?.GetValue<bool>() == true) text += "（叠加）";
        if (row["partial"]?.GetValue<bool>() == true) text += "（部分）";
        return text;
    }
}
