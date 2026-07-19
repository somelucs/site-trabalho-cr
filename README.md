# site-trabalho-cr

Painel web de análise de trânsito sobre o dataset **ECML/PKDD 2015** (trajetórias
GPS de táxis da cidade do Porto), com foco em **grafos**: a cidade é
discretizada numa grade, cada célula vira um **nó** e cada passagem de um táxi
de uma célula para outra vira uma **aresta** de um dígrafo ponderado no tempo.
Sobre esse grafo, o painel calcula a **rota mais rápida (Dijkstra)** e desenha o
grafo sobre o mapa real do Porto.

## Estrutura

O projeto separa a **análise** (grafos, dados e matemática) do **Flask/frontend**:

```
config.py                 constantes (grade, caixa do Porto, buckets, cores)
analise/                  GRAFOS · DADOS · MATEMÁTICA
  ├─ dados.py             carga do CSV e explosão das trajetórias em pontos
  ├─ grafos.py            networkx: dígrafo de progressão e Dijkstra
  ├─ mapa.py              folium: mapa geográfico com camadas por tempo
  └─ processamento.py     orquestra o pipeline (carga → grafos → mapa)
app.py                    FLASK: rotas
templates/                HTML (Jinja)
main.py                   ponto de entrada (prepara os dados e sobe o servidor)
```

## Como executar

```bash
pip install flask pandas numpy networkx folium branca
python main.py            # usa CAMINHO_DATASET (config.py); ou: python main.py meu.csv
```

O dataset (`pkdd.csv`) não está versionado; coloque-o nesta pasta ou aponte o
caminho em `config.py` / na linha de comando. O arquivo é lido **por inteiro** na
inicialização; depois o painel fica em `http://127.0.0.1:5000`.
