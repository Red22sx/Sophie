"""Cliente de LLM compatível com a API da OpenAI (Groq, Gemini, OpenRouter, Ollama...).
Único ponto do código que conhece um provedor. A chave só vem de variável de ambiente."""
import os

import httpx


class LLMNotConfigured(Exception):
    pass


class LLMError(Exception):
    """Falha do provedor, já com mensagem segura (sem corpo da resposta nem chave)."""


class LLMClient:
    def __init__(self, timeout: float = 60.0):
        self.base_url = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
        from .. import settings
        self.model = settings.get("llm_model")
        self.key = os.getenv("LLM_API_KEY", "")
        self.timeout = timeout

    def configured(self) -> bool:
        return bool(self.key)

    def complete_json(self, system: str, user: str) -> str:
        if not self.configured():
            raise LLMNotConfigured("LLM_API_KEY ausente")
        try:
            r = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.key}"},
                json={"model": self.model, "temperature": 0,
                      "response_format": {"type": "json_object"},
                      "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                timeout=self.timeout)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"] or ""
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            hint = {400: " (pedido recusado: o modelo pode não suportar o modo JSON ou gerou JSON inválido)",
                    401: " (chave de IA recusada: confira LLM_API_KEY)", 403: " (acesso negado: confira LLM_API_KEY e o modelo)",
                    404: " (modelo ou endereço não encontrado: confira LLM_MODEL e LLM_BASE_URL)",
                    429: " (limite de uso do plano atingido)"}.get(code, "")
            raise LLMError(f"Modelo de IA respondeu HTTP {code}{hint}") from None
        except httpx.TimeoutException:
            raise LLMError("Tempo esgotado ao consultar o modelo de IA") from None
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            raise LLMError("Resposta inesperada do modelo de IA") from None
