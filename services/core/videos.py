"""Video Maker: a person describes a concept, and Aadhi writes a short video for it.

Aadhi thinks first and writes second. One answer works out what the person wants, who watches, what they should
remember, and three different story ideas (`_think`). A second one turns the best idea into a storyboard (`_write`),
and a storyboard that only repeats the person's sentences is sent back. The person sees the thinking beside the video.

The model writes a storyboard, not pixels: which kinds of scenes, where they play, which drawings act in them and
what is said. The browser draws, scores and saves the video from that (apps/workspace/video-engine.jsx), so a video
needs no video service and no graphics card, and every word in it can be changed.

Everything the model returns is checked here before it is stored. Its text is only ever drawn as text.
"""
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from . import ai_plans, assistant
from .identity import require_membership
from .storage import connection

_log = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="videos")
_lock = threading.Lock()

SHAPES = ("wide", "tall", "square")
LENGTHS = {15: 4, 30: 7, 60: 13}  # seconds: number of scenes
LOOKS = {"sunny": "bright blue sky, friendly", "coral": "warm pink and peach", "forest": "fresh green", "neon": "purple night, modern", "royal": "navy and gold, premium", "candy": "pink and playful"}
MUSIC = {"happy": "upbeat", "calm": "slow and soft", "epic": "big and inspiring", "playful": "bouncy and funny", "tech": "modern electronic", "festive": "Indian celebration"}
PLACES = ("city", "village", "nature", "forest", "mountains", "sea", "underwater", "desert", "space", "sky", "room", "office", "shop", "stage", "shapes")
TIMES = ("day", "sunset", "night")
# kind: (fewest pictures, most pictures, what it shows)
KINDS = {
    "title": (1, 6, "opening: the main picture large, the others circle around it"),
    "story": (1, 3, "characters come on and act together; the first picture is the main character"),
    "journey": (2, 4, "the first picture travels through the place, passes the middle ones and arrives at the last one"),
    "change": (2, 2, "before and after: a dull problem is swept away by the bright answer; label both"),
    "steps": (2, 4, "how it works, one numbered step after the other; label each"),
    "many": (3, 6, "a set of choices, products or features on cards; label each"),
    "number": (1, 4, "one number counts up; only for a number that the person wrote"),
    "hub": (3, 6, "the first picture in the middle, connected to the others; label the others"),
    "words": (1, 3, "one strong sentence of 5 to 14 words fills the screen, a few words at a time"),
    "end": (2, 6, "closing: the name or message, with a short call to action in words"),
}
MAX_VIDEOS, MAX_WRITING, STUCK_MS = 200, 3, 15 * 60_000
MAX_SCENES = 16


