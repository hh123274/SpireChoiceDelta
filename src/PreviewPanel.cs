using System.Text.Json.Nodes;
using Godot;
using SpireAdvisor.Ui;

namespace SpireChoiceDelta;

internal sealed class PreviewPanel
{
    private readonly CanvasLayer _layer;
    private readonly PanelContainer _panel;
    private readonly Label _summary;
    private readonly HBoxContainer _rates;
    private readonly Label _aiProbability, _currentProbability, _footer;
    private readonly Label _title;
    private readonly VBoxContainer _rows;
    private bool _dragging;
    private Vector2 _drag;
    private JsonObject? _pendingResult,_pendingAdvisor;
    private bool _dirty;
    private long _displayRevision = -1;
    private string _detailsHotkey = "";
    private static readonly Color Cream = new(0.94f, 0.92f, 0.86f);
    private static readonly Color Muted = new(0.68f, 0.70f, 0.74f);

    internal bool Visible { set { _layer.Visible=value;if(value) { RefreshTitle();RefreshPending(); } } }

    internal PreviewPanel(Node root)
    {
        _layer = new CanvasLayer { Name = "SpireChoiceDelta", Layer = 105 };
        root.AddChild(_layer);
        var rect = root.GetViewport().GetVisibleRect();
        _panel = new PanelContainer
        {
            Position = new Vector2(Math.Max(10, rect.Size.X - 555), Math.Min(95, Math.Max(10, rect.Size.Y - 640))),
            CustomMinimumSize = new Vector2(530, 0), MouseFilter = Control.MouseFilterEnum.Stop
        };
        _layer.AddChild(_panel);
        StyleBoxFlat style = new()
        {
            BgColor = new Color(0.065f, 0.075f, 0.10f, 0.96f),
            BorderColor = new Color(0.30f, 0.61f, 0.70f),
            BorderWidthLeft = 1, BorderWidthRight = 1, BorderWidthTop = 1, BorderWidthBottom = 1,
            ContentMarginLeft = 14, ContentMarginRight = 14, ContentMarginTop = 12, ContentMarginBottom = 12,
            CornerRadiusTopLeft = 8, CornerRadiusTopRight = 8, CornerRadiusBottomLeft = 8, CornerRadiusBottomRight = 8
        };
        _panel.AddThemeStyleboxOverride("panel", style);
        VBoxContainer body = new();
        body.AddThemeConstantOverride("separation", 8);
        _panel.AddChild(body);
        Label title = _title = Label(body, "", 18, new Color(0.53f, 0.82f, 0.88f));
        RefreshTitle();
        title.MouseFilter = Control.MouseFilterEnum.Stop;
        title.MouseDefaultCursorShape = Control.CursorShape.Drag;
        title.GuiInput += e =>
        {
            if (e is InputEventMouseButton b && b.ButtonIndex == MouseButton.Left)
            {
                _dragging = b.Pressed;
                _drag = _panel.GetGlobalMousePosition() - _panel.Position;
            }
            else if (e is InputEventMouseMotion && _dragging)
                _panel.Position = (_panel.GetGlobalMousePosition() - _drag).Clamp(Vector2.Zero, new Vector2(Math.Max(0, rect.Size.X-100), Math.Max(0, rect.Size.Y-80)));
        };
        _rates = new HBoxContainer { Visible = false };
        _rates.AddThemeConstantOverride("separation", 24);
        body.AddChild(_rates);
        _aiProbability = Probability(_rates, "当前 AI 胜率", "原 AI 对当前页面局面的胜率预测。");
        _currentProbability = Probability(_rates, "当前胜率", "保持当前物品、生命等状态，离开当前页面后的胜率；作为各选项变化的比较起点。");
        DisplaySettings.Refresh(body, 1);
        _summary = Label(body, "等待 AI 局面…", 13, Muted);
        _summary.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        _summary.CustomMinimumSize = new Vector2(500, 0);
        ScrollContainer scroll = new()
        {
            CustomMinimumSize = new Vector2(500, Math.Clamp(rect.Size.Y - 440, 150, 330)),
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
            VerticalScrollMode = ScrollContainer.ScrollMode.Auto
        };
        body.AddChild(scroll);
        _rows = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        _rows.AddThemeConstantOverride("separation", 8);
        scroll.AddChild(_rows);
        _footer = Label(body, "金框：原 AI 推荐；粗蓝框：已评选项中胜率估计最高。", 12, Muted);
        _layer.Visible = false;
    }

