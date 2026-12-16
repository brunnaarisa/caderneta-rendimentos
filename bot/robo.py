"""Robô de tendência, em modo SIMULAÇÃO (dinheiro fictício).

Roda uma vez por dia, logo depois do fechamento diário da Binance (21h em Brasília):
1. busca os candles diários JÁ FECHADOS de BTC/BRL e ETH/BRL (dados públicos da Binance);
2. aplica a mesma regra da pesquisa (estrategia.py), sem mexer nos números;
3. simula a compra ou a venda ao preço do momento, com custo;
4. guarda o estado em bot/estado.json e cada dia em bot/registro.csv;
5. avisa pelo Telegram: cada operação, qualquer erro e um resumo toda segunda.

Lições do Radar aplicadas: roda num servidor (não no celular), avisa até quando
não acontece nada (resumo semanal, para você saber que ele está vivo) e avisa
quando dá erro, em vez de falhar em silêncio.

Uso:  python -m bot.robo
Variável: TELEGRAM_TOKEN (sem ela, só imprime as mensagens). O robô descobre sozinho
para quem mandar: é a pessoa que mandou a primeira mensagem para ele no Telegram.
"""
import csv
import datetime as dt
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

from .estrategia import RADAR, nivel_de_saida, quer_estar_comprado

API = "https://data-api.binance.vision/api/v3"
PARES = {"BTC": "BTCBRL", "ETH": "ETHBRL"}
CAPITAL_INICIAL = 1000.0   # reais fictícios, divididos igualmente entre as moedas
CUSTO = 0.0025             # mesmo custo da pesquisa, por compra e por venda
PASTA = Path(__file__).parent
ARQ_ESTADO = PASTA / "estado.json"
ARQ_REGISTRO = PASTA / "registro.csv"
BRASILIA = dt.timezone(dt.timedelta(hours=-3))


def _get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "robo-tendencia/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def candles_fechados(par: str, agora: dt.datetime) -> pd.Series:
    """Fechamentos diários de candles que já terminaram (o do dia em curso fica de fora)."""
    dados = _get_json(f"{API}/klines?symbol={par}&interval=1d&limit=1000")
    limite = agora.timestamp() * 1000
    linhas = [(pd.Timestamp(k[0], unit="ms"), float(k[4])) for k in dados if k[6] < limite]
    return pd.Series(dict(linhas)).sort_index()


def preco_atual(par: str) -> float:
    return float(_get_json(f"{API}/ticker/price?symbol={par}")["price"])


_chat = {"id": None}  # guardado em estado.json depois de descoberto


def descobrir_chat(token: str):
    """Conversa de quem mandou mensagem para o robô (a primeira que aparecer)."""
    r = _get_json(f"https://api.telegram.org/bot{token}/getUpdates")
    for u in r.get("result", []):
        chat = (u.get("message") or {}).get("chat") or {}
        if chat.get("type") == "private":
            return chat["id"]
    return None


def telegram(texto: str) -> bool:
    """Envia a mensagem. Devolve False se o Telegram ainda não foi configurado."""
    token = os.environ.get("TELEGRAM_TOKEN")
    print(texto, end="\n\n")
    if not token:
        return False
    if not _chat["id"]:
        _chat["id"] = os.environ.get("TELEGRAM_CHAT_ID") or descobrir_chat(token)
    chat = _chat["id"]
    if not chat:
        raise RuntimeError("Mande qualquer mensagem para o robô no Telegram, para ele saber para quem avisar.")
    dados = urllib.parse.urlencode({"chat_id": chat, "text": texto}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", dados, timeout=30).read()
    return True


def brl(v: float) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def pct(x: float) -> str:
    return f"{x * 100:+.1f}%".replace(".", ",")


def carregar_estado() -> dict | None:
    return json.loads(ARQ_ESTADO.read_text()) if ARQ_ESTADO.exists() else None


def salvar_estado(estado: dict) -> None:
    ARQ_ESTADO.write_text(json.dumps(estado, indent=2, ensure_ascii=False) + "\n")


def registrar(linha: dict) -> None:
    novo = not ARQ_REGISTRO.exists()
    with ARQ_REGISTRO.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(linha))
        if novo:
            w.writeheader()
        w.writerow(linha)


def situacao(moeda: str, m: dict, closes: pd.Series, preco: float) -> str:
    if m["qtd"]:
        return (f"{moeda}: comprado desde {m['data_entrada']} · {pct(preco / m['preco_entrada'] - 1)} · "
                f"sai se fechar abaixo de {brl(nivel_de_saida(closes, RADAR))}")
    entrada = float(closes.iloc[-RADAR.entrada:].max())
    espera = " (esperando a alta atual terminar)" if m["esperando_virada"] else ""
    return f"{moeda}: fora · entra se fechar acima de {brl(entrada)} ({pct(entrada / preco - 1)}){espera}"


