using System.Text.Json.Nodes;
using Godot;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Nodes.Cards.Holders;
using MegaCrit.Sts2.Core.Nodes.Potions;
using MegaCrit.Sts2.Core.Nodes.Screens.Overlays;
using MegaCrit.Sts2.Core.Nodes.Screens.Shops;
using SpireAdvisor.Advisor;
using SpireAdvisor.Decisions;
using SpireAdvisor.Game;
using SpireAdvisor.Ui;
using SpireHost.Driver;

namespace SpireChoiceDelta;

// Resolve the same click targets as SpireAdvisor, but keep our own nodes and
// labels. Everything is mouse-transparent; the game's UI remains clickable.
internal sealed class ChoiceHighlights
{
    private sealed class Mark
    {
        internal readonly Panel Frame = new() { MouseFilter = Control.MouseFilterEnum.Ignore };
        internal readonly Label Badge = new() { MouseFilter = Control.MouseFilterEnum.Ignore };
        internal readonly StyleBoxFlat Border = new() { BgColor = new Color(0, 0, 0, 0) };
        internal Control? Target;
        internal NMerchantSlot? ShopSlot;
        internal bool HeldPotion;
        internal int FontSize=16;
        internal readonly StyleBoxFlat BadgeStyle = new() { BgColor = new Color(.05f,.065f,.085f,.96f), ContentMarginLeft=7, ContentMarginRight=7, ContentMarginTop=3, ContentMarginBottom=3 };
        internal Verb Action;
        internal int ActionIndex;
        internal string Text = "";
        internal Font? Font;
        internal Color? TextColor;
        internal bool? Top;
        internal bool SizeDirty = true;
    }
    private readonly record struct HolderState(NCardHolder Holder,CardModel? Card,Control? Hitbox,bool Visible);
    private readonly CanvasLayer _layer;
    private readonly List<Mark> _marks = new();
    private readonly List<UiTarget> _targets = new();
    private readonly Dictionary<ulong,int> _seen = new();
    private readonly Dictionary<int,List<UiTarget>> _selectionTargets = new();
    private readonly List<HolderState> _selectionHolders = new();
    private readonly HashSet<CardModel> _selectionPicked = new(ReferenceEqualityComparer.Instance);
    private CardSelectBuilder? _selection;
    private Node? _selectionScreen;
    private readonly SceneTree _tree;
    private ulong _treeVersion, _selectionTreeVersion;
    private bool _selectionCached, _hasIdentity;
    private ulong _decisionHash;
    private DecisionKind _decisionKind;
    private int _decisionSubKind, _actionCount;
    private float _potionBottom, _potionRowHeight;
    private int _used;
    private double _nextResolve;
    private long _displayRevision = -1;
    private readonly PreviewDisplayState _display = new();
    private object[] _actionKeys=Array.Empty<object>();
    internal bool Visible { set => _layer.Visible = value; }

    internal ChoiceHighlights(Node root)
    {
        _layer = new CanvasLayer { Name = "SpireChoiceDeltaHighlights", Layer = 89, Visible = false };
        root.AddChild(_layer);
        _tree = root.GetTree();
        _tree.TreeChanged += OnTreeChanged;
        _layer.TreeExiting += OnLayerExiting;
    }

    internal bool BeginEvaluation(object? shopScope,IReadOnlyList<object> actionKeys)
    {
        _actionKeys=actionKeys.ToArray();
        bool retained=_display.Begin(shopScope,actionKeys);
        _nextResolve = 0;
        return retained;
    }

    internal void SetResult(JsonObject result)
    {
        _display.Complete(result);
        _nextResolve=0;
    }

    internal void SetError(int count,string error)
    {
        _display.Fail(count,error);
        _nextResolve=0;
    }

