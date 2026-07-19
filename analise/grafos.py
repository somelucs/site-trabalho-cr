# -*- coding: utf-8 -*-
"""
Construção e leitura dos grafos com networkx.

Modelo:
  nó     = célula da grade (trecho da cidade), rótulo "porto·S<id>"
  aresta = um táxi saiu da célula A e entrou na célula B (dígrafo de progressão)
  pesos  = volume (nº de passagens) e tempo_medio_s (permanência média no
           trecho de origem antes de cruzar) — grafo ponderado no tempo.

A rota mais rápida (rota_dijkstra) é o algoritmo de Dijkstra do networkx sobre
esse grafo ponderado.
"""

import pandas as pd
import networkx as nx

from config import *


def transicoes(df):
    """Extrai as transições célula→célula de cada viagem.

    Vetorizado com shift/cumsum (sem laço por veículo). Devolve um DataFrame
    com Location, no_a, no_b, tempo_s e bucket.
    """
    extras = [c for c in ("CALL_TYPE",) if c in df.columns]
    cols = ["Location", "Vehicle_ID", "Global_Time", "dt", "no", "bucket"] + extras
    d = df[cols].sort_values(
        ["Location", "Vehicle_ID", "Global_Time"]).reset_index(drop=True)

    # "Série" = pontos contíguos do mesmo veículo no mesmo sítio; um salto
    # temporal grande quebra a série (rede de segurança contra buracos de GPS).
    mesma_serie = (d["Location"].eq(d["Location"].shift())
                   & d["Vehicle_ID"].eq(d["Vehicle_ID"].shift()))
    gap_s = d["Global_Time"].diff() / 1000.0
    nova_serie = (~mesma_serie) | (gap_s > GAP_MAX_SERIE_S)
    d["serie_id"] = nova_serie.cumsum()

    # "Bloco" = pontos consecutivos numa mesma célula; a transição liga um bloco
    # ao bloco seguinte da mesma série.
    novo_bloco = d["no"].ne(d["no"].shift()) | nova_serie
    d["bloco_id"] = novo_bloco.cumsum()

    agg = {
        "Location": ("Location", "first"),
        "serie_id": ("serie_id", "first"),
        "no": ("no", "first"),
        "t_ini": ("dt", "min"),
        "t_fim": ("dt", "max"),
        "bucket": ("bucket", "first"),
    }
    for c in extras:
        agg[c] = (c, "first")
    blocos = d.groupby("bloco_id").agg(**agg)

    prox_no = blocos["no"].shift(-1)
    prox_serie = blocos["serie_id"].shift(-1)
    m = prox_serie.eq(blocos["serie_id"]) & prox_no.ne(blocos["no"])

    trans = pd.DataFrame({
        "Location": blocos.loc[m, "Location"],
        "no_a": blocos.loc[m, "no"],
        "no_b": prox_no[m],
        # permanência no trecho de origem + 0,1 s (intervalo de um frame)
        "tempo_s": (blocos.loc[m, "t_fim"]
                    - blocos.loc[m, "t_ini"]).dt.total_seconds() + 0.1,
        "bucket": blocos.loc[m, "bucket"],
    })
    for c in extras:
        trans[c] = blocos.loc[m, c]
    return trans.reset_index(drop=True)


def _digrafo(arestas):
    """Monta um nx.DiGraph a partir de linhas (no_a, no_b, volume, tempo)."""
    G = nx.DiGraph()
    for r in arestas.itertuples(index=False):
        G.add_edge(r.no_a, r.no_b,
                   volume=int(r.volume),
                   tempo_medio_s=float(r.tempo_medio_s))
    return G


def construir_grafos(trans):
    """Devolve (grafos_loc, grafos_bucket):

    grafos_loc[loc]            : dígrafo da janela completa do sítio;
    grafos_bucket[(loc, iso)]  : dígrafo só com as transições daquele bucket
                                 (a "fatia temporal" do grafo).
    """
    grafos_loc = {}
    base = (trans.groupby(["Location", "no_a", "no_b"])
                 .agg(volume=("tempo_s", "size"),
                      tempo_medio_s=("tempo_s", "mean"))
                 .reset_index())
    for loc, sub in base.groupby("Location"):
        grafos_loc[loc] = _digrafo(sub)

    grafos_bucket = {}
    por_bucket = (trans.groupby(["Location", "bucket", "no_a", "no_b"])
                       .agg(volume=("tempo_s", "size"),
                            tempo_medio_s=("tempo_s", "mean"))
                       .reset_index())
    for (loc, bk), sub in por_bucket.groupby(["Location", "bucket"]):
        grafos_bucket[(loc, bk.isoformat())] = _digrafo(sub)

    return grafos_loc, grafos_bucket


def rota_dijkstra(grafos_loc, grafos_bucket, origem, destino, bucket_iso):
    """Rota de menor tempo entre dois trechos, no bucket escolhido.

    O peso é tempo_medio_s (Dijkstra sobre a fatia temporal do grafo).
    bucket_iso="TUDO" usa o grafo da janela completa.
    """
    loc_o = origem.split("·")[0]
    loc_d = destino.split("·")[0]
    if loc_o != loc_d:
        return {"ok": False,
                "msg": "Origem e destino precisam estar no mesmo sítio "
                       "(o grafo não conecta locais diferentes)."}

    if bucket_iso == "TUDO":
        G = grafos_loc.get(loc_o)
        rotulo = "janela completa"
    else:
        G = grafos_bucket.get((loc_o, bucket_iso))
        rotulo = bucket_iso
    if G is None:
        return {"ok": False,
                "msg": f"Não há transições observadas em '{loc_o}' "
                       f"nesse intervalo ({rotulo})."}

    try:
        caminho = nx.shortest_path(G, origem, destino, weight="tempo_medio_s")
        segundos = nx.shortest_path_length(G, origem, destino,
                                           weight="tempo_medio_s")
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return {"ok": False,
                "msg": "Sem caminho observado entre esses trechos nesse "
                       "intervalo — nenhuma sequência de veículos cobriu "
                       "essa ligação no dado."}

    # Abre a rota trecho a trecho: tempo e volume de cada aresta percorrida.
    # Alimenta os tooltips do mapa e a identificação do gargalo (aresta mais
    # lenta). É o mesmo peso que o Dijkstra minimizou, agora aberto por hop.
    arestas = []
    for a, b in zip(caminho[:-1], caminho[1:]):
        d = G.get_edge_data(a, b) or {}
        arestas.append({
            "no_a": a, "no_b": b,
            "tempo_s": round(float(d.get("tempo_medio_s", 0.0)), 1),
            "volume": int(d.get("volume", 0)),
        })
    gargalo = max(arestas, key=lambda e: e["tempo_s"]) if arestas else None

    return {"ok": True, "caminho": caminho,
            "segundos": round(float(segundos), 1),
            "minutos": round(float(segundos) / 60.0, 2),
            "hops": len(caminho) - 1,
            "arestas": arestas,
            "gargalo": gargalo,
            "rotulo": rotulo}


__all__ = ["transicoes", "construir_grafos", "rota_dijkstra"]
