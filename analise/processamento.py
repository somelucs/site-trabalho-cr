# -*- coding: utf-8 -*-
"""
Pipeline de ponta a ponta: carga do CSV → grafos → mapa.

Reúne os módulos de análise e devolve o dicionário de contexto (``ctx``) que o
app Flask serve. Roda uma vez, na inicialização.
"""

import pandas as pd

from config import *
from analise.dados import carregar_dados
from analise.grafos import transicoes, construir_grafos
from analise.mapa import coordenadas_e_geometria, construir_mapa


def processar(caminho_csv, *, bucket_min=BUCKET_MIN,
              celula_graus=TAMANHO_CELULA_GRAUS,
              nome_dataset=NOME_DATASET, fonte_dataset=FONTE_DATASET,
              log=lambda *_a, **_k: None):
    """Roda o pipeline e devolve o contexto do painel (df, resumo, grafos, mapa
    e opções de rota). ``log`` é um callback opcional (ex.: ``print``)."""
    log(f"[1/4] Lendo o dataset inteiro ({caminho_csv})…")
    df, resumo = carregar_dados(caminho_csv, bucket_min=bucket_min,
                                celula_graus=celula_graus)
    g = resumo["global"]
    log(f"      {g['linhas_validas']} pontos · {g['viagens']} viagens · "
        f"{g['taxis']} táxis · {g['celulas']} células")

    log("[2/4] Extraindo transições e montando os grafos (networkx)…")
    trans = transicoes(df)
    grafos_loc, grafos_bucket = construir_grafos(trans)
    log(f"      {len(trans)} transições · "
        f"{sum(gr.number_of_edges() for gr in grafos_loc.values())} arestas")

    log("[3/4] Reconstruindo posições dos nós e traçado das arestas…")
    coords_no, geom_arestas = coordenadas_e_geometria(df)

    log("[4/4] Renderizando o mapa geográfico (folium)…")
    html_mapa = construir_mapa(df, trans, coords_no, geom_arestas)

    buckets_ordenados = sorted(pd.Timestamp(b) for b in df["bucket"].unique())
    return {
        "nome_dataset": nome_dataset,
        "fonte_dataset": fonte_dataset,
        "caminho_csv": caminho_csv,
        "bucket_min": bucket_min,
        "celula_graus": celula_graus,
        "resumo": resumo,
        "df": df,
        "trans": trans,
        "coords_no": coords_no,
        "geom_arestas": geom_arestas,
        "grafos_loc": grafos_loc,
        "grafos_bucket": grafos_bucket,
        "html_mapa": html_mapa,
        # Mapa de arestas retas: renderizado sob demanda (ver a rota /mapa).
        "html_mapa_reto": None,
        "nos": sorted(df["no"].unique(),
                      key=lambda n: (n.split("·S")[0], int(n.split("·S")[1]))),
        "buckets": [(ts.isoformat(), ts.strftime("%H:%M"))
                    for ts in buckets_ordenados],
    }


__all__ = ["processar"]