    internal void Update(AdvisorLoop loop, double now,Decision? preview=null)
    {
        Decision? d = preview??loop.AskDecision;
        if (d == null) { Visible = false; _hasIdentity=false; ClearSelectionCache(); return; }
        bool changed=!_hasIdentity || loop.DecisionHash!=_decisionHash || d.Kind!=_decisionKind ||
            d.SubKind!=_decisionSubKind || d.Actions.Count!=_actionCount;
        if (changed || now >= _nextResolve || _displayRevision != Entry.Sampling.DisplayRevision)
        {
            // A reused builder can assign new canonical ordinals after card
            // properties change, even when every holder and CardModel survives.
            if(changed)ClearSelectionCache();
            _hasIdentity=true;_decisionHash=loop.DecisionHash;_decisionKind=d.Kind;
            _decisionSubKind=d.SubKind;_actionCount=d.Actions.Count;
            _nextResolve = now + 0.25;
            _displayRevision = Entry.Sampling.DisplayRevision;
            Resolve(loop, d);
        }
        // A fixed two-row grid below the actual bottles. Absent use/throw
        // actions leave their cell empty, so all discard labels stay aligned.
        _potionBottom=0;_potionRowHeight=0;
        for(int i=0;i<_used;i++)
        {
            Mark m=_marks[i];
            if(!m.HeldPotion || m.Target is not {} target || !GodotObject.IsInstanceValid(target) || !target.IsVisibleInTree())continue;
            if(m.SizeDirty) { m.Badge.ResetSize();m.SizeDirty=false; }
            _potionBottom=Math.Max(_potionBottom,ScreenRect(target).End.Y);
            _potionRowHeight=Math.Max(_potionRowHeight,m.Badge.Size.Y);
        }
        for(int markIndex=0;markIndex<_used;markIndex++)
        {
            Mark m=_marks[markIndex];
            Control? n = m.Target;
            bool valid = n != null && GodotObject.IsInstanceValid(n) && !n.IsQueuedForDeletion() && n.IsVisibleInTree();
            if(valid && d.Kind==DecisionKind.Shop)
            {
                int index=m.ActionIndex;
                valid=index>=0 && index<d.Actions.Count && index<_actionKeys.Length;
                if(valid)
                {
                    var action=d.Actions[index];
                    valid=Equals(_actionKeys[index],Entry.ActionIdentity(action)) && ChoiceVisibility.ShouldShow(d,index);
                    if(action.Source.Kind==RefKind.ShopEntry)
                        valid=valid && action.Source.ShopEntry.IsStocked && action.Source.ShopEntry.EnoughGold &&
                            (m.ShopSlot is null || (GodotObject.IsInstanceValid(m.ShopSlot) && ReferenceEquals(m.ShopSlot.Entry,action.Source.Object)));
                }
            }
            m.Frame.Visible = m.Badge.Visible = valid;
            if (!valid) continue;
            Rect2 r = ScreenRect(n!);
            Vector2 viewport = n!.GetViewportRect().Size;
            if (r.Size.X < 4 || r.Size.Y < 4 || !r.Intersects(new Rect2(Vector2.Zero, viewport)))
            { m.Frame.Hide(); m.Badge.Hide(); continue; }
            bool wide = r.Size.X > 2.5f * r.Size.Y;
            // Shop prices can begin immediately below the click rectangle;
            // keep the outline close to the item rather than growing over them.
            float pad = d.Kind==DecisionKind.Shop || m.HeldPotion || wide ? 2 : 10;
            m.Frame.Position = r.Position - new Vector2(pad, pad);
            m.Frame.Size = r.Size + new Vector2(2 * pad, 2 * pad);
            if(m.SizeDirty) { m.Badge.ResetSize();m.SizeDirty=false; }
            Vector2 b = m.Badge.Size;
            // Fixed anchors only; no collision search or side switching.
            Vector2 pos;
            if(m.HeldPotion)
            {
                int row=m.Action==Verb.DiscardPotion ? 1 : 0;
                pos=new Vector2(r.Position.X+(r.Size.X-b.X)/2,
                    _potionBottom+2+row*(_potionRowHeight+2)+(_potionRowHeight-b.Y)/2);
            }
            else if(m.ShopSlot is {} slot && GodotObject.IsInstanceValid(slot))
            {
                // Cost includes both the number and coin. Keep the label just
                // above it, overlapping the lower artwork instead of the price.
                var price=slot.GetNodeOrNull<Label>("%CostLabel");
                var cost=slot.GetNodeOrNull<Control>("Cost")??price;
                float priceTop=cost is not null && cost.IsVisibleInTree() ? ScreenRect(cost).Position.Y : r.End.Y;
                if(price is not null && price.IsVisibleInTree())
                {
                    // Label bounds exclude its outline; expand in local units
                    // before transforming so the clearance holds at any scale.
                    float outline=Math.Max(0,price.GetThemeConstant("outline_size"));
                    Rect2 ink=TransformedRect(price,new Rect2(Vector2.Zero,price.Size).Grow(outline));
                    priceTop=Math.Min(priceTop,ink.Position.Y);
                }
                pos=new Vector2(r.Position.X+(r.Size.X-b.X)/2,priceTop-b.Y-4);
            }
            else if(d.Kind==DecisionKind.Shop ||
                (d.Kind==DecisionKind.CardSelect && d.SubKind==(int)CardSelectKind.DeckUpgrade && m.Action==Verb.SelectCard) || !wide)
                // Other compact items and smith cards retain their fixed gap.
                pos=new Vector2(r.Position.X+(r.Size.X-b.X)/2,r.End.Y+14);
            else
                pos=new Vector2(r.End.X+pad+4,r.Position.Y+(r.Size.Y-b.Y)/2);
            m.Badge.Position=pos;
        }
    }

