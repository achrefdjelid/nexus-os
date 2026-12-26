"""Assistant back ends.

* Built in: a small intent parser for commands, and for everything else a small language model that runs on this
  computer (ashref.core.localai). With the user's agreement it looks facts up on Wikipedia.
* Commands only: the parser alone. Sends nothing anywhere.
* Online: a language model behind an API, used only after the user adds an API key in Settings.
* Ollama: models that run on this computer, set up in Settings (ashref.core.ollama), or a server the user runs elsewhere.

Models may ask to use desktop tools. Each call is validated against its schema, and tools that change something or
send personal data to the model run only after the user confirms them.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import http.client
import json
import logging
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import psutil

from . import calc, paths
from .looks import LOOKS

log = logging.getLogger("ashref.ai")
VENDOR = Path("/usr/lib/ashref/vendor")
SYSTEM = """You are the built-in assistant of Ashref OS, a Debian 13 based Linux distribution with a Wayland desktop \
(Wayfire compositor, GTK 4 apps, a taskbar with an applications menu). Help the user with their computer and general questions. \
Keep answers short and practical; they appear in a narrow side panel, so avoid tables. Light Markdown is shown \
(bold, lists, inline code). Answer in the language the user writes in. Software is installed with the Store app or \
apt. Use the provided tools when the user asks you to do something on the computer, and say plainly what happened. \
Tools reach only the user's own files, never hidden folders, and never anything that needs an administrator. \
The user can decline a tool call; accept that and do not retry it."""
MAX_ROUNDS = 8


class AIError(RuntimeError):
    pass


class NeedsModel(AIError):
    """The built-in assistant was asked something that takes its language model, which isn't on this computer yet."""


@dataclass(frozen=True)
class Picture:
    """An image a tool hands to the model, with a line that says what it shows."""
    data: bytes
    note: str = ""
    media_type: str = "image/png"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    params: dict[str, dict]
    run: Callable[..., str]
    confirm: bool = True
    model_only: bool = False      # useful only to a model (it looks at the result); the offline commands leave it out

    def schema(self) -> dict:
        return {"type": "object", "properties": self.params, "required": list(self.params), "additionalProperties": False}

    def validate(self, args) -> dict:
        """Check model output strictly. The SDK's tolerant JSON parser may hand over a truncated object."""
        if not isinstance(args, dict) or set(args) != set(self.params):
            raise ValueError(f"expected exactly these arguments: {', '.join(self.params) or 'none'}")
        for name, spec in self.params.items():
            kind = {"string": str, "integer": int, "boolean": bool}[spec["type"]]
            if type(args[name]) is not kind:
                raise ValueError(f"{name} must be of type {spec['type']}")
            if "enum" in spec and args[name] not in spec["enum"]:
                raise ValueError(f"{name} must be one of {spec['enum']}")
            if kind is str and len(args[name]) > 10_000:
                raise ValueError(f"{name} is too long")
        return args


# -- credentials: stored in the login keyring, never in the settings file
def _secret_schema(name: str = "org.ashrefos.Assistant"):
    import gi
    gi.require_version("Secret", "1")
    from gi.repository import Secret
    return Secret, Secret.Schema.new(name, Secret.SchemaFlags.NONE,
                                     {"provider": Secret.SchemaAttributeType.STRING})


def store_key(key: str) -> None:
    secret, schema = _secret_schema()
    if key:
        secret.password_store_sync(schema, {"provider": "anthropic"}, secret.COLLECTION_DEFAULT, "Ashref OS assistant: API key",
                                   key.strip(), None)
    else:
        secret.password_clear_sync(schema, {"provider": "anthropic"}, None)


def load_key() -> str | None:
    try:
        secret, schema = _secret_schema()
        if key := secret.password_lookup_sync(schema, {"provider": "anthropic"}, None):
            return key
        _s, earlier = _secret_schema("org.nexusos.Assistant")             # stored by a version before 4.4: moved over once
        if key := secret.password_lookup_sync(earlier, {"provider": "anthropic"}, None):
            store_key(key)
            secret.password_clear_sync(earlier, {"provider": "anthropic"}, None)
        return key
    except Exception as e:  # no keyring in this session
        log.warning("keyring is not available: %s", e)
        return None


