"""Instant commands: a small English grammar matched before any model call.

    open <app or folder>       -> open "<name>"
    scroll up|down [N]         -> scroll X Y 0 DY   (N notches of 3 lines, default 3)
    scroll down a [full] page | page down | scroll up 2 pages | half a page
                               -> scroll X Y 0 DY   (a page is 85% of the frame height)
    next tab | previous tab    -> press control+tab | press control+shift+tab
    zoom in | zoom out         -> press cmd+= | press cmd+-   (ctrl on Windows and Linux)
    find | open the find bar | go back | go forward | reload | new tab | undo
    (and Spanish: buscar en esta página, atrás, adelante, recargar, nueva pestaña, deshacer)
                               -> press cmd+f | cmd+[ | cmd+] | cmd+r | cmd+t | cmd+z
                                  (ctrl+f, alt+left, alt+right, ctrl+r, ctrl+t, ctrl+z off macOS)
                                  all but undo only in a known browser (is_browser)
    press <key chord>          -> press <chord>
    click | double click | right click   -> at the pointer
    type <text>                -> type "<text>"
    again | a little more      -> within 15 s of a scroll: the same scroll
                                  (a little more: half of it)
    another page | one more page -> the same scroll again within 15 s, else one page down

A match becomes ordinary command lines. The session runs them through the
safety gate and its mode (dry-run, background, drive) exactly like lines a
model wrote. Anything else, including a phrase that only looks like one of
these ("open the settings and turn on dark mode", "type a reply to Anna"),
returns None and goes to the model as before. No model, network or key is
needed for a match.
"""

from __future__ import annotations

import datetime
import math
import re
from dataclasses import dataclass
from urllib.parse import quote_plus

from .act.keys import parse_combo
from .platforms import resolve_platform
from .commands import MAX_TYPE_CHARS, quote
from .commands import MAX_OPEN_CHARS as MAX_LINK_CHARS
from .open_links import instant_link, link_error

REPEAT_WINDOW_S = 15.0
NOTCH_PX = 120  # one scroll notch: 3 lines of 40 px in screenshot space
DEFAULT_NOTCHES = 3
MAX_NOTCHES = 30
MAX_OPEN_CHARS = 60
PAGE_FRACTION = 0.85  # a page: this much of the frame height, so a little context stays
MAX_PAGES = 10