    private void Resolve(AdvisorLoop loop, Decision d)
    {
        _used = 0;
        var selection = loop.LastScan?.Selection;
        IReadOnlyCollection<CardModel> picked = d.Context is CardSelectContext sc ? sc.Picked : Array.Empty<CardModel>();
        var rows = _display.Rows;
        double best=double.NegativeInfinity;
        foreach(JsonObject row in rows.Values)
            if(row["delta_pp"] is {} delta && row["hidden"]?.GetValue<bool>()!=true)
                best=Math.Max(best,delta.GetValue<double>());
        bool mappedSelection=PrepareSelectionTargets(d,selection,picked);
        _seen.Clear();
        Font? font=Hud.BoldFont??Hud.BodyFont;
        for (int i = 0; i < d.Actions.Count; i++)
        {
            if(!ChoiceVisibility.ShouldShow(d,i))continue;
            var action = d.Actions[i];
            // One holder walk serves every select action, including all visible
            // copies of a merged deck entry. Other actions retain their locator.
            if(mappedSelection && action.Verb==Verb.SelectCard)
            {
                _targets.Clear();
                if(_selectionTargets.TryGetValue(action.Source.Index,out var matches))_targets.AddRange(matches);
            }
            else UiLocator.Find(d.Kind, action, (CardSelectKind)d.SubKind, picked, selection, _targets);
            rows.TryGetValue(i,out JsonObject? row);
            if(row?["hidden"]?.GetValue<bool>()==true)continue;
            foreach (var target in _targets)
            {
                if (target.Role != 0 || !GodotObject.IsInstanceValid(target.Node)) continue;
                ulong id=target.Node.GetInstanceId();
                bool heldPotion=target.Node is NPotionHolder && action.Verb is Verb.UsePotion or Verb.DiscardPotion;
                if (_seen.TryGetValue(id,out int previous))
                {
                    // Closed shop / dialogue click surfaces can represent many
                    // actions. Never label that shared button with an arbitrary item.
                    if(previous==i)continue;
                    if (!heldPotion)
                    {
                        for(int oldIndex=0;oldIndex<_used;oldIndex++)
                        {
                            Mark old=_marks[oldIndex];
                            if (old.Target==target.Node) old.Target=null;
                        }
                        continue;
                    }
                }
                _seen[id]=i;
                Mark m = Next(); m.Target = target.Node;m.ActionIndex=i;
                m.ShopSlot=null;
                if(d.Kind==DecisionKind.Shop && !heldPotion)
                    for(Node? parent=target.Node;parent is not null;parent=parent.GetParent())
                        if(parent is NMerchantSlot slot) { m.ShopSlot=slot;break; }
                m.HeldPotion=heldPotion;m.Action=action.Verb;
                int fontSize=heldPotion ? 12 : 16;
                if(m.FontSize!=fontSize)
                {
                    m.FontSize=fontSize;m.Badge.AddThemeFontSizeOverride("font_size",fontSize);
                    m.BadgeStyle.ContentMarginLeft=m.BadgeStyle.ContentMarginRight=heldPotion ? 2 : 7;
                    m.BadgeStyle.ContentMarginTop=m.BadgeStyle.ContentMarginBottom=heldPotion ? 1 : 3;
                    m.SizeDirty=true;
                }
                Color color = WinRateDisplay.Neutral;
                bool top = false;
                if (row?["delta_pp"] != null)
                {
                    double delta = row["delta_pp"]!.GetValue<double>();
                    top = Math.Abs(delta-best) < 0.001;
                    color = WinRateDisplay.ValueColor(row,Entry.Sampling.DisplayMode);
                    string text = WinRateDisplay.Value(row,Entry.Sampling.DisplayMode);
                    if (Entry.Sampling.ShowCalculationMethod) text += WinRateDisplay.Method(row);
                    SetText(m,text,font);
                }
                else
                {
                    SetText(m,_display.Pending ? "正在计算胜率" : "胜率—",font);
                }
                if(m.TextColor!=color) { m.Badge.AddThemeColorOverride("font_color",color);m.TextColor=color; }
                // Gold belongs to SpireAdvisor's policy recommendation. Our
                // thicker cyan outline only means highest evaluated P(win).
                if(m.Top!=top)
                {
                    m.Border.BorderColor=top ? new Color(.37f,.88f,1f) : new Color(.48f,.73f,.78f,.65f);
                    m.Border.SetBorderWidthAll(top ? 3 : 2);m.Top=top;
                }
            }
        }
        for (int i = _used; i < _marks.Count; i++) { _marks[i].Frame.Hide(); _marks[i].Badge.Hide(); }
        // Creating our own marks changes the scene tree too. Those additions
        // cannot change the card screen whose holders were just captured.
        if(mappedSelection)_selectionTreeVersion=_treeVersion;
    }