APP_NAMES = {  # what people call the apps in French and Arabic -> the name the app carries
    "fichiers": "Files", "paramètres": "Settings", "parametres": "Settings", "réglages": "Settings", "reglages": "Settings",
    "navigateur": "Web Browser", "calculatrice": "Calculator", "calendrier": "Calendar", "agenda": "Calendar", "boutique": "Store",
    "logithèque": "Store", "éditeur de texte": "Text Editor", "editeur de texte": "Text Editor", "sauvegarde": "Backup",
    "moniteur système": "System Monitor", "visionneuse": "Image Viewer", "lecteur multimédia": "Media Player",
    "الملفات": "Files", "ملفات": "Files", "الاعدادات": "Settings", "اعدادات": "Settings", "المتصفح": "Web Browser", "متصفح": "Web Browser",
    "الطرفيه": "Terminal", "الحاسبه": "Calculator", "حاسبه": "Calculator", "التقويم": "Calendar", "الملاحظات": "Notes", "ملاحظات": "Notes",
    "المتجر": "Store", "متجر": "Store", "محرر النصوص": "Text Editor", "الصور": "Image Viewer", "مراقب النظام": "System Monitor",
}
UNITS = {"s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "seconde": 1, "secondes": 1, "ثانيه": 1, "ثواني": 1, "ثوان": 1,
         "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60, "دقيقه": 60, "دقائق": 60, "دقايق": 60,
         "h": 3600, "hr": 3600, "hour": 3600, "hours": 3600, "heure": 3600, "heures": 3600, "ساعه": 3600, "ساعات": 3600}
_UNIT = "|".join(sorted(UNITS, key=len, reverse=True))
ON, OFF = r"on|enable|enabled|activer?|active|شغل|فعل", r"off|disable|disabled|désactiver?|desactiver?|طفي|اطفي|اوقف|عطل"


def plain(text: str) -> str:
    """Typed text made comparable: Arabic letters in their bare form, digits as 0-9, no vowel marks or stretching."""
    text = unicodedata.normalize("NFKC", text).replace("\u0640", "")
    text = "".join(c for c in text if not unicodedata.combining(c) or c in "\u0300\u0301\u0302\u0308\u0327")
    text = unicodedata.normalize("NFC", text)
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ة", "ه"), ("ى", "ي")):
        text = text.replace(a, b)
    return text.translate({ord(a): str(i) for i, a in enumerate("٠١٢٣٤٥٦٧٨٩")}).strip()


SMALL_TALK = [      # a greeting needs no language model
    (r"(?:hello|hi|hey|good (?:morning|evening|afternoon))(?: there)?", "Hello! What can I do for you?"),
    (r"(?:hi |hello )?how are you(?: doing)?(?: today)?|what'?s up", "All is well, thank you. What can I do for you?"),
    (r"thanks|thank you(?: very much| so much)?", "You're welcome."),
    (r"bonjour|salut|bonsoir|coucou", "Bonjour ! Que puis-je faire pour vous ?"),
    (r"(?:comment )?(?:ça|ca) va(?: bien)?|comment (?:vas[- ]tu|allez[- ]vous)", "Ça va bien, merci ! Que puis-je faire pour vous ?"),
    (r"merci(?: beaucoup| bien)?", "Avec plaisir."),
    (r"(?:ال)?سلام(?: عليكم)?(?: ورحمه الله(?: وبركاته)?)?", "وعليكم السلام! واش نقدر نعاونك؟"),
    (r"مرحبا|اهلا|صباح الخير|مساء الخير|صباح النور", "أهلا وسهلا! واش نقدر نعاونك؟"),
    (r"(?:سلام )?(?:واش راك|واش راك خويا|واش راكم|كيراك|كي راك|كيف حالك|كيفك|لاباس|لاباس عليك|واش احوالك)", "لاباس، الحمد لله! وانت؟ واش نقدر نعاونك؟"),
    (r"شكرا(?: جزيلا| بزاف)?|يعطيك الصحه|صحيت|بارك الله فيك|صحا", "العفو، راني هنا كي تحتاجني."),
]