def initialize():
    with connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS videos(
            id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, concept TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL,
            shape TEXT NOT NULL, seconds INTEGER NOT NULL, board TEXT, note TEXT, attempt TEXT,
            created_by TEXT NOT NULL, created_at BIGINT NOT NULL, updated_at BIGINT NOT NULL)""")
        # Tables from before 28 December 2026 have no plan.
        if os.environ.get("AADHI_DATABASE_URL"):
            db.execute("ALTER TABLE videos ADD COLUMN IF NOT EXISTS plan TEXT")
        elif "plan" not in {r[1] for r in db.execute("PRAGMA table_info(videos)")}:
            try:
                db.execute("ALTER TABLE videos ADD COLUMN plan TEXT")
            except sqlite3.OperationalError as exc:  # another worker that starts at the same moment was first
                if "duplicate column" not in str(exc):
                    raise
        db.execute("CREATE INDEX IF NOT EXISTS videos_of ON videos(tenant_id,created_at)")


def _now():
    return int(time.time() * 1000)


@lru_cache(maxsize=1)
def pictures():
    path = Path(__file__).resolve().parents[2] / "apps/workspace/public/video-pictures.json"
    return tuple(json.loads(path.read_text(encoding="utf-8"))["pictures"])


# ---------------------------------------------------------------- checking a storyboard

# Words people and models use, and the drawing that shows them.
ALSO = {
    "car": "automobile", "auto": "auto-rickshaw", "rickshaw": "auto-rickshaw", "tuktuk": "auto-rickshaw", "scooter": "motor-scooter", "bike": "bicycle", "cycle": "bicycle", "truck": "delivery-truck", "van": "delivery-truck",
    "lorry": "articulated-lorry", "train": "high-speed-train", "plane": "airplane", "flight": "airplane", "travel": "airplane", "tourism": "airplane", "boat": "sailboat", "delivery": "delivery-truck", "transport": "delivery-truck", "logistics": "delivery-truck",
    "phone": "mobile-phone", "smartphone": "mobile-phone", "app": "mobile-phone", "computer": "laptop", "software": "laptop", "website": "internet", "online": "internet", "digital": "laptop", "ai": "robot", "agent": "robot", "agents": "robot", "automation": "robot",
    "money": "money-bag", "savings": "money-bag", "price": "label", "payment": "credit-card", "finance": "chart-increasing", "growth": "chart-increasing", "sales": "chart-increasing", "profit": "chart-increasing", "graph": "bar-chart", "bill": "receipt", "invoice": "receipt",
    "tree": "deciduous-tree", "plant": "potted-plant", "plants": "potted-plant", "garden": "house-with-garden", "flower": "sunflower", "flowers": "bouquet", "rice": "cooked-rice", "wheat": "sheaf-of-rice", "farm": "tractor", "farming": "tractor", "crop": "sheaf-of-rice",
    "apple": "red-apple", "fruit": "mango", "fruits": "mango", "vegetable": "carrot", "vegetables": "carrot", "corn": "ear-of-corn", "chilli": "hot-pepper", "spice": "hot-pepper", "spices": "hot-pepper", "coffee": "hot-beverage", "tea": "teapot", "chai": "hot-beverage", "milk": "glass-of-milk",
    "food": "pot-of-food", "restaurant": "fork-and-knife-with-plate", "meal": "curry-rice", "curry": "curry-rice", "biryani": "curry-rice", "cake": "birthday-cake", "bakery": "croissant", "honey": "honey-pot", "bee": "honeybee", "juice": "tropical-drink",
    "clothes": "t-shirt", "clothing": "t-shirt", "fashion": "dress", "saree": "sari", "sarees": "sari", "shoe": "running-shoe", "shoes": "running-shoe", "jewellery": "ring", "jewelry": "ring", "diamond": "gem-stone", "beauty": "lipstick", "salon": "scissors",
    "medicine": "pill", "doctor": "woman-doctor", "clinic": "hospital", "health": "stethoscope", "dentist": "tooth", "fitness": "man-lifting-weights", "gym": "man-lifting-weights", "yoga": "woman-in-lotus-position", "cricket": "cricket", "football": "soccer-ball", "run": "woman-running",
    "teacher": "woman-teacher", "student": "girl", "students": "woman-student", "kids": "child", "children": "child", "education": "books", "learning": "open-book", "book": "open-book", "study": "books", "exam": "memo", "class": "woman-teacher",
    "farmer": "man-farmer", "cook": "woman-cook", "chef": "man-cook", "baker": "woman-cook", "engineer": "woman-technologist", "developer": "man-technologist", "programmer": "woman-technologist", "astronaut": "woman-astronaut", "artist": "woman-artist", "singer": "woman-singer",
    "police": "woman-police-officer", "fireman": "man-firefighter", "firefighter": "woman-firefighter", "worker": "man-construction-worker", "builder": "man-construction-worker", "mechanic": "man-mechanic", "scientist": "woman-scientist", "superhero": "woman-superhero", "hero": "woman-superhero",
    "businessman": "man-office-worker", "businesswoman": "woman-office-worker", "manager": "woman-office-worker", "man": "man-walking", "woman": "woman-walking", "people": "crowd", "customers": "crowd", "customer": "woman-raising-hand", "team": "crowd", "community": "crowd", "mother": "hugging", "father": "hugging", "grandmother": "old-woman", "grandfather": "old-man",
    "home": "house", "building": "office-building", "office": "office-building", "store": "shop", "market": "shop", "temple": "hindu-temple", "city": "cityscape", "village": "hut", "construction": "building-construction", "hotel": "hotel",
    "solar": "sun", "electricity": "high-voltage", "energy": "high-voltage", "power": "high-voltage", "lightning": "high-voltage", "idea": "light-bulb", "light": "light-bulb", "water": "droplet", "rain": "cloud-with-rain", "ocean": "water-wave", "wave": "water-wave", "earth": "globe", "world": "globe", "planet": "ringed-planet", "moon": "crescent-moon", "climate": "globe", "pollution": "factory", "plastic": "cup-with-straw", "recycle": "recycling-symbol", "recycling": "recycling-symbol",
    "love": "heart", "time": "alarm", "clock": "alarm", "speed": "stopwatch", "fast": "rocket", "launch": "rocket", "startup": "rocket", "goal": "target", "search": "magnifying-glass", "security": "shield", "safety": "shield", "safe": "shield", "lock": "locked", "success": "trophy", "winner": "trophy", "win": "trophy", "award": "trophy", "gift": "wrapped-gift", "offer": "wrapped-gift", "sale": "shopping-bags", "shopping": "shopping-bags", "box": "package", "email": "envelope", "mail": "envelope", "message": "speech-balloon", "chat": "speech-balloon", "news": "newspaper", "tools": "toolbox", "repair": "wrench", "settings": "gear", "music": "musical-notes", "dance": "woman-dancing", "movie": "clapper-board", "film": "clapper-board", "video": "video-camera", "photo": "camera", "photography": "camera", "game": "video-game", "paint": "artist-palette", "art": "artist-palette",
    "party": "party-popper", "celebration": "party-popper", "birthday": "birthday-cake", "wedding": "ring", "diwali": "diya-lamp", "festival": "diya-lamp", "holi": "artist-palette", "christmas": "christmas-tree", "pongal": "pot-of-food", "onam": "sailboat", "eid": "crescent-moon", "diya": "diya-lamp", "puppy": "dog", "kitten": "cat", "sheep": "ewe", "forest": "evergreen-tree", "wildlife": "tiger", "bulb": "light-bulb", "question": "red-question-mark", "sad": "worried-face", "happy": "grinning-face-with-smiling-eyes", "stress": "exploding-head",
}


def picture(name):
    """The drawing for a name, forgiving about how it is written; None when there is none."""
    known = pictures()
    name = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")
    if name in known:
        return name
    for form in (name, re.sub(r"ies$", "y", name), re.sub(r"es$", "", name), re.sub(r"s$", "", name)):
        found = form if form in known else ALSO.get(form.replace("-", ""), ALSO.get(form))
        if found:
            return found
    words = [w for w in name.split("-") if len(w) > 2]
    for word in reversed(words):  # "red delivery truck": the last word says what it is
        if word in known or word in ALSO:
            return word if word in known else ALSO[word]
    return None


def _text(value, size):
    text = re.sub(r"\s+", " ", re.sub(r"[*_`#<>\x00-\x1f]", " ", str(value or ""))).strip()
    if len(text) <= size:
        return text
    cut = text[:size].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-")


def _one(value, allowed, otherwise):
    return value if isinstance(value, str) and value in allowed else otherwise


_FIGURE = re.compile(r"\d+(?:[.,]\d+)*")


def _figures(text):
    return {m.replace(",", "") for m in _FIGURE.findall(str(text or ""))}


def _number(raw, said):
    """The number of a number scene. It counts only when the person wrote it (`said`); None accepts any."""
    if not isinstance(raw, dict):
        return None
    try:
        value = float(str(raw.get("value")).replace(",", ""))
    except ValueError:
        return None
    if not 0 <= value < 1e13:  # also refuses nan
        return None
    value = int(value) if value == int(value) else round(value, 2)
    if said is not None and str(value) not in said:
        return None
    return {"value": value, "before": _text(raw.get("before"), 4), "after": _text(raw.get("after"), 24)}


def _seconds(scene):
    """Long enough to read the words and to see everybody arrive."""
    count, letters = len(scene["things"]), len(scene["line"]) + len(scene["words"])
    if scene["kind"] == "words":
        return min(9.0, 2.2 + len(scene["line"].split()) * .42)
    if scene["kind"] in ("steps", "many", "hub"):
        letters += sum(len(x["label"]) for x in scene["things"])
        return min(8.0, max(4.0, 1.6 + count * .85, 1.4 + letters / 17))
    return min(7.0, max({"journey": 4.6, "change": 4.4, "number": 4.0}.get(scene["kind"], 3.6), 1.4 + letters / 17))


def check(raw, said=None, seconds=None):
    """A storyboard the studio can play, from whatever the model or the page sent. Raises ValueError when nothing is left.

    `said`: what the person wrote. With it, scenes that state a figure the person never gave lose that figure.
    `seconds`: the length asked for; scenes are timed to come close to it.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("scenes"), list):
        raise ValueError("The storyboard was not readable")
    allowed = _figures(said) if said is not None else None
    honest = _honest(allowed)

    scenes = []
    for item in raw["scenes"][:MAX_SCENES]:
        if not isinstance(item, dict):
            continue
        kind = _one(item.get("kind"), KINDS, "story")
        things, seen = [], set()
        for thing in item.get("things") if isinstance(item.get("things"), list) else []:
            thing = thing if isinstance(thing, dict) else {"picture": thing}
            name = picture(thing.get("picture"))
            if name and name not in seen:
                seen.add(name)
                label = _text(thing.get("label"), 28)
                things.append({"picture": name, "label": label if honest(label) else ""})
        line, words = _text(item.get("line"), 90), _text(item.get("words"), 90)
        if not honest(line):
            continue
        if not honest(words):
            words = ""
        number = _number(item.get("number"), allowed) if kind == "number" else None
        if kind == "number" and not number:
            kind = "story"
        fewest, most, _ = KINDS[kind]
        if len(things) < fewest:
            kind = "story" if things else "words"
            most = KINDS[kind][1]
        if not line or (kind == "words" and len(line.split()) < 3):
            if not line or not things:
                continue
            kind = "story"
            most = 3
        scene = {"kind": kind, "place": _one(item.get("place"), PLACES, "shapes"), "time": _one(item.get("time"), TIMES, "day"), "line": line,
                 "strong": _text(item.get("strong"), 40), "words": words, "things": things[:most]}
        if number:
            scene["number"] = number
        scene["seconds"] = _seconds(scene)
        scenes.append(scene)
    if not scenes:
        raise ValueError("The storyboard had no scenes")
    if seconds:
        limit = LENGTHS[seconds]
        if len(scenes) > limit:
            scenes = scenes[:limit - 1] + scenes[-1:]
        stretch = min(1.35, max(.8, seconds / sum(s["seconds"] for s in scenes)))
        for scene in scenes:
            scene["seconds"] = round(max(3.0, scene["seconds"] * stretch), 2)
    return {"title": _text(raw.get("title"), 80) or scenes[0]["line"][:80], "look": _one(raw.get("look"), LOOKS, "sunny"), "music": _one(raw.get("music"), MUSIC, "happy"), "scenes": scenes}


