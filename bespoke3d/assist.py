"""The assistant: changes a design's settings from a plain request ("make it fit a 90 mm jar, with drainage").

Claude only turns the words into a short list of changes. It never writes geometry or code, and nothing it says is
taken on trust: apply() checks each change against the design's own settings (limits, choices, `needs`), and does
the measuring. A design's `inside` sizes can be set too: asked for an inside width of 94, it works out the outside
width from the walls. So a new design or _mod_ feature works here with nothing to add.

It's off until it's switched on in Settings, as what's typed and the open design's settings go to Anthropic. It
asks through the user's own Claude Code (`claude -p`), so requests count towards their Claude plan and this app never
sees the sign-in.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

from . import get_setup, nozzle
from .modules import need_met

MODEL = "claude-opus-5-5"
EFFORT = "medium"
TIMEOUT = 90            # seconds for one answer
MAX_TEXT = 2000         # characters in a request
MAX_TURNS = 6           # earlier requests sent along, so "a bit taller" makes sense

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["changes", "assumptions", "question", "reply"],
    "properties": {
        "changes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["setting", "value", "room_each_side", "why"],
            "properties": {
                "setting": {"type": "string", "description": "A setting's name, or a worked-out size's label"},
                "value": {"type": "string", "description": "The new value, in the form described for its kind"},
                "room_each_side": {"type": "number", "description": "mm added at both sides of a size; 0 for none"},
                "why": {"type": "string", "description": "A few words, or empty when it's obvious"},
            }}},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "question": {"type": "string", "description": "One question, or empty"},
        "reply": {"type": "string", "description": "One short sentence for the user"},
    },
}

GUIDE = """You change the settings of a 3D-printable design from what its user asks for. The user sees a list of your \
changes and the rebuilt model, and can undo them.

How to answer:
- List only the settings that need to change. Leave everything else as it is. Don't switch features off, or change \
walls, corners or looks, to tidy up or to match a word like "box": if it might help, suggest it in "reply". The one \
exception is a value that a setting's description recommends for the option asked for.
- Use only the settings and worked-out sizes listed below. If the design can't do what's asked, say so in "reply" \
and make no change for that part.
- A setting with "only when" does nothing until that is true. ("a & b" needs both, "a | b" either, "!a" needs a off.) \
Change what it depends on as well. Prefer settings that already apply: on a round shape, "wider" is its diameter.
- All sizes are in mm. Convert inches and cm. A plain number is in the user's units, given with the request.
- "value" by kind: number, digits only; toggle, "on" or "off"; choice, exactly one of its options; text, the text; \
text_list, every row it should end up with, one per line, with the fields of a row separated by " | ".

Measurements:
- When the thing should hold an object, set the worked-out inside size to the object's own size, and put the room to \
leave around it in "room_each_side": 2 mm unless the user says otherwise. The app adds the room, walls and floor. \
Don't add them yourself. An inside height needs no room.
- When it should fit into a space, set the outside sizes to the space's own size, with a negative "room_each_side": \
-1 mm unless the user says otherwise.
- Say in "assumptions" any amount you chose yourself, such as the room around an object.
- For a vague change ("a bit taller"), change it by a sensible amount, around 10 to 20%.
- If a measurement you can't do without is missing, ask for it in "question" and leave out the changes that depend on \
it. Ask at most one question, and only when a sensible assumption won't do.