class Offline:
    """Understands a fixed set of commands, in English and in everyday French and Arabic, and says so when it does not."""
    UNKNOWN = "That isn't a command I know."
    HELP = ("Commands I carry out at once:\n"
            "• open files   • settings display   • install vlc\n• dark mode   • accent rose   • night light on\n"
            "• volume 40   • louder   • mute   • brightness 60\n• find budget report   • read notes.txt   • list Documents\n"
            "• note buy milk   • notes about milk   • events today\n• remind me in 10 minutes to stretch\n"
            "• screenshot   • lock   • workspace 2\n• system status   • security status   • time   • 12% * 80\n\n"
            "The basic ones also work in French and Arabic (“ouvre fichiers”, “الوضع الليلي”, “ذكرني بعد 5 دقائق”).")

    def __init__(self, tools: dict[str, Tool]):
        self.tools = tools

    @staticmethod
    def _seconds(amount: str, unit: str) -> int:
        return max(1, min(int(amount) * UNITS[unit.lower()], 366 * 86400))

    def parse(self, text: str) -> tuple[str, dict] | None:
        t = plain(text).rstrip(".!?؟ ")
        app = lambda m: {"name": APP_NAMES.get(m[1].strip().lower(), m[1].strip())}                     # noqa: E731
        remind = lambda m: {"seconds": self._seconds(m[1], m[2]), "text": (m[3] or "Timer").strip()}   # noqa: E731
        switch = lambda m: {"on": bool(re.fullmatch(ON, m[1], re.I))}                                   # noqa: E731
        rules = [
            # reminders and timers
            (rf"(?:remind me|reminder|timer|set a timer|rappelle[- ]moi|minuteur)(?: in| for| dans| de)?\s+(\d{{1,4}})\s*({_UNIT})(?:\s+(?:to|that|about|de|d'|pour)\s*(.+))?", "set_reminder", remind),
            (rf"(?:ذكرني|فكرني|موقت|مؤقت)(?: بعد| في)?\s+(\d{{1,4}})\s*({_UNIT})(?:\s+(?:باش |بان |ان |ب(?=ال))?\s*(.+))?", "set_reminder", remind),
            # look and sound
            (r"(?:use |switch to |turn on |enable |mode |thème |theme )?(dark|light|sombre|clair)(?: mode| theme)?", "set_theme",
             lambda m: {"scheme": {"sombre": "dark", "clair": "light"}.get(m[1].lower(), m[1].lower())}),
            (r"(?:ال)?وضع (?:ال)?(ليلي|داكن|مظلم|نهاري|فاتح)|(?:ال)?(داكن|فاتح)", "set_theme",
             lambda m: {"scheme": "light" if (m[1] or m[2]) in ("نهاري", "فاتح") else "dark"}),
            (rf"(?:use |set |change )?(?:the )?(?:template|design|look|قالب|القالب|تصميم|التصميم)(?: to)?\s+({'|'.join(LOOKS)})(?: glass)?|({'|'.join(LOOKS)}) (?:template|design|look)", "set_template",
             lambda m: {"name": (m[1] or m[2]).lower()}),
            (r"(?:set )?(?:the )?(?:accent|couleur|لون)(?: colou?r)?(?: to)?\s+(\w+)", "set_accent", lambda m: {"color": m[1].lower()}),
            (r"(?:set )?(?:the |le |ال)?(?:volume|صوت)(?: to| à)?\s+(\d{1,3})\s*%?", "set_volume", lambda m: {"percent": min(100, int(m[1]))}),
            (r"(louder|volume up|turn (?:it|the volume|the sound) up|monte le son|plus fort|(?:زيد|علي|ارفع)(?: في)? (?:ال)?صوت)(?: شويه)?|(?:quieter|softer|volume down|turn (?:it|the volume|the sound) down|baisse le son|moins fort|(?:نقص|هبط|اخفض)(?: من| في)? (?:ال)?صوت)(?: شويه)?",
             "step_volume", lambda m: {"up": bool(m[1])}),
            (r"(brighter|(?:زيد|ارفع)(?: في)? (?:ال)?(?:ضو|سطوع|اضاءه))(?: شويه)?|(?:darker|dimmer|(?:نقص|هبط|اخفض)(?: من| في)? (?:ال)?(?:ضو|سطوع|اضاءه))(?: شويه)?", "step_brightness", lambda m: {"up": bool(m[1])}),
            (r"(?:طفي|سكت|حبس) (?:ال)?صوت", "set_mute", lambda m: {"on": True}),
            (r"(un)?mute|(?:couper|coupe) le son|(?:اكتم|كتم) الصوت", "set_mute", lambda m: {"on": not (m.lastindex and m[1])}),
            (r"(?:set )?(?:the |la |ال)?(?:brightness|luminosité|luminosite|سطوع)(?: to| à)?\s+(\d{1,3})\s*%?", "set_brightness", lambda m: {"percent": min(100, int(m[1]))}),
            (rf"night light\s+({ON}|{OFF})|(?:mode nuit|éclairage nocturne)\s+({ON}|{OFF})", "set_night_light", lambda m: {"on": bool(re.fullmatch(ON, m[1] or m[2], re.I))}),
            (rf"(?:do not disturb|dnd|ne pas déranger|عدم الازعاج)\s+({ON}|{OFF})", "set_do_not_disturb", switch),
            # the desktop
            (r"(?:take a |take |prendre une )?(?:screenshot|capture d'écran|capture d'ecran|capture)|(?:لقطه شاشه|صور الشاشه|خذ لقطه)", "take_screenshot", lambda m: {}),
            (r"lock(?: the screen| screen)?|verrouille(?:r)?(?: l'écran| l'ecran)?|(?:اقفل|قفل)(?: الشاشه)?", "lock_screen", lambda m: {}),
            (r"(?:go to |switch to )?(?:workspace|bureau|مساحه العمل|سطح المكتب)\s+(\d)", "switch_workspace", lambda m: {"number": int(m[1])}),
            (r"(?:open |start |go to |ouvre |lance )?(?:my |the |mon |l')?(.+?) (?:space|workspace)|(?:افتح|حل|شغل|ابدا)?\s*(?:مساحه|سبيس|ورك سبيس)\s+(.+)", "open_space", lambda m: {"name": m[1] or m[2]}),
            (r"(?:open )?(?:the )?(\w+) settings|settings(?: for)?\s+(\w+)|(?:paramètres|parametres|réglages|اعدادات)\s+(\w+)", "open_settings",
             lambda m: {"page": (m[1] or m[2] or m[3]).lower()}),
            (r"(?:install|installer|installe|ثبت|نصب)\s+(.+)", "find_software", lambda m: {"name": m[1]}),
            (r"(?:open|launch|start|run|ouvre|ouvrir|lance|lancer)\s+(?:the |le |la |les |l')?(.+)", "open_app", app),
            (r"(?:افتح|شغل|حل)\s+(.+)", "open_app", app),
            # files, notes, calendar
            (r"(?:read|show|lis|lire|اقرا)\s+(.+\.\w{1,8})", "read_file", lambda m: {"path": m[1]}),
            (r"(?:list|ls|what(?:'s| is) in|liste)\s+(?:the |my )?(.+?)(?: folder)?", "list_folder", lambda m: {"path": m[1]}),
            (r"(?:notes? (?:about|on|with)|find notes?|search notes?(?: for)?)\s+(.+)", "find_notes", lambda m: {"query": m[1]}),
            (r"(?:find|search(?: for)?|look for|cherche|trouve|recherche)\s+(.+)", "search_files", lambda m: {"query": m[1]}),
            (r"(?:ابحث عن|حوس على|دور على)\s+(.+)", "search_files", lambda m: {"query": m[1]}),
            (r"(?:make a |new |add a )?note:?\s+(.+)", "create_note", lambda m: {"text": m[1]}),
            (r"(?:ملاحظه|دون|اكتب ملاحظه):?\s+(.+)", "create_note", lambda m: {"text": m[1]}),
            (r"(?:events?|agenda|calendar|what(?:'s| is) on)(?: for)? (today|tomorrow|this week|the week)|my day|(?:agenda|évènements|evenements) (aujourd'hui|cette semaine)|مواعيد (اليوم|الاسبوع)",
             "list_events", lambda m: {"days": 7 if "week" in (m[1] or "") or "semaine" in (m[2] or "") or m[3] == "الاسبوع" else 2 if m[1] == "tomorrow" else 1}),
            # the computer
            (r"security(?: status| check)?|is (?:my|this) computer (?:safe|secure)|(?:état|etat) de (?:la )?sécurité|حاله الامان|الامان", "security_status", lambda m: {}),
            (r"(?:system )?(?:status|info)|how is (?:my|the) (?:computer|system)|battery|disk space|memory|(?:état|etat) du système|حاله (?:النظام|الجهاز)", "system_status", lambda m: {}),
        ]
        for pattern, name, args in rules:
            m = re.fullmatch(pattern, t, re.I | re.S)
            if m and name in self.tools:
                try:
                    return name, self.tools[name].validate(args(m))
                except ValueError:
                    continue        # "open the display settings" names no settings page of that word: let a later rule try
        return None

    def ask(self, text, on_text, confirm, cancelled) -> None:
        if not self.command(text, on_text):
            on_text(f"{self.UNKNOWN}\n\n{self.HELP}\n\nFor open questions, turn on the built-in AI in Settings › Assistant.")

    def command(self, text, on_text) -> bool:
        """Carry out a command, or say that this isn't one."""
        if call := self.parse(text):
            name, args = call  # typed by the user, so no second confirmation is needed
            result = self.tools[name].run(**args)
            on_text(result.note if isinstance(result, Picture) else result)
            return True
        t = plain(text).rstrip(".!?؟ ").lower()
        if re.fullmatch(r"(?:what(?:'s| is) the )?(?:time|date)|what time is it|what day is it|quelle heure(?: est[- ]il)?|heure|(?:كم|شحال)(?: راهي)? الساعه|الوقت|الساعه", t):
            on_text(f"It's {dt.datetime.now():%A, %-d %B %Y, %H:%M}.")
            return True
        for pattern, answer in SMALL_TALK:
            if re.fullmatch(pattern, t):
                on_text(answer)
                return True
        if re.fullmatch(r"help|commands|what can (?:you|i) (?:do|say|ask).*|que (?:peux|sais)[- ]tu faire|aide|(?:مساعده|واش تقدر (?:دير|تدير)|ماذا (?:تستطيع|يمكنك).*|عاوني)", t):
            on_text(self.HELP)
            return True
        try:
            if re.search(r"\d", text):
                on_text(calc.pretty(calc.evaluate(plain(text).rstrip("=?"))))
                return True
        except calc.CalcError:
            pass
        return False

    def reset(self) -> None:
        pass


