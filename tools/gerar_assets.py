#!/usr/bin/env python3
"""Gera assets/print.png e assets/demo.gif (820×460) da saída real da demo.

Desenha o corte da escavação com PIL: placa de madeira, perfil estratigráfico,
grade de cordas, cacos com as contagens do caderno.md da demo, seixos de
palavras frequentes e etiquetas de artefatos. O GIF mostra o pincel varrendo
a superfície e revelando as camadas. Requer Pillow (só para gerar assets;
a ferramenta em si é só biblioteca padrão).
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import extrator  # noqa: E402

LARGURA, ALTURA = 820, 460
FONTES = "/usr/share/fonts/truetype/dejavu"


def fonte(nome: str, tamanho: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(f"{FONTES}/{nome}", tamanho)


SERIF = "DejaVuSerif-Bold.ttf"
SERIF_NORMAL = "DejaVuSerif.ttf"
MONO = "DejaVuSansMono.ttf"
MONO_B = "DejaVuSansMono-Bold.ttf"


def cena(progresso: float) -> Image.Image:
    """Um quadro da escavação; progresso 0→1 revela as camadas sob o pincel."""
    demo = extrator.executar_demo()
    doc = demo["documentos"][0]                      # caderno.md
    r = doc["resumo"]
    img = Image.new("RGB", (LARGURA, ALTURA), "#cfe0e4")
    d = ImageDraw.Draw(img)
    rng = random.Random(483)

    # céu e placa de madeira
    d.rectangle([0, 0, LARGURA, 86], fill="#c3d9de")
    d.rectangle([0, 62, LARGURA, 86], fill="#e8e2c9")
    d.rounded_rectangle([150, 10, 670, 76], 6, fill="#6d4a26", outline="#4c3115", width=4)
    for x in (168, 652):
        d.ellipse([x - 5, 18, x + 5, 28], fill="#c9c9c9", outline="#666666")
    d.text((410, 16), "ARA 483 Extrator", font=fonte(SERIF, 27), fill="#f7ead2", anchor="ma")
    d.text((410, 50), "Escove a camada, leia o que o arquivo guardou.",
           font=fonte(SERIF_NORMAL, 13), fill="#f7ead2", anchor="ma")

    camadas = [  # (topo, base, cor, rótulo do perfil, profundidade)
        (86, 178, "#3d2b17", "superfície", "0 cm"),
        (178, 254, "#a85b2a", "I · argila", "−20 cm"),
        (254, 332, "#d9b878", "II · areia", "−45 cm"),
        (332, 410, "#6f6455", "III · cascalho", "−70 cm"),
        (410, 460, "#4b4a47", "rocha mãe", "−95 cm"),
    ]
    # perfil estratigráfico à esquerda
    for topo, base, cor, rotulo, prof in camadas:
        d.rectangle([16, topo, 112, base], fill=cor)
        claro = cor in ("#3d2b17", "#6f6455", "#4b4a47", "#a85b2a")
        tinta = "#f7ead2" if claro else "#43300f"
        d.text((22, topo + 8), rotulo, font=fonte(MONO_B, 10), fill=tinta)
        d.text((24, topo + 26), prof, font=fonte(MONO, 11), fill=tinta)
        d.line([16, base, 112, base], fill="#2e1f10", width=2)
    # trincheira
    for topo, base, cor, _rotulo, _prof in camadas:
        d.rectangle([112, topo, 804, base], fill=cor)
        for _ in range(46):  # grãos de terra determinísticos
            x, y = rng.randint(116, 800), rng.randint(topo + 3, base - 3)
            raio = rng.randint(1, 3)
            d.ellipse([x - raio, y - raio, x + raio, y + raio],
                      fill=tuple(max(0, c - 28) for c in
                                 tuple(int(cor[i:i + 2], 16) for i in (1, 3, 5))))
    d.rectangle([112, 86, 804, 460], outline="#2e1f10", width=3)

    # superfície: grade de cordas + pergaminho com o caderno
    for x in range(160, 804, 80):
        d.line([x, 86, x, 178], fill="#cbb98f", width=2)
    for y in (116, 148):
        d.line([112, y, 804, y], fill="#cbb98f", width=2)
    d.rounded_rectangle([136, 100, 560, 166], 3, fill="#fbf3dd", outline="#8a6134", width=2)
    linhas = ["# Sítio Boa Vista — quadra Q3",
              "Em 14/12/2026, Maria Clara escavou a",
              "camada de argila… cerâmica a 45 cm."]
    for i, linha in enumerate(linhas):
        d.text((150, 108 + i * 19), linha, font=fonte(MONO, 13), fill="#2e1f10")

    # pincel varrendo a superfície + poeira
    pincel_x = int(150 + 600 * min(progresso / 0.55, 1.0))
    if progresso < 0.98:
        for i in range(16):
            x = pincel_x - rng.randint(6, 70)
            y = 150 - rng.randint(0, 44)
            d.ellipse([x - 3, y - 3, x + 3, y + 3], fill="#d9b878")
        d.polygon([(pincel_x, 118), (pincel_x + 52, 104), (pincel_x + 58, 122),
                   (pincel_x + 8, 140)], fill="#e9dcc0", outline="#b8a888")
        for i in range(4):
            d.line([pincel_x + 6, 122 + i * 5, pincel_x + 52, 110 + i * 4],
                   fill="#b8a888", width=2)
        d.rounded_rectangle([pincel_x + 52, 102, pincel_x + 118, 122], 7,
                            fill="#8a6134", outline="#5d3f1c", width=2)

    # camada I: cacos com as contagens reais
    if progresso > 0.25:
        cacos = [(r["palavras"], "palavras"), (r["palavras_unicas"], "únicas"),
                 (r["linhas"], "linhas"), (r["entidades"], "entidades"),
                 (demo["totais"]["palavras"], "na demo toda")]
        for i, (numero, rotulo) in enumerate(cacos):
            if progresso < 0.25 + i * 0.09:
                continue
            cx = 196 + i * 132
            d.ellipse([cx - 56, 192, cx + 56, 242], fill="#c1703a",
                      outline="#7c3f16", width=2)
            d.text((cx, 198), str(numero), font=fonte(SERIF, 26),
                   fill="#fff2df", anchor="ma")
            d.text((cx, 226), rotulo, font=fonte(MONO, 10), fill="#fff2df", anchor="ma")

    # camada II: seixos das palavras frequentes
    if progresso > 0.55:
        x = 136
        for i, freq in enumerate(doc["frequentes"][:5]):
            if progresso < 0.55 + i * 0.06:
                continue
            rotulo = f"{freq['palavra']} ×{freq['ocorrencias']}"
            largura = 26 + len(rotulo) * 9
            d.ellipse([x, 278, x + largura, 312], fill="#c8a45e", outline="#9a7738", width=2)
            d.text((x + largura / 2, 286), rotulo, font=fonte(SERIF_NORMAL, 14),
                   fill="#43300f", anchor="ma")
            x += largura + 14
        d.text((136, 258), "palavras mais frequentes do caderno.md",
               font=fonte(MONO, 11), fill="#43300f")

    # camada III: etiquetas de artefatos
    if progresso > 0.78:
        rotulos = {"emails": "e-mail", "urls": "URL", "datas": "data",
                   "nomes": "nome", "siglas": "sigla", "medidas": "medida"}
        etiquetas = [(rotulos[t], item["valor"])
                     for t, lista in doc["entidades"].items() for item in lista][:5]
        x = 136
        for i, (tipo, valor) in enumerate(etiquetas):
            if progresso < 0.78 + i * 0.04:
                continue
            curto = valor if len(valor) <= 19 else valor[:18] + "…"
            largura = 34 + max(len(tipo), len(curto)) * 8
            if x + largura > 796:
                break
            d.rounded_rectangle([x, 348, x + largura, 394], 3, fill="#fbf3dd",
                                outline="#b8a888", width=2)
            d.ellipse([x + 7, 366, x + 17, 376], fill="#6f6455", outline="#b8a888", width=2)
            d.text((x + 24, 352), tipo.upper(), font=fonte(SERIF, 10), fill="#8a4b1f")
            d.text((x + 24, 368), curto, font=fonte(MONO, 12), fill="#43300f")
            x += largura + 12

    # rocha mãe: total da demo
    if progresso > 0.9:
        t = demo["totais"]
        d.text((136, 424),
               f"demo: {t['documentos']} documentos · {t['palavras']} palavras · "
               f"{t['entidades']} entidades · 127.0.0.1:4830",
               font=fonte(MONO, 14), fill="#e8e4da")
    return img


def main() -> int:
    assets = RAIZ / "assets"
    assets.mkdir(exist_ok=True)
    cena(1.0).save(assets / "print.png")
    quadros = [cena(p / 20) for p in range(21)] + [cena(1.0)] * 6
    quadros[0].save(assets / "demo.gif", save_all=True, append_images=quadros[1:],
                    duration=110, loop=0, optimize=True)
    for nome in ("print.png", "demo.gif"):
        caminho = assets / nome
        with Image.open(caminho) as img:
            print(f"{nome}: {img.size[0]}×{img.size[1]}, {caminho.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
