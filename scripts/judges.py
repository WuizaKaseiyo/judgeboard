"""Judge back ends. Add a judge by adding an entry to judges.json.

claude_code   the locally logged-in Claude Code CLI (own experiments only, never for serving other people)
openai        any OpenAI-compatible chat endpoint: {"base_url", "api_key_env", "model"}
anthropic     the Anthropic Messages API:          {"api_key_env", "model", "effort"}
"""
import json, os, pathlib, subprocess, tempfile, time, urllib.error, urllib.request
from judge_prompt import PROBE_SYSTEM, SYSTEM, build_probe, build_prompt, parse, parse_probe

ROOT = pathlib.Path(__file__).resolve().parent.parent
JUDGES = json.loads((ROOT / "judges.json").read_text())
if (ROOT / ".env").exists():                        # API keys live here; never commit or copy this file
    for _line in (ROOT / ".env").read_text().splitlines():
        if "=" in _line and not _line.startswith("#"):
            os.environ.setdefault(*[x.strip() for x in _line.split("=", 1)])


def _claude_code(j, system, prompt, timeout):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
    cmd = ["claude", "-p", "--model", j["model"], "--effort", j["effort"], "--system-prompt", system, "--tools", "",
           "--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--output-format", "json"]
    with tempfile.TemporaryDirectory() as cwd:      # empty folder: no project context to pick up
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, env=env, cwd=cwd, timeout=timeout)
    if not p.stdout.strip():
        raise RuntimeError(f"claude exited with {p.returncode}: {p.stderr[-300:]}")
    out = json.loads(p.stdout)
    if out.get("is_error"):
        raise RuntimeError(str(out.get("result"))[:300])
    u = out["usage"]
    return out["result"], {"input": u["input_tokens"] + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0),
                           "output": u["output_tokens"], "usd_equiv": out.get("total_cost_usd")}


def _post(url, headers, body, timeout):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"content-type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read()[:300].decode('utf-8', 'replace')}") from None


def _openai(j, system, prompt, timeout):
    key = os.environ.get(j.get("api_key_env", ""), "")
    d = _post(j["base_url"].rstrip("/") + "/chat/completions", {"authorization": f"Bearer {key}"},
              {"model": j["model"], "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
               **j.get("params", {})}, timeout)
    if "choices" not in d:
        raise RuntimeError(str(d.get("error", d))[:300])
    u = d.get("usage", {})
    return d["choices"][0]["message"]["content"], {"input": u.get("prompt_tokens"), "output": u.get("completion_tokens"),
            "usd": u.get("cost"), "provider": d.get("provider")}


def _anthropic(j, system, prompt, timeout):
    d = _post("https://api.anthropic.com/v1/messages",
              {"x-api-key": os.environ[j["api_key_env"]], "anthropic-version": "2023-06-01"},
              {"model": j["model"], "max_tokens": 16000, "system": system, "output_config": {"effort": j["effort"]},
               "messages": [{"role": "user", "content": prompt}]}, timeout)
    return "".join(b.get("text", "") for b in d["content"]), {"input": d["usage"]["input_tokens"], "output": d["usage"]["output_tokens"]}


PROVIDERS = {"claude_code": _claude_code, "openai": _openai, "anthropic": _anthropic}


def ask(judge_id, pos, condition="base", timeout=600):
    """One judgement. Never raises: failures come back with an `error` field."""
    j, t = JUDGES[judge_id], time.time()
    probe = condition == "probe"
    prompt, keymap = (build_probe(pos), None) if probe else build_prompt(pos, condition)
    rec = {"judge": judge_id, "id": pos["id"], "condition": condition, "model": j["model"], "effort": j.get("effort")}
    try:
        rec["raw"], rec["usage"] = PROVIDERS[j["provider"]](j, PROBE_SYSTEM if probe else SYSTEM, prompt, timeout)
        rec.update(parse_probe(rec["raw"], pos) if probe else parse(rec["raw"], keymap))
    except Exception as e:
        rec["error"] = f"{type(e).__name__}: {e}"
    rec["seconds"] = round(time.time() - t, 1)
    return rec