    private static void SetText(Mark mark,string text,Font? font)
    {
        if(mark.Text!=text) { mark.Badge.Text=text;mark.Text=text;mark.SizeDirty=true; }
        if(!ReferenceEquals(mark.Font,font))
        {
            if(font is not null)mark.Badge.AddThemeFontOverride("font",font);
            else mark.Badge.RemoveThemeFontOverride("font");
            mark.Font=font;mark.SizeDirty=true;
        }
    }

    private void OnTreeChanged() => _treeVersion++;

    private void OnLayerExiting()
    {
        if(GodotObject.IsInstanceValid(_tree))_tree.TreeChanged-=OnTreeChanged;
        ClearSelectionCache();
    }

    private void ClearSelectionCache()
    {
        _selectionCached=false;_selection=null;_selectionScreen=null;
        _selectionHolders.Clear();_selectionTargets.Clear();_selectionPicked.Clear();
    }

    private bool PrepareSelectionTargets(Decision d,CardSelectBuilder? selection,IReadOnlyCollection<CardModel> picked)
    {
        bool hand=(CardSelectKind)d.SubKind is CardSelectKind.Hand or CardSelectKind.HandDiscard or CardSelectKind.HandUpgrade;
        if(d.Kind!=DecisionKind.CardSelect || hand || selection is null ||
            NOverlayStack.Instance?.Peek() is not Node screen || !GodotObject.IsInstanceValid(screen) || screen.IsQueuedForDeletion())
        { ClearSelectionCache();return false; }
        bool unchanged=_selectionCached && _selectionTreeVersion==_treeVersion &&
            ReferenceEquals(_selection,selection) && ReferenceEquals(_selectionScreen,screen) && _selectionPicked.Count==picked.Count;
        if(unchanged)
            foreach(CardModel card in picked)
                if(!_selectionPicked.Contains(card)) { unchanged=false;break; }
        // TreeChanged covers insertions/removals; holders can also be reused or
        // shown without changing tree structure. Validate those local bindings.
        if(unchanged)
            foreach(HolderState old in _selectionHolders)
                if(!GodotObject.IsInstanceValid(old.Holder) || old.Holder.IsQueuedForDeletion() ||
                    !ReferenceEquals(old.Holder.CardModel,old.Card) || !ReferenceEquals(old.Holder.Hitbox,old.Hitbox) ||
                    old.Holder.IsVisibleInTree()!=old.Visible || old.Hitbox is not null &&
                    (!GodotObject.IsInstanceValid(old.Hitbox) || old.Hitbox.IsQueuedForDeletion()))
                { unchanged=false;break; }
        if(unchanged)return true;
        ClearSelectionCache();_selection=selection;_selectionScreen=screen;
        foreach(CardModel card in picked)_selectionPicked.Add(card);
        foreach(NCardHolder holder in Assist.FindAll<NCardHolder>(screen))
        {
            if(!GodotObject.IsInstanceValid(holder) || holder.IsQueuedForDeletion())continue;
            CardModel? card=holder.CardModel;Control? hitbox=holder.Hitbox;bool visible=holder.IsVisibleInTree();
            _selectionHolders.Add(new(holder,card,hitbox,visible));
            if(!visible || card is null || _selectionPicked.Contains(card) || hitbox is null ||
                !GodotObject.IsInstanceValid(hitbox) || hitbox.IsQueuedForDeletion())continue;
            int ordinal=selection.OrdinalOf(card);
            if(ordinal<0)continue;
            if(!_selectionTargets.TryGetValue(ordinal,out var targets))_selectionTargets[ordinal]=targets=new();
            targets.Add(new UiTarget { Node=hitbox,Role=0 });
        }
        _selectionTreeVersion=_treeVersion;_selectionCached=true;return true;
    }