Write for someone who isn't technical: short, plain sentences, using the settings' labels and never their names."""


class AssistError(ValueError):
    """Something to tell the user, in words they can act on."""


# ---- what Claude is told about a design ----------------------------------------------------------------------

def sizes(d) -> list:
    """The design's worked-out sizes, [(label, needs, {setting: factor})]. The first setting in each is the one that
    changes when the size is set."""
    if not d.inside:
        return []
    if "rows" in d.inside:
        return [tuple(r) for r in d.inside["rows"]]
    ps = {p.name: p.concrete() for p in d.params}
    return [(f"Inside {ps[n].label.lower()}", ps[n].needs, {n: 1, **t}) for n, t in d.inside.items()
            if n != "after"]


def describe(d) -> str:
    """The design and its settings, for the prompt. The same for every request, so it can be cached."""
    out = [f"Design: {d.title}", d.description, "", "Settings (name: label):"]
    for p in (q.concrete() for q in d.params):
        bits = [p.kind]
        if p.kind == "number":
            bits.append(f"{p.min:g} or more" if p.max is None else f"{p.min:g} to {p.max:g}")
            if p.unit:
                bits.append(p.unit)
        elif p.kind == "choice":
            bits.append("options: " + ", ".join(f'"{o}"' for o in p.options))
        elif p.kind == "text_list":
            bits.append(f"up to {p.max:g} rows of: " + " | ".join(p.options or ["text"]))
        if p.needs:
            bits.append(f"only when {p.needs}")
        out.append(f"- {p.name}: {p.label} ({'; '.join(bits)})" + (f" {p.help}" if p.help else ""))
    if sizes(d):
        out += ["", "Worked-out sizes, which you can set by label (the app then changes the setting named first):"]
        out += [f"- {label} (changes {next(iter(t))}{'; only when ' + needs if needs else ''})"
                for label, needs, t in sizes(d)]
    return "\n".join(out)


# ---- checking and applying what it says -----------------------------------------------------------------------

class _Bad(Exception):
    pass


def _read(p, text: str):
    """A change's value, as the kind of value setting p takes."""
    t = str(text).strip()
    if p.kind == "number":
        m = re.fullmatch(r"([-+]?\d+(?:\.\d+)?|[-+]?\.\d+)\s*(?:%s)?" % re.escape(p.unit or "mm"), t)
        if not m or not math.isfinite(float(m[1])):
            raise _Bad(f'"{t[:40]}" isn\'t a number')
        return float(m[1])
    if p.kind == "toggle":
        if t.lower() not in ("on", "off", "1", "0", "true", "false", "yes", "no"):
            raise _Bad(f'"{t[:40]}" isn\'t on or off')
        return int(t.lower() in ("on", "1", "true", "yes"))
    if p.kind == "choice":
        for o in p.options:
            if str(o).lower() == t.lower():
                return o
        raise _Bad(f'"{t[:40]}" isn\'t one of its options: {", ".join(map(str, p.options))}')
    if p.kind == "text_list":
        n = len(p.options or [1])
        return [[c.strip() for c in (line.split("|", n - 1) if n > 1 else [line])] for line in t.splitlines() if line.strip()]
    return t


def _switches(p, params: dict, new: dict, asked: set) -> list | None:
    """The switches to turn on so that setting p applies ([]: it does already), or None if that isn't enough."""
    ns, best = SimpleNamespace(**new), None
    if need_met(p.needs, ns):
        return []
    for alt in p.needs.split("|"):
        off = [t for t in (t.strip() for t in alt.split("&")) if not need_met(t, ns)]
        # only turning on: turning something off, or another choice (the shape!), is for the user to have asked for
        if all(t in params and params[t].kind == "toggle" and t not in asked for t in off):
            best = off if best is None or len(off) < len(best) else best
    return best