    private void RefreshTitle()
    {
        string key = Entry.Sampling.DetailsHotkey;
        if (_detailsHotkey == key) return;
        _detailsHotkey = key;
        _title.Text = string.Equals(key, "None", StringComparison.OrdinalIgnoreCase)
            ? "局外选择 · 估计详情     快捷键已关闭"
            : "局外选择 · 估计详情     " + key + " 显隐";
    }

    private static Label Label(Control parent, string text, int size, Color color)
    {
        var label = new Label { Text = text, MouseFilter = Control.MouseFilterEnum.Ignore };
        label.AddThemeFontSizeOverride("font_size", size);
        label.AddThemeColorOverride("font_color", color);
        if (Hud.BodyFont != null) label.AddThemeFontOverride("font", Hud.BodyFont);
        parent.AddChild(label);
        return label;
    }

    private static Label Probability(Control parent, string title, string tooltip)
    {
        var column = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            MouseFilter = Control.MouseFilterEnum.Pass, TooltipText = tooltip };
        parent.AddChild(column);
        Label(column, title, 13, Muted);
        var value = Label(column, "—", 30, WinRateDisplay.Neutral);
        if (Hud.BoldFont is {} font) value.AddThemeFontOverride("font", font);
        return value;
    }

    private static void SetProbability(Label label, double value)
    {
        label.Text = WinRateDisplay.Probability(value);
        label.AddThemeColorOverride("font_color", WinRateDisplay.ProbabilityColor(value));
    }

    private void Clear()
    {
        foreach (Node node in _rows.GetChildren()) { _rows.RemoveChild(node); node.QueueFree(); }
    }

    internal void ShowMessage(string message)
    {
        _pendingResult=null;_pendingAdvisor=null;
        _dirty=false;_rates.Visible=false;
        _summary.Text = message;
        Clear();
    }

    internal void ShowResult(JsonObject result, JsonObject current)
    {
        // The detail window is normally closed. Do not build dozens of Godot
        // labels on every completed batch when none of them can be seen.
        _pendingResult=result;_pendingAdvisor=current;
        _dirty=true;
        if(_layer.Visible)RefreshPending();
    }

    private void RefreshPending()
    {
        if(_pendingResult is not {} result || _pendingAdvisor is not {} advisor ||
            (!_dirty && _displayRevision == Entry.Sampling.DisplayRevision))return;
        RenderResult(result,advisor);
        _dirty=false;_displayRevision=Entry.Sampling.DisplayRevision;
    }

    private void RenderResult(JsonObject result, JsonObject current)
    {
        Clear();
        double baseline = result["baseline"]!.GetValue<double>();
        double now = current["pwin"]!.GetValue<double>();
        bool coop = result["seats"]?.GetValue<int>() > 1;
        ScoreComparison comparison = new(result, current);
        _rates.Visible = true;
        SetProbability(_aiProbability, now);
        SetProbability(_currentProbability, baseline);
        _summary.Text = (coop ? "联机输入：模型未专门校准。" : "当前胜率：保持物品与生命不变，离开当前页面。") +
            $"  {result["elapsed_ms"]} ms\n" +
            $"AI 推荐：{comparison.Label(comparison.Recommended)}\n" +
            $"已评胜率最高：{comparison.Label(comparison.Highest)}" +
            (comparison.Disagree ? "\n两种排序不同：AI 偏好与选项效果后的静态估计不一致。" : "");
        _footer.Text = "金框：原 AI 推荐；粗蓝框：已评选项中胜率估计最高。\n" +
            (Entry.Sampling.DisplayMode == WinRateMode.AfterChoice
                ? "显示选择后的具体胜率；低于 50% 为红色，高于为绿色。"
                : "显示相对当前胜率的变化；+1% 表示增加 1 个百分点。");
        foreach (JsonNode? node in result["rows"]!.AsArray())
        {
            if (node is not JsonObject row || row["hidden"]?.GetValue<bool>()==true) continue;
            VBoxContainer item = new();
            _rows.AddChild(item);
            HBoxContainer line = new();
            item.AddChild(line);
            string name = row["label"]?.ToString() ?? "";
            Label label = Label(line, name, 14, Cream);
            label.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
            label.CustomMinimumSize = new Vector2(180, 0);
            label.ClipText = true;
            label.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
            label.MouseFilter = Control.MouseFilterEnum.Pass;
            label.TooltipText = name + "\n" + row["note"]?.ToString();
            int index = row["index"]!.GetValue<int>();
            if (comparison.Policy.TryGetValue(index, out double preference))
                Label(item, $"原 AI 偏好：{preference:P1}" +
                    (comparison.Recommended == index ? " · 原 AI 推荐" : ""), 12, Muted);
            if (row["pwin"] != null)
            {
                double p = row["pwin"]!.GetValue<double>();
                WinRateMode mode = Entry.Sampling.DisplayMode;
                Label(line, WinRateDisplay.Value(row, mode), 18, WinRateDisplay.ValueColor(row, mode));
                if (Entry.Sampling.ShowCalculationMethod)
                    Label(line, WinRateDisplay.Method(row), 12, Muted);
                if (mode == WinRateMode.Delta)
                    Label(item, "选择后胜率：" + WinRateDisplay.Probability(p), 12, WinRateDisplay.ProbabilityColor(p));
                if (row["best_followup"] != null)
                    Label(item, "对应目标：" + row["best_followup"],12,Muted);
                if (row["random_potion_rule"]?.GetValue<bool>()==true && row["discard_delta_pp"] is {} clearNode && row["gain_delta_pp"] is {} gainNode)
                {
                    double clear=clearNode.GetValue<double>(),gain=gainNode.GetValue<double>();
                    Label(item,$"清空药水栏：{clear:+0.0;-0.0;0.0} 点 · 装入最优组合：{gain:+0.0;-0.0;0.0} 点",12,Muted);
                }
                if (row["discarded_potion_slot"] != null)
                {
                    int slot=row["discarded_potion_slot"]!.GetValue<int>()+1;
                    double discard=row["discard_delta_pp"]!.GetValue<double>(),gain=row["gain_delta_pp"]!.GetValue<double>();
                    Label(item,$"丢弃第 {slot} 栏：{discard:+0.0;-0.0;0.0} 点 · 获得当前药水：{gain:+0.0;-0.0;0.0} 点",12,Muted);
                    double cost=row["cost_delta_pp"]?.GetValue<double>()??0;
                    if(Math.Abs(cost)>0.000001) Label(item,$"购买成本：{cost:+0.0;-0.0;0.0} 点",12,Muted);
                }
                if (row["aggregation"]?.ToString()=="mean")
                    Label(item, (row["sampled"]?.GetValue<bool>()==true ? "按概率抽样平均 · 样本完成 " : "加权平均 · 已评概率覆盖 ") + $"{row["coverage"]!.GetValue<double>():P1}" +
                        (row["partial"]?.GetValue<bool>()==true ? " · 部分结果" : ""),12,Muted);
            }
            else
            {
                Label(line, "—", 14, Muted);
                Label reason = Label(item, row["note"]?.ToString() ?? "暂不可评估", 12, Muted);
                reason.ClipText = true;
            }
        }
    }
}
