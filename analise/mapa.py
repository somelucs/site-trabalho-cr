# -*- coding: utf-8 -*-
"""
Mapa geográfico do grafo sobre as ruas reais (folium/Leaflet).

Cada aresta do dígrafo vira uma polilinha entre dois trechos:
  * COR       = velocidade média no trecho de origem (lento→vermelho, rápido→ciano);
  * ESPESSURA = volume de passagens na aresta;
  * CAMADAS   = janela completa, uma por faixa horária e o fluxo de despacho.

Os nós são posicionados no medoid da célula (um ponto de GPS real, sobre a rua)
e as arestas seguem o traçado observado entre as células (suavizado por Chaikin),
em vez de retas — ver coordenadas_e_geometria.
"""

import math

import numpy as np
import pandas as pd
import folium
from branca.colormap import LinearColormap

from config import *

# cos da latitude do Porto (~41°N): corrige as medidas em graus para o eixo
# leste-oeste não ficar enviesado ao escolher medoids/curvas.
_COS_LAT_PORTO = math.cos(math.radians((PORTO_LAT_MIN + PORTO_LAT_MAX) / 2.0))


def _polilinha(pts, cor, peso, tooltip=None, opacidade=0.9):
    """PolyLine folium a partir de uma lista de pontos [[lat, lon], ...]."""
    return folium.PolyLine(pts, color=cor, weight=peso, opacity=opacidade,
                           tooltip=tooltip)