def apply(d, current: dict, changes: list) -> dict:
    """The changes Claude asked for, made to a copy of the current settings, each checked.

    {"changes": [{name, from, to, why, auto}], "notes": [text for the user], "problems": [text for Claude: what
    couldn't be done]}. auto: a switch turned on because a setting needs it."""
    params = {p.name: p for p in (q.concrete() for q in d.params)}
    old = d.clean({k: v for k, v in (current or {}).items() if k in params})
    new, why, auto = dict(old), {}, set()
    notes, problems = [], []

    def put(p, v):
        got = p.clean(v)
        if p.kind == "number" and abs(got - v) > 1e-6:
            unit = f" {p.unit}" if p.unit else ""
            if p.max is not None and v > p.max:
                notes.append(f"{p.label}: {v:g}{unit} is too big, so it's at its most, {got:g}{unit}")
            elif v < p.min:
                notes.append(f"{p.label}: {v:g}{unit} is too small, so it's at its least, {got:g}{unit}")
            else:
                notes.append(f"{p.label}: rounded from {v:g} to {got:g}{unit}, to suit your nozzle")
        elif p.kind == "text_list" and len(v) > len(got):
            notes.append(f"{p.label}: only the first {len(got)} fit")
        elif p.kind == "text" and got != v:
            notes.append(f"{p.label}: shortened to {len(got)} characters")
        new[p.name] = got

    def named(label):
        """A size or setting by its label, if it applies as things are now."""
        ns, k = SimpleNamespace(**new), label.strip().lower()
        for lab, needs, t in sizes(d):
            if lab.lower() == k and need_met(needs, ns):
                return t
        return next(({p.name: 1} for p in params.values() if p.label.lower() == k and need_met(p.needs, ns)), None)

    # the settings themselves first: the worked-out sizes depend on them (walls, which shape)
    direct = [c for c in changes if c["setting"].strip() in params]
    asked = {c["setting"].strip() for c in direct}
    for c in direct:
        p = params[c["setting"].strip()]
        try:
            v = _read(p, c["value"])
            put(p, v + 2 * c["room_each_side"] if p.kind == "number" else v)
            why[p.name] = c["why"]
        except _Bad as e:
            problems.append(f"{p.name}: {e}")
    for name in [n for n in params if n in why and new[n] != old[n]]:
        on = _switches(params[name], params, new, asked)
        if on is None:
            problems.append(f"{name}: does nothing now. It only applies when {params[name].needs}")
            new[name] = old[name]
        for s in on or []:
            new[s] = 1
            auto.add(s)
    for c in (c for c in changes if c["setting"].strip() not in params):
        t = named(c["setting"])
        if t is None:
            now = [lab for lab, needs, _ in sizes(d) if need_met(needs, SimpleNamespace(**new))]
            problems.append(f'"{c["setting"][:60]}": no such setting or size applies now. Sizes that do: {", ".join(now) or "none"}')
            continue
        name = next(iter(t))
        try:
            v = _read(params[name], c["value"])
            if params[name].kind == "number":
                rest = sum(f * new[k] for k, f in t.items() if k != name)
                v = round((v + 2 * c["room_each_side"] - rest) / t[name], 2)
            put(params[name], v)
            why[name] = c["why"]
        except _Bad as e:
            problems.append(f'{c["setting"][:60]}: {e}')
    done = [{"name": n, "from": old[n], "to": new[n], "why": why.get(n, ""), "auto": n in auto and n not in why}
            for n in params if new[n] != old[n]]
    return {"changes": done, "notes": notes, "problems": problems}


# ---- asking Claude --------------------------------------------------------------------------------------------

def _command() -> str:
    """The claude program itself. npm's claude.cmd is passed over for the program it starts: a .cmd garbles quotes."""
    found = shutil.which("claude") or shutil.which("claude", path=str(Path.home() / ".local" / "bin"))
    if found and Path(found).suffix.lower() in (".cmd", ".bat", ".ps1"):
        exe = Path(found).parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        found = str(exe) if exe.exists() else None
    if not found:
        raise AssistError("The assistant needs Claude Code on this computer: install it from claude.com/claude-code, run  "
                          "claude  once to sign in, then start Bespoke 3D again")
    return found