    private Mark Next()
    {
        if (_used == _marks.Count)
        {
            Mark m = new();
            m.Border.SetCornerRadiusAll(7);
            m.Frame.AddThemeStyleboxOverride("panel",m.Border);
            m.BadgeStyle.SetCornerRadiusAll(5);
            m.Badge.AddThemeStyleboxOverride("normal",m.BadgeStyle);
            m.Badge.AddThemeFontSizeOverride("font_size",16);
            _layer.AddChild(m.Frame); _layer.AddChild(m.Badge); _marks.Add(m);
        }
        return _marks[_used++];
    }

    private static Rect2 ScreenRect(Control c)
    {
        Rect2 rect=TransformedRect(c,new Rect2(Vector2.Zero,c.Size));
        if (rect.Size.X>=4 && rect.Size.Y>=4) return rect;
        foreach (Node child in c.GetChildren())
            if (child is Control cc && cc.IsVisibleInTree()) rect=rect.Merge(ScreenRect(cc));
        return rect;
    }

    private static Rect2 TransformedRect(CanvasItem item,Rect2 local)
        => TransformBounds(item.GetGlobalTransformWithCanvas(),local);

    // Kept pure so affine geometry can be verified without creating game UI.
    internal static Rect2 TransformBounds(Transform2D t,Rect2 local)
    {
        Vector2 a=t*local.Position,b=t*new Vector2(local.End.X,local.Position.Y),
            c=t*local.End,d=t*new Vector2(local.Position.X,local.End.Y);
        float minX=Math.Min(Math.Min(a.X,b.X),Math.Min(c.X,d.X));
        float minY=Math.Min(Math.Min(a.Y,b.Y),Math.Min(c.Y,d.Y));
        float maxX=Math.Max(Math.Max(a.X,b.X),Math.Max(c.X,d.X));
        float maxY=Math.Max(Math.Max(a.Y,b.Y),Math.Max(c.Y,d.Y));
        return new(minX,minY,maxX-minX,maxY-minY);
    }
}