# ---------------------------------------------------------------- thinking about the concept

GOALS = {"sell": "make people want or buy something", "explain": "help people understand something", "teach": "show how to do something", "story": "entertain with a story", "greet": "wishes, thanks or an invitation",
         "inform": "news or an announcement", "inspire": "move people to feel or to act"}
_THINK = """You are the creative director of a film studio. A person tells you what they want a short animated video about. It may be one word, a rough note, an order ("make a video about..."), a question or a long text. Do not write the video yet. Think about it first.
Return only JSON: {"goal": one goal, "wants": what the person really wants, one sentence, "viewer": who will watch it, at most 8 words, "message": the one thing the viewer should remember, one sentence, "feeling": at most 4 words, "script": true only when the text is a finished script to be used word for word, "ideas": [{"title": 2 to 6 words, "story": 2 to 3 sentences}], "best": number of the strongest idea, counted from 1}
Goals: %s.
How to think:
- Read past the words to the purpose. "Umbrella repair" means: people should bring the umbrella they were about to throw away. Say it for this person's own subject.
- Give exactly 3 ideas, each of another type: 1. a small character with a problem, 2. a surprising comparison or "what if", 3. a journey from one place to another. No two may share the same character or the same moment.
- Each idea has a beginning, a turn and an ending. What the person offers or explains is the thing that makes the turn happen, so it must be seen in the story.
- An idea never retells the person's text in its order. It finds the moment that makes people feel or understand it.
- When the subject is general knowledge, such as how something works, use what you know and explain it correctly.
- Never invent figures, prices, dates, names, awards, quotes, phone numbers or web addresses, and claim nothing about the person's own business that they did not say.
- Write every text in the language the person writes in. Keep the keys and the goal in English.""" % "; ".join(f"{k}: {v}" for k, v in GOALS.items())