def _env() -> dict:
    """The environment for claude. An API key, token or other server is always left out, so requests go through the
    user's own sign-in and count towards their Claude plan. Started from inside a Claude Code session, that session's
    own settings are left out too."""
    drop = {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"}
    keep = {"CLAUDE_CONFIG_DIR", "CLAUDE_CODE_GIT_BASH_PATH"}
    inside = "CLAUDECODE" in os.environ
    return {k: v for k, v in os.environ.items() if k.upper() not in drop
            and (not inside or k.upper() in keep or not k.upper().startswith("CLAUDE"))}


def _claude(system: str, messages: list) -> dict:
    """One request, as SCHEMA, through the user's own Claude Code and its sign-in. It gets no tools, and none of the
    user's Claude Code set-up, so all it can do is answer. Raises AssistError with something the user can act on."""
    *before, now = messages
    text = now["content"]
    if before:
        text = ("The conversation so far:\n" + "\n".join(
            f"<{m['role']}>\n{m['content']}\n</{m['role']}>" for m in before) + f"\n\nNow answer this:\n{text}")
    with tempfile.TemporaryDirectory(prefix="bespoke3d-", ignore_cleanup_errors=True) as tmp:
        prompt = Path(tmp) / "system.txt"
        prompt.write_text(system, encoding="utf-8")
        try:
            r = subprocess.run(
                [_command(), "-p", "--safe-mode", "--tools", "", "--strict-mcp-config", "--no-session-persistence",
                 "--output-format", "json", "--model", MODEL, "--effort", EFFORT,
                 "--system-prompt-file", str(prompt), "--json-schema", json.dumps(SCHEMA)],
                input=text, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp, env=_env(),
                timeout=TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise AssistError("Claude took too long to answer. Try again") from None
        except OSError as e:
            raise AssistError(f"Couldn't start Claude Code: {e}") from None
    try:
        got = json.loads(r.stdout)
        if not isinstance(got, dict):
            raise ValueError
    except ValueError:
        said = (r.stderr or r.stdout).strip()
        if "unknown option" in said:
            raise AssistError("The assistant needs a newer Claude Code: run  claude update") from None
        raise AssistError("Claude Code didn't answer" + (f": {said[-300:]}" if said else "")) from None
    if got.get("is_error"):
        said, status = str(got.get("result") or "").strip(), got.get("api_error_status")
        if status == 401 or "/login" in said:
            raise AssistError("Claude Code isn't signed in on this computer. Run  claude  in a terminal, sign in, then try again")
        raise AssistError("Claude couldn't answer" + (f": {said[:300]}" if said else ". Try again"))
    if not isinstance(got.get("structured_output"), dict):
        if got.get("stop_reason") == "refusal":
            raise AssistError("Claude declined that request. Try putting it another way")
        raise AssistError("The answer came back incomplete. Try again")
    return got["structured_output"]


def ask(d, current: dict, text: str, units: str = "mm", history: list | None = None) -> dict:
    """The answer to one request about design d: apply()'s changes and notes, with Claude's reply, assumptions and
    question. history: the earlier requests, [{"you", "answer"}]. Changes nothing itself: the viewer does."""
    if not get_setup()["assistant"]:
        raise AssistError("The assistant is off. Switch it on in Settings")
    text = str(text or "").strip()
    if not text:
        raise AssistError("Say what you'd like to change")
    if len(text) > MAX_TEXT:
        raise AssistError(f"That's too long: keep it under {MAX_TEXT} characters")
    z, bed = nozzle(), get_setup()["bed_mm"]
    messages = []
    for h in (history or [])[-MAX_TURNS:]:
        you, answer = str(h.get("you", "")).strip(), str(h.get("answer", "")).strip()
        if you and answer:
            messages += [{"role": "user", "content": you[:MAX_TEXT]}, {"role": "assistant", "content": answer[:MAX_TEXT]}]
    now = d.clean({k: v for k, v in (current or {}).items() if k in {p.name for p in d.params}})
    messages.append({"role": "user", "content":
                     f"Settings now, in mm: {json.dumps(now, ensure_ascii=False)}\n"
                     f"Printer: {' x '.join(f'{b:g}' for b in bed)} mm build volume, {z.nozzle:g} mm nozzle\n"
                     f"The user's units: {'inches' if units == 'in' else 'mm'}\n\nRequest: {text}"})
    system = f"{GUIDE}\n\n{describe(d)}"
    said = _claude(system, messages)
    got = apply(d, now, said["changes"])
    if got["problems"]:         # one more go, told what was wrong
        messages += [{"role": "assistant", "content": json.dumps(said, ensure_ascii=False)},
                     {"role": "user", "content": "The app couldn't make some of those changes:\n- " + "\n- ".join(got["problems"])
                      + "\nNothing has been changed yet. Answer the request again in full, with those put right. If one "
                        "can't be done, leave it out and say so in the reply."}]
        said = _claude(system, messages)
        got = apply(d, now, said["changes"])
        if got["problems"]:
            got["notes"].append("Part of that couldn't be done with this design's settings")
    return {"changes": got["changes"], "notes": got["notes"], "assumptions": said["assumptions"],
            "question": said["question"].strip(), "reply": said["reply"].strip()}
