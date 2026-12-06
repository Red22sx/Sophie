"""Investigação de DEMONSTRAÇÃO: tudo é fictício e identificado como tal.
Usa só domínios reservados para exemplos (RFC 2606: example.org/.net/.com); nada aqui é uma pesquisa real."""
from . import models

TAG = "[DEMONSTRAÇÃO]"


def create_demo(db) -> models.Investigation:
    inv = models.Investigation(title="[DEMO] Ana Exemplo (dados fictícios)", status="done", mode="demo",
                               note=f"{TAG} Todos os dados abaixo são fictícios e não vêm de pesquisa real.")
    inv.messages.append(models.Message(role="user", content=f"{TAG} Ana Exemplo, personagem fictícia, pesquisadora de oceanografia."))
    srcs = [
        ("https://example.org/demo/ana-exemplo", "example.org", f"{TAG} Perfil fictício de Ana Exemplo",
         "Ana Exemplo é pesquisadora de oceanografia na Universidade Fictícia do Norte. Doutorado concluído em 2014."),
        ("https://example.net/demo/noticia", "example.net", f"{TAG} Notícia fictícia",
         "Ana Exemplo, pesquisadora de oceanografia, recebeu o Prêmio Exemplo de Ciência em 2021."),
        ("https://example.com/demo/blog", "example.com", f"{TAG} Blog fictício",
         "Segundo o blog, Ana Exemplo recebeu o Prêmio Exemplo de Ciência em 2022 e publicou o artigo Correntes Imaginárias em maio de 2019."),
    ]
    sources = [models.Source(url=u, domain=d, title=t, snippet=s) for u, d, t, s in srcs]
    inv.sources.extend(sources)
    db.add(inv)
    db.flush()
    s1, s2, s3 = (s.id for s in sources)
    ev = lambda title, date, prec, status, sid, quote: models.TimelineEvent(  # noqa: E731
        title=f"{TAG} {title}", description=quote, event_date=date, date_precision=prec, status=status, source_id=sid)
    inv.events.extend([
        ev("Concluiu o doutorado em Oceanografia", "2014", "year", "confirmado", s1, "Doutorado concluído em 2014."),
        ev("Publicou o artigo Correntes Imaginárias", "2019-05", "month", "nao_corroborado", s3, "publicou o artigo Correntes Imaginárias em maio de 2019"),
        ev("Recebeu o Prêmio Exemplo de Ciência", "2021", "year", "contraditorio", s2, "recebeu o Prêmio Exemplo de Ciência em 2021"),
        ev("Recebeu o Prêmio Exemplo de Ciência", "2022", "year", "contraditorio", s3, "recebeu o Prêmio Exemplo de Ciência em 2022"),
        ev("Participou de um congresso fictício (data não informada)", None, "unknown", "nao_corroborado", s3, "fonte sem data"),
    ])
    pf = lambda key, value, status, sid: models.ProfileField(key=key, value=f"{TAG} {value}", status=status, source_id=sid)  # noqa: E731
    inv.profile_fields.extend([
        pf("nome", "Ana Exemplo", "confirmado", s1),
        pf("atuacao", "Pesquisadora de oceanografia", "confirmado", s1),
        pf("formacao", "Doutorado concluído em 2014", "nao_corroborado", s1),
        pf("projetos", "Artigo 'Correntes Imaginárias' (mesmo nome pode ser de outra pessoa)", "incerto", s3),
    ])
    db.commit()
    return inv