def _honest(allowed):
    """Whether a text states only figures the person gave. Small counts ("3 steps") are fine."""
    return lambda text: allowed is None or all(f in allowed or (f.isdigit() and int(f) <= 10) for f in _figures(text))


def check_plan(raw, said):
    """What Aadhi understood and the story ideas, safe to store and show. Raises ValueError when there is no idea."""
    if not isinstance(raw, dict):
        raise ValueError("The plan was not readable")
    honest = _honest(_figures(said))

    def own(value, size):
        text = _text(value, size)
        return text if honest(text) else ""
    ideas, best, wanted = [], 0, str(raw.get("best"))
    for n, idea in enumerate(raw["ideas"][:3] if isinstance(raw.get("ideas"), list) else [], 1):
        idea = idea if isinstance(idea, dict) else {"story": idea}
        story = own(idea.get("story"), 500)
        if story:
            if str(n) == wanted:
                best = len(ideas)
            ideas.append({"title": own(idea.get("title"), 60) or _text(story, 40), "story": story})
    if not ideas:
        raise ValueError("The plan had no ideas")
    return {"goal": _one(raw.get("goal"), GOALS, "inform"), "wants": own(raw.get("wants"), 240), "viewer": own(raw.get("viewer"), 80), "message": own(raw.get("message"), 200),
            "feeling": own(raw.get("feeling"), 40), "script": raw.get("script") is True, "ideas": ideas, "chosen": best}


