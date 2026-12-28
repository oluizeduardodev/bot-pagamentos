# Bot de pagamentos PIX (sandbox) — Desenho

- **Data:** 2026-12-09
- **Status:** aprovado em 2026-12-18; revisado em 2026-12-28 (gateways plugáveis, seção 6.4). O andamento da implementação está no [README](../README.md).

---

## 1. Intenção e porquê

Projeto de portfólio, publicado como **repositório público no GitHub**. Um único projeto, pequeno o bastante para ser lido em uma tarde, que demonstre de forma verificável seis competências:

1. Python com orientação a objetos bem aplicada (não decorativa)
2. TDD — testes escritos antes do código, com o histórico do git mostrando isso
3. PostgreSQL — modelagem, restrições, migrações versionadas, concorrência
4. CI/CD — verificação automática a cada push e publicação automática de versões
5. Integração com gateway de pagamento — cobrança PIX, avisos de pagamento (webhooks), proteção contra duplicidade e conciliação
6. Monitoramento de erros com Sentry

**O produto:** um bot de Telegram que é uma loja fictícia de produtos digitais. O comprador escolhe um produto, recebe um PIX de teste, "paga" (simulação do ambiente de teste da AbacatePay) e recebe o produto no próprio chat. Nenhum dinheiro real circula.

**Quem avalia e como:** recrutadores e entrevistadores técnicos que abrem o repositório. O critério de sucesso é que alguém consiga (a) entender a arquitetura pelo README e por este documento em poucos minutos, (b) clonar e rodar tudo na própria máquina com um comando, usando contas gratuitas, e (c) ver nos testes e no histórico do git que o trabalho foi feito com disciplina.

## 2. Objetivos, não-objetivos e anti-objetivos

### Objetivos

- Fluxo completo de compra pelo Telegram: catálogo → produto → cobrança PIX (QR Code + copia-e-cola) → confirmação → entrega do produto no chat.
- Confirmação de pagamento por dois caminhos independentes: aviso da AbacatePay (webhook) **e** conferência periódica (reconciliação) — o segundo cobre avisos perdidos.
- Botão "Simular pagamento" no bot quando a chave é de teste, para que qualquer avaliador complete a compra sem ferramenta externa.
- Comando `/pedidos` com o histórico do comprador.
- Suíte de testes em camadas, verificação automática no GitHub Actions, imagem Docker publicada a cada versão marcada, versão registrada no Sentry.

### Não-objetivos (fora do escopo desta versão)

- Dinheiro real / ida para produção / hospedagem em servidor.
- Cartão de crédito, boleto, reembolso, cupons, assinaturas.
- Painel administrativo, cadastro de produtos pela interface (produtos vêm de um script de carga).
- Cancelamento de pedido pelo comprador (o PIX não pago simplesmente expira).
- Mais de uma empresa de pagamentos **implementada** — o encaixe existe, só a AbacatePay é implementada (mais um falso em memória para testes).
- Internacionalização (o bot fala português).

### Anti-objetivos (falhas mesmo que "funcione")

- **Entregar produto sem pagamento confirmado** pela AbacatePay — nunca confiar só no conteúdo do aviso.
- **Perder um pagamento:** dinheiro confirmado sempre vira entrega, inclusive se chegar depois de o pedido ter expirado.
- **Cobrar duas vezes** o mesmo comprador pelo mesmo clique repetido.
- **Segredo no repositório** ou vazando em log/Sentry (inclusive o segredo do webhook que trafega na URL).
- Suíte de testes comum dependendo de rede externa (AbacatePay/Telegram reais) — isso fica isolado no teste de ponta a ponta opcional.
- Padrões de projeto por enfeite: cada abstração precisa de um motivo concreto escrito neste documento.

## 3. Restrições

- Python 3.12 (versão do Ubuntu da máquina de desenvolvimento), PostgreSQL 16, Docker + Docker Compose.
- Rodar localmente **sem endereço público**: o Telegram é consultado por *polling* (o bot pergunta ao Telegram por mensagens novas); os avisos da AbacatePay chegam pela CLI oficial (`abacatepay listen`) ou, sem ela, pela reconciliação.
- GitHub Actions no plano gratuito; PRs de forks não recebem segredos.
- AbacatePay em **Modo Teste** (chave `abc_dev_...`), API v2.
- **Política do Telegram:** venda real de bens digitais dentro de bots exige Telegram Stars. Este projeto é demonstração em sandbox; o README deve declarar isso explicitamente.

## 4. Abordagens consideradas

### 4.1 Empresa de pagamentos — **decidido: AbacatePay**

| Opção | Por que sim | Por que não |
|---|---|---|
| **AbacatePay** ✅ | Conta de teste imediata, sem CNPJ; simulação de pagamento por API (`/transparents/simulate-payment`) que dispara o webhook; webhook com segredo + assinatura HMAC; CLI que encaminha avisos para a máquina local e aceita login por chave (funciona em CI); API respondeu normalmente desta rede. | Empresa menor; docs em transição v1→v2 com contradições; SDK Python só da v1 (vamos escrever nosso cliente — o que vira vitrine). A assinatura usa chave pública comum a todas as contas: prova integridade, não origem — a origem é provada pelo segredo. |
| Asaas (plano B) | Sandbox aprovado na hora; endpoint de confirmação de pagamento em sandbox. | Webhook autenticado só por token fixo, sem assinatura; exige preencher dados comerciais. |
| Mercado Pago | Marca mais conhecida; webhook assinado. | PIX em teste instável; a própria documentação diz em uma página que PIX não pode ser pago com credenciais de teste; exige contas de teste vendedor/comprador. |
| Stripe | Melhor sandbox do mercado. | PIX para conta brasileira marcado como "só por convite" em parte da documentação; sem isso, só cartão. |
| PayZu | Credencial só com e-mail. | Credencial de teste vence em 24 h — inviável para CI. |
| DelFinance | Contas de teste públicas, sem cadastro; instituição regulada. | Sandbox respondeu "página indisponível nesta rede" (403) a partir de conexão brasileira comum; site de documentação fora do ar (DNS inexistente em 09/12/2026); contas de teste compartilhadas (a própria empresa desaconselha cadastrar webhook nelas); sem endpoint de simulação no SDK; SDK Python síncrono. |

