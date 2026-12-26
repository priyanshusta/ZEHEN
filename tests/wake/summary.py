"""Sum up bench3's shards: python sum3.py <dir-or-glob>"""
import sys, glob, json, collections
R = [json.loads(l) for g in sys.argv[1:] for f in glob.glob(g) for l in open(f, encoding="utf-8")]
acc = {"Heera": "indian", "Ravi": "indian", "hf_alpha": "indian", "hf_beta": "indian", "hm_omega": "indian", "hm_psi": "indian",
       "zf_xiaobei": "other", "zm_yunxi": "other", "if_sara": "other", "jm_kumo": "other"}
pct = lambda a, b: f"{a}/{b} {100 * a / max(1, b):.0f}%"
for kind, good, dims in (("learn", lambda r: r["n"] > 0, ("ph", "cond", "acc")), ("pos", lambda r: r["ok"], ("ph", "cond", "what", "acc"))):
    S = [dict(r, acc=acc.get(r["vo"], "us/uk")) for r in R if r["kind"] == kind]
    if not S: continue
    print(kind.upper(), pct(sum(map(good, S)), len(S)), "| learned in just 3 tries " + pct(sum(r["n"] == 3 for r in S), len(S)) if kind == "learn" else "")
    for d in dims:
        c = collections.OrderedDict()
        for r in S: c.setdefault(r[d], []).append(good(r))
        print("  ", d, "  ".join(f"{k}: {pct(sum(v), len(v))}" for k, v in c.items()))
J = [r for r in R if r["kind"] == "junk"]
if J: print("OTHER TALK taken as a sample:", pct(sum(len(r["bad"]) for r in J), sum(r["n"] for r in J))); [print("  ", r["ph"], r["vo"], r["cond"], r["bad"]) for r in J if r["bad"]]
N = [r for r in R if r["kind"] == "neg"]
if N: print("OTHER TALK she acted on:", pct(sum(len(r["acts"]) for r in N), sum(r["n"] for r in N)), "| started listening:", sum(len(r["woke"]) for r in N)); [print("  ", r["ph"], r["vo"], r["cond"], r["acts"]) for r in N if r["acts"]]
