#!/usr/bin/env python3
"""Gera assets/maps/mundo.svg e brasil.svg. Só precisa rodar se a geografia mudar.

Uso: python ferramentas/gerar_mapas.py countries-110m.json uf.json
  countries-110m.json: https://cdn.jsdelivr.net/npm/world-atlas@2/countries-110m.json
  uf.json: API de malhas do IBGE (países/BR, intrarregiao=UF, qualidade=minima, GeoJSON)
"""
import json
import math
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
UFS = dict(zip(
    "11 12 13 14 15 16 17 21 22 23 24 25 26 27 28 29 31 32 33 35 41 42 43 50 51 52 53".split(),
    "RO AC AM RR PA AP TO MA PI CE RN PB PE AL SE BA MG ES RJ SP PR SC RS MS MT GO DF".split()))
# estados pequenos ganham o rótulo no mar, para não se amontoar
ROTULO = {"RN": (-33.6, -4.9), "PB": (-33.2, -7), "PE": (-33.3, -8.7), "AL": (-34.2, -10.3), "SE": (-35.4, -11.8),
          "ES": (-38.4, -20.2), "RJ": (-41.2, -23.9), "DF": (-47.8, -15.1), "SC": (-47.4, -28), "GO": (-50.2, -16.6),
          "AM": (-64.5, -4.5), "PA": (-52.5, -4.5), "MA": (-45.2, -5), "TO": (-48.3, -10.2), "PI": (-42.8, -7.8),
          "CE": (-39.5, -5.2), "BA": (-41.7, -12.5), "MG": (-44.6, -18.6), "SP": (-48.7, -22.3), "PR": (-51.6, -24.6),
          "RS": (-53.3, -29.7), "MS": (-54.8, -20.5), "MT": (-55.9, -13), "RO": (-63, -10.9), "AC": (-70.5, -9.2),
          "RR": (-61.4, 2.2), "AP": (-51.8, 1.4)}


def miller(lon, lat):
    y = 1.25 * math.log(math.tan(math.pi / 4 + 0.4 * math.radians(lat)))
    return math.radians(lon), -y


def caminho(aneis, proj):
    d = []
    for anel in aneis:
        pontos, ultimo = [], None
        for lon, lat, *_ in anel:
            x, y = proj(lon, lat)
            p = f"{x:.1f} {y:.1f}"
            if p != ultimo:
                pontos.append(p)
                ultimo = p
        if len(pontos) > 2:
            d.append("M" + "L".join(pontos) + "Z")
    return "".join(d)


def aneis(geo):
    return geo["coordinates"] if geo["type"] == "Polygon" else [a for p in geo["coordinates"] for a in p]


def mundo(origem):
    topo = json.loads(Path(origem).read_text(encoding="utf-8"))
    (ex, ey), (tx, ty) = topo["transform"]["scale"], topo["transform"]["translate"]
    arcos = []
    for arco in topo["arcs"]:
        x = y = 0
        pontos = []
        for dx, dy in arco:
            x, y = x + dx, y + dy
            pontos.append((x * ex + tx, y * ey + ty))
        arcos.append(pontos)

    def anel(indices):
        pontos = []
        for i in indices:
            trecho = arcos[i] if i >= 0 else arcos[~i][::-1]
            pontos += trecho[1:] if pontos else trecho
        lons = [p[0] for p in pontos]
        if max(lons) - min(lons) > 180:  # cruza o meridiano 180 (Rússia, Fiji): continua para leste
            pontos = [(lon + 360 if lon < 0 else lon, lat) for lon, lat in pontos]
        return pontos

    x0, y0 = miller(-170, 80)
    x1, y1 = miller(190, -56)
    escala = 1000 / (x1 - x0)
    proj = lambda lon, lat: ((miller(lon, lat)[0] - x0) * escala, (miller(lon, lat)[1] - y0) * escala)
    paises = {p["num"]: p for p in json.loads((RAIZ / "dados/paises.json").read_text(encoding="utf-8"))}
    formas, usados = [], set()
    for g in topo["objects"]["countries"]["geometries"]:
        if g.get("id") == "010":  # Antártida
            continue
        poligonos = [g["arcs"]] if g["type"] == "Polygon" else g["arcs"]
        d = caminho([anel(a) for p in poligonos for a in p], proj)
        p = paises.get(g.get("id"))
        usados.add(g.get("id"))
        formas.append(f'<path d="{d}"' + (f' data-lugar="{p["nome"]}"' if p else "") + "/>")
    for num, p in paises.items():  # lugares pequenos demais para o mapa viram ponto
        if num not in usados:
            x, y = proj(p["lon"], p["lat"])
            formas.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" data-lugar="{p["nome"]}"/>')
    altura = (y1 - y0) * escala
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {altura:.0f}">' + "\n".join(formas) + "</svg>\n"


def brasil(origem):
    dados = json.loads(Path(origem).read_text(encoding="utf-8"))
    x0, y0 = miller(-74.2, 5.5)
    x1, y1 = miller(-32, -34)
    escala = 600 / (x1 - x0)
    proj = lambda lon, lat: ((miller(lon, lat)[0] - x0) * escala, (miller(lon, lat)[1] - y0) * escala)
    formas, textos = [], []
    for f in sorted(dados["features"], key=lambda f: f["properties"]["codarea"] == "53"):  # DF por cima
        uf = UFS[str(f["properties"]["codarea"])]
        formas.append(f'<path d="{caminho(aneis(f["geometry"]), proj)}" data-lugar="{uf}"/>')
        x, y = proj(*ROTULO[uf])
        textos.append(f'<text x="{x:.0f}" y="{y:.0f}" data-rotulo="{uf}">{uf}</text>')
    altura = (y1 - y0) * escala
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 {altura:.0f}">'
            + "\n".join(formas + textos) + "</svg>\n")


if __name__ == "__main__":
    destino = RAIZ / "assets/maps"
    (destino / "mundo.svg").write_text(mundo(sys.argv[1]), encoding="utf-8", newline="\n")
    (destino / "brasil.svg").write_text(brasil(sys.argv[2]), encoding="utf-8", newline="\n")