def _think(concept, before=None):
    """The plan for a concept. `before`: a plan whose ideas the person has seen and does not want again."""
    request = {"text from the person": concept}
    if before:
        request["ideas they have already seen, so find new ones"] = [i["title"] + ": " + i["story"] for i in before["ideas"]]
    messages = [{"role": "system", "content": _THINK}, {"role": "user", "content": json.dumps(request, ensure_ascii=False)}]
    for last in (False, True):
        try:
            return check_plan(_ask(messages, 1500, 150), concept)
        except (ValueError, KeyError, TypeError):
            if last:
                raise


def _plain(text):
    return [w for w in re.split(r"[^\w\u0900-\u0dff]+", text.lower()) if w]


def repeated(board, concept):
    """The lines that were copied from the concept instead of being written for the video."""
    said = " " + " ".join(_plain(concept)) + " "
    return [s["line"] for s in board["scenes"] if len(_plain(s["line"])) >= 4 and f" {' '.join(_plain(s['line']))} " in said]


# ---------------------------------------------------------------- writing a storyboard

def _rules(seconds):
    kinds = "\n".join(f"- {k} ({a} to {b} pictures): {about}" for k, (a, b, about) in KINDS.items())
    count = LENGTHS[seconds]
    return f"""You are an award-winning director of short animated films. Turn the brief into a storyboard of about {seconds} seconds with {count - 1 if count > 4 else count} to {count} scenes.
Return only JSON: {{"title": short name, "look": one look, "music": one mood, "scenes": [{{"kind": ..., "place": ..., "time": "day", "sunset" or "night", "line": what the scene says, "strong": one to three words copied from line to highlight, "words": optional smaller second line, "things": [{{"picture": name from the list, "label": optional, at most 3 words}}], "number": only for kind number: {{"value": 300, "before": "₹", "after": "homes"}}}}]}}
Kinds of scenes:
{kinds}
Places: {", ".join(PLACES)}. "shapes" is an abstract background.
Looks: {"; ".join(f"{k}: {v}" for k, v in LOOKS.items())}.
Music: {"; ".join(f"{k}: {v}" for k, v in MUSIC.items())}.
How to make it good:
- The person's text is a brief, not a script. Never use its sentences as lines and never retell it in its order. Write new lines that tell the story.
- Tell the story you are given: its beginning, its turn and its ending. Without one, find a surprising angle yourself. Do not just list facts.
- Open with something that makes people stop. Let every scene lead to the next one. End with kind "end", which leaves the message behind.
- Use at least {min(4, count - 1)} different kinds, and change the place or the time as the story moves.
- Show what the person offers or explains in at least one scene in the middle, not only at the end.
- title: 2 to 6 words that make people curious. Never the first words of the text.
- line: 3 to 9 words, never a long sentence, plain and vivid, said out loud easily. No hashtags, no emoji.
- Choose pictures that show exactly what the line says. Never use a picture name that is not in the list.
- Write line, words and labels in the language the person writes in. Keep the keys and names from the lists in English.
- About the person, their business and their product, use only facts from their text. For general knowledge, use what you know and keep it correct. Never invent figures, prices, dates, names, awards, quotes, phone numbers or web addresses.
Pictures: {", ".join(pictures())}"""


def _ask(messages, size=5000, timeout=400):
    from .ai_gateway import generate
    from .application_factory import parse_json
    return parse_json(generate(messages, ai_plans.model_for(None), timeout=timeout, json_output=True, max_tokens=size, think=False, task="creative"))


def _titled(made, concept, plan):
    """A title of its own: small models like to give back the first words of the text."""
    title = " ".join(_plain(made["title"]))
    if plan and not plan["script"] and len(title.split()) >= 4 and " ".join(_plain(concept)).startswith(title):
        made["title"] = plan["ideas"][plan["chosen"]]["title"]
    return made