def _haversine_km(a, b):
    """Distância em km entre dois pontos [lat, lon] (fórmula de Haversine)."""
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = (math.sin(dlat / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2)
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def distancia_rota_km(coords_no, caminho):
    """Comprimento aproximado da rota: soma das distâncias de Haversine entre os
    nós consecutivos (nós sem coordenada conhecida são pulados)."""
    pts = [coords_no[n] for n in caminho if n in coords_no]
    return round(sum(_haversine_km(pts[i], pts[i + 1])
                     for i in range(len(pts) - 1)), 3)


# ---------------------------------------------------------------------------
# Posição dos nós (medoid) e geometria curva das arestas (traçado das ruas)
# ---------------------------------------------------------------------------

def _medoids(com):
    """Coordenada de cada nó = ponto de GPS real mais próximo da mediana da
    célula. Usar um ponto que existe nos dados garante que o nó cai sobre a rua,
    não num centro geométrico que poderia ficar num quarteirão. Devolve dict
    ``no -> [lat, lon]``."""
    lat = com["lat"].to_numpy(dtype=float)
    lon = com["lon"].to_numpy(dtype=float)
    med_lat = com.groupby("no")["lat"].transform("median").to_numpy(dtype=float)
    med_lon = com.groupby("no")["lon"].transform("median").to_numpy(dtype=float)
    dx = (lon - med_lon) * _COS_LAT_PORTO
    dy = lat - med_lat
    d2 = pd.Series(dx * dx + dy * dy, index=com.index)
    idx = d2.groupby(com["no"]).idxmin()
    sel = com.loc[idx.to_numpy(), ["no", "lat", "lon"]]
    return {r.no: [float(r.lat), float(r.lon)]
            for r in sel.itertuples(index=False)}


def _dedup(pts, eps=1e-6):
    """Remove pontos consecutivos quase coincidentes (evita segmentos de
    comprimento zero na suavização). eps ~ 0,1 m em graus."""
    saida = [pts[0]]
    for p in pts[1:]:
        q = saida[-1]
        if abs(p[0] - q[0]) > eps or abs(p[1] - q[1]) > eps:
            saida.append(p)
    return saida


def _chaikin(pts, iteracoes=1):
    """Suavização de Chaikin (corner-cutting) de uma polilinha aberta: cada
    canto interno vira dois pontos (¼ e ¾ do segmento), arredondando a curva; as
    pontas são preservadas para a aresta continuar ancorada nos nós."""
    for _ in range(iteracoes):
        if len(pts) < 3:
            break
        novo = [pts[0]]
        for i in range(len(pts) - 1):
            p, q = pts[i], pts[i + 1]
            novo.append([0.75 * p[0] + 0.25 * q[0],
                         0.75 * p[1] + 0.25 * q[1]])
            novo.append([0.25 * p[0] + 0.75 * q[0],
                         0.25 * p[1] + 0.75 * q[1]])
        novo.append(pts[-1])
        pts = novo
    return pts


def _arco_suave(ca, cb, curvatura=0.14):
    """Curva de reserva quando não há geometria observada: uma Bézier quadrática
    que arqueia levemente a reta ca→cb (ponto de controle deslocado
    perpendicularmente à corda)."""
    ax, ay = ca
    bx, by = cb
    mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
    dx, dy = bx - ax, by - ay
    cx, cy = mx - dy * curvatura, my + dx * curvatura
    pts = []
    for i in range(9):
        t = i / 8.0
        u = 1.0 - t
        pts.append([u * u * ax + 2 * u * t * cx + t * t * bx,
                    u * u * ay + 2 * u * t * cy + t * t * by])
    return pts


def _geometrias(com, coords_no):
    """Geometria curva de cada aresta a partir dos cruzamentos observados.

    Um cruzamento é o par de pontos consecutivos de um mesmo táxi em que a célula
    muda (saiu de A, entrou em B). Para cada aresta tomamos a mediana dos pontos
    de saída e a dos de entrada e montamos a polilinha
    ``[nó_A, saída, entrada, nó_B]``, suavizada por Chaikin. Devolve dict
    ``(no_a, no_b) -> [[lat, lon], ...]``.
    """
    d = com.sort_values(["Vehicle_ID", "Global_Time"])
    if len(d) < 2:
        return {}
    veh = d["Vehicle_ID"].to_numpy()
    no = d["no"].to_numpy()
    lat = d["lat"].to_numpy(dtype=float)
    lon = d["lon"].to_numpy(dtype=float)
    gt = d["Global_Time"].to_numpy(dtype="int64")

    mesmo_veiculo = veh[1:] == veh[:-1]
    troca_celula = no[1:] != no[:-1]
    # Mesma rede de segurança do grafo: um salto temporal grande não conta como
    # cruzamento contíguo entre células.
    gap_ok = (gt[1:] - gt[:-1]) <= int(GAP_MAX_SERIE_S * 1000)
    cruz = np.nonzero(mesmo_veiculo & troca_celula & gap_ok)[0]
    if len(cruz) == 0:
        return {}

    cdf = pd.DataFrame({
        "no_a": no[cruz], "no_b": no[cruz + 1],
        "sai_lat": lat[cruz], "sai_lon": lon[cruz],
        "ent_lat": lat[cruz + 1], "ent_lon": lon[cruz + 1],
    })
    med = cdf.groupby(["no_a", "no_b"]).median()

    geom = {}
    for (a, b), r in med.iterrows():
        ca = coords_no.get(a)
        cb = coords_no.get(b)
        if ca is None or cb is None:
            continue
        bruto = _dedup([ca,
                        [float(r.sai_lat), float(r.sai_lon)],
                        [float(r.ent_lat), float(r.ent_lon)],
                        cb])
        if len(bruto) < 2:
            continue
        geom[(a, b)] = _chaikin(bruto, iteracoes=1)
    return geom


def coordenadas_e_geometria(df):
    """Devolve ``(coords_no, geom_arestas)`` prontos para o mapa:

      * ``coords_no``   : dict ``no -> [lat, lon]`` no medoid da célula;
      * ``geom_arestas``: dict ``(no_a, no_b) -> [[lat, lon], ...]`` com a
                          polilinha suave que segue o traçado real da via.

    Calculado uma vez e reaproveitado pelo mapa geral e pelo mapa de rota.
    """
    com = df.dropna(subset=["lat", "lon"])
    if com.empty:
        return {}, {}
    coords_no = _medoids(com)
    geom_arestas = _geometrias(com, coords_no) if coords_no else {}
    return coords_no, geom_arestas


def _pontos_aresta(a, b, coords_no, geom_arestas, reto=False):
    """Pontos a desenhar para a aresta a→b: geometria curva observada (ou um arco
    de reserva) por padrão, ou a linha reta entre os nós quando ``reto=True``.
    ``None`` se faltar coordenada de algum nó."""
    ca = coords_no.get(a)
    cb = coords_no.get(b)
    if reto:
        if ca is None or cb is None:
            return None
        return [ca, cb]
    if geom_arestas:
        pts = geom_arestas.get((a, b))
        if pts:
            return pts
    if ca is None or cb is None:
        return None
    return _arco_suave(ca, cb)


def _desenhar_aresta(fg, a, b, coords_no, geom_arestas, cor, peso, tooltip,
                     reto=False):
    pts = _pontos_aresta(a, b, coords_no, geom_arestas, reto=reto)
    if pts is None:
        return
    _polilinha(pts, cor, peso, tooltip).add_to(fg)


def construir_mapa(df, trans, coords_no=None, geom_arestas=None, reto=False):
    """Devolve o HTML (string) do mapa folium pronto para servir.

    ``coords_no`` e ``geom_arestas`` são pré-computados por
    coordenadas_e_geometria; se não vierem, são calculados do próprio ``df``.
    ``reto=True`` desenha todas as arestas como retas (visão topológica do grafo).
    """
    com_coord = df.dropna(subset=["lat", "lon"])
    if com_coord.empty:
        return ("<html><body style='background:#070c18;color:#dbe7ff;"
                "font-family:sans-serif;padding:2rem'>"
                "<h2>Mapa indisponível</h2><p>Nenhum ponto dentro da caixa "
                "do Porto — confira os limites PORTO_LAT/LON_* em "
                "config.py.</p></body></html>")

    if coords_no is None or geom_arestas is None:
        coords_no, geom_arestas = coordenadas_e_geometria(df)

    stats_no = com_coord.groupby("no").agg(
        vel=("vel_kmh", "mean"), veic=("Vehicle_ID", "nunique"))
    vel_no_bucket = com_coord.groupby(["no", "bucket"])["vel_kmh"].mean()

    vmin = float(com_coord["vel_kmh"].quantile(0.05))
    vmax = float(com_coord["vel_kmh"].quantile(0.95))
    if vmax <= vmin:
        vmax = vmin + 1.0
    cmap = LinearColormap(
        [CORES["vel_lenta"], CORES["vel_media"], CORES["vel_rapida"]],
        vmin=vmin, vmax=vmax, caption="Velocidade média (km/h)")

    m = folium.Map(location=[float(com_coord["lat"].mean()),
                             float(com_coord["lon"].mean())],
                   zoom_start=15, tiles="cartodbdark_matter",
                   control_scale=True)
    m.fit_bounds([[float(com_coord["lat"].min()),
                   float(com_coord["lon"].min())],
                  [float(com_coord["lat"].max()),
                   float(com_coord["lon"].max())]])

    def _cor(no, bucket=None):
        v = None
        if bucket is not None:
            v = vel_no_bucket.get((no, bucket))
        if v is None or pd.isna(v):
            v = stats_no["vel"].get(no)
        if v is None or pd.isna(v):
            return CORES["neon2"]
        return cmap(float(v))

    # --- Camada agregada (janela completa) ---
    ar_total = (trans.groupby(["no_a", "no_b"])
                     .size().reset_index(name="vol"))
    vol_max = max(int(ar_total["vol"].max()), 1) if len(ar_total) else 1

    # Cada camada mostra só as MAX_ARESTAS_MAPA ligações de maior volume, para o
    # HTML não ficar pesado nem o mapa virar uma teia ilegível.
    omitidas = max(len(ar_total) - MAX_ARESTAS_MAPA, 0)
    if omitidas:
        print(f"[mapa] {len(ar_total)} arestas no agregado; desenhando as "
              f"{MAX_ARESTAS_MAPA} de maior volume por camada "
              f"({omitidas} omitidas — ajuste MAX_ARESTAS_MAPA em config.py).")
    ar_total = ar_total.nlargest(MAX_ARESTAS_MAPA, "vol")

    fg_total = folium.FeatureGroup(name="Agregado — dia inteiro", show=True)
    for r in ar_total.itertuples(index=False):
        if r.no_a not in coords_no or r.no_b not in coords_no:
            continue
        vel = stats_no["vel"].get(r.no_a, float("nan"))
        _desenhar_aresta(fg_total, r.no_a, r.no_b, coords_no, geom_arestas,
                         _cor(r.no_a), 1.5 + 4.0 * r.vol / vol_max,
                         f"{r.no_a} → {r.no_b} · {vel:.0f} km/h · "
                         f"{r.vol} passagens", reto=reto)
    for no, c in coords_no.items():
        if no not in stats_no.index:
            continue
        s = stats_no.loc[no]
        folium.CircleMarker(
            c, radius=3, color=CORES["neon"],
            fill=True, fill_opacity=0.9,
            tooltip=f"{no} · {s.vel:.0f} km/h · {int(s.veic)} viagens",
        ).add_to(fg_total)
    fg_total.add_to(m)

    # --- Uma camada por faixa horária (dinâmica temporal do mapa) ---
    ar_bucket = (trans.groupby(["bucket", "no_a", "no_b"])
                      .size().reset_index(name="vol"))
    for bk in sorted(ar_bucket["bucket"].unique()):
        sub = ar_bucket[ar_bucket["bucket"] == bk].nlargest(
            MAX_ARESTAS_MAPA, "vol")
        fg = folium.FeatureGroup(
            name="Faixa horária " + pd.Timestamp(bk).strftime("%H:%M"),
            show=False)
        for r in sub.itertuples(index=False):
            if r.no_a not in coords_no or r.no_b not in coords_no:
                continue
            _desenhar_aresta(fg, r.no_a, r.no_b, coords_no, geom_arestas,
                             _cor(r.no_a, bk), 1.5 + 4.0 * r.vol / vol_max,
                             f"{r.no_a} → {r.no_b} · {r.vol} passagens",
                             reto=reto)
        fg.add_to(m)

    # --- Camada do fluxo de despacho central (canal de chamada A) ---
    if "CALL_TYPE" in trans.columns:
        disp = trans[trans["CALL_TYPE"] == "A"]
        if len(disp):
            ar_disp = (disp.groupby(["no_a", "no_b"])
                           .size().reset_index(name="vol")
                           .nlargest(MAX_ARESTAS_MAPA, "vol"))
            fg = folium.FeatureGroup(
                name="Fluxo de despacho central (chamada A)", show=False)
            for r in ar_disp.itertuples(index=False):
                if r.no_a not in coords_no or r.no_b not in coords_no:
                    continue
                _desenhar_aresta(fg, r.no_a, r.no_b, coords_no, geom_arestas,
                                 CORES["vel_media"],
                                 1.5 + 4.0 * r.vol / vol_max,
                                 f"despacho central · {r.no_a} → {r.no_b} · "
                                 f"{r.vol} passagens", reto=reto)
            fg.add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)
    m.add_child(cmap)
    return m.get_root().render()


