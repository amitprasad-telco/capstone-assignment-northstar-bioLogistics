"""Model settings: models.json (roles, prices, budget) overlaid with environment variables and the repo's .env.

Mode
    NORTHSTAR_MODEL_MODE=mock  (default) never call a provider; nothing is spent
    NORTHSTAR_MODEL_MODE=live  require a key; fail fast without one
    NORTHSTAR_MODEL_MODE=auto  live OpenAI when OPENAI_API_KEY is set, otherwise the offline mock
Live runs are asked for explicitly: load_settings(mode="live") (demo 'Live' option, evals --mode live).
The API key is read from the environment or .env, never written anywhere, and hidden from repr().
"""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MODELS_PATH = HERE / "models.json"
ENV_PATH = ROOT / ".env"
MODES = ("auto", "mock", "live")
DEFAULT_MODE = "mock"


def key_present(env=None, env_file=None):
    merged = {**read_env_file(env_file or ENV_PATH), **(dict(os.environ) if env is None else env)}
    return bool(merged.get("OPENAI_API_KEY", "").strip())


def read_env_file(path=ENV_PATH):
    """KEY=VALUE lines; '#' comments and blank lines ignored; surrounding quotes stripped."""
    values = {}
    if not Path(path).exists():
        return values
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True)
class RoleConfig:
    role: str
    model: str
    temperature: float
    max_tokens: int


@dataclass(frozen=True)
class Settings:
    mode: str
    provider: str
    base_url: str
    roles: dict
    prices: dict
    ticket_budget_usd: float
    timeout_seconds: float
    max_retries: int
    api_key: str = field(default="", repr=False)

    @property
    def live(self):
        return self.mode == "live"

    def role(self, name):
        if name not in self.roles:
            raise KeyError(f"unknown model role '{name}' (known: {', '.join(self.roles)})")
        return self.roles[name]

    def price(self, model):
        return self.prices.get(model)


class ConfigError(RuntimeError):
    pass


def load_settings(env=None, env_file=ENV_PATH, models_path=MODELS_PATH, mode=None):
    """env: mapping to read instead of os.environ (tests). os.environ wins over .env. mode: forces a mode (e.g. the
    demo's explicit 'Live' choice); otherwise NORTHSTAR_MODEL_MODE, default mock."""
    cfg = json.loads(Path(models_path).read_text(encoding="utf-8"))
    merged = {**read_env_file(env_file), **(dict(os.environ) if env is None else env)}
    key = merged.get("OPENAI_API_KEY", "").strip()
    mode = (mode or merged.get("NORTHSTAR_MODEL_MODE", DEFAULT_MODE)).strip().lower() or DEFAULT_MODE
    if mode not in MODES:
        raise ConfigError(f"NORTHSTAR_MODEL_MODE must be one of {', '.join(MODES)}")
    if mode == "live" and not key:
        raise ConfigError("NORTHSTAR_MODEL_MODE=live but OPENAI_API_KEY is not set (put it in .env)")
    resolved = "live" if (mode == "live" or (mode == "auto" and key)) else "mock"
    roles = {}
    for name, r in cfg["roles"].items():
        model = merged.get(f"NORTHSTAR_{name.upper()}_MODEL", "").strip() or r["model"]
        roles[name] = RoleConfig(name, model, float(r["temperature"]), int(r["max_tokens"]))
    budget = merged.get("NORTHSTAR_TICKET_BUDGET_USD", "").strip()
    return Settings(mode=resolved, provider="openai" if resolved == "live" else "mock",
                    base_url=merged.get("OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1",
                    roles=roles, prices=cfg["prices_usd_per_1m_tokens"],
                    ticket_budget_usd=float(budget) if budget else float(cfg["ticket_budget_usd"]),
                    timeout_seconds=float(cfg["timeout_seconds"]), max_retries=int(cfg["max_retries"]),
                    api_key=key if resolved == "live" else "")