def _write(concept, seconds, board=None, change=None, plan=None):
    said = concept + "\n" + (change or "")
    request = {"text from the person": concept}
    script = bool(plan and plan["script"])
    if plan:
        request["brief"] = {k: plan[k] for k in ("goal", "wants", "viewer", "message", "feeling") if plan[k]}
        if script:
            request["note"] = "The text is a finished script. Use its own words as the lines, in its order."
        else:
            request["story to tell"] = plan["ideas"][plan["chosen"]]
    if change:
        request.update({"storyboard now": {k: board[k] for k in ("title", "look", "music", "scenes")}, "change it like this": change})
        # What the person typed into the scenes themselves is theirs too.
        said += "\n" + json.dumps(board, ensure_ascii=False)
    rules = _rules(seconds) + ("\nYou get a storyboard that exists. Make the change the person asks for, keep everything else as it is, and return the whole storyboard." if change else "")
    messages = [{"role": "system", "content": rules}, {"role": "user", "content": json.dumps(request, ensure_ascii=False)}]
    began, best = time.monotonic(), None  # (lines that only repeat the person, storyboard)
    for last in (False, True):
        try:
            made = _titled(check(_ask(messages), said, seconds), concept, plan)
        except Exception:  # noqa: BLE001 - a second try may do better, unless the first one already took long; a usable first one is kept
            if (last or time.monotonic() - began > 120) and not best:
                raise
            continue
        copied = [] if change or script else repeated(made, concept)
        if len(made["scenes"]) >= 3 and len(copied) * 4 <= len(made["scenes"]):
            return made
        if not best or (len(made["scenes"]) >= 3, -len(copied)) > (len(best[1]["scenes"]) >= 3, -best[0]):
            best = (len(copied), made)
        if copied:
            messages = messages[:2] + [{"role": "assistant", "content": json.dumps(made, ensure_ascii=False)},
                                       {"role": "user", "content": "These lines only repeat the person's text: " + json.dumps(copied, ensure_ascii=False) + ". Write the storyboard again and tell the story in your own new words."}]
    return best[1]


_PLACE_WORDS = (("shop", "shop store bakery market boutique"), ("office", "office team software company business startup crm erp"), ("space", "space rocket planet star astronaut"), ("sea", "sea beach boat island fishing"), ("underwater", "reef ocean underwater coral"),
                ("village", "village farm farmer rural"), ("forest", "forest tiger jungle wildlife"), ("mountains", "mountain trek himalaya snow"), ("desert", "desert camel rajasthan"), ("stage", "music concert dance festival wedding"),
                ("room", "home family kitchen room school class"), ("city", "city street delivery traffic town"), ("nature", "nature garden tree solar green energy"))


def simple(concept, seconds):
    """A storyboard made from the person's own sentences, for when no AI model answers."""
    sentences = [s for s in (_text(p, 400) for p in re.split(r"(?<=[.!?।])\s+|\n+", concept)) if s]
    lines = []
    for sentence in sentences:
        while len(sentence) > 80:
            comma = max(sentence.rfind(m, 20, 80) for m in (", ", "; ", " - ", ": "))
            at = comma if comma > 0 else max(sentence.rfind(" ", 20, 80), 20)
            lines.append(sentence[:at].strip(" ,;:-"))
            sentence = sentence[at:].strip(" ,;:-")
        if sentence:
            lines.append(sentence.rstrip("."))
    lines = lines[:LENGTHS[seconds] - 1] or ["Your idea"]
    text = " ".join(lines).lower()

    def drawn(part):
        found = []
        for word in re.findall(r"[a-z]{2,}", part.lower()):
            name = picture(word)
            if name and name not in found:
                found.append(name)
        return found
    everything = drawn(text) or ["light-bulb", "star", "heart"]
    places = [p for p, words in _PLACE_WORDS if set(words.split()) & set(re.findall(r"[a-z]+", text))] or ["nature", "city"]
    scenes, kinds = [], ("title", "story", "journey", "words", "story", "hub")
    for i, line in enumerate(lines):
        own = drawn(line)
        things = list(dict.fromkeys(own + everything[i % len(everything):] + everything))[:4 if i == 0 else 3]
        scenes.append({"kind": kinds[i % len(kinds)] if i else "title", "place": places[i % len(places)], "time": TIMES[i % 3], "line": line, "words": "", "things": things})
    title = _text(" ".join(lines[0].split()[:6]), 60)
    scenes.append({"kind": "end", "place": places[0], "time": "sunset", "line": title, "words": "", "things": (everything + ["star", "sparkles"])[:6]})
    return check({"title": title, "look": "sunny", "music": "happy", "scenes": scenes}, None, seconds)


# ---------------------------------------------------------------- the videos of an organization

