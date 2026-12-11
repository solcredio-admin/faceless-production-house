"""Which 3D set the Blender backdrop shows for each scene, picked from the words spoken in it. Pure."""
import re

# set name -> words that call for it. Drawn from primitives in worker/mac/motion/blender_scenes.py.
WORDS = {
    "globe": "world earth globe planet global countries country continent international map",
    "city": "city cities town building buildings skyscraper office bank company market street",
    "coins": "money dollar dollars coin coins cash billion million price cost profit fund revenue pay paid sold",
    "rocket": "rocket space spacecraft probe launch satellite mission orbit moon mars nasa",
    "clock": "time clock year years century decades hours minutes deadline age ancient history",
    "water": "water ocean sea river lake flood wave waves rain ship boat",
    "mountains": "mountain mountains hill valley desert land landscape volcano rock climate",
    "trees": "tree trees forest jungle plant plants nature farm garden wood",
    "people": "people person human humans team crowd workers children family king queen army students",
}
ABSTRACT = ("orbit", "blocks", "tunnel")  # when nothing specific is said


def pick(narration, query, index, previous=None):
    said = set(re.findall(r"[a-z]+", f"{narration} {query}".lower()))
    scored = sorted(((len(said & set(words.split())), name) for name, words in WORDS.items()), key=lambda x: -x[0])
    for hits, name in scored:
        if hits and name != previous:
            return name
    return ABSTRACT[index % len(ABSTRACT)]


def for_scenes(scenes):
    out, previous = [], None
    for i, sc in enumerate(scenes):
        previous = pick(sc.get("narration", ""), sc.get("asset_query", ""), i, previous)
        out.append(previous)
    return out
