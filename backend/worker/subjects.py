"""Which 3D set the Blender backdrop shows for each scene, picked from what is said in it and what the video is about. Pure."""
import re

# set name -> words that call for it. Drawn from primitives in worker/mac/motion/blender_scenes.py.
WORDS = {
    "globe": "world earth globe planet global countries country continent international map nation nations border travel tourist",
    "city": "city cities town building buildings skyscraper office bank company companies market street business economy urban capital store shop retail",
    "coins": "money dollar dollars coin coins cash billion million price cost profit fund revenue pay paid sold rich wealth wealthy tax salary invest investment crypto debt loan stock stocks trade",
    "rocket": "rocket space spacecraft probe launch satellite mission orbit moon mars nasa astronaut galaxy star stars universe telescope",
    "clock": "time clock year years century decades hours minutes deadline age ancient history past future era medieval day days week month",
    "water": "water ocean sea river lake flood wave waves rain ship boat fish navy island coast beach storm shark whale submarine",
    "mountains": "mountain mountains hill valley desert land landscape volcano rock climate cliff canyon earthquake glacier ice snow cave",
    "trees": "tree trees forest jungle plant plants nature farm garden wood animal animals wildlife bird birds crop food harvest",
    "people": "people person human humans team crowd workers children family king queen army students society population community citizens public",
    "gears": "machine machines engine factory industry industrial technology invent invention inventor build built robot robots engineer engineering tool tools manufacturing production mechanical car cars vehicle train plane",
    "bulb": "idea ideas science scientist scientists discover discovery experiment brain think thinking mind learn research genius secret mystery theory solve problem answer why how knowledge",
    "shield": "war battle soldier soldiers defense defence security protect protection law police crime criminal castle empire attack weapon safe danger risk fraud scam court legal government military spy",
    "heart": "health body doctor medicine disease hospital virus blood life love sleep pain sick cure patient medical cancer diet exercise brain mental stress fear emotion",
    "screen": "internet phone computer data digital online app apps software code social video game games network hack hacker website email ai algorithm chip tech smartphone media screen",
}
ABSTRACT = ("orbit", "blocks", "tunnel")  # when nothing at all matches


def _stem(w):
    for tail, new in (("ies", "y"), ("ing", ""), ("es", ""), ("ed", ""), ("s", "")):
        if w.endswith(tail) and len(w) - len(tail) >= 4:
            return w[:-len(tail)] + new
    return w


def _words(text):
    return {_stem(w) for w in re.findall(r"[a-z]+", text.lower())}


VOCAB = {name: {_stem(w) for w in words.split()} for name, words in WORDS.items()}


def theme(scenes, topic=""):
    """The set that best sums up the whole video, or None."""
    title, whole = _words(topic), _words(" ".join(x.get("narration", "") for x in scenes))
    score, name = max((3 * len(title & v) + len(whole & v), n) for n, v in VOCAB.items())
    return name if score > 0 else None


def for_scenes(scenes, topic=""):
    """One set name per scene. A scene's own words count most, the topic title and the whole script keep the video on theme,
    and neighbours never repeat when another set fits."""
    title, whole = _words(topic), _words(" ".join(s.get("narration", "") for s in scenes))
    out, previous = [], None
    for i, sc in enumerate(scenes):
        said = _words(f"{sc.get('narration', '')} {sc.get('asset_query', '')}")
        ranked = sorted(((3 * len(said & v) + 1.5 * len(title & v) + 0.2 * len(whole & v), name) for name, v in VOCAB.items()), reverse=True)
        pick = next((name for score, name in ranked if score > 0 and name != previous), None)
        previous = pick or ABSTRACT[i % len(ABSTRACT)]
        out.append(previous)
    return out
