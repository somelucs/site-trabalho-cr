# -*- coding: utf-8 -*-
"""
Carga e preparação do dataset ECML/PKDD 2015 (táxis do Porto).

Cada linha do CSV é uma VIAGEM, com a trajetória GPS embutida na coluna
POLYLINE (lista de pares [lon, lat] amostrados a cada 15 s). O dataset é lido
por inteiro: "explodimos" cada viagem em uma linha por ponto de GPS e derivamos
as colunas que a análise usa — instante, célula da grade (nó do grafo), faixa
horária e velocidade estimada.
"""

import json
import math

import pandas as pd
import numpy as np

from config import *

# Colunas exigidas; sem elas a análise não se sustenta.
COLUNAS_NECESSARIAS = ["TRIP_ID", "TAXI_ID", "TIMESTAMP", "POLYLINE"]

# Metros por grau (aproximação local, boa para os passos de ~100 m do GPS).
_M_POR_GRAU_LAT = 110540.0
_M_POR_GRAU_LON = 111320.0  # ajustado por cos(lat) em cada segmento

# Dia de referência onde os buckets de "hora do dia" são ancorados.
_DIA_CANONICO = pd.Timestamp("2013-07-01")


def _explodir_viagens(dfv):
    """Converte o DataFrame de VIAGENS (uma POLYLINE por linha) num DataFrame de
    PONTOS (uma posição de GPS por linha), estimando a velocidade de cada ponto
    pelo deslocamento até o ponto anterior."""
    intervalo = INTERVALO_AMOSTRAGEM_S
    trip_id, taxi_id, call = [], [], []
    t_epoch, lon_l, lat_l, vel_l = [], [], [], []

    for r in dfv.itertuples(index=False):
        if getattr(r, "MISSING_DATA", "False") == "True":
            continue
        try:
            pts = json.loads(r.POLYLINE) if r.POLYLINE else []
        except (ValueError, TypeError):
            continue
        if not pts:
            continue

        lons = np.array([p[0] for p in pts], dtype=float)
        lats = np.array([p[1] for p in pts], dtype=float)
        k = len(pts)
        t0 = int(r.TIMESTAMP)

        # Velocidade por segmento (aprox. equirretangular local).
        vel = np.full(k, np.nan)
        if k >= 2:
            dlon = np.diff(lons)
            dlat = np.diff(lats)
            mlat = np.radians((lats[:-1] + lats[1:]) / 2.0)
            dx = dlon * np.cos(mlat) * _M_POR_GRAU_LON
            dy = dlat * _M_POR_GRAU_LAT
            seg = np.sqrt(dx * dx + dy * dy)      # metros
            spd = seg / intervalo * 3.6           # km/h
            spd[spd > VEL_MAX_KMH] = np.nan       # salto de GPS -> descarta
            vel[1:] = spd
            vel[0] = spd[0]

        tid, tx = str(r.TRIP_ID), str(r.TAXI_ID)
        ct = getattr(r, "CALL_TYPE", "") or ""
        for i in range(k):
            trip_id.append(tid)
            taxi_id.append(tx)
            call.append(ct)
            t_epoch.append(t0 + intervalo * i)
            lon_l.append(lons[i])
            lat_l.append(lats[i])
            vel_l.append(vel[i])

    return pd.DataFrame({
        "Vehicle_ID": trip_id,          # o "veículo" do modelo = a viagem
        "TAXI_ID": taxi_id,
        "CALL_TYPE": call,
        "Global_Time": np.array(t_epoch, dtype="int64") * 1000,  # epoch em ms
        "lon": lon_l,
        "lat": lat_l,
        "vel_kmh": vel_l,
    })


