namespace SpireChoiceDelta;

// Pure screen-space geometry, shared with tests; no Godot/native dependency.
internal static class BadgeLayout
{
    internal readonly record struct Box(float X,float Y,float Width,float Height)
    {
        internal float Right=>X+Width;
        internal float Bottom=>Y+Height;
        internal Box Grow(float n)=>new(X-n,Y-n,Width+2*n,Height+2*n);
        internal bool Intersects(Box b)=>X<b.Right&&Right>b.X&&Y<b.Bottom&&Bottom>b.Y;
        internal bool Contains(Box b)=>b.X>=X&&b.Y>=Y&&b.Right<=Right&&b.Bottom<=Bottom;
    }

    // Shop and top-bar labels belong to a fixed column. Keep their centre on
    // that column and move down only, never to another item's side or above it.
    // A small shop limit prevents jumping underneath an unrelated next row;
    // potion holders may use several rows because their cells are narrower
    // than the unchanged label font. Obstacles include the advisor's badges.
    internal static Box? PlaceBelow(Box anchor,float width,float height,Box viewport,
        IReadOnlyList<Box> protectedAreas,IReadOnlyList<Box> occupied,float gap,float maxDrop)
    {
        if(width<=0||height<=0||width>viewport.Width||height>viewport.Height)return null;
        float x=anchor.X+(anchor.Width-width)/2,firstY=anchor.Bottom+gap;
        var obstacles=protectedAreas.Concat(occupied).ToArray();
        var lower=new SortedSet<float>();
        foreach(var obstacle in obstacles)
            if(x<obstacle.Right+3 && x+width>obstacle.X-3 && obstacle.Bottom+4>=firstY)
                lower.Add(obstacle.Bottom+4);
        // Tighten the price gap before dropping past another badge. This
        // preserves the existing font in the narrow gap between shop rows.
        foreach(float y in new[]{firstY,anchor.Bottom+Math.Min(gap,4)}.Concat(lower).Distinct())
        {
            if(y>firstY+maxDrop)break;
            Box candidate=new(x,y,width,height);
            if(viewport.Contains(candidate)&&!obstacles.Any(r=>r.Grow(3).Intersects(candidate)))return candidate;
        }
        return null;
    }

    // Prefer a badge adjacent to its own complete item+price footprint. Never
    // clamp an obstructed candidate onto a card or price. A crowded item may
    // retain only its frame; its numerical result remains in the details panel.
    internal static Box? Place(Box anchor,float width,float height,Box viewport,
        IReadOnlyList<Box> protectedAreas,IReadOnlyList<Box> occupied,float gap,bool wide)
    {
        if(width<=0||height<=0||width>viewport.Width||height>viewport.Height)return null;
        float centeredX=anchor.X+(anchor.Width-width)/2,centeredY=anchor.Y+(anchor.Height-height)/2;
        Box below=new(centeredX,anchor.Bottom+gap,width,height);
        Box right=new(anchor.Right+gap,centeredY,width,height);
        Box left=new(anchor.X-gap-width,centeredY,width,height);
        Box above=new(centeredX,anchor.Y-gap-height-22,width,height);
        var candidates=new List<Box>(wide?new[]{right,left,below,above}:new[]{below,right,left,above});
        foreach(float y in new[]{anchor.Bottom+gap,anchor.Y-gap-height-22})
            foreach(float x in new[]{anchor.X,anchor.Right-width}) candidates.Add(new(x,y,width,height));
        foreach(Box candidate in candidates)
            if(viewport.Contains(candidate)&&!protectedAreas.Any(r=>r.Grow(3).Intersects(candidate))&&
                !occupied.Any(r=>r.Grow(3).Intersects(candidate)))return candidate;
        return null;
    }
}
