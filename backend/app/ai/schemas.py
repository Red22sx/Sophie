from typing import Literal
from pydantic import BaseModel, Field

DATE_RE = r"^\d{4}(-\d{2}(-\d{2})?)?$"
PROFILE_KEYS = ("nome", "biografia", "formacao", "atuacao", "projetos")


class ExtractedClaim(BaseModel):
    source_index: int = Field(ge=0)
    kind: Literal["profile", "event"]
    field: str | None = None            # só para kind=profile; precisa estar em PROFILE_KEYS
    text: str = Field(min_length=3, max_length=500)
    quote: str = Field(min_length=8, max_length=500)   # trecho LITERAL da fonte que sustenta o texto
    event_date: str | None = Field(default=None, pattern=DATE_RE)  # só a data do ACONTECIMENTO, nunca a de publicação


class Extraction(BaseModel):
    claims: list[ExtractedClaim] = Field(default_factory=list, max_length=60)
