using SpireChoiceDelta;
using Box=SpireChoiceDelta.BadgeLayout.Box;

int checks=0;
void Assert(bool value,string message) { if(!value)throw new Exception(message);checks++; }
void Safe(Box? badge,Box view,IReadOnlyList<Box> items,IReadOnlyList<Box> previous,string scenario,bool required=true)
{
    if(badge is not {} b) { Assert(!required,scenario+": unexpectedly hidden");return; }
    Assert(view.Contains(b),scenario+": outside viewport");
    Assert(items.All(r=>!r.Grow(3).Intersects(b)),scenario+": covered card or price");
    Assert(previous.All(r=>!r.Grow(3).Intersects(b)),scenario+": covered previous badge");
}
// A card's price is below its click rectangle; anchor uses their union. Test
// both fixed-size labels and labels that follow the game's UI scale.
foreach(float scale in new[]{.65f,1f,1.5f,2f})
foreach(bool scaleLabel in new[]{false,true})
{
    Box S(float x,float y,float w,float h)=>new(x*scale,y*scale,w*scale,h*scale);
    Box view=S(0,0,1920,1080),card=S(240,150,200,270),price=S(285,422,110,32),anchor=S(240,150,200,304);
    var items=new[]{card,price,S(480,150,200,270),S(525,422,110,32),S(240,560,200,180)};
    float labelScale=scaleLabel?scale:1;
    var badge=BadgeLayout.Place(anchor,160*labelScale,28*labelScale,view,items,Array.Empty<Box>(),14*scale,false);
    Safe(badge,view,items,Array.Empty<Box>(),$"scale {scale}, font {scaleLabel}");
    Assert(badge!.Value.Y>=price.Bottom,$"scale {scale}: price anchor was ignored");
}
// Neighbouring unavailable items are obstacles even though no badge/action
// was generated for them. A next row also blocks a naive below-item label.
{
    Box view=new(0,0,900,600),anchor=new(320,30,180,260);
    Box[] protectedAreas={anchor,new(310,300,210,60),new(510,60,210,240)};
    var badge=BadgeLayout.Place(anchor,160,28,view,protectedAreas,Array.Empty<Box>(),14,false);
    Safe(badge,view,protectedAreas,Array.Empty<Box>(),"unaffordable neighbour");
    Assert(badge!.Value.Right<anchor.X,"should use the free left side");
}
// Hover-expanded art and a long sale price are protected at their current
// screen dimensions, independently from the smaller logical item hitbox.
{
    Box view=new(0,0,1200,800),anchor=new(180,100,330,400);
    Box[] protectedAreas={new(200,120,220,280),new(180,100,330,360),new(220,465,240,35)};
    var badge=BadgeLayout.Place(anchor,220,34,view,protectedAreas,Array.Empty<Box>(),14,false);
    Safe(badge,view,protectedAreas,Array.Empty<Box>(),"hover and sale price");
    Assert(badge!.Value.Y>=500,"must sit beyond actual expanded item and price");
}
// Sequential labels in an ordinary shop row cannot cover each other.
{
    Box view=new(0,0,1200,800);
    var anchors=Enumerable.Range(0,4).Select(i=>new Box(200+i*200,180,170,230)).ToArray();
    var occupied=new List<Box>();
    foreach(var anchor in anchors)
    {
        var badge=BadgeLayout.Place(anchor,185,28,view,anchors,occupied,14,false);
        Safe(badge,view,anchors,occupied,"adjacent labels");occupied.Add(badge!.Value);
    }
}
// An edge-clamped fallback used to cover the bottom card/price. A fully busy
// view now hides that badge; no forced overlap is an acceptable fallback.
{
    Box view=new(0,0,320,240),anchor=new(20,10,280,220);
    var badge=BadgeLayout.Place(anchor,200,32,view,new[]{view},Array.Empty<Box>(),14,false);
    Assert(badge is null,"crowded viewport should hide badge");
    Assert(BadgeLayout.Place(anchor,400,32,view,Array.Empty<Box>(),Array.Empty<Box>(),14,false) is null,"oversized badge should hide");
}
// Approved shop screenshot geometry, including next row's recommendation.
foreach(float scale in new[]{.65f,1f,1.5f,2f})
{
    Box S(float x,float y,float w,float h)=>new(x*scale,y*scale,w*scale,h*scale);
    Box view=S(0,0,1920,1080);
    var occupied=new List<Box>();
    var cards=Enumerable.Range(0,5).Select(i=>S(338+i*264,245,196,278)).ToArray();
    var prices=Enumerable.Range(0,5).Select(i=>S(410+i*264,530,56,30)).ToArray();
    var recommendations=new[]{S(920,212,80,25),S(1440,210,90,25),S(1422,595,95,25)};
    var obstacles=cards.Concat(prices).Concat(recommendations).ToArray();
    for(int i=0;i<cards.Length;i++)
    {
        Box anchor=new(cards[i].X,prices[i].Bottom,cards[i].Width,0);
        var badge=BadgeLayout.PlaceBelow(anchor,124,28,view,obstacles,occupied,10,32);
        // At 65% geometry a fixed 28px font cannot fit between the last price
        // and the next recommendation. Hiding is preferable to false alignment.
        Safe(badge,view,obstacles,occupied,$"fixed shop column {scale}/{i}",!(scale==.65f&&i==4));
        if(badge is null)continue;
        Assert(Math.Abs(badge!.Value.X+62-(cards[i].X+cards[i].Width/2))<.01,"shop centre moved sideways");
        Assert(badge.Value.Y>=prices[i].Bottom+4,"shop label must follow cost, including coin");
        occupied.Add(badge.Value);
    }
}
// A top-edge recommendation falls BELOW its bottle. Adjacent 60px holders
// need separate rows at the existing font size; Use and Discard both survive.
{
    Box view=new(0,0,1920,1080);
    var holders=Enumerable.Range(0,5).Select(i=>new Box(490+i*62,5,60,60)).ToArray();
    var obstacles=new List<Box>{new(0,0,1000,80),new(475,73,94,24),new(15,82,450,60)};
    obstacles.AddRange(holders);
    var occupied=new List<Box>();
    foreach(int slot in new[]{0,0,1,2,3,4})
    {
        var h=holders[slot];
        var badge=BadgeLayout.PlaceBelow(new(h.X,80,h.Width,0),156,28,view,obstacles,occupied,10,260);
        Safe(badge,view,obstacles,occupied,$"held potion slot {slot}");
        Assert(Math.Abs(badge!.Value.X+78-(h.X+h.Width/2))<.01,"potion label moved off its bottle centre");
        occupied.Add(badge.Value);
    }
    Assert(occupied[1].Y>occupied[0].Y,"use and discard must not erase or cover each other");
}
// A user-positioned advisor panel can extend below the relic row. Potion
// labels must reach the first free position, not disappear after a 260px cap.
{
    Box view=new(0,0,1920,1080),anchor=new(497,80,60,0);
    Box[] obstacles={new(0,0,1000,80),new(0,88,540,65),new(0,156,520,332)};
    var badge=BadgeLayout.PlaceBelow(anchor,156,28,view,obstacles,Array.Empty<Box>(),10,view.Height);
    Safe(badge,view,obstacles,Array.Empty<Box>(),"left advisor panel potion clearance");
    Assert(badge!.Value.Y>=492,"potion label must clear the complete advisor panel");
}
// Obstructed shop labels cannot escape sideways or underneath another row.
{
    Box view=new(0,0,1000,700),anchor=new(350,300,200,0);
    Box[] blockers={new(325,305,250,280)};
    Assert(BadgeLayout.PlaceBelow(anchor,140,28,view,blockers,Array.Empty<Box>(),10,32) is null,
        "shop must not escape sideways or to an unrelated lower row");
    Box[] badgeAbove={new(390,310,100,24)};
    var result=BadgeLayout.PlaceBelow(anchor,140,28,view,badgeAbove,Array.Empty<Box>(),10,32);
    Safe(result,view,badgeAbove,Array.Empty<Box>(),"recommendation collision");
    Assert(result!.Value.Y==338,"move only far enough below actual recommendation badge");
}
Console.WriteLine($"PASS: {checks} badge layout assertions; price alignment, recommendation clearance, potion rows, scaling and crowded viewport");