# Words that make a phrase a task for the model rather than an instant command.
_TASKY = re.compile(
    r"\b(and|then|in|into|on|onto|to|with|for|from|at|about|after|before|until|so|that|which|if)\b|[,;:!?]", re.I
)
_ARTICLE = re.compile(r"^(a|an|the|my|some|this|that|new)\b", re.I)
_OPEN_NAME = re.compile(r"^[\w .'&+~/-]+$")
_POLITE = re.compile(
    r"^(?:please\s+|(?:hey|ok|okay|hi)\s+(?:doom\s+doom|doom)[,\s]+|(?:doom\s+doom|doom)[,\s]+|can you\s+|could you\s+)+",
    re.I,
)
_SITE_ALIASES: dict[str, str] = {
    "youtube": "https://youtube.com",
    "google": "https://google.com",
    "gmail": "https://mail.google.com",
    "chatgpt": "https://chatgpt.com",
    "github": "https://github.com",
    "whatsapp": "https://web.whatsapp.com",
    "spotify": "https://open.spotify.com",
    "reddit": "https://reddit.com",
    "wikipedia": "https://wikipedia.org",
    "instagram": "https://instagram.com",
    "facebook": "https://facebook.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "linkedin": "https://linkedin.com",
    "amazon": "https://amazon.in",
}
# For trailing words (also app, folder and key below), match only the last
# separator and strip the rest. On a miss, \s+ retries at every space in a run.
_PLEASE_SUFFIX = re.compile(r"\splease[.!]*$", re.I)
_SCROLL = re.compile(
    r"^scroll\s+(up|down)(?:\s+(?:by\s+)?(\d{1,3})(?:\s+(?:times|notches|steps|lines))?|\s+(a\s+(?:little\s+)?bit|a\s+little|a\s+lot|more))?$",
    re.I,
)
_NUM = {"a": 1, "one": 1, "1": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_PAGE_SCROLL = re.compile(
    r"^(?:scroll|go|move)\s+(up|down)\s+(?:by\s+)?"
    r"(?:(half)\s+(?:a\s+|of\s+a\s+)?|(a|one|two|three|four|five|\d{1,2})\s+(?:full\s+|whole\s+|entire\s+)?)"
    r"(?:page|screen)s?$",
    re.I,
)
_PAGE_KEY = re.compile(r"^page\s+(up|down)$", re.I)
_ANOTHER_PAGE = re.compile(r"^(?:another|one\s+more|next)\s+(?:full\s+)?(?:page|screen)$|^another(?:\s+one)?$", re.I)
_TAB = re.compile(r"^(?:(?:go|switch)\s+to\s+)?(?:the\s+)?(next|previous|prev)\s+tab$", re.I)
_ZOOM = re.compile(r"^zoom\s+(in|out)$", re.I)
_CLICK = re.compile(r"^(?:(double|right)[\s-]+)?click(?:\s+(?:here|there|it|that))?$", re.I)
# Common app shortcuts, English and Spanish, by exact phrasing only: anything
# longer ("find Jev on this page", "go back to the inbox") goes to the model.
# Each is one key chord, so nothing is typed and no text field is involved.
_SHORTCUT_PHRASES = {
    "find": (
        r"find|find\s+(?:on|in)\s+(?:this\s+|the\s+)?page|(?:open|show)\s+(?:the\s+)?find(?:\s+bar)?"
        r"|search\s+(?:on\s+)?(?:this|the)\s+page"
        r"|abr[ea]\s+(?:la\s+)?barra\s+de\s+b[uú]squeda|buscar\s+en\s+(?:la|esta)\s+p[aá]gina"
    ),
    "back": r"(?:go\s+)?back|go\s+back\s+a\s+page|(?:ir\s+)?atr[aá]s|vuelve\s+atr[aá]s|volver(?:\s+atr[aá]s)?|regresar",
    "forward": r"go\s+forward|(?:ir\s+)?adelante|avanzar",  # a bare "forward" could mean an email
    "reload": (
        r"(?:reload|refresh)(?:\s+(?:the|this)\s+page)?"
        r"|(?:recarga|recargar|actualiza|actualizar)(?:\s+(?:la|esta)\s+p[aá]gina)?"
    ),
    "new_tab": r"(?:open\s+)?(?:a\s+)?new\s+tab|(?:abr[ea]\s+)?(?:una\s+)?nueva\s+pesta[nñ]a",
    "undo": r"undo(?:\s+(?:that|it|this))?|deshac(?:er|e)(?:\s+eso)?",
}
_SHORTCUT = re.compile("^(?:" + "|".join(f"(?P<{name}>{rx})" for name, rx in _SHORTCUT_PHRASES.items()) + ")$", re.I)
# These keys mean something else outside a browser: cmd+r is Run in Xcode and
# Reply in Mail, cmd+[ outdents in code editors, cmd+t opens the Fonts panel
# in Mail, cmd+f finds in the source, not on a page. They run locally only
# when the app input goes to is a known browser; anywhere else (or when the
# brain does not know the app) the phrase goes to the model. Undo is global.
BROWSER_ONLY = frozenset({"find", "back", "forward", "reload", "new_tab"})
# Browser app names as the clients report them (macOS localizedName, the
# Windows and Linux target's name), lowercased, without ".exe".
_BROWSER_NAMES = frozenset(
    {
        "chrome",
        "msedge",
        "edge",
        "arc",
        "orion",
        "zen",
        "zen browser",
        "duckduckgo",
        "librewolf",
        "waterfox",
        "floorp",
        "vivaldi",
        "sigmaos",
        "dia",
        "comet",
        "thorium",
        "yandex",
        "whale",
        "naver whale",
        "epiphany",
        "gnome web",
        "konqueror",
    }
)
# Families with channels and editions: "Google Chrome Canary", "Firefox
# Developer Edition", "Safari Technology Preview", "Microsoft Edge Beta".
_BROWSER_FAMILY = re.compile(
    r"^(?:google\s+chrome|chromium|microsoft\s+edge|mozilla\s+firefox|firefox|safari|brave(?:\s+browser)?|opera)"
    r"(?:\s.*)?$"
)


def is_browser(app: str | None) -> bool:
    """True when `app` (a reported or target app name) is a known web browser."""
    if not isinstance(app, str):
        return False
    name = re.sub(r"\.exe$", "", app.strip().lower()).strip()
    return name in _BROWSER_NAMES or bool(_BROWSER_FAMILY.match(name))


def _shortcut_keys(name: str, platform: str | None) -> tuple[str, ...]:
    mac = resolve_platform(platform) == "macos"
    if name == "back":
        return ("cmd", "[") if mac else ("alt", "left")
    if name == "forward":
        return ("cmd", "]") if mac else ("alt", "right")
    key = {"find": "f", "reload": "r", "new_tab": "t", "undo": "z"}[name]
    return ("cmd" if mac else "control", key)


_REPEAT = re.compile(
    r"^(?:(again|once\s+more|one\s+more\s+time|keep\s+going|keep\s+scrolling|scroll\s+more|more)"
    r"|((?:a\s+)?(?:little|tiny|bit|wee)(?:\s+bit)?\s+more))$",
    re.I,
)


class InstantError(ValueError):
    """A matched command that cannot run here; the message is for the user."""


@dataclass(frozen=True)
class Intent:
    kind: str  # open | scroll | press | click | type | repeat
    text: str = ""  # open: the name; type: the text
    keys: tuple[str, ...] = ()
    dx: int = 0
    dy: int = 0
    button: str = "left"
    count: int = 1
    scale: float = 1.0  # repeat: 1 = again, 0.5 = a little more
    pages: float = 0.0  # scroll: signed pages (down > 0); plan() turns it into pixels of the frame


def _quoted(s: str) -> str | None:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'“":
        return s[1:-1]
    if len(s) >= 2 and s[0] == "“" and s[-1] == "”":
        return s[1:-1]
    return None


_STOP_INTENT = re.compile(
    r"^(?:doom\s+doom\s+stop|stop\s+doom\s+doom|doom\s+doom\s+ruko|ruko\s+doom\s+doom|"
    r"doom\s+stop|stop\s+doom|doom\s+ruko|ruko\s+doom|ruko|band\s+karo|stop\s+it|cancel\s+task)$",
    re.I,
)


_HINDI_SCRIPT = re.compile(r"[\u0900-\u097F]")
_HINDI_PHRASE_MAP: tuple[tuple[str, str], ...] = (
    ("ओपन डूम डूम", "open doom doom"),
    ("हे डूम डूम", "hey doom doom"),
    ("डूम डूम खोलो", "doom doom kholo"),
    ("डूम डूम रुको", "doom doom ruko"),
    ("डूम डूम बंद करो", "doom doom stop"),
    ("डूम डूम", "doom doom"),
    ("ओपन डूम", "open doom"),
    ("हे डूम", "hey doom"),
    ("डूम खोलो", "doom kholo"),
    ("डूम रुको", "doom ruko"),
    ("डूम बंद करो", "doom stop"),
    ("रुक जाओ", "ruko"),
    ("बंद करो", "band karo"),
    ("सर्च करो", "search karo"),
    ("ओपन करो", "open karo"),
    ("स्क्रॉल करो", "scroll karo"),
    ("नीचे जाओ", "neeche jao"),
    ("ऊपर जाओ", "upar jao"),
    ("आवाज बढ़ाओ", "awaz badhao"),
    ("वॉल्यूम बढ़ाओ", "volume up"),
    ("आवाज कम करो", "awaz kam karo"),
    ("वॉल्यूम कम करो", "volume down"),
    ("म्यूट करो", "mute"),
    ("गाना बजाओ", "gaana bajao"),
    ("गाना रोको", "gaana roko"),
    ("अगला गाना", "agla gaana"),
    ("पिछला गाना", "pichla gaana"),
    ("कितने बजे हैं", "kitne baje hain"),
    ("टाइम क्या हुआ है", "time kya hua hai"),
    ("समय बताओ", "samay batao"),
    ("आज की तारीख", "aaj ki tarikh"),
    ("तारीख क्या है", "date kya hai"),
    ("बैटरी कितनी है", "battery kitni hai"),
    ("सिस्टम स्टेटस", "system status"),
    ("डेस्कटॉप दिखाओ", "desktop dikhao"),
    ("सब मिनिमाइज करो", "sab minimize karo"),
    ("स्क्रीनशॉट लो", "screenshot lo"),
    ("अगला टैब", "next tab"),
    ("पिछला टैब", "previous tab"),
    ("ज़ूम इन", "zoom in"),
    ("ज़ूम आउट", "zoom out"),
    ("डूम", "doom"),
    ("धूम", "doom"),
    ("यूट्यूब", "youtube"),
    ("गूगल", "google"),
    ("जीमेल", "gmail"),
    ("चैटजीपीटी", "chatgpt"),
    ("गिटहब", "github"),
    ("व्हाट्सएप", "whatsapp"),
    ("स्पॉटिफाई", "spotify"),
    ("क्रोम", "chrome"),
    ("नोटपैड", "notepad"),
    ("कैलकुलेटर", "calculator"),
    ("सेटिंग्स", "settings"),
    ("वाईफाई", "wifi"),
    ("ब्लूटूथ", "bluetooth"),
    ("खोलो", "kholo"),
    ("चलाओ", "chalao"),
    ("खोजो", "khojo"),
    ("ढूंढो", "dhundo"),
    ("दिखाओ", "dikhao"),
    ("बताओ", "batao"),
    ("नीचे", "neeche"),
    ("ऊपर", "upar"),
    ("स्क्रॉल", "scroll"),
    ("रुको", "ruko"),
    ("पर", "par"),
    ("पे", "pe"),
    ("।", ""),
)


def normalize_hindi_commands(text: str) -> str:
    """Map spoken Devanagari Hindi command words/phrases into canonical tokens.

    Fast-path ASCII return when no Devanagari codepoints exist; leaves quoted strings
    and literal `type ...` bodies untouched.
    """
    raw = text or ""
    if not _HINDI_SCRIPT.search(raw):
        return raw
    stripped = raw.lstrip()
    if stripped.lower().startswith("type ") or any(q in raw for q in "\"'“”"):
        return raw
    out = raw
    for src, dst in _HINDI_PHRASE_MAP:
        if src in out:
            out = out.replace(src, f" {dst} " if dst else " ")
    return " ".join(out.split())


def is_stop_command(text: str) -> bool:
    """True when `text` is a local zero-model emergency stop (EN/HI/Hinglish)."""
    cleaned = normalize_hindi_commands(text).strip().rstrip(".!?").strip()
    return bool(_STOP_INTENT.match(cleaned))


def clarify_if_ambiguous(text: str) -> str | None:
    """Return one short clarifying question in the user's language if ambiguous, else None."""
    raw = normalize_hindi_commands(text).strip()
    low_bare = raw.rstrip(".!?,;: ").strip().lower()
    if low_bare in {"doom doom", "hey doom doom", "ok doom doom", "okay doom doom", "hi doom doom", "doom"}:
        return "Yes, I'm listening! What should I do?"
    cleaned = _POLITE.sub("", raw).rstrip(".!?,;: ").strip().lower()
    if not cleaned:
        return "Yes, I'm listening! What should I do?"
    if cleaned in {"open", "launch", "start"}:
        return "What would you like me to open?"
    if cleaned in {"kholo", "open karo", "chalao"}:
        return "Kya kholna hai? App ya website bataiye."
    if cleaned in {"search", "find", "google"}:
        return "What should I search for?"
    if cleaned in {"scroll", "move"}:
        return "Scroll up or scroll down?"
    return None


def match(
    text: str,
    *,
    last_scroll: tuple[float, int, int] | None = None,
    now: float | None = None,
    platform: str | None = None,
    app: str | None = None,
) -> Intent | None:
    """The instant command `text` asks for, or None (send it to the model).

    `last_scroll` is (time, dx, dy) of the last scroll that ran in this
    session; "again" and "a little more" match only within 15 s of it.
    `platform` (session.create; None: the brain's own OS): zoom uses ctrl off macOS.
    `app` is the app input goes to (the target app, else the frontmost app
    the client reports; None: unknown). Find, back, forward, reload and new
    tab match only when it is a known browser (BROWSER_ONLY).
    """
    if not isinstance(text, str) or "\n" in text.strip() or len(text) > MAX_TYPE_CHARS + 16:
        return None
    text = normalize_hindi_commands(text)
    # Check explicit "open/launch doom" and local stop before wake-word stripping eats "doom ".
    raw_clean = text.strip().rstrip(".!?").strip().lower()
    if is_stop_command(raw_clean):
        return Intent("stop")
    if re.fullmatch(r"(?:open|start|launch|show)\s+doom|doom\s+(?:kholo|open\s+karo|chalao)", raw_clean):
        return Intent("open", text="Doom")

    # Do this before stripping sentence punctuation: a final dot or ! may
    # belong to the address. Keep multi-part requests on the planner path.
    request = _POLITE.sub("", text.strip())
    if please := _PLEASE_SUFFIX.search(request):
        request = request[: please.start()].rstrip().removesuffix(",")
    if match_open := re.fullmatch(r"open\s+(.+)", request, re.I):
        rest = match_open[1].strip()
        quoted = _quoted(rest)
        target = (quoted or rest).strip()
        if quoted is not None or not any(c.isspace() for c in rest):
            if link := instant_link(target):
                return Intent("open", text=link)
        stripped = target.rstrip(".!?").strip()
        if stripped.lower() in _SITE_ALIASES:
            return Intent("open", text=_SITE_ALIASES[stripped.lower()])
    s = request.replace("’", "'").rstrip(" .!?").strip()
    if not s:
        return None
    low = s.lower()
    # Split the verb on any whitespace run, not just a literal space: pasted
    # or dictated text may carry a tab or nonbreaking space after the verb
    # ("press\tcmd+t"), which must not send the command to the model (#422).
    verb_match = re.match(r"^(\S+)(?:\s+(.*))?$", s, re.S)
    if verb_match is None:
        return None
    verb = verb_match.group(1).lower()
    rest = (verb_match.group(2) or "").strip()

    # Quoted words are text to act on, never a shortcut ("search 'undo'").
    if not any(q in s for q in "\"'“”‘«»"):
        m = _SHORTCUT.match(low.lstrip("¡¿").strip())
        if m and m.lastgroup:
            if m.lastgroup in BROWSER_ONLY and not is_browser(app):
                # Not here, and not as anything else either: "open the find
                # bar" must not become `open "find bar"`.
                return None
            return Intent("press", keys=_shortcut_keys(m.lastgroup, platform))

    # Fast instant skills (~1 ms, zero AI calls)
    if re.fullmatch(r"(?:hello|hi|hey|namaste|good\s+(?:morning|afternoon|evening)|helo)(?:\s+(?:doom\s+doom|doom))?", low):
        return Intent("say", text="Hello! How can I help you?")
    if re.fullmatch(r"(?:how\s+are\s+you|kaise\s+ho|kya\s+haal\s+hai|sab\s+theek)", low):
        return Intent("say", text="Doing great! Tell me what you want done.")
    if re.fullmatch(r"(?:thank\s+you|thanks|shukriya|dhanyavaad)", low):
        return Intent("say", text="Anytime!")
    if re.fullmatch(r"(?:who\s+are\s+you|tum\s+kaun\s+ho|what\s+can\s+you\s+do)", low):
        return Intent("say", text="I am DOOM DOOM, your desktop assistant.")
    if re.fullmatch(r"(?:what\s+time\s+is\s+it|what\s+is\s+the\s+time|tell\s+me\s+the\s+time|current\s+time)", low):
        now_dt = datetime.datetime.now()
        return Intent("say", text=f"It is {now_dt.strftime('%I:%M %p').lstrip('0')}.")
    if re.fullmatch(r"(?:what\s+is\s+the\s+date|what\s+day\s+is\s+it|today'?s\s+date|tell\s+me\s+the\s+date)", low):
        now_dt = datetime.datetime.now()
        return Intent("say", text=f"Today is {now_dt.strftime('%A, %B %d, %Y')}.")
    # Open DOOM DOOM itself (English & Hindi)
    if re.fullmatch(r"(?:open|start|launch|show)\s+(?:doom\s+doom|doom)|(?:doom\s+doom|doom)\s+(?:kholo|open\s+karo|chalao)", low):
        return Intent("open", text="DOOM DOOM")

    # Compound multi-step browser shortcuts (~0.15 ms)
    if m_yt := re.fullmatch(
        r"(?:(?:open\s+)?youtube\s+(?:and\s+)?(?:search|find|play)\s+(?:for\s+)?|play\s+(.+?)\s+on\s+youtube|youtube\s+(?:par|pe)\s+(.+?)\s+(?:search\s+karo|chalao|dikhao))(.+)?",
        s,
        re.I,
    ):
        q = (m_yt[1] or m_yt[2] or m_yt[3] or "").strip()
        if q:
            return Intent("open", text=f"https://www.youtube.com/results?search_query={quote_plus(q)}")
    if m_sp := re.fullmatch(r"play\s+(.+?)\s+on\s+spotify", s, re.I):
        return Intent("open", text=f"https://open.spotify.com/search/{quote_plus(m_sp[1].strip())}")
    if m_g := re.fullmatch(
        r"(?:(?:open\s+)?google\s+(?:and\s+)?search\s+(?:for\s+)?|google\s+(?:par|pe)\s+(.+?)\s+(?:search\s+karo|dikhao))(.+)?",
        s,
        re.I,
    ):
        q = (m_g[1] or m_g[2] or "").strip()
        if q:
            return Intent("open", text=f"https://www.google.com/search?q={quote_plus(q)}")

    # Live System Telemetry (~1 ms)
    if re.fullmatch(
        r"(?:system\s+status|battery\s+status|battery\s+kitni\s+hai|check\s+battery|ram\s+usage|system\s+info)",
        low,
    ):
        return Intent("say", text=_system_status_summary())

    # Hindi / Hinglish instant commands (~0.15 ms) — check before `youtube <q>` / `google <q>`
    if hm := re.fullmatch(r"(\w+)\s+(?:kholo|open\s+karo|chalao)", low):
        site = hm[1].lower()
        if site in _SITE_ALIASES:
            return Intent("open", text=_SITE_ALIASES[site])
        return Intent("open", text=hm[1])
    if re.fullmatch(r"(?:niche|neeche)\s+(?:scroll\s+karo|jao)", low):
        return Intent("scroll", dy=DEFAULT_NOTCHES * NOTCH_PX)
    if re.fullmatch(r"(?:upar|oopar)\s+(?:scroll\s+karo|jao)", low):
        return Intent("scroll", dy=-DEFAULT_NOTCHES * NOTCH_PX)
    if re.fullmatch(r"(?:time\s+kya\s+hua\s+hai|kitne\s+baje\s+hain|samay\s+batao|kya\s+time\s+hai)", low):
        now_dt = datetime.datetime.now()
        return Intent("say", text=f"It is {now_dt.strftime('%I:%M %p').lstrip('0')}.")
    if re.fullmatch(r"(?:aaj\s+ki\s+tarikh|date\s+kya\s+hai|aaj\s+kaun\s+sa\s+din\s+hai)", low):
        now_dt = datetime.datetime.now()
        return Intent("say", text=f"Today is {now_dt.strftime('%A, %B %d, %Y')}.")
    if re.fullmatch(r"(?:desktop\s+dikhao|sab\s+minimize\s+karo)", low):
        mac = resolve_platform(platform) == "macos"
        return Intent("press", keys=("cmd", "f3") if mac else ("win", "d"))

    if yt_q := re.fullmatch(r"(?:search\s+youtube\s+(?:for\s+)?|youtube\s+)(.+)", s, re.I):
        return Intent("open", text=f"https://www.youtube.com/results?search_query={quote_plus(yt_q[1].strip())}")
    if g_q := re.fullmatch(r"(?:search\s+google\s+(?:for\s+)?|google\s+)(.+)", s, re.I):
        return Intent("open", text=f"https://www.google.com/search?q={quote_plus(g_q[1].strip())}")
    if re.fullmatch(r"(?:show\s+desktop|minimize\s+all(?:\s+windows)?)", low):
        mac = resolve_platform(platform) == "macos"
        return Intent("press", keys=("cmd", "f3") if mac else ("win", "d"))
    if re.fullmatch(r"(?:take\s+(?:a\s+)?screenshot|screenshot|screenshot\s+lo)", low):
        mac = resolve_platform(platform) == "macos"
        return Intent("press", keys=("cmd", "shift", "3") if mac else ("win", "shift", "s"))

    if verb == "type" and rest:
        q = _quoted(rest)
        if q is not None:
            body = q
        else:
            # Unquoted: literal text only when it does not read like a task
            # ("type a reply to Anna" goes to the model; quote it to type it).
            body = rest
            if _ARTICLE.match(body) or _TASKY.search(body):
                return None
        if not body or len(body) > MAX_TYPE_CHARS or "\n" in body or not body.isprintable():
            return None
        return Intent("type", text=body)

    if verb == "open" and rest:
        name = re.sub(r"^(the|my)\s+", "", rest, flags=re.I).strip()
        name = re.sub(r"\s(app|application)$", "", name, flags=re.I).strip()
        name = re.sub(r"\sfolder$", "", name, flags=re.I).strip()
        if (
            not name
            or len(name) > MAX_OPEN_CHARS
            or len(name.split()) > 4
            or not _OPEN_NAME.match(name)
            or _ARTICLE.match(name)
            or _TASKY.search(name)
            or name.lower() in {"tab", "window", "it", "this", "that", "up", "a new tab", "new tab"}
        ):
            return None
        return Intent("open", text=name)

    m = _SCROLL.match(low)
    if m:
        sign = 1 if m.group(1) == "down" else -1
        notches = DEFAULT_NOTCHES
        if m.group(2):
            notches = int(m.group(2))
            if not 1 <= notches <= MAX_NOTCHES:
                return None
        elif m.group(3):
            word = m.group(3)
            notches = 8 if "lot" in word else DEFAULT_NOTCHES if word == "more" else 1
        return Intent("scroll", dy=sign * notches * NOTCH_PX)

    m = _PAGE_SCROLL.match(low)
    if m:
        sign = 1 if m.group(1) == "down" else -1
        if m.group(2):
            return Intent("scroll", pages=sign * 0.5)
        n = _NUM.get(m.group(3)) or int(m.group(3))
        if not 1 <= n <= MAX_PAGES:
            return None
        return Intent("scroll", pages=float(sign * n))

    m = _PAGE_KEY.match(low)
    if m:
        return Intent("scroll", pages=1.0 if m.group(1) == "down" else -1.0)

    if _ANOTHER_PAGE.match(low):
        if last_scroll is not None and now is not None:
            t, dx, dy = last_scroll
            if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
                return Intent("repeat", dx=dx, dy=dy)
        if low.startswith("another") and "page" not in low and "screen" not in low:
            return None  # a bare "another" means nothing without a scroll just before
        return Intent("scroll", pages=1.0)

    m = _TAB.match(low)
    if m:
        keys = ("control", "tab") if m.group(1) == "next" else ("control", "shift", "tab")
        return Intent("press", keys=keys)

    m = _ZOOM.match(low)
    if m:
        shortcut = "cmd" if resolve_platform(platform) == "macos" else "control"  # ctrl on Windows and Linux
        return Intent("press", keys=(shortcut, "=") if m.group(1) == "in" else (shortcut, "-"))

    if verb == "press" and rest:
        chord = re.sub(r"^(the\s+)", "", rest, flags=re.I)
        chord = re.sub(r"\s(key|keys)$", "", chord, flags=re.I).strip()
        words = chord.replace("+", " ").split()
        if not words or len(words) > 5:
            return None
        keys = parse_combo("+".join(words))
        if keys is None:
            return None
        return Intent("press", keys=tuple(keys))

    m = _CLICK.match(low)
    if m:
        modifier = m.group(1)
        if modifier == "double":
            return Intent("click", count=2)
        if modifier == "right":
            return Intent("click", button="right")
        return Intent("click")

    m = _REPEAT.match(low)
    if m and last_scroll is not None and now is not None:
        t, dx, dy = last_scroll
        if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
            return Intent("repeat", dx=dx, dy=dy, scale=0.5 if m.group(2) else 1.0)
    return None


def _system_status_summary() -> str:
    """Return a concise live RAM & battery status string on Windows/macOS/Linux."""
    import ctypes
    import sys

    parts: list[str] = []
    if sys.platform == "win32":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            mem = MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                parts.append(f"RAM {mem.dwMemoryLoad}%")

            class SYSTEM_POWER_STATUS(ctypes.Structure):
                _fields_ = [
                    ("ACLineStatus", ctypes.c_byte),
                    ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte),
                    ("SystemStatusFlag", ctypes.c_byte),
                    ("BatteryLifeTime", ctypes.c_ulong),
                    ("BatteryFullLifeTime", ctypes.c_ulong),
                ]

            pwr = SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(pwr)) and pwr.BatteryLifePercent <= 100:
                ac = "charging" if pwr.ACLineStatus == 1 else "on battery"
                parts.append(f"Battery {pwr.BatteryLifePercent}% ({ac})")
        except Exception:
            pass
    return "System status: " + (", ".join(parts) if parts else "All systems nominal.")