class BuiltIn:
    """Commands first; everything else goes to the model on this computer."""
    KEEP = 8                    # messages of the conversation the model sees again

    def __init__(self, tools: dict[str, Tool], model: str, lookup: bool):
        from . import localai
        self.local, self.offline, self.lookup = localai, Offline(tools), lookup
        self.model = localai.MODELS.get(model) or localai.MODELS["small"]
        self.messages: list[dict] = []

    def reset(self) -> None:
        self.messages = []

    @staticmethod
    def system() -> str:
        return (f"You are the assistant of Ashref OS, a Linux desktop based on Debian 13. You run on the user's own computer. Today is {dt.date.today():%A, %-d %B %Y}. "
                "Answer in the language and dialect the user writes in. Answer directly, in a few sentences or a short list; no tables. "
                "If you don't know something, say so instead of guessing. Software is installed with the Store app or with apt. "
                "You can't see the screen or files. The user can type commands such as “dark mode”, “volume 40”, “open files” or “remind me in 10 minutes”, and the system carries them out.")

    def ask(self, text, on_text, confirm, cancelled) -> None:
        if self.offline.command(text, on_text):
            return
        if not self.model.ready():
            on_text(f"{Offline.UNKNOWN} To answer questions I need my language model, which is downloaded once ({self.model.size / 1e9:.1f} GB) and then runs on this computer.")
            raise NeedsModel()
        found = self.local.look_up(text) if self.lookup and self.local.wants_facts(text) else []
        question = text
        if found:
            notes = "\n\n".join(f"{title}: {beginning}" for title, beginning, _url in found)
            question = f"{text}\n\n(Beginnings of Wikipedia articles found for this question. Take facts and numbers only from them. If they don't contain a number or name that was asked for, say that you aren't sure of it. If they are about something else, ignore them.)\n{notes}"
        history = [m for m in self.messages[-self.KEEP:]]
        engine = self.local.ENGINE_PROCESS
        try:
            engine.start(self.model, cancelled)
            answer = engine.chat([{"role": "system", "content": self.system()}, *history, {"role": "user", "content": question}], on_text, cancelled)
        except self.local.LocalError as e:
            raise AIError(str(e)) from e
        if found:
            on_text("\n\nLooked up: " + ", ".join(f"[{title}]({url})" for title, _b, url in found))
        self.messages += [{"role": "user", "content": text}, {"role": "assistant", "content": answer[:2000]}]


