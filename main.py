# -*- coding: utf-8 -*-
"""
main.py — Ponto de entrada: prepara os dados uma vez e sobe o servidor Flask.

USO
    python main.py [caminho/para/pkdd.csv] [--host 127.0.0.1] [--porta 5000]
                   [--bucket-min 60] [--celula-graus 0.006]

Sem o argumento de CSV, usa CAMINHO_DATASET (config.py). O dataset é lido por
INTEIRO na inicialização (a carga pode levar de segundos a minutos); depois
disso o site responde na hora, pois o mapa e os grafos ficam em cache.

ESTRUTURA DO PROJETO
    config.py                 constantes (grade, caixa do Porto, buckets, cores)
    analise/dados.py          carga do CSV e explosão das trajetórias em pontos
    analise/grafos.py         networkx: dígrafo de progressão e Dijkstra
    analise/mapa.py           folium: mapa geográfico com camadas por tempo
    analise/processamento.py  orquestra o pipeline (carga → grafos → mapa)
    app.py                    Flask: rotas
    templates/                HTML (Jinja)

DEPENDÊNCIAS
    pip install flask pandas numpy networkx folium branca
"""

import argparse
import os

from config import *
from analise.processamento import processar
from app import criar_app


def _parse_args():
    p = argparse.ArgumentParser(
        description="Painel de análise descritiva de trânsito sobre o dataset "
                    "ECML/PKDD 2015 (táxis do Porto).")
    p.add_argument("csv", nargs="?", default=CAMINHO_DATASET,
                   help="caminho do CSV (padrão: CAMINHO_DATASET em config.py)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--porta", type=int, default=5000)
    p.add_argument("--bucket-min", type=int, default=BUCKET_MIN,
                   help="largura da faixa horária (bucket) em minutos")
    p.add_argument("--celula-graus", type=float, default=TAMANHO_CELULA_GRAUS,
                   help="lado da célula da grade (nó do grafo) em graus")
    p.add_argument("--nome-dataset", default=NOME_DATASET,
                   help="nome exibido no painel")
    p.add_argument("--fonte-dataset", default=FONTE_DATASET)
    return p.parse_args()


def main():
    args = _parse_args()

    if not os.path.exists(args.csv):
        raise SystemExit(
            f"\n[erro] arquivo não encontrado: {args.csv}\n"
            f"        Edite CAMINHO_DATASET em config.py ou passe o caminho na "
            f"linha de comando:\n            python main.py "
            f"/caminho/do/dataset.csv\n")

    print("Preparando o painel com o dataset inteiro…")
    # Todo o pipeline pesado (carga → grafos → mapa) vive em
    # analise.processamento; o dicionário devolvido É o contexto servido pelas
    # rotas do Flask.
    ctx = processar(args.csv, bucket_min=args.bucket_min,
                    celula_graus=args.celula_graus,
                    nome_dataset=args.nome_dataset,
                    fonte_dataset=args.fonte_dataset, log=print)

    print("Subindo o servidor Flask…")
    app = criar_app(ctx)
    print(f"      Painel em http://{args.host}:{args.porta}")
    app.run(host=args.host, port=args.porta, debug=False, threaded=True)


if __name__ == "__main__":
    main()
