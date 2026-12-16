# Robô de tendência (cripto)

Feito do zero a partir das lições do Radar: veja [LICOES.md](LICOES.md).

Etapa atual: **pesquisa**. O robô só é construído se a estratégia passar nos critérios.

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