DEFAULT_MODEL = "claude-opus-5-6"       # used while Settings names no other


class Online:
    def __init__(self, tools: dict[str, Tool], model: str, api_key: str | None, base_url: str | None = None):
        if VENDOR.is_dir() and str(VENDOR) not in sys.path:
            sys.path.append(str(VENDOR))
        try:
            import anthropic
        except ImportError as e:
            raise AIError("The part for the online API isn't installed.") from e
        self.sdk, self.tools, self.model = anthropic, tools, model
        extra = {"base_url": base_url} if base_url else {}
        self.client = anthropic.Anthropic(api_key=api_key, **extra) if api_key else anthropic.Anthropic(**extra)
        self.messages: list = []
        self.web_search = False

    def reset(self) -> None:
        self.messages = []

    def _definitions(self) -> list[dict]:
        own = [{"name": t.name, "description": t.description, "input_schema": t.schema(), "eager_input_streaming": True}
               for t in self.tools.values()]
        # The service runs the search itself. Called directly (not from code it writes), which every model accepts.
        search = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 5, "allowed_callers": ["direct"]}] if self.web_search else []
        return own + search

    def ask(self, text, on_text, confirm, cancelled) -> None:
        start = len(self.messages)
        self.messages.append({"role": "user", "content": text})
        try:
            self._loop(on_text, confirm, cancelled)
        except BaseException as e:
            del self.messages[start:]  # a failed turn leaves no half-finished exchange behind
            a = self.sdk
            if isinstance(e, a.AuthenticationError):
                raise AIError("The API key was rejected. Check it in Settings › Assistant.") from e
            if isinstance(e, a.PermissionDeniedError):
                raise AIError("This API key isn't allowed to use the selected model.") from e
            if isinstance(e, a.NotFoundError):
                raise AIError(f"The model “{self.model}” isn't available to this account.") from e
            if isinstance(e, a.RateLimitError):
                raise AIError("Too many requests right now. Try again in a minute.") from e
            if isinstance(e, a.APIStatusError):
                raise AIError(f"The API returned an error: {e.message}") from e
            if isinstance(e, a.APIConnectionError):
                raise AIError("Can't reach the API. Check the network connection.") from e
            if isinstance(e, a.AnthropicError):
                raise AIError("The API isn't set up yet. Add an API key in Settings › Assistant.") from e
            if isinstance(e, ValueError):
                raise AIError("The reply was damaged. Try again.") from e
            raise

    def _loop(self, on_text, confirm, cancelled) -> None:
        for _ in range(MAX_ROUNDS):
            with self.client.beta.messages.stream(
                model=self.model, max_tokens=16000, system=SYSTEM, tools=self._definitions(), messages=self.messages,
                thinking={"type": "adaptive"}, output_config={"effort": "medium"},
                cache_control={"type": "ephemeral"},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            ) as stream:
                for piece in stream.text_stream:
                    if cancelled():
                        raise AIError("Stopped.")
                    on_text(piece)
                reply = stream.get_final_message()
            self.messages.append({"role": "assistant", "content": reply.content})
            if reply.stop_reason == "pause_turn":
                continue
            if reply.stop_reason == "refusal":
                raise AIError("The model declined to answer this request.")
            if reply.stop_reason == "max_tokens":
                raise AIError("The reply was too long and was cut off.")
            calls = [b for b in reply.content if b.type == "tool_use"]
            if reply.stop_reason != "tool_use" or not calls:
                if cited := sources(reply.content):
                    on_text("\n\nSources:\n" + "\n".join(f"- [{title}]({url})" for title, url in cited))
                return
            self.messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": b.id, **run_tool(self.tools, b.name, b.input, confirm)} for b in calls]})
            on_text("\n\n")
        raise AIError("The assistant took too many steps and was stopped.")


