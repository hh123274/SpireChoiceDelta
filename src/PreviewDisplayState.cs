using System.Globalization;
using System.Runtime.CompilerServices;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace SpireChoiceDelta;

// Display-only state. Reused shop values remain visible while the new request
// runs; inference and the caller's stale-response checks stay separate.
internal sealed class PreviewDisplayState
{
    private readonly Dictionary<object,JsonObject> _shopRows = new();
    private Dictionary<int,JsonObject> _rows = new();
    private object? _shopScope;
    private object[] _actionKeys = Array.Empty<object>();
    private bool _currentShop;

    internal IReadOnlyDictionary<int,JsonObject> Rows => _rows;
    internal bool Pending { get; private set; }

    internal bool Begin(object? shopScope,IReadOnlyList<object> actionKeys)
    {
        ArgumentNullException.ThrowIfNull(actionKeys);
        _actionKeys = actionKeys.ToArray();
        _currentShop = shopScope is not null;
        _rows = new();
        Pending = true;
        if (!_currentShop) return false;
        if (!Equals(_shopScope,shopScope))
        {
            _shopRows.Clear();
            _shopScope = shopScope;
        }
        for (int i=0;i<_actionKeys.Length;i++)
        {
            if (_actionKeys[i] is not {} key || !_shopRows.TryGetValue(key,out JsonObject? cached)) continue;
            JsonObject row = (JsonObject)cached.DeepClone();
            row["index"] = i;
            _rows[i] = row;
        }
        return _rows.Count>0;
    }

    internal void Complete(JsonObject result)
    {
        ArgumentNullException.ThrowIfNull(result);
        var rows = new Dictionary<int,JsonObject>();
        if (result["rows"] is JsonArray incoming)
        {
            foreach (JsonObject row in incoming.OfType<JsonObject>())
            {
                if (row["index"] is not JsonValue value || !value.TryGetValue<int>(out int index) ||
                    index<0 || index>=_actionKeys.Length) continue;
                rows[index] = (JsonObject)row.DeepClone();
            }
        }
        _rows = rows;
        Pending = false;
        if (!_currentShop) return;
        // Replace this shop's snapshot, including removal of a previously
        // supported value that the completed request now marks unsupported.
        _shopRows.Clear();
        foreach ((int index,JsonObject row) in rows)
            if (_actionKeys[index] is {} key && IsVisibleNumeric(row))
                _shopRows[key] = (JsonObject)row.DeepClone();
    }

    internal void Fail(int count,string error)
    {
        var rows = new Dictionary<int,JsonObject>();
        for (int i=0;i<count;i++)
        {
            if (_currentShop && _rows.TryGetValue(i,out JsonObject? row) && IsVisibleNumeric(row))
                rows[i] = (JsonObject)row.DeepClone();
            else rows[i] = new JsonObject { ["index"]=i,["note"]=error };
        }
        _rows = rows;
        Pending = false;
        // An unavailable worker must not erase the last successful shop
        // snapshot; a retry can reuse it while evaluating again.
    }

    private static bool IsVisibleNumeric(JsonObject row)
    {
        if (row["hidden"] is JsonValue hidden && hidden.TryGetValue<bool>(out bool hide) && hide) return false;
        if (row["delta_pp"] is not JsonValue number || number.GetValueKind()!=JsonValueKind.Number) return false;
        if (number.TryGetValue<double>(out double value)) return double.IsFinite(value);
        // JsonValue may hold a native int/decimal as well as a parsed number.
        return double.TryParse(number.ToJsonString(),NumberStyles.Float,CultureInfo.InvariantCulture,out value)
            && double.IsFinite(value);
    }
}

// A tuple can combine structural fields (verb/slot) with strict object identity
// for run, shop and item instances, even when their types override Equals.
internal readonly struct ReferenceIdentity : IEquatable<ReferenceIdentity>
{
    private readonly object? _value;
    internal ReferenceIdentity(object? value) => _value=value;
    public bool Equals(ReferenceIdentity other) => ReferenceEquals(_value,other._value);
    public override bool Equals(object? obj) => obj is ReferenceIdentity other && Equals(other);
    public override int GetHashCode() => _value is null ? 0 : RuntimeHelpers.GetHashCode(_value);
}
