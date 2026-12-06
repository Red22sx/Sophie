# Sophia

Plataforma de pesquisa em fontes públicas com **rastreabilidade**. Você informa pistas (texto, imagens ou documentos) e a Sophia pesquisa, lê as páginas, extrai afirmações **com a citação e a fonte de cada uma**, verifica e organiza tudo em **perfil**, **linha do tempo** e **central de evidências**.

> **Aviso importante:** a Sophia **não verifica a identidade** de ninguém. Homônimos podem se misturar nos resultados. Use apenas informações públicas, para finalidade legítima e respeitando a LGPD. Não use como base única para decisões sobre pessoas.

**Stack:** React + TypeScript + Vite · Python + FastAPI + SQLAlchemy + Alembic + SQLite · Brave Search, Wikipedia, OpenAlex e Querido Diário · IA via API compatível com OpenAI (padrão Groq) · Tesseract opcional para OCR.

## Como funciona

1. **Pistas:** você descreve o que sabe (e, localmente, anexa imagens/PDFs).
2. **Planejamento:** o texto vira consultas. Trechos que parecem CPF, RG, e-mail ou telefone **nunca** viram consulta.
3. **Pesquisa:** cada consulta vai para as fontes ligadas (Brave, Wikipedia, OpenAlex, Querido Diário). Um erro ou limite de uma fonte não derruba as outras.
4. **Leitura de páginas (opcional):** baixa algumas páginas respeitando `robots.txt`, com proteção contra SSRF, e extrai o trecho relevante e a data de publicação.
5. **Análise por IA:** o modelo devolve afirmações estruturadas (texto, citação literal, fonte). O conteúdo das páginas é tratado como dado não confiável.
6. **Verificação determinística (sem IA):** a citação precisa existir literalmente na fonte; "confirmado" exige **2 ou mais sites independentes**; contradições só para eventos com datas incompatíveis; sem porcentagem de confiança.
7. **Resultado:** Perfil, Linha do tempo, Fontes (com filtros), Histórico e Configurações.

## Fontes de pesquisa

| Fonte | Chave | Padrão | Observação |
|---|---|---|---|
| Brave Search | `BRAVE_SEARCH_API_KEY` | ativa se houver chave | web aberta |
| Wikipedia | não | ligada | idioma configurável |
| OpenAlex | opcional | ligada | trabalhos acadêmicos |
| Querido Diário | não | **desligada** | diários oficiais municipais; cita pessoas em atos oficiais |

Cada fonte pode ser ligada/desligada em **Configurações**. Sem a chave da Brave, a pesquisa usa só as fontes públicas ligadas. Sem `LLM_API_KEY`, as fontes são coletadas, mas perfil e linha do tempo não são gerados.

## Publicar no Render

O projeto roda como **um único serviço web**: o backend FastAPI também entrega o site (mesma origem, sem CORS).

1. Suba este repositório no GitHub.
2. No Render: **New + → Blueprint** e escolha o repositório (ele lê o `render.yaml`).
3. Preencha as variáveis pedidas:
   - `SOPHIA_ACCESS_PASSWORD`: **obrigatória**, mínimo 8 caracteres. Sem ela a API recusa tudo (503), para que visitantes não gastem suas chaves nem leiam as investigações.
   - `LLM_API_KEY`: chave da Groq (plano gratuito), para gerar perfil e linha do tempo.
   - `BRAVE_SEARCH_API_KEY`: opcional.
   - `SOPHIA_SECRET_KEY` é gerada automaticamente.
4. Aguarde o deploy e abra a URL `https://<seu-servico>.onrender.com`. Entre com a senha.

**Limitações da hospedagem gratuita (importante):**
- O disco é **efêmero**: banco e arquivos somem a cada deploy ou reinício. Para persistir, use um plano pago com disco e siga os comentários do `render.yaml` (`SOPHIA_DB_URL`, `SOPHIA_UPLOAD_DIR`, bloco `disk`).
- O serviço **hiberna** após inatividade; a primeira requisição demora. Uma pesquisa em andamento é interrompida (a investigação aparece como interrompida e pode ser reiniciada).
- **OCR não está disponível** (não há Tesseract no ambiente); PDFs com texto continuam funcionando.
- Há **uma única senha** compartilhada, não contas por usuário. O limitador de requisições é em memória: use **uma instância**.
- O build usa `frontend/dist` pré-compilado se o Node não existir no ambiente; se você alterar o frontend, rode `npm run build` e versione `frontend/dist`.

## Rodar localmente (Windows)

Requisitos: Python 3.10+ e Node.js 18+ (20 LTS recomendado). Tesseract é opcional.

```powershell
# com os scripts
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

```powershell
# manualmente
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd ..
copy .env.example .env          # edite com suas chaves
cd backend
uvicorn app.main:app --reload --port 8000

# em outro terminal
cd frontend
npm install
npm run dev                     # abra http://localhost:5173
```

Localmente o acesso por senha fica **desligado**. O banco (`data/sophia.db`) é criado e migrado sozinho.

Para testar o site como na hospedagem: `cd frontend && npm run build`, depois `cd ../backend && uvicorn app.main:app --port 8000` e abra `http://localhost:8000`.

## Configuração (variáveis de ambiente)

