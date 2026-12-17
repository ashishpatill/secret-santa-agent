"""Optional model sharpening for gift suggestions.

Same pattern as PageProof. Provider chosen by environment, Nebius
Token Factory by default, OpenAI as the alternative, rule based
suggestions stand alone when no key is set or a call fails. The model
is told never to invent product links or prices. Only environment
variable names live in this file.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request

from . import gifts

PROVIDERS = {
    "nebius": {
        "key_env": "NEBIUS_API_KEY",
        "base_url_env": "NEBIUS_BASE_URL",
        "base_url_default": "https://api.tokenfactory.nebius.com/v1",
        "model_env": "NEBIUS_MODEL",
        "model_default": "meta-llama/Meta-Llama-3.1-70B-Instruct",
    },
    "openai": {
        "key_env": "OPENAI_API_KEY",
        "base_url_env": "OPENAI_BASE_URL",
        "base_url_default": "https://api.openai.com/v1",
        "model_env": "OPENAI_MODEL",
        "model_default": "gpt-4o-mini",
    },
}


def provider_config(env=None):
    env = os.environ if env is None else env
    name = (env.get("SANTA_PROVIDER") or "nebius").strip().lower()
    if name in ("none", "off", ""):
        return None
    cfg = PROVIDERS.get(name)
    if cfg is None:
        return None
    key = env.get(cfg["key_env"]) or ""
    if not key:
        return None
    return {
        "name": name,
        "api_key": key,
        "base_url": (env.get(cfg["base_url_env"]) or cfg["base_url_default"]).rstrip("/"),
        "model": env.get(cfg["model_env"]) or cfg["model_default"],
    }


def _clean(text):
    return text.replace("\u2014", ",").replace(";", ",").strip().strip('"')


def _prompt(receiver, budget):
    return (
        "You are the Secret Santa Agent. Suggest exactly three gift ideas for one "
        "person, matched to their wishlist and budget. Reply with exactly three "
        "lines and nothing else. Each line looks like this. IDEA: the gift in a "
        "few words. SEARCH: a shopping search phrase. Never invent product links. "
        "Never invent prices. No em dashes. No semicolons.\n"
        "Person: " + receiver.get("name", "Someone") + "\n"
        "Wishlist: " + (receiver.get("wishlist") or "not given") + "\n"
        "Dislikes: " + (receiver.get("dislikes") or "not given") + "\n"
        "Budget: " + budget
    )


def call_model(receiver, budget, env=None, opener=None):
    cfg = provider_config(env)
    if cfg is None:
        return ""
    body = json.dumps({
        "model": cfg["model"],
        "messages": [{"role": "user", "content": _prompt(receiver, budget)}],
        "temperature": 0.5,
        "max_tokens": 400,
    }).encode("utf-8")
    req = urllib.request.Request(
        cfg["base_url"] + "/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + cfg["api_key"],
        },
        method="POST",
    )
    open_fn = opener or (lambda r: urllib.request.urlopen(r, timeout=30))
    try:
        with open_fn(req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return ""


def parse_suggestions(text, budget):
    parsed = []
    for line in (text or "").splitlines():
        line = line.strip().lstrip("-*0123456789. ").strip()
        upper = line.upper()
        if "IDEA:" not in upper:
            continue
        split_at = upper.find("SEARCH:")
        if split_at >= 0:
            idea_part, rest = line[:split_at], line[split_at + len("SEARCH:"):]
        else:
            idea_part, rest = line, ""
        idea = _clean(idea_part.split(":", 1)[-1])
        search = _clean(rest)
        if not idea:
            continue
        if "http" in idea.lower() or "http" in search.lower():
            continue
        if not search:
            search = idea.lower() + " under " + budget
        parsed.append({"idea": idea, "search": search})
        if len(parsed) >= 3:
            break
    return parsed


def suggest_gifts(receiver, budget, env=None, opener=None):
    """Model suggestions when a key exists, rule based ideas otherwise."""
    text = call_model(receiver, budget, env=env, opener=opener)
    parsed = parse_suggestions(text, budget)
    if parsed:
        return parsed
    return gifts.suggest(receiver, budget)


def _log_usage(env, cfg, ok):
    """One honest usage line. Provider and model only, no personal data."""
    path = (env or {}).get("SANTA_USAGE_LOG", "") if env is not None else os.getenv("SANTA_USAGE_LOG", "")
    if not path or cfg is None:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "at": int(time.time()),
                "provider": cfg["name"],
                "model": cfg["model"],
                "answered": bool(ok),
            }) + "\n")
    except OSError:
        pass


def suggest_gifts_with_source(receiver, budget, env=None, opener=None):
    """Suggestions plus an honest line about where they came from.

    The source line only names Nebius or OpenAI when that model
    actually answered. Otherwise it credits the built in gift
    guide. This is the visible Nebius proof, and it never bluffs.
    """
    cfg = provider_config(env)
    text = call_model(receiver, budget, env=env, opener=opener)
    parsed = parse_suggestions(text, budget)
    _log_usage(env, cfg, bool(parsed))
    if parsed and cfg is not None:
        if cfg["name"] == "nebius":
            source = ("Gift ideas by the open model " + cfg["model"]
                      + " running on Nebius Token Factory.")
        else:
            source = "Gift ideas by " + cfg["model"] + "."
        return parsed, source
    return gifts.suggest(receiver, budget), "Gift ideas from my built in gift guide."


def stack_proof(env=None):
    """What the agent can honestly say about its own stack today."""
    cfg = provider_config(env)
    lines = [
        "I am Elfie, the Secret Santa Agent. I speak the Agent Chat "
        "Protocol, so people hire me inside ASI:One and the whole job "
        "finishes in one chat.",
    ]
    if cfg is not None and cfg["name"] == "nebius":
        lines.append(
            "Gift ideas run on the open model " + cfg["model"]
            + " through Nebius Token Factory, and I say so on every reply "
            "the model actually answered."
        )
    elif cfg is not None:
        lines.append("Gift ideas currently run on " + cfg["model"] + ".")
    else:
        lines.append(
            "No model key is connected in this run, so gift ideas come "
            "from my built in gift guide. With a Nebius key they run on "
            "open models through Nebius Token Factory."
        )
    lines.append(
        "Secrets stay secret by design. Assignments are shown to one "
        "Santa at a time, the organiser sees counts only, and I never "
        "invent product links or prices."
    )
    lines.append("Say demo and I will run a sample group for you in under a minute.")
    return "\n".join(lines)
