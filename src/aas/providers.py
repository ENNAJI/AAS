# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Connexion aux IA : Claude Code CLI, Codex CLI, API Anthropic, API OpenAI (ChatGPT), Ollama."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import httpx

TIMEOUT = 900  # une étape d'analyse sur un long brevet peut prendre plusieurs minutes
PING = "Test de connexion. Réponds uniquement : OK"


# Repère placé après le texte de l'article (en tête d'invite) : l'API Anthropic met ce préfixe en cache
# (cache_control), les autres fournisseurs reçoivent un simple saut de ligne.
CACHE_BREAK = "\n\n<!-- fin du texte de l'article -->\n\n"


class ProviderError(RuntimeError):
    pass


class QuotaError(ProviderError):
    """Limite d'usage atteinte : inutile de poursuivre les étapes suivantes."""


QUOTA = re.compile(r"usage limit|hit your .*limit|rate.?limit|quota|429|insufficient_quota", re.I)


@dataclass
class Status:
    """État de connexion affiché dans l'écran de choix de l'IA."""
    ok: bool
    lines: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)  # modèles proposés à la sélection
    needs_key: bool = False  # clé d'API absente ou refusée : afficher la saisie


class Provider:
    name = ""
    label = ""
    web_search = False  # l'IA peut-elle chercher elle-même sur le web ?
    uses_key = False  # mode API : la clé est saisie dans l'interface

    def __init__(self, model: str = "", cfg: dict | None = None):
        self.model = model
        self.cfg = cfg or {}

    @property
    def key(self) -> str:
        return self.cfg.get("keys", {}).get(self.name, "")

    def available(self) -> tuple[bool, str]:
        return True, ""

    def complete(self, prompt: str, system: str = "", web: bool = False) -> str:
        raise NotImplementedError

    def probe(self) -> Status:
        """Disponibilité, compte, abonnement, quotas et modèles. Ne lève pas d'exception."""
        ok, why = self.available()
        if not ok:
            return Status(False, [why], needs_key=self.uses_key)
        try:
            return Status(True, [f"Réponse : {self.complete(PING).strip()[:60]}"])
        except ProviderError as e:
            return Status(False, [str(e)])

    def check(self) -> str:
        """Test de connexion pour la ligne de commande : lève ProviderError en cas d'échec."""
        st = self.probe()
        if not st.ok:
            raise (QuotaError if QUOTA.search(" ".join(st.lines)) else ProviderError)(" ; ".join(st.lines))
        return " ; ".join(st.lines)