### 4.2 Divisão do sistema — **decidido: B (dois programas, um núcleo)**

- **A — um programa só** (bot + receptor de avisos no mesmo processo): mais simples; mas se cai, o recebimento de pagamentos cai junto, e as responsabilidades ficam misturadas.
- **B — dois programas sobre o mesmo núcleo** ✅: `bot` (conversa) e `receiver` (avisos de pagamento, reconciliação e entrega), compartilhando regras de negócio e o Postgres. O pagamento é registrado e entregue mesmo com o bot reiniciando. Custo: um serviço a mais no Compose; o teste de ponta a ponta sobe os dois.
- **C — tudo por webhook** (Telegram também): exigiria endereço público HTTPS e túnel para rodar localmente — contraria "clonar e rodar com um comando". Descartado.

## 5. O que o comprador vê

```
/start
┌──────────────────────────────────────────┐
│ Olá, Ana! Esta é uma loja de DEMONSTRAÇÃO │
│ — nenhum pagamento é real.                │
│                                           │
│ [📘 E-book: Python Assíncrono — R$ 19,90] │
│ [🧪 Mini-curso: pytest na Prática — 49,90]│
│ [🧩 Pacote de Templates — R$ 9,90]        │
└──────────────────────────────────────────┘
        ↓ toca no produto
┌──────────────────────────────────────────┐
│ 📘 E-book: Python Assíncrono              │
│ <descrição curta>                         │
│ [Comprar por R$ 19,90]   [⬅ Voltar]       │
└──────────────────────────────────────────┘
        ↓ toca em comprar
┌──────────────────────────────────────────┐
│ [imagem do QR Code]                       │
│ PIX copia e cola (toque para copiar):     │
│ 00020101021226950014br.gov.bcb.pix...     │
│ Válido até 14:35.                         │
│ [🔄 Já paguei — verificar]                │
│ [🧪 Simular pagamento (modo teste)]       │
└──────────────────────────────────────────┘
        ↓ pagamento confirmado (aviso ou conferência)
┌──────────────────────────────────────────┐
│ ✅ Pagamento confirmado! Pedido #A1B2C3   │
│ Aqui está o seu produto: <link/conteúdo>  │
└──────────────────────────────────────────┘
```

Comandos: `/start`, `/catalogo`, `/pedidos` (últimos 10 pedidos e status), `/ajuda`.

Se o PIX expirar sem pagamento, o bot avisa: "Seu PIX do pedido #A1B2C3 expirou. Quer gerar outro?" com botão para recomprar.

## 6. Arquitetura

### 6.1 Componentes

```
 Comprador ──Telegram──► [bot]  (aiogram, polling)
                           │  usa o núcleo: PlaceOrder, CheckPayment, SimulatePayment, ListOrders
                           ▼
                       [PostgreSQL] ◄─────────────┐
                           ▲                      │
                           │                      │
 AbacatePay ──webhook──► [receiver] (FastAPI)     │
   (ou CLI listen)         │  ConfirmPayment, DeliverOrder
                           │  laço de reconciliação a cada 60 s ──┘
                           └──► Telegram (envio da entrega, via aiogram Bot sem dispatcher)
```

Ambos os processos inicializam o Sentry com uma tag `process=bot|receiver`.

### 6.2 Camadas (núcleo único, dois pontos de entrada)

| Camada | Conteúdo | Regra |
|---|---|---|
| `domain` | `Product`, `Customer`, `Order` (máquina de estados), `Charge` (com o status normalizado `ChargeStatus`), `PaymentMethod`, `Money` (centavos), erros de domínio | Sem I/O, sem importar framework. Não conhece nenhum gateway pelo nome. |
| `services` | Casos de uso: `PlaceOrder`, `ConfirmPayment`, `DeliverOrder`, `Reconcile`, `CheckPayment`, `SimulatePayment`, `ListOrders`; `GatewayRegistry` (catálogo dos gateways instalados) | Dependem só de `ports`. Nunca decidem nada pelo nome de um gateway. |
| `ports` | `typing.Protocol`: `PaymentGateway` (com sua ficha `GatewaySpec`), `Notifier`, `UnitOfWork` (com repositórios); tipos de fronteira comuns a todos os gateways (`ChargeRequest`, `CreatedCharge`, `ChargeSnapshot`, `WebhookRequest`, `PaymentEvent`) | O "encaixe" — é onde a POO tem função real. |
| `adapters` | `gateways/abacatepay` (cliente httpx, tradução de status e verificação de avisos), `postgres` (SQLAlchemy + UoW), `telegram` (Notifier com aiogram) | Únicas peças que falam com o mundo externo. |
| `bot`, `receiver` | Pontos de entrada finos: traduzem Telegram/HTTP em chamadas de serviço | Sem regra de negócio. |

**Justificativa das abstrações** (seguindo *Architecture Patterns with Python*, de Percival e Gregory: uma abstração só entra quando há um motivo concreto):
- `PaymentGateway` como Protocol + `GatewayRegistry`: existe variação real — AbacatePay real × falso em memória nos testes; Asaas como plano B documentado; e o nome do projeto prevê cartão e cripto. O que muda de um gateway para outro é o algoritmo de cobrar, consultar e autenticar avisos (padrão **Estratégia**); o catálogo escolhe a estratégia pela chave gravada na cobrança ou pela forma de pagamento (padrão **Registro**). Detalhes na seção 6.4.
- Repositórios + `UnitOfWork`: necessários porque a confirmação de pagamento exige transação com bloqueio de linha (concorrência webhook × reconciliação × botão "verificar"), e porque a maior parte dos testes roda nos serviços com falsos em memória — sem banco.
- `Notifier`: a entrega é disparada pelo `receiver`, que não tem o dispatcher do bot; e os testes precisam observar o que foi enviado.
- Nada além disso: sem barramento de mensagens, sem CQRS, sem fábricas abstratas, sem registro global preenchido por efeito colateral de importação.

### 6.3 Estrutura de pastas (proposta)

