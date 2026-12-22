"""Assistant back ends.

* Offline commands: a small intent parser. Always available, sends nothing anywhere.
* Claude: the official Anthropic SDK, used only after the user adds an API key in Settings.
* Ollama: a model server the user runs, by default on this machine.

Models may ask to use desktop tools. Each call is validated against its schema, and tools that change something or
send personal data to the model run only after the user confirms them.
"""
from __future__ import annotations

import json
import logging
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import calc

log = logging.getLogger("nexus.ai")
VENDOR = Path("/usr/lib/nexus/vendor")
SYSTEM = """You are the built-in assistant of NEXUS OS, a Debian 13 based Linux distribution with a Wayland desktop \
(Wayfire compositor, GTK 4 apps). Help the user with their computer and general questions. Keep answers short and \
practical; they appear in a narrow side panel, so avoid tables. Software is installed with the Store app or apt. \
Use the provided tools when the user asks you to do something on the computer, and say plainly what happened. \
The user can decline a tool call; accept that and do not retry it."""
MAX_ROUNDS = 8


class AIError(RuntimeError):
    pass


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    params: dict[str, dict]
    run: Callable[..., str]
    confirm: bool = True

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
def _secret_schema():
    import gi
    gi.require_version("Secret", "1")
    from gi.repository import Secret
    return Secret, Secret.Schema.new("org.nexusos.Assistant", Secret.SchemaFlags.NONE,
                                     {"provider": Secret.SchemaAttributeType.STRING})


def store_key(key: str) -> None:
    secret, schema = _secret_schema()
    if key:
        secret.password_store_sync(schema, {"provider": "anthropic"}, secret.COLLECTION_DEFAULT, "NEXUS assistant: Claude API key",
                                   key.strip(), None)
    else:
        secret.password_clear_sync(schema, {"provider": "anthropic"}, None)


def load_key() -> str | None:
    try:
        secret, schema = _secret_schema()
        return secret.password_lookup_sync(schema, {"provider": "anthropic"}, None)
    except Exception as e:  # no keyring in this session
        log.warning("keyring is not available: %s", e)
        return None


class Offline:
    """Understands a fixed set of commands and says so when it does not understand."""
    HELP = ("I'm running offline, so I only understand commands. Try:\n"
            "• open files\n• dark mode, or light mode\n• volume 40\n• find budget report\n• note buy milk\n"
            "• system status\n• 12% * 80\n\nFor open questions, connect Claude or a local model in Settings › Assistant.")

    def __init__(self, tools: dict[str, Tool]):
        self.tools = tools

    def parse(self, text: str) -> tuple[str, dict] | None:
        t = text.strip().rstrip(".!?")
        rules = [
            (r"(?:open|launch|start|run)\s+(?:the\s+)?(.+)", "open_app", lambda m: {"name": m[1]}),
            (r"(?:use |switch to |turn on |enable )?(dark|light)(?: mode| theme)?", "set_theme", lambda m: {"scheme": m[1].lower()}),
            (r"(?:set )?(?:the )?volume(?: to)?\s+(\d{1,3})\s*%?", "set_volume", lambda m: {"percent": min(100, int(m[1]))}),
            (r"(?:find|search(?: for)?|look for)\s+(.+)", "search_files", lambda m: {"query": m[1]}),
            (r"(?:make a |new |add a )?note:?\s+(.+)", "create_note", lambda m: {"text": m[1]}),
            (r"(?:system )?(?:status|info)|how is (?:my|the) (?:computer|system)", "system_status", lambda m: {}),
        ]
        for pattern, name, args in rules:
            m = re.fullmatch(pattern, t, re.I | re.S)
            if m and name in self.tools:
                return name, args(m)
        return None

    def ask(self, text, on_text, confirm, cancelled) -> None:
        if call := self.parse(text):
            name, args = call  # typed by the user, so no second confirmation is needed
            on_text(self.tools[name].run(**args))
            return
        try:
            if re.search(r"\d", text):
                on_text(calc.pretty(calc.evaluate(text.strip().rstrip("=?"))))
                return
        except calc.CalcError:
            pass
        on_text(self.HELP)

    def reset(self) -> None:
        pass