def rodar(agora: dt.datetime | None = None, buscar_candles=candles_fechados,
          buscar_preco=preco_atual, avisar=telegram) -> dict:
    """Processa o dia. Salva o estado ANTES de avisar, para uma falha no Telegram não desfazer nada."""
    agora = agora or dt.datetime.now(dt.timezone.utc)
    avisos = []
    hoje = agora.astimezone(BRASILIA)
    estado = carregar_estado()
    primeira_vez = estado is None
    if estado and estado.get("telegram_chat"):
        _chat["id"] = estado["telegram_chat"]
    if primeira_vez:
        parte = CAPITAL_INICIAL / len(PARES)
        estado = {"inicio": f"{hoje:%Y-%m-%d}", "capital_inicial": CAPITAL_INICIAL, "moedas": {
            m: {"caixa": parte, "qtd": 0.0, "preco_entrada": None, "data_entrada": None,
                "esperando_virada": None, "ultimo_candle": None} for m in PARES}}

    linhas, total = [], 0.0
    for moeda, par in PARES.items():
        m = estado["moedas"][moeda]
        closes = buscar_candles(par, agora)
        preco = buscar_preco(par)
        dia = f"{closes.index[-1]:%Y-%m-%d}"
        quer = bool(quer_estar_comprado(closes, RADAR).iloc[-1])
        acao = "nada"
        if m["ultimo_candle"] != dia:  # cada candle é processado uma vez só
            if m["esperando_virada"] is None:
                # Começou no meio de uma alta? Espera a regra sair e entrar de novo (igual à pesquisa).
                m["esperando_virada"] = quer
            elif m["esperando_virada"]:
                m["esperando_virada"] = quer
            elif quer and not m["qtd"]:
                m["qtd"], m["caixa"] = m["caixa"] * (1 - CUSTO) / preco, 0.0
                m["preco_entrada"], m["data_entrada"] = preco, f"{hoje:%d/%m/%Y}"
                acao = "compra"
                avisos.append(f"🟢 COMPRA (simulada) de {moeda} a {brl(preco)}\n"
                       f"Sai se fechar abaixo de {brl(nivel_de_saida(closes, RADAR))}.")
            elif not quer and m["qtd"]:
                resultado = preco / m["preco_entrada"] * (1 - CUSTO) ** 2 - 1
                m["caixa"], m["qtd"] = m["qtd"] * preco * (1 - CUSTO), 0.0
                acao = "venda"
                avisos.append(f"🔴 VENDA (simulada) de {moeda} a {brl(preco)}\n"
                       f"Resultado da operação: {pct(resultado)} (comprou em {m['data_entrada']}).")
                m["preco_entrada"], m["data_entrada"] = None, None
            m["ultimo_candle"] = dia
            registrar({"data": f"{hoje:%Y-%m-%d}", "moeda": moeda, "candle": dia, "acao": acao,
                       "preco": round(preco, 2), "valor": round(m["caixa"] + m["qtd"] * preco, 2)})
        total += m["caixa"] + m["qtd"] * preco
        linhas.append(situacao(moeda, m, closes, preco))

    estado["ultima_execucao"] = agora.isoformat(timespec="seconds")
    if _chat["id"]:
        estado["telegram_chat"] = _chat["id"]
    estado["patrimonio"] = round(total, 2)
    salvar_estado(estado)

    resumo = (f"Patrimônio simulado: {brl(total)} ({pct(total / estado['capital_inicial'] - 1)} desde "
              f"{dt.date.fromisoformat(estado['inicio']):%d/%m/%Y})\n" + "\n".join(linhas))
    if not estado.get("boas_vindas_enviadas"):
        avisos.insert(0, "🤖 Robô de tendência ligado, em SIMULAÇÃO, com "
               f"{brl(CAPITAL_INICIAL)} fictícios. Vou avisar cada compra e venda, e mando um resumo "
               "toda segunda. Se um dia der erro, você também fica sabendo.\n\n" + resumo)
    elif hoje.weekday() == 0:
        avisos.append("📊 Resumo da semana\n" + resumo)
    entregues = [avisar(texto) is not False for texto in avisos]
    if (avisos and all(entregues) and not estado.get("boas_vindas_enviadas")) or (
            _chat["id"] and _chat["id"] != estado.get("telegram_chat")):
        estado["boas_vindas_enviadas"] = estado.get("boas_vindas_enviadas") or all(entregues)
        if _chat["id"]:
            estado["telegram_chat"] = _chat["id"]
        salvar_estado(estado)
    return estado


def main():
    try:
        rodar()
    except Exception as e:
        try:
            telegram(f"⚠️ O robô deu erro e não rodou hoje: {type(e).__name__}: {e}")
        finally:
            raise


if __name__ == "__main__":
    main()
