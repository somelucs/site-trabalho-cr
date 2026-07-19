# -*- coding: utf-8 -*-
"""
config.py — Constantes do projeto (sem lógica, apenas parâmetros).

Todo ajuste fino (tamanho da célula da grade, faixa horária, caixa geográfica
do Porto, cores) mora aqui, para o restante do código não ter números mágicos.
Dataset: ECML/PKDD 2015 — trajetórias GPS de táxis da cidade do Porto.
"""

# ---------------------------------------------------------------------------
# Identidade e caminho do dataset
# ---------------------------------------------------------------------------
NOME_DATASET = "Táxis do Porto"
FONTE_DATASET = ("ECML/PKDD 2015 Taxi Trajectory (Porto, Portugal) — "
                 "trajetórias GPS de táxis reamostradas em células de uma "
                 "grade urbana e em faixas horárias do dia.")

# Caminho do CSV. Só o nome, se estiver nesta pasta; ou um caminho relativo/
# absoluto. Um caminho passado na linha de comando tem prioridade sobre este.
CAMINHO_DATASET = "pkdd.csv"

# ---------------------------------------------------------------------------
# Discretização espacial — a grade que vira os nós do grafo
# ---------------------------------------------------------------------------
# Cada célula visitada por algum táxi vira um NÓ; uma aresta liga duas células
# quando um táxi passou de uma para a outra. Lado da célula em graus:
# ~0,006° ≈ 667 m em latitude. Menor = grade mais fina (mais nós, mapa pesado).
TAMANHO_CELULA_GRAUS = 0.006

# Caixa geográfica do Porto (lat/lon mín/máx). Pontos fora dela são descartados
# como ruído de GPS. Se faltar/sobrar região no mapa, ajuste estes limites.
PORTO_LAT_MIN = 41.04
PORTO_LAT_MAX = 41.25
PORTO_LON_MIN = -8.75
PORTO_LON_MAX = -8.45

# ---------------------------------------------------------------------------
# Discretização temporal
# ---------------------------------------------------------------------------
# O PKDD cobre ~1 ano; colapsamos tudo na HORA DO DIA (cada bucket agrega a
# mesma faixa horária de todos os dias). Largura da faixa em minutos
# (60 => 24 buckets; 30 => 48 buckets).
BUCKET_MIN = 60

# Intervalo de amostragem do GPS no PKDD: 15 s entre pontos da POLYLINE.
INTERVALO_AMOSTRAGEM_S = 15

# Acima desta velocidade (km/h) o ponto é tratado como ruído de GPS e sua
# velocidade vira NaN (o ponto continua no mapa/grafo).
VEL_MAX_KMH = 180.0

# Salto temporal máximo entre pontos da mesma viagem (s): acima disso, tratamos
# como outra passagem — rede de segurança contra buracos grandes de GPS.
GAP_MAX_SERIE_S = 90.0

# Faixa de anos válida do PKDD (07/2013–06/2014); linhas fora são descartadas.
ANO_MIN = 2013
ANO_MAX = 2014

# Máximo de arestas desenhadas em CADA camada do mapa folium (as de maior
# volume). A grade gera milhares de ligações; desenhar todas deixaria o HTML
# pesado e o mapa ilegível.
MAX_ARESTAS_MAPA = 600

# ---------------------------------------------------------------------------
# Tema visual (azul escuro + ciano neon) — usado pelo mapa folium
# ---------------------------------------------------------------------------
CORES = {
    "fundo": "#070c18",
    "painel": "#0e1830",
    "borda": "#1d3a63",
    "texto": "#dbe7ff",
    "suave": "#8fb3e6",
    "neon": "#00e5ff",
    "neon2": "#4da3ff",
    "grade": "#16294a",
    # Escala semafórica (lento -> rápido) usada no mapa:
    "vel_lenta": "#ff3860",
    "vel_media": "#ffdd57",
    "vel_rapida": "#00e5ff",
}

__all__ = [
    "CAMINHO_DATASET", "NOME_DATASET", "FONTE_DATASET",
    "TAMANHO_CELULA_GRAUS",
    "PORTO_LAT_MIN", "PORTO_LAT_MAX", "PORTO_LON_MIN", "PORTO_LON_MAX",
    "BUCKET_MIN", "INTERVALO_AMOSTRAGEM_S", "VEL_MAX_KMH",
    "ANO_MIN", "ANO_MAX", "GAP_MAX_SERIE_S", "MAX_ARESTAS_MAPA",
    "CORES",
]