def sources(content) -> list[tuple[str, str]]:
    """The web pages an answer cites, once each, in the order they are first cited."""
    found: dict[str, str] = {}
    for block in content:
        for c in getattr(block, "citations", None) or []:
            url = getattr(c, "url", None)
            if url and re.match(r"https?://", url) and url not in found:
                found[url] = (getattr(c, "title", None) or url).strip()
    return [(title, url) for url, title in found.items()]


def run_tool(tools: dict[str, Tool], name: str, args, confirm) -> dict:
    tool = tools.get(name)
    if tool is None:
        return {"content": f"There is no tool named {name}.", "is_error": True}
    try:
        args = tool.validate(args)
        if tool.confirm and not confirm(tool, args):
            return {"content": "The user declined this action.", "is_error": True}
        result = tool.run(**args)
        if isinstance(result, Picture):
            return {"content": [{"type": "image", "source": {"type": "base64", "media_type": result.media_type,
                                                              "data": base64.standard_b64encode(result.data).decode()}},
                                {"type": "text", "text": result.note or "The picture that was asked for."}]}
        return {"content": result or "Done."}
    except Exception as e:
        log.warning("tool %s failed: %s", name, e)
        return {"content": f"Failed: {e}", "is_error": True}


# What a small model on this computer may ask for. The list is short, because every tool makes it slower to answer.
FEW = ("run_command", "open_app", "open_settings", "search_files", "read_file", "list_folder", "create_note", "set_reminder", "system_status")


