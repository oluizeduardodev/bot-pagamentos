# bot-pagamentos

Bot de Telegram que funciona como uma loja fictícia de produtos digitais: o comprador escolhe um produto, recebe um PIX de teste, "paga" no ambiente de teste da [AbacatePay](https://docs.abacatepay.com) e recebe o produto no próprio chat.

> **Projeto de demonstração.** Nenhum pagamento é real: tudo roda no Modo Teste da AbacatePay. Venda real de bens digitais dentro de bots do Telegram exige Telegram Stars — este repositório não é um produto para uso comercial.

## O que este projeto demonstra

- **Python com orientação a objetos** aplicada onde há variação real (portas e adaptadores para gateway de pagamento, banco e Telegram).
- **TDD** — cada comportamento tem um commit de teste (`test:`) antes do commit de código (`feat:`).
- **PostgreSQL** — modelagem com restrições, migrações versionadas e controle de concorrência.
- **CI/CD** — verificação automática a cada envio e publicação de versões.
- **Integração com gateway de pagamento** — cobrança PIX, avisos de pagamento (webhooks) autenticados, proteção contra duplicidade e conciliação.
- **Monitoramento de erros com Sentry.**

## Status

🚧 Em construção. O desenho completo — arquitetura, decisões e alternativas descartadas — está em [`docs/design.md`](docs/design.md).

### Roteiro

| Parte | Entrega | Status |
|---|---|---|
| 0 | Fundação: ferramentas, padrão de código, tipos, testes e verificação automática | ✅ concluída |
| 1 | Domínio: dinheiro em centavos, pedido e seus estados, status da cobrança | 🔜 próxima |
| 2 | Casos de uso: comprar, confirmar pagamento, entregar, conferir, receber aviso | ⏳ |
| 3 | Cliente da AbacatePay e verificação dos avisos de pagamento | ⏳ |
| 4 | PostgreSQL: tabelas, migração e controle de concorrência | ⏳ |
| 5 | Receptor de avisos, entrega pelo Telegram e conciliação periódica | ⏳ |
| 6 | Bot do Telegram: catálogo, compra e pedidos | ⏳ |
| 7 | Monitoramento de erros com Sentry | ⏳ |
| 8 | Subir tudo com um comando (Docker Compose) | ⏳ |
| 9 | Teste de ponta a ponta no ambiente de teste da AbacatePay | ⏳ |
| 10 | Publicação automática de versões | ⏳ |

## Desenvolvimento

Requer [uv](https://docs.astral.sh/uv/) e Python 3.12.

```bash
uv sync          # instala as dependências
make lint        # padrão de código (ruff)
make typecheck   # tipos (mypy --strict)
make test        # testes com cobertura
```
