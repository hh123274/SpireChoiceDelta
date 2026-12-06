using System.Text.Json.Nodes;
using SpireChoiceDelta;

static JsonObject Parse(string text) => JsonNode.Parse(text)!.AsObject();
static void Check(bool condition, string message) { if (!condition) throw new Exception(message); }
var result = Parse("""{"rows":[{"index":0,"label":"same label","pwin":0.42},{"index":1,"label":"same label","pwin":0.64},{"index":2,"label":"unknown"}]}""");
var policy = Parse("""{"actions":[{"row":2,"prob":1,"banned":true},{"row":0,"prob":0.7},{"row":1,"prob":0.3}]}""");
var score = new ScoreComparison(result,policy);
Check(score.Recommended==0 && score.Highest==1 && score.Disagree,"Different heads must remain different");
Check(score.Policy[0]==0.7 && score.Policy[1]==0.3 && !score.Policy.ContainsKey(2),"Match decision IDs, exclude banned");
policy["actions"] = Parse("""{"a":[{"row":1,"prob":0.8},{"row":0,"prob":0.2}]}""")["a"]!.DeepClone();
score = new ScoreComparison(result,policy);
Check(score.Recommended==1 && score.Highest==1 && !score.Disagree,"Sorted policy list is not decision order");
policy["actions"] = Parse("""{"a":[{"row":2,"prob":0.9},{"row":0,"prob":0.1}]}""")["a"]!.DeepClone();
score = new ScoreComparison(result,policy);
Check(score.Recommended==2 && score.Highest==1 && !score.Disagree,"Unknown win rate is not zero");
result["rows"]![0]!["pwin"] = 0.63999;
policy["actions"] = Parse("""{"a":[{"row":0,"prob":0.7},{"row":1,"prob":0.3}]}""")["a"]!.DeepClone();
Check(!new ScoreComparison(result,policy).Disagree,"Rounding ties are not disagreements");
Check(new ScoreComparison(Parse("""{"rows":[]}"""),policy).Highest is null,"Empty previews handled");
result["rows"]!.AsArray().Add(new JsonObject { ["index"]=3,["label"]="replace potion",["pwin"]=0.8 });
score=new ScoreComparison(result,policy);
Check(score.Highest==3 && score.Recommended==0 && !score.Policy.ContainsKey(3),"Appended replacement preview must not inherit another policy action's probability");
Console.WriteLine("PASS: policy/preview row mapping, duplicate labels, unavailable rows, disagreements and rounding ties");
var additive=Parse("""{"rows":[{"index":0,"label":"transform A","pwin":1,"additive_transform":true,"additive_score":1.03},{"index":1,"label":"transform B","pwin":1,"additive_transform":true,"additive_score":1.07},{"index":2,"label":"ordinary","pwin":0.99}]}""");
var recommend=Parse("""{"actions":[{"row":0,"prob":0.8},{"row":1,"prob":0.2}]}""");
var additiveScore=new ScoreComparison(additive,recommend);
Check(additiveScore.Highest==1 && additiveScore.Disagree,"Independent delta sums retain ordering above the probability boundary");
Console.WriteLine("PASS: additive transform scores retain the requested delta ordering");