```
.
├── src/bot_pagamentos/
│   ├── domain/
│   ├── services/
│   ├── ports.py
│   ├── adapters/
│   │   ├── gateways/
│   │   │   ├── plugin.py       # GatewayPlugin: a ficha + como construir o gateway
│   │   │   ├── installed.py    # INSTALLED_GATEWAYS: a lista explícita de gateways instalados
│   │   │   └── abacatepay/     # spec, status, webhook, client, plugin
│   │   ├── postgres/
│   │   └── telegram/
│   ├── bot/            # main.py, handlers.py, keyboards.py, texts.py
│   ├── receiver/       # main.py (FastAPI), webhooks.py, reconciler.py
│   ├── bootstrap.py    # raiz de composição: constrói os gateways e o catálogo
│   ├── config.py       # pydantic-settings
│   ├── observability.py# init do Sentry + limpeza de dados sensíveis
│   └── seed.py         # carga idempotente do catálogo
├── migrations/         # Alembic
├── tests/
│   ├── unit/  services/  contract/  integration/  e2e/
│   ├── fakes.py  strategies.py  conftest.py
│   └── fixtures/abacatepay/   # payloads de contrato copiados da documentação
├── Dockerfile  compose.yaml  Makefile
├── .github/workflows/{ci.yml,release.yml}  .github/dependabot.yml
├── docs/design.md
├── pyproject.toml  uv.lock  .env.example  README.md
```

### 6.4 Gateways plugáveis (aberto para extensão, fechado para modificação)

**Objetivo:** acrescentar um gateway de pagamento sem editar o núcleo (`domain`, `services`, `ports`), a rota de avisos nem a reconciliação. É o princípio aberto/fechado aplicado com dois padrões: **Estratégia** (cada gateway é uma implementação de `PaymentGateway`) e **Registro** (o `GatewayRegistry` escolhe qual usar).

**As peças:**

1. **Contrato único** (`ports.PaymentGateway`), que todo gateway cumpre:
   - `spec: GatewaySpec` — a ficha do gateway: `key` (chave curta: minúsculas, dígitos e `_`, 2 a 20 caracteres; é o nome da pasta, vai na URL `/webhooks/<key>` e na coluna `charges.gateway`), `display_name`, `methods` (formas de pagamento aceitas), `supports_simulation` (se oferece pagamento simulado em teste) e onde moram os segredos dele, para a limpeza do Sentry (seção 10): `sensitive_query_params` (parâmetros da URL), `sensitive_headers` (cabeçalhos, em minúsculas) e `secret_patterns` (formato das chaves, como expressão regular).
   - `is_test_mode: bool` — se está ligado a um ambiente de teste (na AbacatePay, chave `abc_dev_`).
   - `create_charge(ChargeRequest) -> CreatedCharge`, `get_charge_status(id) -> ChargeSnapshot`, `simulate_payment(id)`.
   - `verify_webhook(WebhookRequest) -> PaymentEvent` — recebe o corpo bruto, os cabeçalhos e os parâmetros da URL; prova que o aviso veio do gateway e o traduz. Recusa com `WebhookRejected` (vira `401`) ou `MalformedWebhook` (vira `400`). É assíncrono para comportar gateways que confirmam a origem consultando a própria API.
2. **Tipos comuns:** `ChargeRequest` (forma de pagamento, valor, `external_id`, descrição, validade), `CreatedCharge` (com `instructions`: hoje só a variante `PixInstructions`, que traz o copia-e-cola e o QR Code), `ChargeSnapshot` e `PaymentEvent` (id do evento, se é aviso de pagamento, se veio do ambiente de teste, id da cobrança, `external_id`, valor). **Regra: nenhum tipo comum recebe campo de um gateway específico.** Uma necessidade particular fica dentro da pasta do gateway. Se um tipo comum começar a acumular campos com nome de gateway, o núcleo voltou a depender deles.
3. **Status normalizado:** cada gateway traduz suas palavras para `ChargeStatus` — `PENDING`, `PAID`, `EXPIRED` ou `UNEXPECTED` (o quinto valor, `STALE`, é só local: nenhum gateway o produz). A tabela de tradução fica no adaptador (a da AbacatePay está na seção 9). A cobrança guarda o status normalizado, para decidir, e a palavra original do gateway, para auditoria.
4. **Uma pasta por gateway** (`adapters/gateways/<key>/`), com tudo que é dele: ficha, cliente HTTP, tabela de status, verificador de avisos, configuração (lê as próprias variáveis de ambiente, com o prefixo do gateway) e um `PLUGIN` que diz como construí-lo.
5. **Lista de instalados explícita** (`adapters/gateways/installed.py`): uma tupla de `GatewayPlugin`. A raiz de composição (`bootstrap.py`) constrói cada gateway da lista e monta o `GatewayRegistry`. Não há registro global nem inscrição por efeito colateral de importação: o catálogo é um objeto comum, criado uma vez e entregue aos serviços em `Deps` — nos testes, monta-se um catálogo com falsos.
6. **Catálogo que recusa configuração incoerente na partida:** o `GatewayRegistry` recusa lista vazia, chave repetida, chave fora do formato, gateway sem forma de pagamento, forma de pagamento sem gateway padrão e padrão que aponta para gateway desconhecido ou que não aceita aquela forma. O programa não sobe com configuração incoerente.
7. **Núcleo que só pergunta ao catálogo:** uma compra usa `registry.for_method(forma)` — o gateway padrão daquela forma, definido por configuração (`PIX_GATEWAY`). Consulta, reconciliação, simulação e avisos usam `registry.get(charge.gateway)` — **o gateway que criou a cobrança**, mesmo que o padrão tenha mudado depois.
8. **Rota de aviso genérica:** `POST /webhooks/{gateway}`; chave desconhecida → `404`; o resto do fluxo é igual para todos (seção 8.2).
9. **Bateria de contrato** (`tests/contract/`): os mesmos testes rodam para todo gateway instalado, e um teste falha se houver gateway instalado sem kit de contrato.

**O núcleo conhece formas de pagamento, não gateways.** Formas de pagamento (PIX hoje; cartão ou cripto no futuro) são decisão de produto: poucas, estáveis, e mudam o que o comprador vê. Gateways são detalhe de integração: muitos e trocáveis.

**O que custa cada extensão:**

