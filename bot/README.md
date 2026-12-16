# Robô de tendência (cripto)

Feito do zero a partir das lições do Radar: veja [LICOES.md](LICOES.md).

A pesquisa reprovou a estratégia como forma de ganhar do CDI (veja o fim de LICOES.md).
Ela segue como a parte em cripto de quem já tem a reserva conservadora em outro lugar:
o robô cuida só dessa parte.

Etapa atual: **simulação** (`robo.py`), com R$ 1.000 fictícios em BTC e ETH.

```bash
pip install pandas pytest
python -m pytest bot -q          # testes com dados inventados
python -m bot.pesquisa           # baixa dados reais e gera bot/relatorio.md
```

A pesquisa precisa de acesso a `data.binance.vision` (histórico de preços) e
`api.bcb.gov.br` (CDI e dólar).

| arquivo | o que faz |
|---|---|
| `estrategia.py` | a regra, num lugar só (pesquisa e robô usam a mesma) |
| `dados.py` | baixa preços e CDI, converte tudo para reais |
| `pesquisa.py` | simula, compara com CDI e "só segurar", dá o veredito |
| `robo.py` | roda uma vez por dia, simula as operações e avisa pelo Telegram |
| `github/robo-simulacao.yml` | agenda o robô no GitHub (vai em `.github/workflows/` do repositório privado) |