def _mapa_mensagem(texto):
    """Página HTML mínima, no tema do painel, para quando não há rota a desenhar."""
    return ("<html><body style='margin:0;height:100%;display:flex;"
            "align-items:center;justify-content:center;background:#04070f;"
            "color:#8fb3e6;font-family:Segoe UI,system-ui,sans-serif;"
            "text-align:center;padding:2rem'>"
            f"<div><div style='font-size:2rem;margin-bottom:.4rem'>🛰️</div>"
            f"<p style='max-width:32ch;line-height:1.5'>{texto}</p></div>"
            "</body></html>")


def construir_mapa_rota(coords_no, resultado, origem, destino,
                        geom_arestas=None, reto=False):
    """Mapa contendo APENAS a rota mais rápida do Dijkstra.

    Cada trecho (hop) é uma polilinha que segue o traçado da via (ou uma reta,
    quando ``reto=True``), colorida pelo tempo de travessia (ciano rápido →
    vermelho lento); um halo neon corre por baixo e marcadores distinguem origem
    e destino.
    """
    if not resultado or not resultado.get("ok"):
        msg = (resultado or {}).get(
            "msg", "Escolha origem e destino e clique em “Calcular rota”.")
        return _mapa_mensagem(msg)

    caminho = resultado.get("caminho", [])
    arestas = resultado.get("arestas", [])
    pts = [(n, coords_no[n]) for n in caminho if n in coords_no]
    if len(pts) < 2:
        return _mapa_mensagem(
            "A rota foi calculada, mas não há coordenadas suficientes para "
            "desenhá-la no mapa.")

    lats = [p[1][0] for p in pts]
    lons = [p[1][1] for p in pts]
    m = folium.Map(location=[sum(lats) / len(lats), sum(lons) / len(lons)],
                   zoom_start=15, tiles="cartodbdark_matter",
                   control_scale=True)
    m.fit_bounds([[min(lats), min(lons)], [max(lats), max(lons)]],
                 padding=(40, 40))

    # Cor por tempo de travessia (invertida em relação à velocidade: mais tempo
    # => mais lento => vermelho).
    tempos = [e["tempo_s"] for e in arestas] or [0.0]
    tmin, tmax = min(tempos), max(tempos)
    if tmax <= tmin:
        tmax = tmin + 1.0
    cmap = LinearColormap(
        [CORES["vel_rapida"], CORES["vel_media"], CORES["vel_lenta"]],
        vmin=tmin, vmax=tmax, caption="Tempo de travessia por trecho (s)")

    coord_por_no = {n: c for n, c in pts}

    def _hop_pts(a, b):
        """Pontos do hop a→b: traçado curvo (ou reta quando ``reto=True``)."""
        ca = coord_por_no.get(a)
        cb = coord_por_no.get(b)
        if reto:
            if ca is None or cb is None:
                return None
            return [ca, cb]
        if geom_arestas:
            g = geom_arestas.get((a, b))
            if g:
                return g
        if ca is None or cb is None:
            return None
        return _arco_suave(ca, cb)

    # Geometria contínua da rota inteira (para o halo), concatenando os hops e
    # descartando o ponto de junção repetido entre trechos vizinhos.
    rota_pts = []
    for e in arestas:
        hp = _hop_pts(e["no_a"], e["no_b"])
        if not hp:
            continue
        if (rota_pts and abs(rota_pts[-1][0] - hp[0][0]) < 1e-9
                and abs(rota_pts[-1][1] - hp[0][1]) < 1e-9):
            hp = hp[1:]
        rota_pts.extend(hp)
    if not rota_pts:
        rota_pts = [c for _, c in pts]

    # Halo neon translúcido por baixo de toda a rota (destaque visual).
    folium.PolyLine(rota_pts, color=CORES["neon"], weight=13,
                    opacity=0.20).add_to(m)

    # Cada hop como polilinha própria, colorida pelo tempo, com tooltip.
    for i, e in enumerate(arestas, start=1):
        hp = _hop_pts(e["no_a"], e["no_b"])
        if not hp:
            continue
        folium.PolyLine(
            hp, color=cmap(e["tempo_s"]), weight=6, opacity=0.95,
            tooltip=(f"Trecho {i}/{len(arestas)} · {e['no_a']} → {e['no_b']}"
                     f" · {e['tempo_s']:.0f}s · {e['volume']} passagens"),
        ).add_to(m)

    # Nós intermediários (paradas) como pequenos círculos.
    for i, (no, c) in enumerate(pts):
        if i == 0 or i == len(pts) - 1:
            continue
        folium.CircleMarker(
            c, radius=3, color=CORES["neon"], weight=1, fill=True,
            fill_color=CORES["texto"], fill_opacity=0.9,
            tooltip=f"{no} · parada {i}").add_to(m)

    # Marcadores de origem e destino.
    folium.Marker(
        pts[0][1], tooltip=f"Origem · {pts[0][0]}",
        icon=folium.Icon(color="green", icon="play", prefix="fa")).add_to(m)
    folium.Marker(
        pts[-1][1], tooltip=f"Destino · {pts[-1][0]}",
        icon=folium.Icon(color="red", icon="flag-checkered",
                         prefix="fa")).add_to(m)

    m.add_child(cmap)
    return m.get_root().render()


__all__ = ["construir_mapa", "construir_mapa_rota", "distancia_rota_km",
           "coordenadas_e_geometria"]