| Mudança | O que se edita |
|---|---|
| Novo gateway para uma forma que já existe (ex.: Asaas para PIX) | Pasta nova `adapters/gateways/<key>/`, com a ficha declarando onde moram os segredos dele; uma linha em `installed.py`; o kit dele na bateria de contrato; as variáveis dele no `.env.example`. Nada no núcleo, na rota, na reconciliação ou na limpeza do Sentry. Para torná-lo o padrão: `PIX_GATEWAY=<key>`. |
| Nova forma de pagamento (ex.: cartão) | Além do acima: um valor novo em `PaymentMethod`, uma variante nova de instruções de pagamento ao lado de `PixInstructions`, o jeito de mostrá-la no bot e onde guardá-la na cobrança (coluna nova, acréscimo simples). Confirmar, entregar, reconciliar e receber aviso não mudam. |

**Regras de operação:**

- Todo gateway instalado precisa estar configurado para o programa subir, mesmo o que não é padrão de nenhuma forma de pagamento.
- Trocar o padrão (`PIX_GATEWAY`) é seguro: as cobranças antigas continuam no gateway que as criou. Tirar da lista de instalados um gateway com cobranças pendentes não é: até ele voltar, os avisos dele recebem `404`, a reconciliação pula essas cobranças, "verificar" e "simular" respondem que não conseguem verificar agora, e uma nova compra do mesmo produto fecha o pedido antigo como `EXPIRED` (seção 8.1, decisão 18). A cobrança antiga fica como está: se o gateway voltar e ela tiver sido paga, a entrega acontece como pagamento tardio.

**Fica de fora de propósito:** campos na ficha para recursos que este projeto não tem (vários vendedores, credencial por vendedor, divisão de valores entre recebedores, painel administrativo, chaves de liga/desliga). A ficha cresce quando uma necessidade concreta aparecer.

## 7. Modelo de dados (PostgreSQL)

Convenções: `snake_case`, tabelas no plural, `TIMESTAMPTZ` em todas as datas, dinheiro em **centavos inteiros** (`INTEGER`, `CHECK > 0`) — exato, sem ponto flutuante, e igual ao contrato da AbacatePay (`amount` em centavos), evitando conversão na fronteira. Todas as chaves estrangeiras indexadas. Nomes de restrições: `ix_`, `uq_`, `ck_`, `fk_`.

**`products`** — catálogo
- `id` UUID PK · `slug` TEXT `uq` · `name` VARCHAR(120) · `description` VARCHAR(500) · `price_cents` INTEGER `ck > 0` · `delivery_content` TEXT (o que é entregue: link/texto) · `active` BOOLEAN · `created_at`

**`customers`** — compradores do Telegram
- `id` UUID PK · `telegram_user_id` BIGINT `uq` · `first_name` VARCHAR(64) · `created_at`
- Não guardamos `username` nem telefone (minimização de dado pessoal).

**`orders`** — a compra
- `id` UUID PK · `customer_id` FK→customers · `product_id` FK→products · `amount_cents` INTEGER `ck > 0` · `status` VARCHAR(20) `ck in (...)` · `created_at` · `paid_at` · `delivered_at` · `delivery_attempts` SMALLINT default 0 · `last_delivery_error` TEXT NULL · `telegram_chat_id` BIGINT
- `amount_cents` é **cópia deliberada** do preço no momento da compra (o preço do produto pode mudar depois; o pedido não). Documentado como desnormalização intencional.
- **Índice único parcial** `uq_orders_one_pending_per_customer_product` em `(customer_id, product_id) WHERE status = 'PENDING_PAYMENT'` — impede dois pedidos pendentes do mesmo produto para o mesmo comprador (clique duplo).
- Índice para a reconciliação: `(status, created_at)`.

**`charges`** — a cobrança na empresa de pagamentos (1 pedido : 0..1 cobrança)
- `id` UUID PK · `order_id` FK→orders `uq` · `gateway` VARCHAR(20) (chave do gateway que criou a cobrança) · `gateway_charge_id` VARCHAR(64) · `status` VARCHAR(20) `ck in ('PENDING','PAID','EXPIRED','UNEXPECTED','STALE')` (status normalizado — seção 6.4; `STALE` é local) · `gateway_status` VARCHAR(40) (palavra original do gateway, para auditoria) · `amount_cents` INTEGER · `br_code` TEXT (instruções do PIX; uma forma de pagamento nova ganha coluna própria) · `expires_at` TIMESTAMPTZ · `created_at` · `updated_at`
- `uq_charges_gateway_charge` em `(gateway, gateway_charge_id)`.
- Índice para a reconciliação: `(status, created_at)`. A reconciliação procura `status = 'PENDING'` sem saber de qual gateway a cobrança é — por isso o status gravado é o normalizado, e não a palavra de cada gateway.

**`webhook_events`** — registro de avisos recebidos (descarte de repetidos e auditoria)
- PK `(gateway, event_id)` · `event_type` VARCHAR(60) · `received_at` · `processed_at` NULL · `outcome` VARCHAR(30) · `payload` JSONB
- `INSERT ... ON CONFLICT DO NOTHING` decide se o aviso é novo.

**Máquina de estados do pedido**

```
PENDING_PAYMENT ──pago──► PAID ──entregue──► DELIVERED
      │                    ▲
      └──expirou──► EXPIRED ┘ (pagamento tardio confirmado: dinheiro recebido vira entrega)
```

Transições inválidas levantam erro de domínio. `DELIVERED` é terminal. `EXPIRED` quer dizer "não pago": cobre a expiração dita pelo gateway e também a cobrança com status inesperado ou parada (seções 8.1 e 8.5, decisão 18); a palavra original do gateway fica em `charges.gateway_status`.

**Migrações:** Alembic, uma migração inicial com todo o esquema; `downgrade` funcional; o catálogo é carregado por `seed.py` (idempotente, por `slug`), não por migração — esquema e dado separados.

## 8. Fluxos críticos

### 8.1 Criar pedido e cobrança (`PlaceOrder`)

