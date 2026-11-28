# Termoterapia API — Observabilidade

## Não consegui de jeito nenhum fazer funcionar os Dashboards do Grafana, o único que funcionou foi o de taxa de erros. Mesmo usando ia não conseguio resolver esse problema.

API REST desenvolvida com **FastAPI** e **MySQL** (`termoterapia_db`), instrumentada com **Prometheus**, **Grafana** e **Loguru** para monitoramento de métricas e registros de execução em tempo real.

## Arquitetura Utilizada

- **API REST (`main.py` — FastAPI + PyMySQL):**
  - Middleware HTTP dedicado para interceptar todas as requisições (exceto `/metrics`), contabilizando volume, códigos de status HTTP (`2xx`, `4xx`, `5xx`) e tempo de resposta.
  - Exposição das métricas no formato OpenMetrics/Prometheus através do endpoint `GET /metrics` utilizando `prometheus-client`.
  - Geração de logs estruturados com **Loguru** no console (`stdout`) e em arquivo rotativo (`logs/termoterapia_api.log`).
- **Prometheus (`prometheus.yml` — Porta `9090`):**
  - Responsável por realizar o *scrape* periódico (`5s`) do endpoint `/metrics` da API.
- **Grafana (`docker-compose.yml` — Porta `3000`):**
  - Conectado ao Prometheus como *data source* (`http://prometheus:9090`), exibindo o dashboard operacional da aplicação.
- **Orquestração e Ambiente:**
  - Containers do Prometheus e Grafana orquestrados via `docker-compose.yml` no **GitHub Codespaces**, com encaminhamento público das portas `8000` (API), `9090` (Prometheus) e `3000` (Grafana).

## Painéis do Dashboard (Grafana)

1. **Vazão:** taxa de requisições por segundo (`sum(rate(http_requests_total[1m]))`).
2. **Taxa de Erros (4xx e 5xx):** monitoramento de respostas de erro de cliente (`status_code=~"4.."`) e de servidor (`status_code=~"5.."`).
3. **Latência Média de Resposta:** tempo médio de processamento das requisições HTTP (`sum(rate(http_request_duration_seconds_sum[1m])) / clamp_min(sum(rate(http_request_duration_seconds_count[1m])), 0.0001)`).

## Como Executar

1. Instale as dependências e inicie a API:
   ```bash
   pip install fastapi uvicorn pymysql prometheus-client loguru
   uvicorn main:app --host 0.0.0.0 --port 8000 --reload