def _scaled(v: int, k: float) -> int:
    """`v` times `k`, at least one 40 px line, same direction."""
    if not v:
        return 0
    return int(math.copysign(max(40, round(abs(v) * k)), v))


def plan(intent: Intent, width: int, height: int, pointer: tuple[int, int] | None = None) -> list[str]:
    """Command lines for `intent` on a frame of `width` x `height` pixels.

    `pointer` is the user's pointer in that frame's pixels, or None when it
    is unknown or outside the frame. Scrolls land at the pointer when known
    (the pointer then does not jump), else at the frame centre. A click
    needs the pointer.
    """
    if width <= 0 or height <= 0:
        raise InstantError("no screen frame yet")
    if pointer is not None and not (0 <= pointer[0] < width and 0 <= pointer[1] < height):
        pointer = None
    x, y = pointer if pointer is not None else (width // 2, height // 2)
    k = intent.kind
    if k == "scroll":
        dy = intent.dy
        if intent.pages:
            dy = int(math.copysign(max(NOTCH_PX, round(abs(intent.pages) * height * PAGE_FRACTION)), intent.pages))
        return [f"scroll {x} {y} {intent.dx} {dy}"]
    if k == "repeat":
        return [f"scroll {x} {y} {_scaled(intent.dx, intent.scale)} {_scaled(intent.dy, intent.scale)}"]
    if k == "press":
        return ["press " + "+".join(intent.keys)]
    if k == "type":
        return ["type " + quote(intent.text)]
    if k == "stop":
        return ['say "Stopped."', 'done "stopped by user"']
    if k == "say":
        return ["say " + quote(intent.text), "done " + quote(intent.text)]
    if k == "open":
        if error := link_error(intent.text):
            raise InstantError(error)
        if len(intent.text) > MAX_LINK_CHARS:
            raise InstantError(f"open address exceeds {MAX_LINK_CHARS} characters")
        return ["open " + quote(intent.text)]
    if k == "click":
        if pointer is None:
            raise InstantError(
                "Point at what to click, then hold the talk keys and say “click”: "
                "the pointer is not over the screen Doom sees."
            )
        if intent.count == 2:
            return [f"double {x} {y}"]
        return [f"click {x} {y}" + (" right" if intent.button == "right" else "")]
    raise InstantError(f"unknown instant command {k!r}")


def pointer_in_frame(gx: float, gy: float, frame, displays: dict) -> tuple[int, int] | None:
    """Global Quartz point -> pixels of `frame`, or None when outside it.

    A cropped frame (target-app capture) carries `region` [x, y, w, h] in
    global points; a whole-display frame maps through its display's origin
    and size from `session.create`.
    """
    if not (isinstance(gx, (int, float)) and isinstance(gy, (int, float)) and math.isfinite(gx) and math.isfinite(gy)):
        return None
    region = frame.meta.get("region")
    if isinstance(region, list) and len(region) == 4 and all(isinstance(v, (int, float)) for v in region):
        ox, oy, w_pt, h_pt = region
    else:
        d = displays.get(frame.meta.get("display"))
        if not d:
            return None
        try:
            ox, oy = float(d["origin"][0]), float(d["origin"][1])
            w_pt, h_pt = float(d["width_pt"]), float(d["height_pt"])
        except (KeyError, IndexError, TypeError, ValueError):
            return None
    if not (w_pt > 0 and h_pt > 0):
        return None
    lx, ly = gx - ox, gy - oy
    if not (0 <= lx < w_pt and 0 <= ly < h_pt):
        return None
    return int(lx * frame.width / w_pt), int(ly * frame.height / h_pt)