1. Upsert do `customer` pelo `telegram_user_id`.
2. Se já existe pedido `PENDING_PAYMENT` do mesmo comprador para o mesmo produto: se a cobrança ainda está dentro da validade, devolve esse (mesmo PIX). Se já passou do `expiresAt`, **quem decide é o gateway da cobrança, não o nosso relógio** (a única exceção é o gateway ter saído da lista de instalados): consulta o status normalizado (`CheckPayment`) — `PAID` → confirma e entrega (e avisa o comprador que ele já tem o produto); `EXPIRED` → pedido `EXPIRED` e segue para o passo 3; `UNEXPECTED` → pedido `EXPIRED` com alerta no Sentry e segue para o passo 3 (decisão 18); ainda `PENDING` → devolve o mesmo. Se o gateway da cobrança não está mais instalado: pedido `EXPIRED` com alerta, a cobrança fica como está, e segue para o passo 3 no gateway padrão.
3. Transação 1: cria `order` (`PENDING_PAYMENT`, `amount_cents` = preço atual). Conflito no índice único parcial (clique duplo concorrente) → recarrega e devolve o existente.
4. **Fora de transação:** `registry.for_method(PIX).create_charge(ChargeRequest(method=PIX, amount, external_id=order.id, description, expires_in_seconds))`. Nunca segurar transação aberta durante chamada HTTP.
5. Transação 2: grava `charge` com a chave do gateway que a criou, o status normalizado e a palavra original.
6. Se o passo 4 falhar: o pedido fica sem cobrança; o bot mostra erro amigável e o Sentry recebe o evento; um novo toque em "comprar" reaproveita o pedido e tenta criar a cobrança de novo.
7. Resposta ao bot: QR Code (imagem de `PixInstructions`, enviada como foto), copia-e-cola e validade. Ao reexibir um pedido existente, mostra só o copia-e-cola (suficiente para pagar).

### 8.2 Receber aviso de pagamento (`POST /webhooks/{gateway}`)

Uma rota só, igual para todos os gateways. Ordem obrigatória:

1. Procurar no catálogo o gateway da chave na URL. Chave desconhecida → `404`.
2. Ler o **corpo bruto** (bytes), antes de qualquer parse.
3. **Autenticidade e tradução, a cargo do gateway:** entregar a `verify_webhook` o corpo bruto, os cabeçalhos (nomes em minúsculas) e os parâmetros da URL. Origem não comprovada (`WebhookRejected`) → `401`. Origem comprovada mas corpo malformado (`MalformedWebhook`) → `400`, nada processado. Cada gateway prova a origem do seu jeito — o da AbacatePay exige segredo **e** assinatura (seção 9).
4. O verificador devolve um `PaymentEvent` comum: o núcleo daqui em diante não vê nenhuma palavra do gateway.
5. Evento de ambiente de teste num gateway de produção, ou o contrário (`test_mode` diferente de `is_test_mode`) → registrar como `ignored_env_mismatch`, responder `200`.
6. Registrar em `webhook_events` (`ON CONFLICT DO NOTHING`). Já existia e foi processado → `200` sem reprocessar.
7. Evento que não é aviso de pagamento (`is_payment_notice` falso) → registrar como `ignored`, `200`.
8. **Não confiar no conteúdo:** consultar `get_charge_status` na API **do gateway que enviou o aviso**. O status normalizado precisa ser `PAID`, e o valor tem que bater com `orders.amount_cents`. Divergência → `outcome='amount_mismatch'`, alerta no Sentry, `200` (reenviar não resolveria).
9. `ConfirmPayment` (8.3) e `DeliverOrder` (8.4).
10. Responder `2xx` em bem menos que 30 s. Banco indisponível → `500` (gateways reenviam em erro 5xx; a AbacatePay tenta em 5 s, 5 min, 30 min… até ~18 h).

### 8.3 Confirmar pagamento (`ConfirmPayment`)

- Transação com `SELECT ... FOR UPDATE` no pedido.
- `PENDING_PAYMENT` ou `EXPIRED` → `PAID` (`paid_at`); `EXPIRED → PAID` também gera aviso no Sentry ("pagamento tardio") para visibilidade.
- Já `PAID`/`DELIVERED` → nada a fazer (idempotente).
- Chamado por três origens concorrentes: webhook, reconciliação e botão "verificar" do bot — o bloqueio de linha garante uma única transição.

### 8.4 Entregar (`DeliverOrder`) — entrega "pelo menos uma vez"

- Transação: `SELECT ... FOR UPDATE SKIP LOCKED` no pedido `PAID` (se outro processo está entregando, este pula).
- Envia a mensagem pelo `Notifier`; sucesso → `DELIVERED`, `delivered_at`; falha → `delivery_attempts += 1`, `last_delivery_error`.
- **Decisão consciente:** se o processo cair entre "enviou" e "gravou", a reconciliação reenvia — o comprador pode receber a mensagem de entrega duas vezes. Aceito porque o produto é digital (reenviar o mesmo link não custa nada) e a alternativa (marcar antes de enviar) arrisca **não entregar** algo pago, que é um anti-objetivo.
- Erros do Telegram: limite de envio (`TelegramRetryAfter`) → respeitar `retry_after`; comprador bloqueou o bot (`TelegramForbiddenError`) → não insistir, registrar e avisar o Sentry. Após 5 tentativas a reconciliação desiste e o Sentry recebe alerta.

### 8.5 Reconciliação (laço no `receiver`, a cada 60 s)

- Pedidos `PENDING_PAYMENT` cuja cobrança está com status normalizado `PENDING` e foi criada há mais de 1 min, de qualquer gateway → `get_charge_status` no **gateway que criou a cobrança** (`registry.get(charge.gateway)`), agindo pelo status normalizado (a tradução fica no adaptador de cada gateway; a da AbacatePay está na seção 9). O pedido não vira `EXPIRED` pelo nosso relógio quando a validade acaba: só quando o **gateway** diz que a cobrança expirou, ou nos dois casos abaixo. Assim, um pagamento feito no limite da validade é visto pela reconciliação mesmo sem webhook.
  - Status `UNEXPECTED` → alerta no Sentry, nenhuma entrega, a cobrança sai da fila e o pedido vira `EXPIRED` (não pago), para não travar a recompra (decisão 18).
  - Cobrança que continua `PENDING` no gateway mais de 1 h depois do `expiresAt` → alerta no Sentry, sai da fila (status local `STALE`), para não consultar para sempre, e o pedido vira `EXPIRED` (decisão 18).
  - Cobrança de um gateway que não está mais instalado → alerta no Sentry, a cobrança fica como está e a rodada segue com as demais.
- Pedidos `PAID` não entregues com `delivery_attempts < 5` → `DeliverOrder`.
- Lotes limitados (ex.: 50 por rodada), `SKIP LOCKED` para permitir mais de uma instância.
- Efeito colateral útil: quem clona o projeto **sem** a CLI da AbacatePay ainda vê a compra concluir em até ~1 min.