def carregar_dados(caminho_csv, bucket_min=BUCKET_MIN,
                   celula_graus=TAMANHO_CELULA_GRAUS):
    """Lê o CSV inteiro do PKDD e devolve (df de pontos, resumo).

    ``celula_graus`` é o lado da célula da grade que define os nós do grafo;
    ``bucket_min`` é a largura da faixa horária, em minutos.
    """
    dfv = pd.read_csv(caminho_csv, dtype=str)   # dtype=str preserva o TRIP_ID
    total_arquivo = len(dfv)

    faltando = [c for c in COLUNAS_NECESSARIAS if c not in dfv.columns]
    if faltando:
        raise SystemExit("CSV incompatível com o PKDD: faltam as colunas "
                         + ", ".join(faltando))

    df = _explodir_viagens(dfv)
    if df.empty:
        raise SystemExit("Nenhum ponto de GPS válido — confira se o CSV é o "
                         "PKDD (colunas TRIP_ID, TIMESTAMP, POLYLINE).")

    # A cidade inteira é um único sítio: o grafo é a rede viária do Porto.
    df["Location"] = "porto"

    # Instante real do ponto (epoch ms) e filtro de sanidade do ano.
    df["dt"] = pd.to_datetime(df["Global_Time"], unit="ms", errors="coerce")
    mask_ano = df["dt"].dt.year.between(ANO_MIN, ANO_MAX)
    descartadas_timestamp = int((~mask_ano).sum())
    df = df[mask_ano].copy()

    # Descarta pontos fora da caixa do Porto (outliers de GPS).
    dentro = (df["lat"].between(PORTO_LAT_MIN, PORTO_LAT_MAX)
              & df["lon"].between(PORTO_LON_MIN, PORTO_LON_MAX))
    descartadas_bbox = int((~dentro).sum())
    df = df[dentro].dropna(subset=["lat", "lon", "dt"]).copy()

    # Tempo agregado na HORA DO DIA: colapsa o ano inteiro no ciclo de 24 h,
    # ancorando cada faixa horária num dia de referência.
    seg_no_dia = (df["dt"].dt.hour * 3600 + df["dt"].dt.minute * 60
                  + df["dt"].dt.second)
    largura = bucket_min * 60
    df["bucket"] = _DIA_CANONICO + pd.to_timedelta(
        (seg_no_dia // largura) * largura, unit="s")

    # Espaço: célula da grade = nó do grafo (secao = id da célula).
    ncols = max(int(math.ceil((PORTO_LON_MAX - PORTO_LON_MIN) / celula_graus)), 1)
    col = ((df["lon"] - PORTO_LON_MIN) / celula_graus).astype(int)
    row = ((df["lat"] - PORTO_LAT_MIN) / celula_graus).astype(int)
    df["secao"] = (row * ncols + col).astype(int)
    df["no"] = df["Location"] + "·S" + df["secao"].astype(str)

    resumo = _montar_resumo(df, total_arquivo,
                            descartadas_timestamp + descartadas_bbox)
    return df, resumo


def _montar_resumo(df, total_arquivo, descartadas):
    """Números de qualidade dos dados exibidos no painel. A tabela é quebrada
    por CANAL DE CHAMADA (A = central de despacho, B = praça, C = rua)."""
    rotulos_canal = {"A": "A · central de despacho",
                     "B": "B · praça de táxi",
                     "C": "C · pedido na rua"}
    total_viagens = int(df["Vehicle_ID"].nunique())
    por_canal = []
    for canal, sub in df.groupby("CALL_TYPE"):
        viagens = int(sub["Vehicle_ID"].nunique())
        por_canal.append({
            "canal": rotulos_canal.get(canal, canal or "—"),
            "pontos": int(len(sub)),
            "viagens": viagens,
            "taxis": int(sub["TAXI_ID"].nunique()),
            "vel_media_kmh": round(float(sub["vel_kmh"].mean()), 1),
            "share_pct": round(100.0 * viagens / max(total_viagens, 1), 1),
        })
    por_canal.sort(key=lambda r: -r["viagens"])

    return {
        "global": {
            "total_arquivo": int(total_arquivo),         # viagens no arquivo
            "linhas_validas": int(len(df)),              # pontos GPS válidos
            "descartadas_timestamp": int(descartadas),   # fora do Porto / ano
            "viagens": total_viagens,
            "taxis": int(df["TAXI_ID"].nunique()),
            "celulas": int(df["no"].nunique()),
            "periodo_inicio": df["dt"].min().strftime("%d/%m/%Y"),
            "periodo_fim": df["dt"].max().strftime("%d/%m/%Y"),
        },
        "por_local": por_canal,
    }


__all__ = ["carregar_dados", "COLUNAS_NECESSARIAS"]
