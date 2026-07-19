# -*- coding: utf-8 -*-
"""
app.py — Aplicação Flask (só rotas).

Todo o cálculo pesado já vem pronto no dicionário ``ctx`` (montado por
analise.processamento): dataframe, grafos e mapa renderizado. As rotas apenas
leem esse contexto. Os templates ficam na pasta ``templates/`` (Jinja).

Rotas:
    /            página do mapa (qualidade dos dados + rota Dijkstra + mapa)
    /mapa        HTML do mapa folium (grafo completo; ?reto=1 = arestas retas)
    /mapa/rota   HTML do mapa com apenas a rota mais rápida do par escolhido
    /api/rota    JSON da rota (atualiza o painel sem recarregar a página)
"""

from urllib.parse import urlencode

from flask import Flask, render_template, request, jsonify

from analise.grafos import rota_dijkstra
from analise.mapa import (construir_mapa, construir_mapa_rota,
                          distancia_rota_km)

# Valores que ligam o modo "arestas retas" na query string.
_VERDADEIROS = ("1", "true", "sim", "on", "reto")


def _enriquecer_rota(resultado, coords_no):
    """Acrescenta à rota do Dijkstra a distância (km) e a velocidade média
    implícita, calculadas a partir dos centróides dos nós."""
    if not resultado or not resultado.get("ok"):
        return resultado
    dist = distancia_rota_km(coords_no, resultado.get("caminho", []))
    segundos = resultado.get("segundos", 0) or 0
    resultado["distancia_km"] = dist
    resultado["vel_media_kmh"] = (round(dist / (segundos / 3600.0), 1)
                                  if segundos > 0 else None)
    return resultado


def _rota_do_request(ctx, args):
    """Lê origem/destino/bucket do request e devolve a rota já enriquecida
    (ou None se faltar origem ou destino)."""
    origem = args.get("rota_origem", "")
    destino = args.get("rota_destino", "")
    bucket = args.get("rota_bucket", "TUDO")
    if not (origem and destino):
        return origem, destino, bucket, None
    resultado = rota_dijkstra(ctx["grafos_loc"], ctx["grafos_bucket"],
                              origem, destino, bucket)
    return origem, destino, bucket, _enriquecer_rota(resultado,
                                                     ctx["coords_no"])


def criar_app(ctx):
    app = Flask(__name__)

    @app.route("/")
    def index():
        origem, destino, bucket, resultado = _rota_do_request(ctx, request.args)
        # Com uma rota calculada, o mapa abaixo mostra APENAS ela; senão, o
        # grafo completo.
        if resultado and resultado.get("ok"):
            mapa_src = "/mapa/rota?" + urlencode(
                {"rota_origem": origem, "rota_destino": destino,
                 "rota_bucket": bucket})
        else:
            mapa_src = "/mapa"
        return render_template(
            "index.html", resumo=ctx["resumo"], nos=ctx["nos"],
            buckets=ctx["buckets"], bucket_min=ctx["bucket_min"],
            resultado=resultado, mapa_src=mapa_src,
            sel={"origem": origem, "destino": destino, "bucket": bucket})

    @app.route("/mapa")
    def mapa():
        # Arestas retas: renderizado sob demanda na 1ª vez e cacheado em ctx.
        if request.args.get("reto", "").lower() in _VERDADEIROS:
            if not ctx.get("html_mapa_reto"):
                ctx["html_mapa_reto"] = construir_mapa(
                    ctx["df"], ctx["trans"], ctx["coords_no"],
                    ctx["geom_arestas"], reto=True)
            return ctx["html_mapa_reto"]
        return ctx["html_mapa"]

    # Mapa contendo APENAS a rota mais rápida (Dijkstra) do par escolhido.
    @app.route("/mapa/rota")
    def mapa_rota():
        origem, destino, bucket, resultado = _rota_do_request(ctx, request.args)
        reto = request.args.get("reto", "").lower() in _VERDADEIROS
        return construir_mapa_rota(ctx["coords_no"], resultado, origem,
                                   destino, ctx["geom_arestas"], reto=reto)

    # API JSON da rota: alimenta a atualização do painel e do mapa sem recarregar
    # a página (o formulário também funciona sem JavaScript).
    @app.route("/api/rota")
    def api_rota():
        origem, destino, bucket, resultado = _rota_do_request(ctx, request.args)
        if resultado is None:
            return jsonify({"ok": False,
                            "msg": "Escolha origem e destino."}), 400
        return jsonify(resultado)

    return app


__all__ = ["criar_app"]