### 8.6 Botões do bot

- **"🔄 Já paguei — verificar":** chama `CheckPayment` (mesma lógica da reconciliação, para um pedido). Num pedido já `EXPIRED`, ainda consulta o gateway da cobrança: `PAID` → confirma e entrega como pagamento tardio; qualquer outro status → responde "este PIX expirou" e oferece recompra. Assim um pagamento tardio não se perde quando o aviso não chega e a cobrança já saiu da fila da reconciliação.
- **"🧪 Simular pagamento":** visível só quando o gateway da cobrança oferece simulação (`supports_simulation`) e está em modo de teste (na AbacatePay, chave `abc_dev_`). Chama `simulate_payment` nesse gateway e responde "Pagamento simulado, aguardando confirmação…". **Não** marca nada localmente: a confirmação vem pelo caminho real (aviso ou reconciliação).

## 9. Integração AbacatePay — contrato verificado em 09/12/2026 (API v2)

Tudo nesta seção vive em `adapters/gateways/abacatepay/` (chave `abacatepay`, forma de pagamento PIX, com simulação). O núcleo não conhece nada daqui: recebe só os tipos comuns e o status normalizado da seção 6.4.

- Base: `https://api.abacatepay.com/v2`, `Authorization: Bearer <chave>`. Ambiente definido pela chave (`abc_dev_` teste, `abc_prod_` produção).
- Permissões da chave: `TRANSPARENT:CREATE` e `TRANSPARENT:READ`.
- Criar PIX: `POST /transparents/create` com `{"method":"PIX","data":{"amount":<centavos ≥ 100>,"expiresIn":<≥ 300 s>,"description":...,"externalId":...,"metadata":{...}}}`. Resposta: `id` (`pix_char_...`), `status`, `brCode`, `brCodeBase64`, `expiresAt`, `devMode`.
- Status: `GET /transparents/check?id=...` → `status` ∈ {PENDING, EXPIRED, CANCELLED, PAID, UNDER_DISPUTE, REFUNDED, REDEEMED, APPROVED, FAILED}, `expiresAt`.
- Simular: `POST /transparents/simulate-payment?id=...` (só Modo Teste) → cobrança vira `PAID` e o webhook `transparent.completed` é disparado.
- **Tabela de tradução de status** (no adaptador, `status.py`; decisão conservadora — só `PAID` entrega; comparação exata, em maiúsculas):

  | Status da AbacatePay | Status normalizado | Efeito no pedido | Observação |
  |---|---|---|---|
  | `PENDING` | `PENDING` | nenhum (aguarda) | |
  | `PAID` | `PAID` | `ConfirmPayment` + `DeliverOrder` | Único status que libera entrega em PIX (a documentação diz que PIX/boleto pagos chegam como `PAID`; `APPROVED` é do cartão). |
  | `EXPIRED`, `CANCELLED`, `FAILED` | `EXPIRED` | `EXPIRED` (não pago) | Comprador avisado, pode recomprar. |
  | `APPROVED`, `REDEEMED`, `UNDER_DISPUTE`, `REFUNDED` ou qualquer valor desconhecido | `UNEXPECTED` | `EXPIRED` (não pago), nenhuma entrega; palavra original gravada em `charges.gateway_status` | Alerta no Sentry; a cobrança sai da fila de reconciliação (só cobranças com status normalizado `PENDING` são consultadas). Um pagamento confirmado depois ainda é entregue (pagamento tardio). Reembolso/disputa estão fora do escopo. |

  O primeiro passo da implementação, havendo chave de teste, é um teste exploratório contra o sandbox real para confirmar esta tabela, o comportamento de `externalId` repetido e a CLI (seção 17).
- Webhook: envelope `{id, event, apiVersion: 2, devMode, data}`; em `transparent.completed`, `data.transparent.{id, amount, status, metadata, externalId}`. Segredo em `X-Webhook-Secret` e `?webhookSecret=`; assinatura HMAC-SHA256 base64 em `X-Webhook-Signature`. Reenvio em 5xx/408/429/timeout; 4xx não reenvia; `410` desativa o webhook.
- **Verificador de avisos** (`verify_webhook` da AbacatePay), nesta ordem:
  1. **Segredo:** ler `x-webhook-secret` ou, na falta, o parâmetro `webhookSecret` da URL (a CLI só envia na URL); comparar em tempo constante (`hmac.compare_digest`). Falhou → `WebhookRejected` (`401`; a AbacatePay não reenvia 4xx).
  2. **Assinatura:** HMAC-SHA256 do corpo bruto com a chave pública documentada da AbacatePay, base64, comparação em tempo constante com `x-webhook-signature`. Falhou → `WebhookRejected`.
  3. **Parse tolerante** do envelope (`id`, `event`, `devMode`, `data`) — campos extras ignorados (a documentação pede para não validar o payload inteiro de forma rígida). JSON inválido ou sem `id`/`event` → `MalformedWebhook` (`400`).
  4. **Tradução para `PaymentEvent`:** `gateway="abacatepay"`; `is_payment_notice` verdadeiro só para `transparent.completed`; `test_mode` = `devMode`; `data.transparent.{id, externalId, amount}` → id da cobrança, `external_id`, valor.
- Configuração própria do adaptador: lê `ABACATEPAY_API_KEY` e `ABACATEPAY_WEBHOOK_SECRET` (mínimo de 32 caracteres) na partida; o núcleo não conhece essas variáveis.
- CLI: `abacatepay login --key <chave>`; `abacatepay listen --forward-to "<url>?webhookSecret=<segredo>"`. Segundo a documentação da CLI, ela encaminha cada evento com o mesmo `X-Webhook-Signature` válido da produção (mesma chave pública), mas **não** adiciona o segredo — por isso ele vai na URL do `--forward-to`. Consequência: o verificador exige as duas provas também localmente, sem exceção para o modo teste. Só eventos de Modo Teste chegam pela CLI.
- Cliente próprio (httpx assíncrono): timeouts explícitos, novas tentativas só em leituras e em erros de rede/5xx, erros da API mapeados para as exceções comuns das portas (`GatewayUnavailable`, `GatewayRejected`).

## 10. Monitoramento (Sentry)