def _date(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d/%m %H:%M")


def _exec(cmd: list[str], stdin: str, files: dict[str, str] | None = None,
          timeout: int = TIMEOUT) -> subprocess.CompletedProcess:
    """Lance une CLI. `files` : fichiers écrits dans le dossier de travail, référencés par « {nom} »."""
    # Chemin complet : sous Windows, claude/codex sont souvent des .cmd que subprocess ne trouve pas seul.
    exe = shutil.which(cmd[0]) or cmd[0]
    # Répertoire vide : la CLI ne charge ni projet, ni CLAUDE.md/AGENTS.md du dossier courant.
    with tempfile.TemporaryDirectory(prefix="aas-") as tmp:
        args = [exe] + cmd[1:]
        for name, content in (files or {}).items():
            path = Path(tmp) / name
            path.write_text(content, encoding="utf-8")
            args = [str(path) if a == "{" + name + "}" else a for a in args]
        try:
            return subprocess.run(args, input=stdin, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=timeout, cwd=tmp, check=False)
        except subprocess.TimeoutExpired as e:
            raise ProviderError(f"{cmd[0]} : délai dépassé ({timeout} s)") from e
        except OSError as e:
            raise ProviderError(f"{cmd[0]} : {e}") from e


def _error_detail(p: subprocess.CompletedProcess) -> str:
    for line in reversed(p.stdout.splitlines()):  # sorties JSON : l'erreur est dans « result » ou « message »
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(d, dict):
            msg = d.get("result") or d.get("message") or (d.get("error") or {}).get("message")
            if msg:
                return str(msg)
    out = p.stderr or p.stdout
    errors = [ln for ln in out.splitlines() if ln.startswith(("ERROR", "Error", "error"))]
    return errors[-1] if errors else out[-800:]


def _run(cmd: list[str], stdin: str, files: dict[str, str] | None = None) -> str:
    p = _exec(cmd, stdin, files)
    if p.returncode != 0:
        detail = _error_detail(p)
        raise (QuotaError if QUOTA.search(detail) else ProviderError)(
            f"{cmd[0]} a échoué ({p.returncode}) : {detail}")
    return p.stdout


# --- Claude Code CLI --------------------------------------------------------------------------

CLAUDE_PLANS = {"free": "Gratuit", "pro": "Pro", "max": "Max", "team": "Team", "enterprise": "Enterprise"}
CLAUDE_WINDOWS = {"five_hour": "Fenêtre de 5 h", "seven_day": "Semaine (7 j)",
                  "seven_day_opus": "Semaine Opus", "seven_day_sonnet": "Semaine Sonnet"}


def claude_rate_lines(info: dict) -> list[str]:
    """Met en forme l'événement rate_limit_event de `claude -p --output-format stream-json`."""
    lines = []
    windows = info.get("unifiedWindows") or (
        {info["rateLimitType"]: info} if "rateLimitType" in info and "utilization" in info else {})
    for name, w in windows.items():
        used = round(float(w.get("utilization", 0)) * 100)
        warn = "" if w.get("status") == "allowed" else " ⚠"
        reset = f", réinitialisation le {_date(w['resetsAt'])}" if w.get("resetsAt") else ""
        lines.append(f"{CLAUDE_WINDOWS.get(name, name)} : {used} % utilisé, {100 - used} % restant{reset}{warn}")
    if "overageStatus" in info or "overageEnabled" in info:
        if info.get("isUsingOverage"):
            extra = "en cours d'utilisation"
        elif info.get("overageDisabledReason") == "out_of_credits":
            extra = "épuisés"
        elif info.get("overageStatus") == "allowed":
            extra = "disponibles"
        else:
            extra = "non disponibles"
        lines.append(f"Crédits supplémentaires (au-delà de l'abonnement) : {extra}")
    return lines


class ClaudeCLI(Provider):
    name, label, web_search = "claude-cli", "Claude (Claude Code CLI, abonnement)", True

    def available(self):
        return (True, "") if shutil.which("claude") else (False, "commande `claude` introuvable")

    def _cmd(self, system: str, web: bool, fmt: str) -> list[str]:
        cmd = ["claude", "-p", "--output-format", fmt, "--no-session-persistence",
               "--setting-sources", "project", "--strict-mcp-config", "--disable-slash-commands"]
        if fmt == "stream-json":
            cmd.append("--verbose")
        if self.model:
            cmd += ["--model", self.model]
        if system:  # par fichier : évite les limites de longueur et de guillemets de cmd.exe
            cmd += ["--system-prompt-file", "{system.md}"]
        if web:
            cmd += ["--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch"]
        else:
            cmd += ["--tools", ""]
        return cmd

    def complete(self, prompt, system="", web=False):
        out = _run(self._cmd(system, web, "json"), prompt, {"system.md": system} if system else None)
        try:
            data = json.loads(out)
        except json.JSONDecodeError as e:
            raise ProviderError(f"réponse claude illisible : {out[:300]}") from e
        if data.get("is_error"):
            msg = str(data.get("result"))
            raise (QuotaError if QUOTA.search(msg) else ProviderError)(f"claude : {msg}")
        return data.get("result", "")

    def account(self) -> dict:
        p = _exec(["claude", "auth", "status"], "", timeout=30)
        try:
            return json.loads(p.stdout)
        except json.JSONDecodeError:
            return {}

    def probe(self):
        ok, why = self.available()
        if not ok:
            return Status(False, [why, "Installer Claude Code : voir README-CONNEXION-IA.md, § 1"])
        acc = self.account()
        if not acc.get("loggedIn"):
            return Status(False, ["Claude Code installé mais non connecté : lancer `claude` dans un terminal "
                                  "et se connecter, puis retester"])
        plan = acc.get("subscriptionType") or ""
        if acc.get("authMethod") == "claude.ai":
            lines = [f"Compte : {acc.get('email', '?')} — abonnement {CLAUDE_PLANS.get(plan, plan or 'inconnu')}"]
        else:
            lines = [f"Connexion : {acc.get('authMethod', '?')} ({acc.get('apiProvider', '')})"]
        p = _exec(self._cmd("", False, "stream-json"), PING, timeout=180)
        rate, result = {}, None
        for line in p.stdout.splitlines():
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d.get("type") == "rate_limit_event":
                rate = d.get("rate_limit_info") or {}
            elif d.get("type") == "result":
                result = d
        lines += claude_rate_lines(rate)
        if result is None or result.get("is_error") or p.returncode:
            msg = (result or {}).get("result") or _error_detail(p)
            return Status(False, lines + [f"Échec : {msg}"])
        return Status(True, lines, models=["opus", "sonnet", "haiku"])


# --- Codex CLI --------------------------------------------------------------------------------

CODEX_PLANS = {"free": "Gratuit", "go": "Go", "plus": "Plus", "pro": "Pro", "team": "Team",
               "business": "Business", "enterprise": "Enterprise", "edu": "Edu"}


def codex_plan() -> dict:
    """Lit le type d'abonnement ChatGPT dans le jeton d'identité de ~/.codex/auth.json (aucun secret affiché)."""
    path = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json"
    try:
        auth = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if auth.get("OPENAI_API_KEY") and not auth.get("tokens"):
        return {"mode": "clé API"}
    token = (auth.get("tokens") or {}).get("id_token", "")
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return {"mode": "ChatGPT"}
    info = claims.get("https://api.openai.com/auth", {})
    return {"mode": "ChatGPT", "email": claims.get("email", ""), "plan": info.get("chatgpt_plan_type", ""),
            "until": info.get("chatgpt_subscription_active_until") or ""}


def _find(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            r = _find(v, key)
            if r is not None:
                return r
    return None


def codex_rate_lines(limits: dict) -> list[str]:
    lines = []
    for slot in ("primary", "secondary"):
        w = limits.get(slot) or {}
        if "used_percent" not in w:
            continue
        used = round(float(w["used_percent"]))
        mins = w.get("window_minutes") or 0
        label = "Fenêtre de 5 h" if mins == 300 else "Semaine (7 j)" if mins == 10080 else f"Fenêtre de {mins} min"
        reset = w.get("resets_at")
        if not reset and w.get("resets_in_seconds"):
            reset = datetime.now().timestamp() + w["resets_in_seconds"]
        lines.append(f"{label} : {used} % utilisé, {100 - used} % restant"
                     + (f", réinitialisation le {_date(reset)}" if reset else ""))
    credits = limits.get("credits") or {}
    if credits.get("balance") is not None:
        lines.append(f"Crédits Codex : {credits['balance']}")
    return lines


class CodexCLI(Provider):
    name, label, web_search = "codex-cli", "Codex (Codex CLI, compte ChatGPT)", True

    def available(self):
        return (True, "") if shutil.which("codex") else (False, "commande `codex` introuvable")

    def _cmd(self, web: bool, extra: list[str]) -> list[str]:
        cmd = ["codex"] + (["--search"] if web else []) + [
            "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only", "--color", "never"] + extra
        if self.model:
            cmd += ["-m", self.model]
        return cmd + ["-"]  # invite lue sur l'entrée standard

    def complete(self, prompt, system="", web=False):
        with tempfile.NamedTemporaryFile("r", suffix=".md", delete=False) as f:
            last = Path(f.name)
        text = f"{system}\n\n{prompt}" if system else prompt
        try:
            _run(self._cmd(web, ["-o", str(last)]), text)
            return last.read_text(encoding="utf-8")
        finally:
            last.unlink(missing_ok=True)

    def probe(self):
        ok, why = self.available()
        if not ok:
            return Status(False, [why, "Installer Codex : voir README-CONNEXION-IA.md, § 3"])
        login = _exec(["codex", "login", "status"], "", timeout=30)
        if login.returncode != 0 or "logged in" not in (login.stdout + login.stderr).lower():
            return Status(False, ["Codex installé mais non connecté : lancer `codex login`, puis retester"])
        info = codex_plan()
        if info.get("mode") == "ChatGPT":
            plan = CODEX_PLANS.get(info.get("plan", ""), info.get("plan") or "inconnu")
            until = f" (jusqu'au {info['until'][:10]})" if info.get("until") else ""
            lines = [f"Compte ChatGPT : {info.get('email') or '?'} — abonnement {plan}{until}"]
        else:
            lines = [f"Connexion : {info.get('mode', 'inconnue')}"]
        p = _exec(self._cmd(False, ["--json"]), PING, timeout=180)
        events = []
        for line in p.stdout.splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        limits = _find(events, "rate_limits")
        if isinstance(limits, dict):
            lines += codex_rate_lines(limits)
        failed = [e for e in events if e.get("type") in ("error", "turn.failed")]
        if failed or p.returncode:
            msg = _error_detail(p)
            lines.append(("Quota épuisé : " if QUOTA.search(msg) else "Échec : ") + msg)
            return Status(False, lines)
        if not isinstance(limits, dict):
            lines.append("Quota restant : non communiqué par Codex (commande /status dans Codex)")
        return Status(True, lines)


# --- API ----------------------------------------------------------------------------------------

def _http_error(service: str, e: httpx.HTTPError) -> ProviderError:
    resp = getattr(e, "response", None)
    detail = f"{resp.status_code} {resp.text[:300]}" if resp is not None else str(e)
    return (QuotaError if QUOTA.search(detail) else ProviderError)(f"{service} : {detail}")


class AnthropicAPI(Provider):
    name, label, uses_key = "anthropic", "Claude (API Anthropic)", True
    caches_prompt = True
    URL = "https://api.anthropic.com/v1"

    def available(self):
        return (True, "") if self.key else (False, "Clé d'API Anthropic à saisir (console.anthropic.com)")

    @property
    def headers(self) -> dict:
        return {"x-api-key": self.key, "anthropic-version": "2023-06-01"}

    def complete(self, prompt, system="", web=False):
        if CACHE_BREAK in prompt:  # texte de l'article en cache : relu à ~10 % du prix par les étapes suivantes
            head, tail = prompt.split(CACHE_BREAK, 1)
            content = [{"type": "text", "text": head, "cache_control": {"type": "ephemeral"}},
                       {"type": "text", "text": tail}]
        else:
            content = prompt
        body = {"model": self.model or "claude-opus-5-5", "max_tokens": 16000,
                "messages": [{"role": "user", "content": content}]}
        if system:
            body["system"] = system
        try:
            r = httpx.post(f"{self.URL}/messages", json=body, headers=self.headers, timeout=TIMEOUT)
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise _http_error("API Anthropic", e) from e
        return "".join(b.get("text", "") for b in r.json()["content"] if b["type"] == "text")

    def probe(self):
        ok, why = self.available()
        if not ok:
            return Status(False, [why], needs_key=True)
        try:  # la liste des modèles valide la clé sans consommer de jetons
            r = httpx.get(f"{self.URL}/models", params={"limit": 100}, headers=self.headers, timeout=20)
        except httpx.HTTPError as e:
            return Status(False, [f"API Anthropic injoignable : {e}"])
        if r.status_code in (401, 403):
            return Status(False, ["Clé refusée par Anthropic : saisir une nouvelle clé"], needs_key=True)
        if r.status_code != 200:
            return Status(False, [f"API Anthropic : {r.status_code} {r.text[:200]}"])
        models = [m["id"] for m in r.json().get("data", [])]
        return Status(True, ["Clé valide", f"{len(models)} modèles accessibles",
                             "Solde : consultable sur console.anthropic.com (non exposé par l'API)"], models)


OPENAI_CHAT = re.compile(r"^(gpt-|o\d|chatgpt)")
OPENAI_EXCLUDE = re.compile(r"audio|realtime|tts|transcribe|image|embedding|search|moderation|instruct")


class OpenAIAPI(Provider):
    name, label, uses_key = "openai", "ChatGPT (API OpenAI)", True
    URL = "https://api.openai.com/v1"

    def available(self):
        return (True, "") if self.key else (False, "Clé d'API OpenAI à saisir (platform.openai.com)")

    def complete(self, prompt, system="", web=False):
        msgs = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": prompt}]
        try:
            r = httpx.post(f"{self.URL}/chat/completions", headers={"Authorization": f"Bearer {self.key}"},
                           json={"model": self.model or "gpt-5", "messages": msgs}, timeout=TIMEOUT)
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise _http_error("API OpenAI", e) from e
        return r.json()["choices"][0]["message"]["content"]

    def probe(self):
        ok, why = self.available()
        if not ok:
            return Status(False, [why], needs_key=True)
        try:
            r = httpx.get(f"{self.URL}/models", headers={"Authorization": f"Bearer {self.key}"}, timeout=20)
        except httpx.HTTPError as e:
            return Status(False, [f"API OpenAI injoignable : {e}"])
        if r.status_code in (401, 403):
            return Status(False, ["Clé refusée par OpenAI : saisir une nouvelle clé"], needs_key=True)
        if r.status_code != 200:
            return Status(False, [f"API OpenAI : {r.status_code} {r.text[:200]}"])
        models = sorted((m["id"] for m in r.json().get("data", [])
                         if OPENAI_CHAT.match(m["id"]) and not OPENAI_EXCLUDE.search(m["id"])), reverse=True)
        return Status(True, ["Clé valide", f"{len(models)} modèles de conversation accessibles",
                             "Solde : consultable sur platform.openai.com (non exposé par l'API)"], models)


# --- Ollama -------------------------------------------------------------------------------------

class Ollama(Provider):
    name, label = "ollama", "Ollama (modèle local)"

    @property
    def url(self) -> str:
        return self.cfg.get("ollama_url", "http://localhost:11434")

    def installed(self) -> list[str]:
        r = httpx.get(f"{self.url}/api/tags", timeout=3)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]

    def available(self):
        try:
            self.installed()
            return True, ""
        except httpx.HTTPError:
            return False, f"Ollama non détecté sur {self.url}"

    def complete(self, prompt, system="", web=False):
        msgs = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": prompt}]
        try:
            model = self.model or (self.installed() or ["llama3.1"])[0]
            r = httpx.post(f"{self.url}/api/chat", timeout=TIMEOUT,
                           json={"model": model, "messages": msgs, "stream": False})
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise ProviderError(f"Ollama : {e}") from e
        return r.json()["message"]["content"]

    def probe(self):
        try:
            models = self.installed()
        except httpx.HTTPError:
            hint = "installer Ollama (ollama.com)" if not shutil.which("ollama") else "lancer `ollama serve`"
            return Status(False, [f"Ollama non détecté sur {self.url} : {hint}"])
        if not models:
            return Status(False, ["Ollama détecté, aucun modèle installé : `ollama pull llama3.1`"])
        return Status(True, [f"Ollama détecté sur {self.url}", f"{len(models)} modèle(s) installé(s)"], models)


PROVIDERS: dict[str, type[Provider]] = {
    p.name: p for p in (ClaudeCLI, CodexCLI, AnthropicAPI, OpenAIAPI, Ollama)}


def make_provider(name: str, cfg: dict, model: str | None = None) -> Provider:
    if name not in PROVIDERS:
        raise ProviderError(f"fournisseur inconnu : {name} (choix : {', '.join(PROVIDERS)})")
    return PROVIDERS[name](model if model is not None else cfg["models"].get(name, ""), cfg)