class Claude:
    def __init__(self, tools: dict[str, Tool], model: str, api_key: str | None, base_url: str | None = None):
        if VENDOR.is_dir() and str(VENDOR) not in sys.path:
            sys.path.append(str(VENDOR))
        try:
            import anthropic
        except ImportError as e:
            raise AIError("The Claude SDK isn't installed.") from e
        self.sdk, self.tools, self.model = anthropic, tools, model
        extra = {"base_url": base_url} if base_url else {}
        self.client = anthropic.Anthropic(api_key=api_key, **extra) if api_key else anthropic.Anthropic(**extra)
        self.messages: list = []

    def reset(self) -> None:
        self.messages = []

    def _definitions(self) -> list[dict]:
        return [{"name": t.name, "description": t.description, "input_schema": t.schema(), "eager_input_streaming": True}
                for t in self.tools.values()]

    def ask(self, text, on_text, confirm, cancelled) -> None:
        start = len(self.messages)
        self.messages.append({"role": "user", "content": text})
        try:
            self._loop(on_text, confirm, cancelled)
        except BaseException as e:
            del self.messages[start:]  # a failed turn leaves no half-finished exchange behind
            a = self.sdk
            if isinstance(e, a.AuthenticationError):
                raise AIError("Claude rejected the API key. Check it in Settings › Assistant.") from e
            if isinstance(e, a.PermissionDeniedError):
                raise AIError("This API key isn't allowed to use the selected model.") from e
            if isinstance(e, a.NotFoundError):
                raise AIError(f"The model “{self.model}” isn't available to this account.") from e
            if isinstance(e, a.RateLimitError):
                raise AIError("Too many requests right now. Try again in a minute.") from e
            if isinstance(e, a.APIStatusError):
                raise AIError(f"Claude returned an error: {e.message}") from e
            if isinstance(e, a.APIConnectionError):
                raise AIError("Can't reach Claude. Check the network connection.") from e
            if isinstance(e, a.AnthropicError):
                raise AIError("Claude isn't set up yet. Add an API key in Settings › Assistant.") from e
            if isinstance(e, ValueError):
                raise AIError("Claude's reply was damaged. Try again.") from e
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
                raise AIError("Claude declined to answer this request.")
            if reply.stop_reason == "max_tokens":
                raise AIError("The reply was too long and was cut off.")
            calls = [b for b in reply.content if b.type == "tool_use"]
            if reply.stop_reason != "tool_use" or not calls:
                return
            self.messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": b.id, **run_tool(self.tools, b.name, b.input, confirm)} for b in calls]})
            on_text("\n\n")
        raise AIError("The assistant took too many steps and was stopped.")


def run_tool(tools: dict[str, Tool], name: str, args, confirm) -> dict:
    tool = tools.get(name)
    if tool is None:
        return {"content": f"There is no tool named {name}.", "is_error": True}
    try:
        args = tool.validate(args)
        if tool.confirm and not confirm(tool, args):
            return {"content": "The user declined this action.", "is_error": True}
        return {"content": tool.run(**args) or "Done."}
    except Exception as e:
        log.warning("tool %s failed: %s", name, e)
        return {"content": f"Failed: {e}", "is_error": True}


class Ollama:
    def __init__(self, url: str, model: str):
        if not re.match(r"https?://", url):
            raise AIError("The model server address must start with http:// or https://.")
        self.url, self.model, self.messages = url.rstrip("/"), model, []

    def reset(self) -> None:
        self.messages = []

    def models(self) -> list[str]:
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=5) as r:
                return sorted(m["name"] for m in json.load(r)["models"])
        except (OSError, ValueError, KeyError) as e:
            raise AIError(f"No Ollama server answered at {self.url}.") from e

    def ask(self, text, on_text, confirm, cancelled) -> None:
        model = self.model or next(iter(self.models()), "")
        if not model:
            raise AIError("The Ollama server has no models yet. Run “ollama pull” with a model name.")
        history = [*self.messages, {"role": "user", "content": text}]
        body = json.dumps({"model": model, "stream": True, "messages": [{"role": "system", "content": SYSTEM}, *history]})
        request = urllib.request.Request(f"{self.url}/api/chat", body.encode(), {"Content-Type": "application/json"})
        answer = ""
        try:
            with urllib.request.urlopen(request, timeout=120) as r:
                for line in r:
                    if cancelled():
                        raise AIError("Stopped.")
                    part = json.loads(line)
                    if "error" in part:
                        raise AIError(part["error"])
                    piece = part.get("message", {}).get("content", "")
                    answer += piece
                    on_text(piece)
        except urllib.error.HTTPError as e:
            raise AIError(f"The model server returned an error ({e.code}).") from e
        except (OSError, ValueError) as e:
            raise AIError(f"Lost the connection to {self.url}.") from e
        self.messages = [*history, {"role": "assistant", "content": answer}]


def create(settings, tools: list[Tool]):
    table = {t.name: t for t in tools}
    provider = settings.get("ai.provider")
    if provider == "anthropic":
        return Claude(table, settings.get("ai.model"), load_key())
    if provider == "ollama":
        return Ollama(settings.get("ai.ollama_url"), settings.get("ai.ollama_model"))
    return Offline(table)