def _public(row, full=True):
    status, note = row["status"], row["note"]
    if status == "writing" and row["updated_at"] < _now() - STUCK_MS:
        status, note = "failed" if not row["board"] else "ready", "This took too long and was stopped. Try again."
    out = {"id": row["id"], "title": row["title"], "concept": row["concept"], "status": status, "shape": row["shape"], "seconds": row["seconds"], "note": note, "created_at": row["created_at"], "updated_at": row["updated_at"]}
    board = json.loads(row["board"]) if row["board"] else None
    if board and not full:
        board = {**board, "scenes": board["scenes"][:1]}  # enough for the still in the list
    out["board"] = board
    if full:
        out["plan"] = json.loads(row["plan"]) if row["plan"] else None
    return out


def _row(db, uid, tenant, video_id):
    require_membership(db, uid, tenant)
    row = db.execute("SELECT * FROM videos WHERE id=? AND tenant_id=?", (video_id, tenant)).fetchone()
    if not row:
        raise LookupError("This video was not found")
    return row


def list_videos(uid, tenant):
    with connection() as db:
        require_membership(db, uid, tenant)
        return [_public(r, False) for r in db.execute("SELECT * FROM videos WHERE tenant_id=? ORDER BY created_at DESC,id LIMIT 60", (tenant,)).fetchall()]


def get(uid, tenant, video_id):
    with connection() as db:
        return _public(_row(db, uid, tenant, video_id))


def _reserve(uid, tenant):
    """Counts against the organization's daily AI requests, like a question to the assistant."""
    try:
        assistant.reserve_usage(uid, tenant)
    except RuntimeError as exc:
        raise OverflowError("Your organization has used its AI requests for today. The rate resets at midnight UTC.") from exc


def _writing(db, tenant):
    return db.execute("SELECT COUNT(*) AS n FROM videos WHERE tenant_id=? AND status='writing' AND updated_at>?", (tenant, _now() - STUCK_MS)).fetchone()["n"]


def create(uid, tenant, concept, shape="wide", seconds=30, background=True):
    concept = str(concept or "").strip()
    if not 3 <= len(concept) <= 3000:
        raise ValueError("Describe your video in 3 to 3000 characters")
    if shape not in SHAPES or seconds not in LENGTHS:
        raise ValueError("Choose a shape and a length from the list")
    video_id, attempt, now = str(uuid.uuid4()), uuid.uuid4().hex, _now()
    with _lock:
        with connection() as db:
            require_membership(db, uid, tenant)
            if _writing(db, tenant) >= MAX_WRITING:
                raise OverflowError(f"{MAX_WRITING} videos are being written already. Wait for one to finish.")
            if db.execute("SELECT COUNT(*) AS n FROM videos WHERE tenant_id=?", (tenant,)).fetchone()["n"] >= MAX_VIDEOS:
                raise OverflowError(f"You have {MAX_VIDEOS} videos. Delete some that you no longer need.")
        _reserve(uid, tenant)
        with connection() as db:
            db.execute("INSERT INTO videos(id,tenant_id,concept,title,status,shape,seconds,attempt,created_by,created_at,updated_at) VALUES(?,?,?,?,'writing',?,?,?,?,?,?)",
                       (video_id, tenant, concept, _text(concept, 60) or "Your video", shape, seconds, attempt, uid, now, now))
    _start(background, tenant, video_id, attempt, concept, seconds)
    return get(uid, tenant, video_id)


def plainly(uid, tenant, video_id):
    """Makes the simple version from the person's own sentences. Only when they ask for it: it has no story."""
    with connection() as db:
        row = _row(db, uid, tenant, video_id)
        if _public(row)["status"] == "writing":
            raise OverflowError("This video is being written. Wait until it is ready.")
        board = simple(row["concept"], row["seconds"])
        db.execute("UPDATE videos SET status='ready',note=?,board=?,title=?,plan=NULL,updated_at=? WHERE id=? AND tenant_id=?",
                   ("This simple version uses your own sentences. Choose “New idea” to let Aadhi write a story.", json.dumps(board, ensure_ascii=False), board["title"], _now(), video_id, tenant))
    return get(uid, tenant, video_id)


def _why(tenant):
    """Why the model did not answer, as far as the person can do something about it."""
    from . import ai_budget, ai_router
    if any((ai_budget.blocked(p, tenant) or "").startswith("organization") for p in ai_router.configured_providers()):
        return "Your organization has used its fast AI models for today, and Aadhi’s own model is slow just now. They are back at midnight UTC."
    return "The AI did not answer in time."