| Variável | Para quê |
|---|---|
| `SOPHIA_ACCESS_PASSWORD` | Senha de acesso (obrigatória no Render). |
| `SOPHIA_SECRET_KEY` | Assina as sessões. Trocar invalida os logins. |
| `SOPHIA_REQUIRE_AUTH` | `true`/`false` força a senha. Padrão: ligada só quando `RENDER` existe. |
| `SOPHIA_SESSION_HOURS` | Validade da sessão (padrão 168). |
| `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | IA (padrão Groq, `openai/gpt-oss-120b`). |
| `BRAVE_SEARCH_API_KEY` | Busca na web. |
| `OPENALEX_API_KEY` / `OPENALEX_MAILTO` | Opcionais. |
| `SOPHIA_MAX_QUERIES`, `SOPHIA_FETCH_PAGES`, `SOPHIA_MAX_PAGES` | Limites de pesquisa (também editáveis na tela). |
| `SOPHIA_DEMO_MODE` | `true` mostra dados **fictícios**, sempre identificados. |
| `SOPHIA_RETAIN_FILES`, `SOPHIA_MAX_UPLOAD_MB`, `SOPHIA_MAX_PDF_PAGES` | Arquivos enviados (originais descartados por padrão). |
| `SOPHIA_DB_URL`, `SOPHIA_UPLOAD_DIR` | Local do banco e dos uploads. |
| `SOPHIA_RATE_LIMIT_PER_MIN` | Limite de requisições por IP (padrão 240). |

Veja `.env.example`. **Nunca** publique o `.env` nem suas chaves. Ajustes não secretos mudados na tela valem mais que o `.env`.

## Privacidade e segurança

- Chaves ficam só no backend. Originais enviados são descartados após a análise, salvo `SOPHIA_RETAIN_FILES=true`.
- Para pesquisar e analisar, trechos das pistas e dos resultados são enviados aos provedores configurados (Brave, Wikipedia, OpenAlex, Querido Diário, IA).
- Auditoria e logs não guardam o conteúdo das pistas. Excluir uma investigação apaga todos os dados dela.
- Sessão por cookie `HttpOnly`, `SameSite=Lax` e `Secure` em HTTPS; limite de tentativas de login; resposta fechada (503) se a senha não estiver configurada.
- Leitura de páginas com proteção SSRF (IP validado e fixado, redirecionamentos revalidados), `robots.txt`, limite de tamanho e tempo.
- Upload validado por extensão, tipo declarado e conteúdo real, com limites de tamanho, páginas e pixels. Sem reconhecimento facial.
- Cabeçalhos `nosniff`, `X-Frame-Options`, `Referrer-Policy`; respostas da API sem cache.

## Testes

```bash
cd backend && pytest -q          # 208 testes
cd frontend && npm test          # 14 testes
cd frontend && npm run build     # tipos + build
```

Os testes usam provedores **simulados**. Eles provam o encadeamento do código, não a integração com Brave, Groq, Wikipedia, OpenAlex ou Querido Diário reais.

## Estrutura

```
sophia/
├─ backend/app/        main.py, models.py, db.py, settings.py, demo.py
│  ├─ ai/              cliente LLM, esquemas, extrator
│  ├─ research/        Brave, fontes públicas, planejador, leitor de páginas, orquestrador
│  ├─ verification/    verificação, perfil e linha do tempo
│  ├─ vision/          validação de upload, OCR/PDF
│  └─ security/        senha/sessão, limite de requisições, SSRF
├─ backend/migrations/ Alembic          backend/tests/ pytest
├─ frontend/           React + TS + Vite (frontend/dist = build servido pelo backend)
├─ scripts/            setup.ps1, start.ps1, test.ps1
├─ render.yaml         Blueprint do Render
└─ .env.example
```

## API

`GET /api/health` · `POST /api/auth/login` · `POST /api/auth/logout` · `GET /api/admin/audit` · `POST /api/demo` · `GET/PUT /api/settings` · `DELETE /api/settings/{key}` · `POST/GET /api/investigations` · `GET/DELETE /api/investigations/{id}` · `POST .../messages` · `.../start` · `.../cancel` · `GET .../status` · `.../profile` · `.../timeline` · `.../sources` · `POST/GET/DELETE .../files`

Documentação interativa em `/docs` quando o acesso por senha está desligado (local).

## Limitações conhecidas

- **Identidade não verificada**; homônimos são um risco real (principalmente Wikipedia e diários oficiais).
- "Sites independentes" é aproximado (compara os dois últimos rótulos do domínio) e não detecta o mesmo texto republicado. "Confirmado" mede concordância entre fontes, não verdade.
- Páginas que dependem de JavaScript, exigem login/CAPTCHA ou proíbem robôs não são lidas.
- Pesquisas rodam em uma thread do servidor: reiniciar interrompe a pesquisa em andamento.
- Não há descrição visual de imagens, contas de usuários nem filtros por categoria.
- **Não verificado em ambiente real:** chamadas às APIs externas, leitura de sites reais, os scripts `.ps1` no Windows, o deploy no Render e a interface em navegador de verdade. Se algo falhar, abra uma *issue* com a mensagem de erro.

## Licença

Defina a licença do seu repositório (por exemplo MIT) antes de publicar.