- `sentry-sdk` nos dois processos; **opcional**: sem `SENTRY_DSN`, desliga sem erro (avaliadores não precisam de conta).
- Padrão Sentry: erros + rastreamento de desempenho + logs, com `environment` e `release` (versão do pacote / SHA do commit).
- Integrações: FastAPI no `receiver`; no `bot`, manipulador de erros do aiogram que captura exceções não tratadas.
- Eventos de negócio enviados explicitamente: divergência de valor, pagamento tardio, entrega falhou 5 vezes, falha de autenticação de webhook (como aviso, com agregação).
- **Proteção de dados:** `send_default_pii=False`; `before_send` remove os segredos que cada gateway instalado declara na ficha (parâmetros da URL, cabeçalhos e formato das chaves — seção 6.4; na AbacatePay, `webhookSecret`, `X-Webhook-Secret` e chaves `abc_*`), mais os cabeçalhos `Authorization` e `Cookie` de qualquer requisição; o código de observabilidade não nomeia nenhum gateway. Log de acesso do servidor HTTP sem query string nas rotas de aviso. Contexto do evento com `order_id` (não é dado pessoal), nunca nome ou usuário do Telegram.
- Rota de diagnóstico `GET /debug/sentry` habilitada apenas com `ENABLE_DEBUG_ROUTES=true`, para demonstrar a captura.

## 11. Estratégia de testes (TDD)

Ordem de trabalho: Red → Green → Refactor em cada comportamento. **O histórico do git mostra isso:** commits `test: ...` antes de `feat: ...` para cada comportamento relevante — é parte da vitrine.

Fluxo de git que preserva essa prova sem deixar a `main` vermelha:
- Trabalho em ramos curtos por fatia (`feat/<assunto>`), cada um com seus pares `test:` (vermelho) → `feat:` (verde) → `refactor:` opcional.
- O commit `test:` fica vermelho **de propósito** dentro do ramo — sem `xfail`, que esconderia o vermelho que se quer mostrar.
- Pull request por ramo; a verificação automática roda na ponta do ramo (verde).
- Junção com **merge commit** — nunca *squash* nem *rebase*, que apagariam a sequência teste→código.
- A `main` só recebe junções verdes.
- Os commits de cada parte são feitos ao fim dela, na ordem em que cada comportamento foi especificado: `test:` antes de `feat:`.

| Nível | O que cobre | Ferramentas |
|---|---|---|
| Domínio e funções puras | Máquina de estados (transições válidas parametrizadas, inválidas levantam erro); `Money` (formatação `R$ 19,90`, propriedade ida-e-volta); no adaptador da AbacatePay, tradução de status e verificador de assinatura (propriedade: assinatura do corpo confere; qualquer byte alterado não confere) | pytest, Hypothesis |
| Serviços (a maior parte) | `PlaceOrder` (reaproveita pendente, clique duplo, falha do gateway), `ConfirmPayment` (idempotência: N avisos → 1 entrega; pagamento tardio; divergência de valor), `DeliverOrder` (falha, limite de tentativas, bloqueio do comprador), `Reconcile` | falsos em memória (`FakeGateway`, `InMemoryUnitOfWork`, `FakeNotifier`) |
| Contrato de gateway | A mesma bateria para todo gateway instalado: ficha aceita pelo catálogo; status desconhecido vira `UNEXPECTED` e nunca `STALE`; aviso autêntico vira `PaymentEvent` com a chave do gateway; segredo errado é recusado; aviso autêntico malformado é recusado como malformado; a cobrança criada traz as instruções da forma pedida; os segredos declarados na ficha somem do evento enviado ao Sentry. Falha se houver gateway instalado sem kit de contrato | pytest parametrizado sobre os gateways instalados, com um kit de teste por gateway; respx |
| Integração | Repositórios Postgres reais (inclui concorrência: duas confirmações simultâneas → uma transição; índice único parcial); migração sobe/desce/sobe; cliente AbacatePay contra HTTP simulado com payloads copiados da documentação; rota de aviso genérica (404 gateway desconhecido, 401 aviso recusado, 400 malformado, 200 repetido, 200 evento ignorado, 500 com banco fora) e a ligação dela com o verificador real da AbacatePay (segredo pela URL, segredo errado, assinatura errada) | testcontainers (Postgres), respx, httpx `AsyncClient` |
| Ponta a ponta (opcional) | Chave real de teste da AbacatePay + CLI `listen` + `receiver` real + Postgres; Telegram substituído por servidor falso local; cria cobrança → simula → aviso chega → pedido `DELIVERED` e mensagem enviada ao Telegram falso | marcador `e2e`, roda só com segredo disponível |

- Bot: manipuladores finos; textos e teclados testados como funções puras; poucos testes de manipulador.
- Meta de cobertura de linhas e ramos ≥ 90% em `domain` e `services`; a verificação automática falha abaixo disso.
- A suíte padrão (`make test`) não acessa a internet.

## 12. CI/CD (GitHub Actions)

**`ci.yml`** — a cada push e pull request:
1. `ruff check` + `ruff format --check`
2. `mypy --strict` em `src/`
3. `pytest` (domínio, serviços, integração com Postgres via testcontainers) + cobertura com piso
4. Migração sobe/desce/sobe
5. `docker build` (garante que a imagem constrói)
6. **E2E sandbox** — só em push na `main` e acionamento manual, e só se o segredo `ABACATEPAY_DEV_KEY` existir (PRs de forks pulam)

**`release.yml`** — ao criar tag `v*.*.*`:
1. Reexecuta o CI
2. Constrói e publica a imagem em `ghcr.io/<usuário>/<repo>:<versão>` e `:latest`
3. Cria a release no Sentry, associa os commits e finaliza
4. Cria a GitHub Release com notas geradas automaticamente

**`dependabot.yml`** para dependências Python e actions. Proteção de branch é configuração manual do dono do repositório.

## 13. Configuração e segredos

`pydantic-settings`, lido uma vez na inicialização. `.env.example` versionado; `.env` no `.gitignore`. As variáveis de cada gateway (prefixadas com a chave dele) são lidas pela configuração do próprio gateway, na pasta dele; a configuração do núcleo só conhece `PIX_GATEWAY`.

