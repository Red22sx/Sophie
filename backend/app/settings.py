"""Ajustes não secretos. Precedência: valor salvo na interface > variável de ambiente (.env) > padrão.
Chaves de API e endereços de serviços NÃO são editáveis aqui (ficam só no .env)."""
import os
import re

from sqlalchemy import select

SPEC: dict[str, dict] = {
    "max_queries":   dict(type="int", env="SOPHIA_MAX_QUERIES", default=8, min=1, max=20,
                          label="Consultas por investigação"),
    "fetch_pages":   dict(type="bool", env="SOPHIA_FETCH_PAGES", default=True,
                          label="Ler páginas completas dos resultados (respeita robots.txt)"),
    "max_pages":     dict(type="int", env="SOPHIA_MAX_PAGES", default=5, min=0, max=15,
                          label="Páginas lidas por investigação"),
    "retain_files":  dict(type="bool", env="SOPHIA_RETAIN_FILES", default=False,
                          label="Reter os arquivos originais enviados"),
    "max_upload_mb": dict(type="float", env="SOPHIA_MAX_UPLOAD_MB", default=10.0, min=1, max=50,
                          label="Tamanho máximo de upload (MB)"),
    "llm_model":     dict(type="str", env="LLM_MODEL", default="openai/gpt-oss-120b", max=100,
                          label="Modelo de IA (nome)", pattern=r"^[\w./:\-]{1,100}$", error="nome de modelo inválido (use letras, números e . / : _ -)"),
    "search_lang":   dict(type="str", env="SOPHIA_SEARCH_LANG", default="", max=10, allow_empty=True,
                          label="Idioma da busca (opcional, ex.: pt-br; vazio = padrão do provedor)",
                          pattern=r"^[A-Za-z]{2}([-_][A-Za-z]{2,4})?$", error="código de idioma inválido (ex.: pt ou pt-br)"),
    "search_country": dict(type="str", env="SOPHIA_SEARCH_COUNTRY", default="", max=3, allow_empty=True,
                          label="País da busca (opcional, ex.: BR; vazio = padrão do provedor)",
                          pattern=r"^([A-Za-z]{2}|ALL)$", error="país inválido (use 2 letras, ex.: BR, ou ALL)"),
    "use_wikipedia": dict(type="bool", env="SOPHIA_USE_WIKIPEDIA", default=True,
                          label="Fonte: Wikipedia (sem chave)"),
    "wikipedia_lang": dict(type="str", env="SOPHIA_WIKIPEDIA_LANG", default="pt", max=3,
                          label="Idioma da Wikipedia", pattern=r"^[a-z]{2,3}$", error="código inválido (ex.: pt, en)"),
    "use_openalex":  dict(type="bool", env="SOPHIA_USE_OPENALEX", default=True,
                          label="Fonte: OpenAlex — trabalhos acadêmicos (sem chave)"),
    "use_querido_diario": dict(type="bool", env="SOPHIA_USE_QUERIDO_DIARIO", default=False,
                          label="Fonte: Querido Diário — diários oficiais municipais (desligada por padrão: citam pessoas em atos oficiais)"),
    "qd_territory_id": dict(type="str", env="SOPHIA_QD_TERRITORY_ID", default="", max=7, allow_empty=True,
                          label="Querido Diário: código IBGE do município (opcional, 7 dígitos; vazio = todos)",
                          pattern=r"^\d{7}$", error="use o código IBGE de 7 dígitos"),
}


class SettingError(ValueError):
    pass


def _parse(spec: dict, raw):
    t = spec["type"]
    if t == "bool":
        if isinstance(raw, bool):
            return raw
        if str(raw).strip().lower() in ("true", "1", "yes", "sim"):
            return True
        if str(raw).strip().lower() in ("false", "0", "no", "não", "nao"):
            return False
        raise SettingError("valor booleano inválido")
    if t in ("int", "float"):
        if isinstance(raw, bool):
            raise SettingError("número inválido")
        try:
            v = int(raw) if t == "int" and float(raw) == int(float(raw)) else float(raw)
        except (TypeError, ValueError):
            raise SettingError("número inválido") from None
        if t == "int" and isinstance(v, float):
            raise SettingError("precisa ser um número inteiro")
        if not (spec["min"] <= v <= spec["max"]):
            raise SettingError(f"precisa estar entre {spec['min']} e {spec['max']}")
        return v
    v = str(raw).strip()
    if v == "" and spec.get("allow_empty"):
        return v
    if not re.match(spec["pattern"], v):
        raise SettingError(spec["error"])
    return v


def _stored(key: str) -> str | None:
    try:
        from .db import SessionLocal
        from .models import AppSetting
        with SessionLocal() as db:
            row = db.scalar(select(AppSetting).where(AppSetting.key == key))
            return row.value if row else None
    except Exception:       # tabela ainda inexistente etc.: cai para .env/padrão
        return None


def source_and_value(key: str):
    spec = SPEC[key]
    stored = _stored(key)
    if stored is not None:
        try:
            return "override", _parse(spec, stored)
        except SettingError:
            pass
    env = os.getenv(spec["env"])
    if env not in (None, ""):
        try:
            return "env", _parse(spec, env)
        except SettingError:
            pass
    return "default", spec["default"]


def get(key: str):
    return source_and_value(key)[1]


def describe() -> list[dict]:
    out = []
    for key, spec in SPEC.items():
        source, value = source_and_value(key)
        out.append({"key": key, "label": spec["label"], "type": spec["type"], "value": value,
                    "default": spec["default"], "source": source,
                    "min": spec.get("min"), "max": spec.get("max")})
    return out


def update(values: dict) -> list[str]:
    """Valida TUDO antes de gravar. Chaves desconhecidas (incluindo segredos) são rejeitadas."""
    from .db import SessionLocal
    from .models import AppSetting
    clean = {}
    for k, raw in values.items():
        if k not in SPEC:
            raise SettingError(f"ajuste desconhecido ou não editável: {k}")
        try:
            clean[k] = _parse(SPEC[k], raw)
        except SettingError as e:
            raise SettingError(f"{k}: {e}") from None
    with SessionLocal() as db:
        for k, v in clean.items():
            db.merge(AppSetting(key=k, value=str(v).lower() if isinstance(v, bool) else str(v)))
        db.commit()
    return list(clean)


def reset(key: str) -> None:
    if key not in SPEC:
        raise SettingError(f"ajuste desconhecido: {key}")
    from .db import SessionLocal
    from .models import AppSetting
    with SessionLocal() as db:
        row = db.get(AppSetting, key)
        if row:
            db.delete(row)
            db.commit()
