using System.Text.Json.Nodes;

namespace SpireChoiceDelta;

// Advisor actions arrive sorted by policy, while previews retain decision row
// order. Always join by row ID, never by position or translated label.
internal sealed class ScoreComparison
{
    internal readonly Dictionary<int, double> Policy = new();
    internal readonly Dictionary<int, JsonObject> Rows = new();
    internal int? Recommended { get; }
    internal int? Highest { get; }
    internal bool Disagree { get; }

    internal ScoreComparison(JsonObject result, JsonObject advisor)
    {
        foreach (JsonObject row in (result["rows"] as JsonArray ?? new()).OfType<JsonObject>())
            if (row["index"] is JsonValue index && index.TryGetValue<int>(out int i) && i >= 0)
                Rows.TryAdd(i, row);
        foreach (JsonObject action in (advisor["actions"] as JsonArray ?? new()).OfType<JsonObject>())
        {
            if (action["banned"]?.GetValue<bool>() == true || action["row"] is not JsonValue row ||
                !row.TryGetValue<int>(out int i) || !Rows.ContainsKey(i) ||
                action["prob"] is not JsonValue value || !value.TryGetValue<double>(out double p) ||
                !double.IsFinite(p) || p < 0 || p > 1) continue;
            Policy.TryAdd(i, p);
            Recommended ??= i;
        }
        double best = double.NegativeInfinity;
        foreach (var (index, row) in Rows)
        {
            if (!TryScore(row,out double p)) continue;
            if (p > best) { best = p; Highest = index; }
        }
        if (Recommended is int rec && TryScore(Rows[rec],out double now))
            Disagree = best - now > 0.0005; // below 0.05 percentage points rounds away
    }

    private static bool TryScore(JsonObject row,out double score)
    {
        score=0;
        if(row["pwin"] is not JsonValue value || !value.TryGetValue<double>(out double p) ||
            !double.IsFinite(p) || p<0 || p>1)return false;
        if(row["additive_transform"]?.GetValue<bool>()==true && row["additive_score"] is JsonValue sum &&
            sum.TryGetValue<double>(out double combined) && double.IsFinite(combined))p=combined;
        score=p;return true;
    }

    internal string Label(int? index) => index is int i && Rows.TryGetValue(i, out var row)
        ? row["label"]?.ToString() ?? "—" : "—";
}