| Variável | Uso |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token do @BotFather |
| `DATABASE_URL` | `postgresql+asyncpg://...` |
| `PIX_GATEWAY` | Chave do gateway usado nas compras por PIX. Padrão `abacatepay` |
| `ABACATEPAY_API_KEY` | Chave `abc_dev_...` (lida pelo adaptador da AbacatePay) |
| `ABACATEPAY_WEBHOOK_SECRET` | ≥ 32 caracteres aleatórios (lida pelo adaptador da AbacatePay) |
| `SENTRY_DSN` | Opcional |
| `ENVIRONMENT` / `RELEASE` | Rótulos no Sentry |
| `PIX_EXPIRES_IN_SECONDS` | Padrão 1800 |
| `RECONCILE_INTERVAL_SECONDS` | Padrão 60 |
| `ENABLE_DEBUG_ROUTES` | Padrão `false` |

## 14. Como alguém roda localmente (o README seguirá isto)

1. Criar um bot no @BotFather → token.
2. Criar conta na AbacatePay, ativar 2FA, criar chave de Modo Teste com `TRANSPARENT:CREATE` e `TRANSPARENT:READ`.
3. `cp .env.example .env` e preencher.
4. `docker compose up` → sobe Postgres, roda migração + carga do catálogo (serviço de execução única), `bot` e `receiver`.
5. Opcional, para confirmação instantânea: `abacatepay login --key ...` e `abacatepay listen --forward-to "http://localhost:8000/webhooks/abacatepay?webhookSecret=..."`. Sem isso, a reconciliação confirma em até ~1 min.
6. `make test` roda a suíte local (precisa de Docker para o Postgres de teste).

## 15. Ferramentas (versões atuais em 09/12/2026, a confirmar na implementação)

Python 3.12 · uv 0.14 (dependências e lockfile) · aiogram 3.34 · FastAPI 0.166 + uvicorn 0.56 · SQLAlchemy 2.1 + asyncpg 0.32 · Alembic 1.20 · httpx 0.29 · Pydantic 2.14 + pydantic-settings 2.16 · sentry-sdk 3.0 (major nova — conferir a API atual antes de usar) · pytest 9.2 + pytest-asyncio 1.5 · Hypothesis 6.170 · respx 0.23 · testcontainers 4.15 · ruff 0.17 · mypy 2.4. Logs com `logging` da biblioteca padrão (sem structlog — uma dependência a menos).

## 16. Decisões de projeto

1. Identificadores de código em inglês (padrão de mercado); textos do bot, README e este documento em português.
2. Repositório `oluizeduardodev/bot-pagamentos` e pacote `bot_pagamentos`: o nome não fica preso ao PIX, para comportar cartão ou cripto no futuro.
3. Dinheiro em centavos inteiros em vez de `NUMERIC` — exato e igual ao contrato do gateway.
4. Entrega "pelo menos uma vez" (possível mensagem duplicada) em vez de "no máximo uma vez" (possível não-entrega).
5. Pagamento confirmado após expiração é honrado e entregue.
6. Catálogo via script idempotente, não via migração.
7. Reconciliação roda dentro do `receiver` (sem um terceiro processo).
8. Sentry opcional (desliga sem DSN).
9. Histórico do git com commits de teste antes dos de implementação.
10. Sem cancelamento pelo comprador; PIX expira sozinho (padrão 30 min).
11. Só `PAID` libera entrega; status inesperados geram alerta e nenhuma entrega (tabela na seção 9).
12. A expiração do pedido é decidida pelo status do gateway da cobrança, não pelo nosso relógio.
13. O verificador de avisos da AbacatePay exige segredo **e** assinatura também no modo teste (a CLI envia a assinatura; o segredo vai na URL).
14. Fluxo de git: ramos curtos + pull request + merge commit (sem squash), commits de teste vermelhos dentro do ramo.
15. Sem prazo fixo: escopo completo, construído em fatias de ponta a ponta.
16. Gateways plugáveis (seção 6.4): contrato único + catálogo explícito montado na raiz de composição. Acrescentar um gateway é criar uma pasta e incluí-la na lista de instalados, sem editar núcleo, rota ou reconciliação. Preferido a manter um gateway fixo (mais barato hoje, mas cada gateway novo editaria domínio, serviços e rota) e a um registro global preenchido por importação (estado global, mais difícil de testar).
17. O núcleo conhece formas de pagamento, não gateways: status normalizado e tipos comuns sem campo de gateway específico; a tradução de status e de avisos fica no adaptador de cada gateway.
18. Cobrança com status inesperado (`UNEXPECTED`) ou parada (`STALE`), ou de um gateway que saiu da lista de instalados quando o comprador tenta comprar de novo, fecha o pedido como `EXPIRED` (não pago), com alerta no Sentry e sem mensagem ao comprador, para não travar a recompra. Pagamento confirmado depois ainda é entregue (decisão 5). No caso `STALE` quem decide é o nosso relógio — exceção à decisão 12.

## 17. Deixado para quem constrói

- Textos exatos das mensagens do bot e conteúdo fictício dos 3 produtos.
- Forma de instalar a CLI da AbacatePay no CI (binário, npm etc.) e se o `listen` precisa de algum webhook cadastrado no painel.
- Como subir o Telegram falso no E2E (aiogram aceita servidor de API customizado).
- Detalhes do `Dockerfile` (multi-stage, usuário não-root) e alvos do `Makefile`.
- Se `externalId` repetido é rejeitado pela AbacatePay (útil como proteção extra; o desenho não depende disso).

## 18. Riscos conhecidos

- **Documentação da AbacatePay em transição (v1/v2) e contraditória** → usar só v2; fixtures de contrato copiadas da documentação; o E2E contra o sandbox real detecta mudança de contrato.
- **AbacatePay é empresa menor** → o catálogo de gateways permite acrescentar o Asaas (plano B) como pasta nova e torná-lo o padrão por configuração (`PIX_GATEWAY`), sem mexer no núcleo (seção 6.4).
- **CLI no CI pode ter exigências não documentadas** → plano de recuo: E2E sem a perna do webhook, confirmando pela reconciliação (o webhook continua coberto pelos testes de integração com payload assinado).
- **Segredo do webhook trafega na URL quando vem pela CLI** → limpeza no Sentry e no log de acesso (seção 10).
- **sentry-sdk 3.0 mudou a API** → consultar a documentação atual antes de escrever a inicialização.
- **Política de Stars do Telegram** → projeto declarado como demonstração; não é um produto para vender de verdade.
