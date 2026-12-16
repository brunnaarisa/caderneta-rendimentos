"""Baixa e guarda em cache os dados da pesquisa.

- Candles diários da Binance, do arquivo público data.binance.vision (pares em USDT).
- CDI diário e dólar PTAX, da API do Banco Central (api.bcb.gov.br).

Lição do Radar: uma fonte por dado e uma moeda só. Tudo é convertido para reais
aqui, num lugar só, antes de qualquer cálculo.
"""
import csv
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

PASTA = Path(__file__).parent / "dados"
BINANCE = "https://data.binance.vision/data/spot"
BCB = ("https://api.bcb.gov.br/dados/serie/bcdata.sgs.{serie}/dados"
       "?formato=json&dataInicial={ini}&dataFinal={fim}")
SERIE_CDI = 12     # CDI, % ao dia útil
SERIE_DOLAR = 1    # dólar comercial (PTAX venda), R$ por US$

# Moedas grandes e líquidas. Atenção: são as que SOBREVIVERAM até hoje; moedas que
# quebraram (LUNA, FTT...) não estão aqui, o que deixa qualquer teste otimista.
MOEDAS = ["BTC", "ETH", "BNB", "SOL", "XRP", "ADA", "DOGE", "LINK"]


def _hoje() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()


def _baixar(url: str, tentativas: int = 4) -> bytes | None:
    """Baixa uma URL. Devolve None se não existir (404)."""
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "pesquisa-tendencia/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if i == tentativas - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if i == tentativas - 1:
                raise
        time.sleep(2 ** i)
    return None


def _ler_klines(conteudo: bytes) -> list[tuple]:
    linhas = []
    with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
        for nome in z.namelist():
            with z.open(nome) as f:
                for row in csv.reader(io.TextIOWrapper(f, encoding="utf-8")):
                    if not row or not row[0].isdigit():
                        continue  # cabeçalho, se houver
                    t = int(row[0])
                    if t > 10 ** 14:  # desde 2025 a Binance grava em microssegundos
                        t //= 1000
                    linhas.append((pd.Timestamp(t, unit="ms").normalize(),
                                   float(row[1]), float(row[2]), float(row[3]), float(row[4])))
    return linhas


def candles_usdt(moeda: str, desde: str = "2017-08-01", atualizar: bool = True) -> pd.DataFrame:
    """Candles diários fechados de MOEDA/USDT: colunas open, high, low, close."""
    par = f"{moeda}USDT"
    arq = PASTA / f"{par}.csv"
    df = pd.read_csv(arq, parse_dates=["data"], index_col="data") if arq.exists() else None
    if atualizar:
        hoje = _hoje()
        ultimo_mes = hoje.to_period("M") - 1
        inicio = (df.index.max() + pd.Timedelta(days=1)) if df is not None and len(df) else pd.Timestamp(desde)
        novas = []
        for mes in pd.period_range(inicio.to_period("M"), hoje.to_period("M"), freq="M"):
            dias = []
            if mes < hoje.to_period("M"):
                z = _baixar(f"{BINANCE}/monthly/klines/{par}/1d/{par}-1d-{mes}.zip")
                if z:
                    novas += _ler_klines(z)
                    continue
                if mes != ultimo_mes:
                    continue  # moeda ainda não era negociada nesse mês
                # O arquivo do mês passado demora uns dias para sair: usa os diários.
                dias = pd.date_range(mes.start_time, mes.end_time.normalize())
            else:
                dias = pd.date_range(mes.start_time, hoje - pd.Timedelta(days=1))
            for d in dias:
                z = _baixar(f"{BINANCE}/daily/klines/{par}/1d/{par}-1d-{d:%Y-%m-%d}.zip")
                if z:
                    novas += _ler_klines(z)
        if novas:
            n = pd.DataFrame(novas, columns=["data", "open", "high", "low", "close"]).set_index("data")
            df = n if df is None else pd.concat([df, n])
            df = df[~df.index.duplicated(keep="last")].sort_index()
            df = df[df.index < hoje]  # só candles já fechados
            PASTA.mkdir(exist_ok=True)
            df.to_csv(arq, index_label="data")
    if df is None or df.empty:
        raise RuntimeError(f"Sem dados de {par}. Rode sem --offline para baixar.")
    return df


def serie_bcb(serie: int, nome: str, desde: str = "2017-01-01", atualizar: bool = True) -> pd.Series:
    """Série diária do Banco Central, em cache."""
    arq = PASTA / f"{nome}.csv"
    s = pd.read_csv(arq, parse_dates=["data"], index_col="data")["valor"] if arq.exists() else None
    if atualizar:
        ini = (s.index.max() + pd.Timedelta(days=1)) if s is not None and len(s) else pd.Timestamp(desde)
        fim_total = _hoje()
        novos = {}
        while ini <= fim_total:  # a API limita o tamanho do período por consulta
            fim = min(ini + pd.DateOffset(years=5) - pd.Timedelta(days=1), fim_total)
            bruto = _baixar(BCB.format(serie=serie, ini=f"{ini:%d/%m/%Y}", fim=f"{fim:%d/%m/%Y}"))
            for item in json.loads(bruto or b"[]"):
                novos[pd.to_datetime(item["data"], dayfirst=True)] = float(item["valor"])
            ini = fim + pd.Timedelta(days=1)
        if novos:
            n = pd.Series(novos, name="valor")
            s = n if s is None else pd.concat([s, n])
            s = s[~s.index.duplicated(keep="last")].sort_index()
            PASTA.mkdir(exist_ok=True)
            s.to_csv(arq, index_label="data")
    if s is None or s.empty:
        raise RuntimeError(f"Sem dados de {nome}. Rode sem --offline para baixar.")
    return s


def cdi_diario(atualizar: bool = True) -> pd.Series:
    """CDI como fração por dia útil (ex.: 0,0005). Fins de semana e feriados não aparecem."""
    return serie_bcb(SERIE_CDI, "cdi", atualizar=atualizar) / 100


def precos_em_reais(moedas=MOEDAS, atualizar: bool = True) -> dict[str, pd.DataFrame]:
    """Abertura e fechamento diários em R$ (preço em USDT × dólar do dia)."""
    dolar = serie_bcb(SERIE_DOLAR, "dolar", atualizar=atualizar)
    saida = {}
    for m in moedas:
        c = candles_usdt(m, atualizar=atualizar)
        fx = dolar.reindex(dolar.index.union(c.index)).ffill().reindex(c.index)
        df = pd.DataFrame({"open": c["open"] * fx, "close": c["close"] * fx}).dropna()
        saida[m] = df
    return saida