class Ollama:
    def __init__(self, url: str, model: str, tools: dict[str, Tool] | None = None):
        if not re.match(r"https?://", url):
            raise AIError("The model server address must start with http:// or https://.")
        self.url, self.model, self.messages = url.rstrip("/"), model, []
        self.tools = {n: t for n, t in (tools or {}).items() if n in FEW}
        self.offline = Offline({n: t for n, t in (tools or {}).items() if not t.model_only})
        self.handy = True                        # until the model says that it can't use tools

    def reset(self) -> None:
        self.messages = []

    def models(self) -> list[str]:
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=5) as r:
                return sorted(m["name"] for m in json.load(r)["models"])
        except (OSError, ValueError, KeyError) as e:
            raise AIError(f"No Ollama server answered at {self.url}.") from e

    def _round(self, model: str, history: list[dict], on_text, cancelled) -> dict:
        """One answer of the model: {"content", "tool_calls"}."""
        body = {"model": model, "stream": True, "think": False, "options": {"num_ctx": 8192 if psutil.virtual_memory().total > 7 * 1024 ** 3 else 4096}, "messages": [{"role": "system", "content": SYSTEM}, *history]}
        if self.tools and self.handy:
            body["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.schema()}} for t in self.tools.values()]
        while True:
            request = urllib.request.Request(f"{self.url}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
            answer, calls = "", []
            try:
                with urllib.request.urlopen(request, timeout=300) as r:
                    for line in r:
                        if cancelled():
                            raise AIError("Stopped.")
                        part = json.loads(line)
                        if "error" in part:
                            raise AIError(part["error"])
                        message = part.get("message", {})
                        calls += message.get("tool_calls") or []
                        if piece := message.get("content", ""):
                            answer += piece
                            on_text(piece)
                return {"content": answer, "tool_calls": calls}
            except urllib.error.HTTPError as e:
                text = e.read(2000).decode("utf-8", "replace")
                if "does not support tools" in text and "tools" in body:
                    self.handy = False
                    del body["tools"]
                elif "think" in text and "think" in body:
                    del body["think"]
                elif e.code == 404:
                    raise AIError(f"The model {model} isn't on this computer. Choose another one in Settings.") from e
                elif "memory" in text or "terminated" in text or "signal: killed" in text:
                    raise AIError("There isn't enough free memory for this model. Close some programs, or choose a smaller model in Settings.") from e
                else:
                    raise AIError(f"The model server returned an error ({e.code}).") from e
            except (http.client.HTTPException, ConnectionResetError) as e:       # it was there, and is gone in the middle of the question
                raise AIError("The model stopped, most likely because the computer ran out of memory. Close some programs, or choose a smaller model in Settings.") from e
            except (OSError, ValueError) as e:
                raise AIError(f"No answer from {self.url}. Is the offline assistant turned on in Settings?") from e

    def ask(self, text, on_text, confirm, cancelled) -> None:
        # "run firefox" opens it; "run the command uname and tell me the result" is for the model.
        meant = self.offline.parse(text)
        if not (meant and meant[0] == "open_app" and (len(meant[1]["name"].split()) > 3 or "command" in meant[1]["name"].lower())) and self.offline.command(text, on_text):
            return
        model = self.model or next(iter(self.models()), "")
        if not model:
            raise AIError("There is no model yet. Settings > Assistant has some to choose from.")
        history = [*self.messages, {"role": "user", "content": text}]
        for _ in range(MAX_ROUNDS):
            said = self._round(model, history, on_text, cancelled)
            history.append({"role": "assistant", "content": said["content"], **({"tool_calls": said["tool_calls"]} if said["tool_calls"] else {})})
            if not said["tool_calls"]:
                break
            for call in said["tool_calls"]:
                if cancelled():
                    raise AIError("Stopped.")
                f = call.get("function", {})
                result = run_tool(self.tools, str(f.get("name", "")), f.get("arguments") or {}, confirm)      # asks the user first
                history.append({"role": "tool", "tool_name": str(f.get("name", "")), "content": result["content"] if isinstance(result["content"], str) else "A picture, which this model can't see."})
            if said["content"].strip():
                on_text("\n\n")
        self.messages = history[-40:]


def user_path(raw: str, home: Path | None = None, must_exist: bool = True) -> Path:
    """A path the assistant may use: inside the user's home folder and not in a hidden file or folder.

    Links are followed first, so a link in the home folder that points elsewhere is refused like its target."""
    home = (home or Path.home()).resolve()
    raw = raw.strip().strip("\"'")
    if not raw or "\x00" in raw:
        raise ValueError("no file was named")
    given = Path(raw).expanduser()
    tries = [given] if given.is_absolute() else [home / given, *(home / d / given for d in ("Documents", "Desktop", "Downloads"))]
    for candidate in tries if must_exist else tries[:1]:
        try:
            real = candidate.resolve(strict=must_exist)
        except (OSError, RuntimeError):
            continue
        if real != home and home not in real.parents:
            raise ValueError("only files in your home folder can be used here")
        if any(part.startswith(".") for part in real.relative_to(home).parts):
            raise ValueError("hidden files and folders are off limits to the assistant")
        return real
    raise ValueError(f"“{raw}” was not found in your home folder")


def read_text(path: Path, limit: int = 20_000) -> str:
    """The text of a file, or a ValueError that says why it cannot be given (a folder, not text, unreadable)."""
    if not path.is_file():
        raise ValueError(f"{path.name} is not a file")
    try:
        with open(path, "rb") as f:
            raw = f.read(4 * limit + 4)
    except OSError as e:
        raise ValueError(f"{path.name} can't be read: {e.strerror}") from e
    if b"\x00" in raw:
        raise ValueError(f"{path.name} is not a text file")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = raw[:-4].decode("utf-8")          # a character cut in half at the end of what was read
        except UnicodeDecodeError as e:
            raise ValueError(f"{path.name} is not a text file") from e
    return text if len(text) <= limit else text[:limit] + f"\n… (the first {limit} characters of a longer file)"


class Transcript:
    """What was said, kept on this computer so a conversation is still there after the panel or the session closes."""

    def __init__(self, path: Path | None = None, limit: int = 200):
        self.path, self.limit = Path(path) if path else paths.STATE / "assistant.json", limit

    def load(self) -> list[tuple[str, str]]:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [(e[0], e[1]) for e in data if isinstance(e, list) and len(e) == 2 and e[0] in ("me", "bot") and isinstance(e[1], str)]

    def add(self, who: str, text: str) -> None:
        if who in ("me", "bot") and text.strip():
            paths.ensure(self.path.parent)
            paths.atomic_write(self.path, json.dumps([*self.load(), [who, text.strip()[:20_000]]][-self.limit:], ensure_ascii=False))

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)

    def context(self, turns: int = 12) -> list[dict]:
        """The last exchanges as plain messages a model can be given: they start with the user and alternate."""
        out: list[dict] = []
        for who, text in self.load():
            role = "user" if who == "me" else "assistant"
            if out and out[-1]["role"] == role:
                out[-1]["content"] += "\n\n" + text
            elif out or role == "user":
                out.append({"role": role, "content": text})
        if out and out[-1]["role"] == "user":       # a question that never got its answer
            out.pop()
        return out[-2 * turns:]


def markup(text: str) -> str:
    """Light Markdown as Pango markup: bold, italics, code, headings, bullets and links. Anything else stays as typed."""
    kept: list[str] = []

    def keep(fragment: str) -> str:
        kept.append(fragment)
        return f"\x00{len(kept) - 1}\x00"

    def link(m: re.Match) -> str:
        return keep(f'<a href="{html.escape(html.unescape(m[2]), quote=True)}">{m[1]}</a>')

    t = html.escape(text.replace("\x00", ""), quote=False)
    t = re.sub(r"```[^\n]*\n(.*?)(?:```|\Z)", lambda m: keep(f"<tt>{m[1].rstrip()}</tt>"), t, flags=re.S)
    t = re.sub(r"`([^`\n]+)`", lambda m: keep(f"<tt>{m[1]}</tt>"), t)
    t = re.sub(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)", link, t)
    t = re.sub(r"^(\s*)[-*]\s+", r"\1• ", t, flags=re.M)
    t = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s+(.+)$", lambda m: "<b>" + re.sub(r"</?b>", "", m[1]) + "</b>", t, flags=re.M)
    t = re.sub(r"(?<![\w*])\*(?=\S)([^*\n<>]+?)(?<=\S)\*(?![\w*])", r"<i>\1</i>", t)
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], t)


def without_links(marked: str) -> str:
    """The markup minus its links. A label draws links itself; the text engine that checks markup does not know them."""
    return re.sub(r"</?a\b[^>]*>", "", marked)


def create(settings, tools: list[Tool], context: list[dict] | None = None):
    """The back end the settings name. `context` is an earlier conversation for it to carry on from."""
    table = {t.name: t for t in tools}
    provider = settings.get("ai.provider")
    if provider == "anthropic":
        online = Online(table, settings.get("ai.model") or DEFAULT_MODEL, load_key())
        online.web_search = bool(settings.get("ai.web_search"))
        online.messages = list(context or [])
        return online
    if provider == "ollama":
        ollama = Ollama(settings.get("ai.ollama_url"), settings.get("ai.ollama_model"), table)
        ollama.messages = list(context or [])
        return ollama
    if provider == "builtin":
        own = BuiltIn({name: t for name, t in table.items() if not t.model_only}, settings.get("ai.local_model"), bool(settings.get("ai.lookup")))
        own.messages = list(context or [])
        return own
    return Offline({name: t for name, t in table.items() if not t.model_only})