def rewrite(uid, tenant, video_id, change=None, background=True, idea=None):
    """Changes the storyboard as asked, or tells another of the ideas; without both, thinks of new ideas."""
    change = str(change or "").strip()
    if len(change) > 1000:
        raise ValueError("Describe the change in at most 1000 characters")
    attempt = uuid.uuid4().hex
    with _lock:
        with connection() as db:
            row = _row(db, uid, tenant, video_id)
            if _public(row)["status"] == "writing":
                raise OverflowError("This video is being written. Wait until it is ready.")
            plan = json.loads(row["plan"]) if row["plan"] else None
            if idea is not None and not (plan and 0 <= idea < len(plan["ideas"])):
                raise ValueError("Choose an idea from the list")
            if _writing(db, tenant) >= MAX_WRITING:
                raise OverflowError(f"{MAX_WRITING} videos are being written already. Wait for one to finish.")
        _reserve(uid, tenant)
        with connection() as db:
            db.execute("UPDATE videos SET status='writing',note=NULL,attempt=?,updated_at=? WHERE id=? AND tenant_id=?", (attempt, _now(), video_id, tenant))
    board = json.loads(row["board"]) if row["board"] else None
    _start(background, tenant, video_id, attempt, row["concept"], row["seconds"], board, change or None, plan, idea)
    return get(uid, tenant, video_id)


def _start(background, *args):
    if background:
        _pool.submit(_run, *args)
    else:
        _run(*args)


def _plan(video_id, attempt, concept, before):
    """Thinks about the concept and saves that at once, so that the person can read it while the scenes are written."""
    try:
        plan = _think(concept, before)
    except Exception as exc:  # noqa: BLE001 - the storyboard can still be written without it
        _log.warning("Video plan failed: %s: %s", type(exc).__name__, exc)
        return None
    with connection() as db:
        db.execute("UPDATE videos SET plan=?,updated_at=? WHERE id=? AND attempt=? AND status='writing'", (json.dumps(plan, ensure_ascii=False), _now(), video_id, attempt))
    return plan


def _run(tenant, video_id, attempt, concept, seconds, board=None, change=None, plan=None, idea=None):
    ai_plans.use_tenant(tenant)
    note, made, old = None, None, plan
    try:
        if idea is not None:
            plan = {**plan, "chosen": idea, "script": False}
        elif not (board and change) and (board or not plan):  # a plan whose video was never finished is still good
            plan = _plan(video_id, attempt, concept, plan)
        made = _write(concept, seconds, board, change if board else None, plan)
    except Exception as exc:  # noqa: BLE001 - whatever the model does, the person gets a video or a clear message
        _log.warning("Storyboard failed: %s: %s", type(exc).__name__, exc)
        if board:
            note = _why(tenant) + " Your video is as it was. Try again later."
        else:
            # No video from the typed sentences instead: people took that for Aadhi's work and found it thoughtless.
            note = _why(tenant) + " Your idea is saved, so you can try again here."
    status, keep = "ready" if made or board else "failed", old if board else plan
    with connection() as db:  # `attempt` keeps a late answer from replacing newer work
        if made:
            db.execute("UPDATE videos SET status=?,note=?,board=?,title=?,plan=?,updated_at=? WHERE id=? AND attempt=? AND status='writing'",
                       (status, note, json.dumps(made, ensure_ascii=False), made["title"], json.dumps(plan, ensure_ascii=False) if plan else None, _now(), video_id, attempt))
        else:
            db.execute("UPDATE videos SET status=?,note=?,plan=?,updated_at=? WHERE id=? AND attempt=? AND status='writing'", (status, note, json.dumps(keep, ensure_ascii=False) if keep else None, _now(), video_id, attempt))


def update(uid, tenant, video_id, board=None, shape=None):
    """Saves what the person changed by hand: words, scenes, colours, music or shape."""
    if shape is not None and shape not in SHAPES:
        raise ValueError("Choose a shape from the list")
    with connection() as db:
        row = _row(db, uid, tenant, video_id)
        clean = check(board, None, row["seconds"]) if board is not None else None
        if _public(row)["status"] == "writing":
            raise OverflowError("This video is being written. Wait until it is ready.")
        body = json.dumps(clean, ensure_ascii=False) if clean else row["board"]
        db.execute("UPDATE videos SET board=?,title=?,shape=?,status=?,note=NULL,updated_at=? WHERE id=? AND tenant_id=?",
                   (body, clean["title"] if clean else row["title"], shape or row["shape"], "ready" if body else row["status"], _now(), video_id, tenant))
    return get(uid, tenant, video_id)


def delete(uid, tenant, video_id):
    with connection() as db:
        _row(db, uid, tenant, video_id)
        db.execute("DELETE FROM videos WHERE id=? AND tenant_id=?", (video_id, tenant))
