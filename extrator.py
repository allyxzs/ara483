#!/usr/bin/env python3
"""ARA 483 Extrator — escava texto e estrutura de arquivos locais.

Ferramenta 100% local e privada: lê txt, md, csv, json, zip, html e xml da
própria máquina, conta palavras e levanta entidades simples (e-mails, URLs,
datas, nomes próprios, siglas e medidas). Nada sai da máquina: o servidor web
escuta só em 127.0.0.1:4830 e não há nenhuma chamada de rede de saída.
Somente biblioteca padrão do Python.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import re
import sys
import zipfile
from collections import Counter
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.etree import ElementTree

VERSAO = "1.0.0"
PORTA_PADRAO = 4830
LIMITE_BYTES = 5 * 1024 * 1024          # teto por arquivo analisado
LIMITE_ZIP_ARQUIVOS = 20                # arquivos internos lidos de um zip
LIMITE_ZIP_INTERNO = 1024 * 1024        # teto por arquivo interno do zip
FORMATOS = {".txt", ".md", ".markdown", ".csv", ".json", ".zip", ".html", ".htm", ".xml"}

PALAVRAS_VAZIAS = {
    "a", "o", "e", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas",
    "um", "uma", "uns", "umas", "para", "por", "com", "sem", "que", "se", "ao",
    "aos", "à", "às", "foi", "ser", "são", "era", "como", "mais", "mas", "ou",
    "já", "também", "muito", "quando", "onde", "isso", "este", "esta", "esse",
    "essa", "aquele", "aquela", "seu", "sua", "seus", "suas", "meu", "minha",
    "lhe", "lhes", "nem", "só", "após", "sobre", "entre", "até", "desde",
}

_RE_PALAVRA = re.compile(r"[^\W_]+(?:[-'][^\W_]+)*", re.UNICODE)
_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_RE_URL = re.compile(r"https?://[^\s<>\")\]]+")
_RE_DATA = re.compile(r"\b(?:\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b")
_RE_NOME = re.compile(
    r"\b[A-ZÀ-Ö][a-zà-öø-ÿ]+(?:[ ]+(?:de|da|do|das|dos)[ ]+[A-ZÀ-Ö][a-zà-öø-ÿ]+"
    r"|[ ]+[A-ZÀ-Ö][a-zà-öø-ÿ]+)+\b"
)
_RE_SIGLA = re.compile(r"\b[A-ZÀ-Ö]{2,}(?:-\d+)?\b")
_RE_MEDIDA = re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:mm|cm|km|kg|mg|m|g|l)\b")


# --------------------------------------------------------------------------
# Leitura e decodificação
# --------------------------------------------------------------------------

def _decodificar(dados: bytes) -> tuple[str, str]:
    """Decodifica bytes tentando UTF-8 (com/sem BOM) e caindo para Latin-1."""
    if b"\x00" in dados[:4096]:
        raise ValueError("conteúdo binário não suportado (byte nulo encontrado)")
    for cod in ("utf-8-sig", "utf-8"):
        try:
            return dados.decode(cod), cod
        except UnicodeDecodeError:
            continue
    return dados.decode("latin-1"), "latin-1"


def _formato_de(nome: str) -> str:
    ext = Path(nome).suffix.lower()
    if ext in (".md", ".markdown"):
        return "md"
    if ext in (".html", ".htm"):
        return "html"
    if ext in FORMATOS:
        return ext[1:]
    return "txt"


# --------------------------------------------------------------------------
# Extratores por formato: cada um devolve (texto, estrutura, avisos)
# --------------------------------------------------------------------------

def _extrair_txt(texto: str) -> tuple[str, dict, list]:
    paragrafos = [p for p in re.split(r"\n\s*\n", texto) if p.strip()]
    return texto, {"paragrafos": len(paragrafos)}, []


def _extrair_md(texto: str) -> tuple[str, dict, list]:
    titulos, links, itens, blocos = [], [], 0, 0
    dentro_bloco = False
    limpo: list[str] = []
    for linha in texto.splitlines():
        if linha.strip().startswith("```"):
            dentro_bloco = not dentro_bloco
            if dentro_bloco:
                blocos += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", linha)
        if m:
            titulos.append({"nivel": len(m.group(1)), "texto": m.group(2).strip()})
            limpo.append(m.group(2).strip())
            continue
        if re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", linha):
            itens += 1
        for rotulo, destino in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", linha):
            links.append({"rotulo": rotulo, "destino": destino})
        linha_limpa = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", linha)
        linha_limpa = re.sub(r"[*_`>#]", "", linha_limpa)
        limpo.append(linha_limpa)
    estrutura = {"titulos": titulos, "links": links,
                 "itens_de_lista": itens, "blocos_de_codigo": blocos}
    return "\n".join(limpo).strip(), estrutura, []


def _extrair_csv(texto: str) -> tuple[str, dict, list]:
    amostra = texto[:8192]
    try:
        dialeto = csv.Sniffer().sniff(amostra, delimiters=",;\t|")
        delimitador = dialeto.delimiter
    except csv.Error:
        delimitador = ","
    linhas = [l for l in csv.reader(io.StringIO(texto), delimiter=delimitador) if l]
    if not linhas:
        return "", {"colunas": [], "linhas_de_dados": 0, "delimitador": delimitador,
                    "celulas_vazias": 0}, ["CSV sem linhas"]
    cabecalho = [c.strip() for c in linhas[0]]
    dados = linhas[1:]
    vazias = sum(1 for l in dados for c in l if not c.strip())
    texto_extraido = "\n".join(" · ".join(c.strip() for c in l) for l in linhas)
    estrutura = {"colunas": cabecalho, "linhas_de_dados": len(dados),
                 "delimitador": delimitador, "celulas_vazias": vazias}
    return texto_extraido, estrutura, []


def _extrair_json(texto: str) -> tuple[str, dict, list]:
    try:
        objeto = json.loads(texto)
    except json.JSONDecodeError as erro:
        raise ValueError(f"JSON inválido: {erro.msg} (linha {erro.lineno})") from erro
    caminhos: list[str] = []
    tipos: Counter = Counter()
    valores: list[str] = []

    def andar(no, caminho: str, profundidade: int) -> int:
        tipos[type(no).__name__] += 1
        maior = profundidade
        if isinstance(no, dict):
            for chave, valor in no.items():
                novo = f"{caminho}.{chave}" if caminho else str(chave)
                caminhos.append(novo)
                maior = max(maior, andar(valor, novo, profundidade + 1))
        elif isinstance(no, list):
            for i, valor in enumerate(no):
                maior = max(maior, andar(valor, f"{caminho}[{i}]", profundidade + 1))
        elif isinstance(no, str):
            valores.append(no)
        elif no is not None:
            valores.append(str(no))
        return maior

    profundidade = andar(objeto, "", 0)
    estrutura = {"tipo_raiz": type(objeto).__name__, "caminhos": caminhos[:60],
                 "total_de_caminhos": len(caminhos), "profundidade": profundidade,
                 "tipos": dict(sorted(tipos.items()))}
    return "\n".join(valores), estrutura, []


class _LeitorHTML(HTMLParser):
    """Coleta texto visível, título, títulos, links e contagem de tags."""

    IGNORAR = {"script", "style", "noscript"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.partes: list[str] = []
        self.titulo = ""
        self.titulos: list[dict] = []
        self.links: list[dict] = []
        self.tags: Counter = Counter()
        self._pilha: list[str] = []
        self._link_atual: str | None = None
        self._texto_link: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.tags[tag] += 1
        self._pilha.append(tag)
        if tag == "a":
            self._link_atual = dict(attrs).get("href", "")
            self._texto_link = []
        if tag in ("p", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.partes.append("\n")

    def handle_endtag(self, tag):
        if tag in self._pilha:
            while self._pilha and self._pilha.pop() != tag:
                pass
        if tag == "a" and self._link_atual is not None:
            self.links.append({"rotulo": " ".join(self._texto_link).strip(),
                               "destino": self._link_atual})
            self._link_atual = None

    def handle_data(self, dados):
        if any(t in self.IGNORAR for t in self._pilha):
            return
        trecho = dados.strip()
        if not trecho:
            return
        if "title" in self._pilha:
            self.titulo = (self.titulo + " " + trecho).strip()
            return
        for nivel in ("h1", "h2", "h3", "h4", "h5", "h6"):
            if nivel in self._pilha:
                self.titulos.append({"nivel": int(nivel[1]), "texto": trecho})
                break
        if self._link_atual is not None:
            self._texto_link.append(trecho)
        self.partes.append(trecho)


def _extrair_html(texto: str) -> tuple[str, dict, list]:
    leitor = _LeitorHTML()
    leitor.feed(texto)
    leitor.close()
    extraido = re.sub(r"\n{2,}", "\n", " ".join(leitor.partes)).strip()
    extraido = extraido.replace(" \n ", "\n").replace("\n ", "\n")
    estrutura = {"titulo_da_pagina": leitor.titulo, "titulos": leitor.titulos,
                 "links": leitor.links,
                 "tags": dict(leitor.tags.most_common(12)),
                 "total_de_tags": sum(leitor.tags.values())}
    return extraido, estrutura, []


def _extrair_xml(texto: str) -> tuple[str, dict, list]:
    try:
        raiz = ElementTree.fromstring(texto)
    except ElementTree.ParseError as erro:
        raise ValueError(f"XML inválido: {erro}") from erro
    tags: Counter = Counter()
    atributos = 0
    valores: list[str] = []
    for elemento in raiz.iter():
        tags[elemento.tag.rsplit("}", 1)[-1]] += 1
        atributos += len(elemento.attrib)
        if elemento.text and elemento.text.strip():
            valores.append(elemento.text.strip())
        valores.extend(v for v in elemento.attrib.values() if v.strip())
    estrutura = {"elemento_raiz": raiz.tag.rsplit("}", 1)[-1],
                 "tags": dict(tags.most_common(12)), "total_de_elementos": sum(tags.values()),
                 "atributos": atributos}
    return "\n".join(valores), estrutura, []


def _extrair_zip(dados: bytes) -> tuple[str, dict, list]:
    try:
        arquivo = zipfile.ZipFile(io.BytesIO(dados))
    except zipfile.BadZipFile as erro:
        raise ValueError("ZIP inválido ou corrompido") from erro
    avisos: list[str] = []
    entradas, subdocumentos, textos = [], [], []
    lidos = 0
    for info in arquivo.infolist():
        if info.is_dir():
            continue
        formato = _formato_de(info.filename)
        entradas.append({"nome": info.filename, "bytes": info.file_size,
                         "formato": formato})
        if Path(info.filename).suffix.lower() not in FORMATOS or formato == "zip":
            avisos.append(f"ignorado (formato não lido): {info.filename}")
            continue
        if lidos >= LIMITE_ZIP_ARQUIVOS:
            avisos.append(f"limite de {LIMITE_ZIP_ARQUIVOS} arquivos internos atingido")
            break
        if info.file_size > LIMITE_ZIP_INTERNO:
            avisos.append(f"ignorado (maior que 1 MiB): {info.filename}")
            continue
        try:
            interno = arquivo.read(info)
        except (RuntimeError, zipfile.BadZipFile) as erro:
            avisos.append(f"não foi possível ler {info.filename}: {erro}")
            continue
        analise = analisar_bytes(info.filename, interno)
        lidos += 1
        subdocumentos.append({"nome": info.filename, "formato": formato,
                              "palavras": analise["resumo"]["palavras"]})
        textos.append(f"[{info.filename}]\n{analise['texto']}")
    estrutura = {"arquivos": entradas, "total_de_arquivos": len(entradas),
                 "arquivos_lidos": lidos, "subdocumentos": subdocumentos}
    # Nada é gravado em disco: o conteúdo interno só vive na memória.
    return "\n\n".join(textos), estrutura, avisos


# --------------------------------------------------------------------------
# Contagem e entidades
# --------------------------------------------------------------------------

def contar_palavras(texto: str) -> list[str]:
    return _RE_PALAVRA.findall(texto)


def _unicas_com_contagem(achados: list[str]) -> list[dict]:
    contagem = Counter(a.strip(".,;:") for a in achados)
    return [{"valor": valor, "ocorrencias": n}
            for valor, n in sorted(contagem.items(), key=lambda kv: (-kv[1], kv[0]))]


def levantar_entidades(texto: str) -> dict:
    """Entidades simples por expressões regulares — honestas, sem NER."""
    return {
        "emails": _unicas_com_contagem(_RE_EMAIL.findall(texto)),
        "urls": _unicas_com_contagem(_RE_URL.findall(texto)),
        "datas": _unicas_com_contagem(_RE_DATA.findall(texto)),
        "nomes": _unicas_com_contagem(_RE_NOME.findall(texto)),
        "siglas": _unicas_com_contagem(_RE_SIGLA.findall(texto)),
        "medidas": _unicas_com_contagem([re.sub(r"\s+", " ", m)
                                         for m in _RE_MEDIDA.findall(texto)]),
    }


def total_entidades(entidades: dict) -> int:
    return sum(item["ocorrencias"] for lista in entidades.values() for item in lista)


# --------------------------------------------------------------------------
# Análise completa
# --------------------------------------------------------------------------

def analisar_bytes(nome: str, dados: bytes) -> dict:
    if len(dados) > LIMITE_BYTES:
        raise ValueError(f"arquivo maior que o limite de {LIMITE_BYTES // (1024 * 1024)} MiB")
    formato = _formato_de(nome)
    if formato == "zip":
        texto, estrutura, avisos = _extrair_zip(dados)
        codificacao = "binário (zip)"
    else:
        bruto, codificacao = _decodificar(dados)
        extrator = {"txt": _extrair_txt, "md": _extrair_md, "csv": _extrair_csv,
                    "json": _extrair_json, "html": _extrair_html,
                    "xml": _extrair_xml}[formato]
        texto, estrutura, avisos = extrator(bruto)
    palavras = contar_palavras(texto)
    minusculas = [p.lower() for p in palavras]
    frequentes = Counter(p for p in minusculas
                         if p not in PALAVRAS_VAZIAS and len(p) > 2)
    linhas = [l for l in texto.splitlines() if l.strip()]
    paragrafos = [p for p in re.split(r"\n\s*\n", texto) if p.strip()]
    frases = [f for f in re.split(r"[.!?…]+", texto) if f.strip()]
    entidades = levantar_entidades(texto)
    # destinos de links (md/html) também são artefatos, mesmo fora do texto limpo
    destinos = [link["destino"] for link in estrutura.get("links", [])
                if link.get("destino", "").startswith(("http://", "https://"))]
    if destinos:
        ja = {item["valor"] for item in entidades["urls"]}
        entidades["urls"] += [{"valor": d, "ocorrencias": 1}
                               for d in destinos if d not in ja]
    return {
        "nome": nome,
        "formato": formato,
        "bytes": len(dados),
        "codificacao": codificacao,
        "texto": texto,
        "resumo": {
            "caracteres": len(texto),
            "palavras": len(palavras),
            "palavras_unicas": len(set(minusculas)),
            "linhas": len(linhas),
            "paragrafos": len(paragrafos),
            "frases": len(frases),
            "leitura_min": round(len(palavras) / 200, 2),
            "entidades": total_entidades(entidades),
        },
        "frequentes": [{"palavra": p, "ocorrencias": n}
                       for p, n in frequentes.most_common(10)],
        "entidades": entidades,
        "estrutura": estrutura,
        "avisos": avisos,
    }


def analisar_texto(nome: str, conteudo: str) -> dict:
    return analisar_bytes(nome, conteudo.encode("utf-8"))


def analisar_caminho(caminho: str | Path) -> dict:
    caminho = Path(caminho)
    if not caminho.is_file():
        raise ValueError(f"arquivo não encontrado: {caminho}")
    return analisar_bytes(caminho.name, caminho.read_bytes())


def varrer_pasta(pasta: str | Path, limite: int = 500) -> dict:
    """Varre uma pasta (scan) resumindo cada arquivo suportado, sem seguir links."""
    raiz = Path(pasta)
    if not raiz.is_dir():
        raise ValueError(f"pasta não encontrada: {pasta}")
    resultados, erros = [], []
    for caminho in sorted(raiz.rglob("*")):
        if len(resultados) + len(erros) >= limite:
            break
        if caminho.is_symlink() or not caminho.is_file():
            continue
        if any(parte.startswith(".") for parte in caminho.relative_to(raiz).parts):
            continue
        if caminho.suffix.lower() not in FORMATOS:
            continue
        try:
            analise = analisar_caminho(caminho)
            resultados.append({
                "caminho": str(caminho.relative_to(raiz)),
                "formato": analise["formato"],
                "palavras": analise["resumo"]["palavras"],
                "entidades": analise["resumo"]["entidades"],
            })
        except (ValueError, OSError) as erro:
            erros.append({"caminho": str(caminho.relative_to(raiz)), "erro": str(erro)})
    return {"pasta": str(raiz), "arquivos": resultados, "erros": erros,
            "total_palavras": sum(r["palavras"] for r in resultados),
            "total_entidades": sum(r["entidades"] for r in resultados)}


# --------------------------------------------------------------------------
# Demo determinística (amostras embutidas: nada de relógio, git ou mtime)
# --------------------------------------------------------------------------

AMOSTRAS: dict[str, str] = {
    "caderno.md": (
        "# Sítio Boa Vista — quadra Q3\n\n"
        "Em 14/12/2026, Maria Clara escavou a camada de argila da quadra Q3 e "
        "encontrou cerâmica pintada a 45 cm de profundidade. O fragmento maior "
        "mede 12 cm e pesa 340 g.\n\n"
        "## Achados do dia\n\n"
        "- borda de pote com pintura vermelha\n"
        "- ponta de quartzo lascada\n"
        "- carvão para datação no laboratório da UFMG\n\n"
        "O relatório completo vai para equipe@sitio.example e o mapa da quadra "
        "está em https://example.org/quadra-q3 para a equipe conferir.\n"
    ),
    "inventario.csv": (
        "peca,material,profundidade_cm,quadra\n"
        "borda de pote,cerâmica,45,Q3\n"
        "ponta lascada,quartzo,52,Q3\n"
        "conta furada,osso,38,Q4\n"
        "fragmento pintado,cerâmica,61,Q4\n"
    ),
    "catalogo.json": (
        '{\n  "sitio": "Boa Vista",\n  "responsavel": "Maria Clara",\n'
        '  "quadras": ["Q3", "Q4"],\n  "pecas": [\n'
        '    {"id": "BV-001", "material": "cerâmica", "profundidade_cm": 45},\n'
        '    {"id": "BV-002", "material": "quartzo", "profundidade_cm": 52}\n'
        "  ],\n  \"atualizado_em\": \"2026-12-14\"\n}\n"
    ),
    "pagina.html": (
        "<!DOCTYPE html><html lang=\"pt-BR\"><head><title>Diário de campo</title>"
        "<style>body{color:red}</style></head><body>"
        "<h1>Diário de campo</h1><p>A escavação da quadra Q4 rendeu uma conta "
        "de osso a 38 cm.</p><script>alert('não entra')</script>"
        "<p>Detalhes no <a href=\"https://example.org/diario\">diário completo</a>.</p>"
        "</body></html>"
    ),
}


def executar_demo() -> dict:
    documentos = [analisar_texto(nome, AMOSTRAS[nome])
                  for nome in ("caderno.md", "inventario.csv", "catalogo.json")]
    return {
        "documentos": documentos,
        "totais": {
            "documentos": len(documentos),
            "palavras": sum(d["resumo"]["palavras"] for d in documentos),
            "entidades": sum(d["resumo"]["entidades"] for d in documentos),
            "caracteres": sum(d["resumo"]["caracteres"] for d in documentos),
        },
    }


def texto_da_demo() -> str:
    demo = executar_demo()
    linhas = ["ARA 483 Extrator — demo determinística (3 documentos de campo)", ""]
    for doc in demo["documentos"]:
        r = doc["resumo"]
        linhas.append(f"▸ {doc['nome']} [{doc['formato']}] — {r['palavras']} palavras, "
                      f"{r['palavras_unicas']} únicas, {r['entidades']} entidades, "
                      f"{r['linhas']} linhas")
        top = ", ".join(f"{f['palavra']}×{f['ocorrencias']}" for f in doc["frequentes"][:4])
        linhas.append(f"  frequentes: {top}")
        achados = [f"{tipo}: {item['valor']}"
                   for tipo, lista in doc["entidades"].items() for item in lista]
        linhas.append(f"  artefatos: {'; '.join(achados) if achados else 'nenhum'}")
    t = demo["totais"]
    linhas += ["", f"Total escavado: {t['documentos']} documentos, {t['palavras']} palavras, "
                   f"{t['entidades']} entidades, {t['caracteres']} caracteres de texto."]
    return "\n".join(linhas)


# --------------------------------------------------------------------------
# Gráfico SVG (perfil estratigráfico da demo, gerado pelo próprio código)
# --------------------------------------------------------------------------

def gerar_grafico_svg() -> str:
    demo = executar_demo()
    docs = demo["documentos"]
    largura, altura = 820, 460
    cores = ["#4a3220", "#a85b2a", "#d9b878"]
    rotulos = ["camada I · húmus", "camada II · argila", "camada III · areia"]
    maior = max(d["resumo"]["palavras"] for d in docs) or 1
    partes = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura}" height="{altura}" '
        f'viewBox="0 0 {largura} {altura}" font-family="Georgia, serif">',
        f'<rect width="{largura}" height="{altura}" fill="#efe3c8"/>',
        '<text x="40" y="48" font-size="26" fill="#3b2817">ARA 483 Extrator — perfil da demo</text>',
        '<text x="40" y="74" font-size="14" fill="#6b4e2e">palavras extraídas por documento, '
        'uma camada por arquivo</text>',
    ]
    y = 110
    for i, doc in enumerate(docs):
        palavras = doc["resumo"]["palavras"]
        barra = int(470 * palavras / maior)
        partes.append(f'<rect x="40" y="{y}" width="740" height="78" fill="{cores[i]}" opacity="0.16"/>')
        partes.append(f'<rect x="250" y="{y + 22}" width="{barra}" height="34" fill="{cores[i]}"/>')
        partes.append(f'<text x="52" y="{y + 34}" font-size="13" fill="#3b2817">{rotulos[i]}</text>')
        partes.append(f'<text x="52" y="{y + 56}" font-size="15" font-weight="bold" '
                      f'fill="#3b2817">{doc["nome"]}</text>')
        partes.append(f'<text x="{262 + barra}" y="{y + 45}" font-size="16" fill="#3b2817">'
                      f'{palavras} palavras · {doc["resumo"]["entidades"]} entidades</text>')
        for j in range(doc["resumo"]["entidades"]):
            cx = 268 + j * 26
            partes.append(f'<path d="M{cx} {y + 66} l7 -9 l7 9 l-7 5 z" fill="#8a4b1f"/>')
        y += 92
    t = demo["totais"]
    partes.append(f'<text x="40" y="{y + 28}" font-size="15" fill="#3b2817">'
                  f'Total: {t["documentos"]} documentos · {t["palavras"]} palavras · '
                  f'{t["entidades"]} entidades</text>')
    partes.append("</svg>")
    return "\n".join(partes) + "\n"


# --------------------------------------------------------------------------
# Interface web — a escavação: perfil de camadas, grade de cordas e pincel
# --------------------------------------------------------------------------

PAGINA = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ARA 483 Extrator — escavação de arquivos</title>
<style>
  * { box-sizing: border-box; }
  body { margin:0; font-family: Verdana, Geneva, sans-serif; color:#2e1f10;
         background:#cfe0e4; }
  /* céu pálido sobre o corte da escavação */
  .ceu { background:linear-gradient(#bcd6dd,#e8e2c9 78%); padding:22px 18px 0; }
  .placa { max-width:1060px; margin:0 auto; background:#6d4a26; color:#f7ead2;
           border:4px solid #4c3115; border-radius:6px; padding:14px 22px 12px;
           box-shadow:0 4px 0 #3c270f, inset 0 0 0 2px #8a6134; position:relative; }
  .placa:before,.placa:after { content:""; position:absolute; top:10px; width:11px; height:11px;
           border-radius:50%; background:#c9c9c9; box-shadow:inset -2px -2px 3px #666; }
  .placa:before{left:12px}.placa:after{right:12px}
  .placa h1 { font-family:Georgia,'Times New Roman',serif; margin:0; font-size:34px;
              letter-spacing:.5px; text-shadow:0 2px 0 #3c270f; }
  .placa h1 small { font-size:15px; font-family:ui-monospace,Menlo,Consolas,monospace;
                    background:#f7ead2; color:#4c3115; padding:2px 8px; border-radius:3px;
                    vertical-align:middle; }
  .placa p { margin:5px 0 2px; font-family:Georgia,serif; font-style:italic; font-size:17px; }
  .placa .ficha { font-family:ui-monospace,Menlo,Consolas,monospace; font-style:normal;
                  font-size:12px; opacity:.9; }
  /* o corte: coluna do perfil + trincheira */
  .corte { max-width:1060px; margin:18px auto 0; display:grid;
           grid-template-columns:118px 1fr; box-shadow:0 10px 28px rgba(46,31,16,.35); }
  .perfil { background:#3a2a18; color:#e9dcc0; font-family:ui-monospace,Menlo,Consolas,monospace;
            font-size:11px; }
  .perfil div { padding:12px 10px; border-bottom:2px dashed rgba(233,220,192,.35);
                cursor:pointer; min-height:118px; }
  .perfil div:hover { background:#4a3620; }
  .perfil b { display:block; font-size:12px; color:#fff3da; margin-bottom:4px; }
  .perfil .prof { opacity:.75; }
  .trincheira { min-width:0; }
  section.camada { padding:20px 24px 24px; position:relative; }
  section.camada h2 { font-family:Georgia,serif; margin:0 0 4px; font-size:21px; }
  section.camada .legenda { font-family:ui-monospace,Menlo,Consolas,monospace;
                            font-size:12px; margin:0 0 14px; opacity:.85; }
  /* superfície: húmus escuro com grade de cordas da quadra */
  #superficie { color:#f3e8d2;
    background:
      repeating-linear-gradient(90deg, rgba(247,234,210,.20) 0 2px, transparent 2px 92px),
      repeating-linear-gradient(0deg, rgba(247,234,210,.14) 0 2px, transparent 2px 64px),
      radial-gradient(circle at 18% 30%, #5a4126 0 3px, transparent 4px),
      radial-gradient(circle at 72% 62%, #5a4126 0 3px, transparent 4px),
      radial-gradient(circle at 44% 82%, #654a2b 0 2px, transparent 3px),
      #3d2b17; }
  #superficie.sobre { outline:3px dashed #f0c75e; outline-offset:-10px; }
  .estaca { display:inline-block; background:#f7ead2; color:#4c3115; font-family:ui-monospace,monospace;
            font-size:12px; padding:2px 9px; border-radius:2px; transform:rotate(-1.2deg);
            box-shadow:0 2px 3px rgba(0,0,0,.4); }
  textarea { width:100%; min-height:132px; margin-top:12px; padding:12px; resize:vertical;
             background:#fbf3dd; color:#2e1f10; border:2px solid #8a6134; border-radius:3px;
             font-family:ui-monospace,Menlo,Consolas,monospace; font-size:13px; line-height:1.5;
             box-shadow:inset 0 0 18px rgba(138,97,52,.25); }
  .linha { display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin-top:12px; }
  input[type=text] { padding:9px 11px; border:2px solid #8a6134; border-radius:3px;
                     background:#fbf3dd; font-family:ui-monospace,monospace; font-size:13px; }
  button, .caixote { font-family:Georgia,serif; font-size:15px; cursor:pointer;
                     border-radius:4px; padding:9px 16px; }
  .amostra { background:#e9dcc0; color:#4c3115; border:2px solid #8a6134; }
  .amostra:hover { background:#fff3da; }
  .caixote { background:#8a6134; color:#fff3da; border:2px solid #5d3f1c;
             box-shadow:inset 0 0 0 2px #a67c48; }
  input[type=file] { display:none; }
  #escovar { background:#b3541e; color:#fff7e8; border:2px solid #7c370f; font-size:17px;
             font-weight:bold; padding:11px 22px; box-shadow:0 3px 0 #7c370f; }
  #escovar:active { transform:translateY(2px); box-shadow:0 1px 0 #7c370f; }
  #escovar svg { vertical-align:-5px; margin-right:8px; }
  #aviso { font-family:ui-monospace,monospace; font-size:13px; min-height:18px; margin-top:10px; }
  /* varredura do pincel */
  #poeira { position:absolute; inset:0; pointer-events:none; opacity:0; overflow:hidden; }
  #poeira.ativo { opacity:1; }
  #poeira span { position:absolute; width:7px; height:7px; border-radius:50%;
                 background:#d9b878; animation:subir 1s ease-out forwards; }
  @keyframes subir { from{transform:translateY(26px);opacity:.95}
                     to{transform:translateY(-46px) translateX(18px);opacity:0} }
  /* camada I: argila — cacos com números incisos */
  #camada1 { background:
      radial-gradient(circle at 12% 24%, rgba(90,45,18,.35) 0 4px, transparent 5px),
      radial-gradient(circle at 84% 70%, rgba(90,45,18,.30) 0 5px, transparent 6px),
      radial-gradient(circle at 55% 40%, rgba(255,220,180,.25) 0 3px, transparent 4px),
      #a85b2a; color:#fff2df; }
  .cacos { display:flex; flex-wrap:wrap; gap:14px; }
  .caco { background:#c1703a; border:2px solid #7c3f16; padding:12px 18px 10px; min-width:128px;
          border-radius:46% 54% 52% 48% / 38% 42% 58% 62%; text-align:center;
          box-shadow:inset 0 -6px 10px rgba(90,45,18,.45), 0 3px 5px rgba(46,31,16,.35); }
  .caco:nth-child(2n){ transform:rotate(-1.6deg);} .caco:nth-child(3n){ transform:rotate(1.4deg);}
  .caco b { display:block; font-family:Georgia,serif; font-size:30px; line-height:1;
            text-shadow:0 1px 0 rgba(255,230,200,.6), 0 -1px 1px rgba(60,30,8,.7); }
  .caco span { font-family:ui-monospace,monospace; font-size:11px; letter-spacing:.4px; }
  /* camada II: areia — seixos de palavras e estrutura */
  #camada2 { background:
      radial-gradient(circle at 22% 18%, rgba(160,120,60,.35) 0 2px, transparent 3px),
      radial-gradient(circle at 68% 78%, rgba(160,120,60,.30) 0 2px, transparent 3px),
      radial-gradient(circle at 90% 30%, rgba(160,120,60,.28) 0 3px, transparent 4px),
      #d9b878; color:#43300f; }
  .seixos { display:flex; flex-wrap:wrap; gap:9px; align-items:center; margin-bottom:16px; }
  .seixo { background:#c8a45e; border:1.5px solid #9a7738; border-radius:50% 46% 54% 48%;
           padding:6px 14px; font-family:Georgia,serif; box-shadow:0 2px 3px rgba(90,64,20,.4); }
  .seixo small { font-family:ui-monospace,monospace; opacity:.75; }
  .estrutura { background:rgba(251,243,221,.75); border:1.5px solid #9a7738; border-radius:3px;
               padding:12px 16px; font-family:ui-monospace,Menlo,Consolas,monospace;
               font-size:13px; line-height:1.65; white-space:pre-wrap; word-break:break-word; }
  /* camada III: cascalho — etiquetas de artefato amarradas */
  #camada3 { background:
      radial-gradient(circle at 15% 30%, #8d8577 0 6px, transparent 7px),
      radial-gradient(circle at 78% 22%, #7b7263 0 8px, transparent 9px),
      radial-gradient(circle at 46% 74%, #948b7a 0 7px, transparent 8px),
      radial-gradient(circle at 92% 66%, #857c6b 0 5px, transparent 6px),
      #6f6455; color:#f5eedd; }
  .etiquetas { display:flex; flex-wrap:wrap; gap:12px; }
  .etiqueta { background:#fbf3dd; color:#43300f; padding:10px 14px 9px 26px; position:relative;
              border-radius:3px; transform:rotate(-1deg); box-shadow:0 3px 6px rgba(0,0,0,.35);
              font-family:ui-monospace,monospace; font-size:13px; max-width:100%;
              word-break:break-all; }
  .etiqueta:nth-child(2n){ transform:rotate(1.1deg); }
  .etiqueta:before { content:""; position:absolute; left:8px; top:50%; width:9px; height:9px;
                     margin-top:-5px; border-radius:50%; background:#6f6455;
                     box-shadow:inset 0 0 0 2px #b8a888; }
  .etiqueta b { display:block; font-family:Georgia,serif; font-size:12px; color:#8a4b1f;
                text-transform:uppercase; letter-spacing:.8px; }
  .vazio { font-family:Georgia,serif; font-style:italic; opacity:.9; }
  /* rocha mãe */
  #rocha { background:
      linear-gradient(115deg, transparent 46%, rgba(0,0,0,.35) 47%, transparent 49%),
      linear-gradient(64deg, transparent 68%, rgba(0,0,0,.30) 69%, transparent 71%),
      #4b4a47; color:#e8e4da; }
  #texto { background:#3a3936; border:1.5px solid #2b2a28; border-radius:3px; padding:14px 16px;
           font-family:ui-monospace,Menlo,Consolas,monospace; font-size:13px; line-height:1.6;
           white-space:pre-wrap; word-break:break-word; max-height:340px; overflow:auto; }
  #copiar { background:#e8e4da; color:#33322f; border:2px solid #2b2a28; margin-top:12px; }
  footer { max-width:1060px; margin:0 auto; padding:16px 6px 30px; color:#43300f;
           font-family:ui-monospace,monospace; font-size:12px; }
  button:focus-visible, input:focus-visible, textarea:focus-visible, .caixote:focus-visible {
    outline:3px solid #f0c75e; outline-offset:2px; }
  @media (max-width:720px){ .corte{grid-template-columns:1fr} .perfil{display:flex;flex-wrap:wrap}
    .perfil div{min-height:0;flex:1 1 40%} .placa h1{font-size:25px} }
</style>
</head>
<body>
<div class="ceu">
  <header class="placa">
    <h1>ARA 483 Extrator <small>quadra Q-483 · 127.0.0.1:4830</small></h1>
    <p>Escove a camada, leia o que o arquivo guardou.</p>
    <p class="ficha">txt · md · csv · json · zip · html · xml — tudo escavado na sua máquina, nada sai daqui.</p>
  </header>
</div>

<div class="corte">
  <nav class="perfil" aria-label="Perfil estratigráfico">
    <div data-alvo="superficie"><b>superfície</b><span class="prof">0 cm</span><br>o arquivo como chegou</div>
    <div data-alvo="camada1"><b>camada I · argila</b><span class="prof">−20 cm</span><br>contagens nos cacos</div>
    <div data-alvo="camada2"><b>camada II · areia</b><span class="prof">−45 cm</span><br>estrutura e seixos</div>
    <div data-alvo="camada3"><b>camada III · cascalho</b><span class="prof">−70 cm</span><br>artefatos etiquetados</div>
    <div data-alvo="rocha"><b>rocha mãe</b><span class="prof">−95 cm</span><br>texto extraído</div>
  </nav>

  <main class="trincheira">
    <section class="camada" id="superficie">
      <div id="poeira" aria-hidden="true"></div>
      <span class="estaca">superfície · grade da quadra</span>
      <h2>Deposite o arquivo na quadra</h2>
      <p class="legenda">cole o conteúdo, solte o arquivo sobre a grade ou abra um caixote do disco — zip é lido na memória, sem gravar nada.</p>
      <div class="linha" role="group" aria-label="Amostras de campo">
        <button class="amostra" data-amostra="caderno.md">caderno.md</button>
        <button class="amostra" data-amostra="inventario.csv">inventario.csv</button>
        <button class="amostra" data-amostra="catalogo.json">catalogo.json</button>
        <button class="amostra" data-amostra="pagina.html">pagina.html</button>
        <label class="caixote" for="arquivo" tabindex="0">abrir caixote (arquivo local)</label>
        <input type="file" id="arquivo" accept=".txt,.md,.markdown,.csv,.json,.zip,.html,.htm,.xml">
      </div>
      <textarea id="conteudo" aria-label="Conteúdo do arquivo" spellcheck="false"></textarea>
      <div class="linha">
        <label>nome do achado
          <input type="text" id="nome" value="caderno.md" size="18" aria-label="Nome do arquivo">
        </label>
        <button id="escovar">
          <svg width="26" height="18" viewBox="0 0 26 18" aria-hidden="true"><rect x="14" y="6" width="11" height="5" rx="2" fill="#8a6134"/><path d="M14 5 L3 2 L1 8 L3 15 L14 12 Z" fill="#e9dcc0"/><path d="M4 4 L13 7 M3 8 L13 9 M4 12 L13 11" stroke="#b8a888" stroke-width="1.4"/></svg>
          Escovar e extrair
        </button>
      </div>
      <p id="aviso" role="status"></p>
    </section>

    <section class="camada" id="camada1">
      <h2>Camada I — argila das contagens</h2>
      <p class="legenda" id="legenda1">números incisos nos cacos, depois da primeira escovada.</p>
      <div class="cacos" id="cacos"><p class="vazio">ainda soterrado…</p></div>
    </section>

    <section class="camada" id="camada2">
      <h2>Camada II — areia da estrutura</h2>
      <p class="legenda">seixos são as palavras mais frequentes; abaixo, o desenho da estrutura do arquivo.</p>
      <div class="seixos" id="seixos"><p class="vazio">nenhum seixo peneirado ainda.</p></div>
      <div class="estrutura" id="estrutura">—</div>
    </section>

    <section class="camada" id="camada3">
      <h2>Camada III — cascalho dos artefatos</h2>
      <p class="legenda">entidades simples etiquetadas: e-mails, URLs, datas, nomes, siglas e medidas.</p>
      <div class="etiquetas" id="etiquetas"><p class="vazio">nenhum artefato etiquetado ainda.</p></div>
    </section>

    <section class="camada" id="rocha">
      <h2>Rocha mãe — texto extraído</h2>
      <p class="legenda">o texto limpo, sem a terra da marcação.</p>
      <div id="texto">—</div>
      <button id="copiar">copiar texto extraído</button>
    </section>
  </main>
</div>
<footer>ARA 483 Extrator · ferramenta local e privada · servidor só em 127.0.0.1:4830 · MIT allyxzs</footer>

<script>
"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let base64Atual = null;   // zip (binário) viaja em base64 até o servidor local

async function carregarAmostra(nome) {
  const r = await fetch("/api/amostra?nome=" + encodeURIComponent(nome));
  const dados = await r.json();
  base64Atual = null;
  $("nome").value = nome;
  $("conteudo").value = dados.conteudo;
  escovar();
}

function poeira() {
  const caixa = $("poeira");
  caixa.innerHTML = "";
  for (let i = 0; i < 26; i++) {
    const g = document.createElement("span");
    g.style.left = (4 + Math.random() * 92) + "%";
    g.style.top = (30 + Math.random() * 55) + "%";
    g.style.animationDelay = (Math.random() * .35) + "s";
    caixa.appendChild(g);
  }
  caixa.classList.remove("ativo"); void caixa.offsetWidth; caixa.classList.add("ativo");
}

function desenharEstrutura(est) {
  const linhas = [];
  const andar = (obj, prefixo) => {
    for (const [chave, valor] of Object.entries(obj)) {
      if (Array.isArray(valor)) {
        linhas.push(prefixo + chave + ": " + (valor.length
          ? valor.map(v => typeof v === "object" ? JSON.stringify(v) : v).join(" · ")
          : "(vazio)"));
      } else if (valor && typeof valor === "object") {
        linhas.push(prefixo + chave + ": " +
          Object.entries(valor).map(([k, v]) => k + "×" + v).join(", "));
      } else {
        linhas.push(prefixo + chave + ": " + valor);
      }
    }
  };
  andar(est, "");
  return linhas.join("\n") || "—";
}

function mostrar(d) {
  const r = d.resumo;
  $("legenda1").textContent = d.nome + " [" + d.formato + "] · " + d.bytes +
    " bytes · codificação " + d.codificacao +
    (d.avisos.length ? " · avisos: " + d.avisos.join("; ") : "");
  const cacos = [[r.palavras,"palavras"],[r.palavras_unicas,"únicas"],[r.linhas,"linhas"],
                 [r.frases,"frases"],[r.entidades,"entidades"],[r.leitura_min,"min de leitura"]];
  $("cacos").innerHTML = cacos.map(([n, rotulo]) =>
    '<div class="caco"><b>' + esc(n) + "</b><span>" + esc(rotulo) + "</span></div>").join("");
  const maior = d.frequentes.length ? d.frequentes[0].ocorrencias : 1;
  $("seixos").innerHTML = d.frequentes.length ? d.frequentes.map(f =>
    '<span class="seixo" style="font-size:' + (13 + Math.round(9 * f.ocorrencias / maior)) +
    'px">' + esc(f.palavra) + " <small>×" + f.ocorrencias + "</small></span>").join("")
    : '<p class="vazio">nenhum seixo peneirado.</p>';
  $("estrutura").textContent = desenharEstrutura(d.estrutura);
  const rotulos = {emails:"e-mail", urls:"URL", datas:"data", nomes:"nome",
                   siglas:"sigla", medidas:"medida"};
  const etiquetas = [];
  for (const [tipo, lista] of Object.entries(d.entidades))
    for (const item of lista)
      etiquetas.push('<div class="etiqueta"><b>' + esc(rotulos[tipo] || tipo) +
        (item.ocorrencias > 1 ? " ×" + item.ocorrencias : "") + "</b>" +
        esc(item.valor) + "</div>");
  $("etiquetas").innerHTML = etiquetas.length ? etiquetas.join("")
    : '<p class="vazio">nenhum artefato nesta camada.</p>';
  $("texto").textContent = d.texto || "(sem texto extraível)";
}

async function escovar() {
  poeira();
  $("aviso").textContent = "escovando…";
  const corpo = base64Atual
    ? {nome: $("nome").value, conteudo_base64: base64Atual}
    : {nome: $("nome").value, conteudo: $("conteudo").value};
  try {
    const r = await fetch("/api/analisar", {method:"POST",
      headers:{"Content-Type":"application/json"}, body: JSON.stringify(corpo)});
    const dados = await r.json();
    if (!r.ok) { $("aviso").textContent = "⚠ " + (dados.erro || r.status); return; }
    mostrar(dados);
    $("aviso").textContent = "camada escovada: " + dados.resumo.palavras +
      " palavras e " + dados.resumo.entidades + " artefatos etiquetados.";
  } catch (e) {
    $("aviso").textContent = "⚠ servidor local não respondeu: " + e.message;
  }
}

function receberArquivo(arquivo) {
  if (!arquivo) return;
  $("nome").value = arquivo.name;
  const leitor = new FileReader();
  if (arquivo.name.toLowerCase().endsWith(".zip")) {
    leitor.onload = () => {
      const bytes = new Uint8Array(leitor.result);
      let binario = "";
      for (let i = 0; i < bytes.length; i += 8192)
        binario += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
      base64Atual = btoa(binario);
      $("conteudo").value = "(zip binário — será lido na memória pelo servidor local)";
      escovar();
    };
    leitor.readAsArrayBuffer(arquivo);
  } else {
    leitor.onload = () => { base64Atual = null; $("conteudo").value = leitor.result; escovar(); };
    leitor.readAsText(arquivo);
  }
}

document.querySelectorAll("[data-amostra]").forEach(b =>
  b.addEventListener("click", () => carregarAmostra(b.dataset.amostra)));
document.querySelectorAll(".perfil div").forEach(d =>
  d.addEventListener("click", () =>
    $(d.dataset.alvo).scrollIntoView({behavior:"smooth", block:"start"})));
$("escovar").addEventListener("click", escovar);
$("conteudo").addEventListener("input", () => { base64Atual = null; });
$("arquivo").addEventListener("change", e => receberArquivo(e.target.files[0]));
const superficie = $("superficie");
["dragover","dragenter"].forEach(ev => superficie.addEventListener(ev, e => {
  e.preventDefault(); superficie.classList.add("sobre"); }));
["dragleave","drop"].forEach(ev => superficie.addEventListener(ev, e => {
  e.preventDefault(); superficie.classList.remove("sobre"); }));
superficie.addEventListener("drop", e => receberArquivo(e.dataTransfer.files[0]));
$("copiar").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("texto").textContent);
  $("aviso").textContent = "texto extraído copiado da rocha mãe.";
});
carregarAmostra("caderno.md");
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------
# Servidor local (somente 127.0.0.1) e API JSON
# --------------------------------------------------------------------------

class Manipulador(BaseHTTPRequestHandler):
    server_version = f"ARA483/{VERSAO}"

    def log_message(self, formato, *args):  # silêncio: ferramenta de campo
        pass

    def _json(self, codigo: int, objeto: dict) -> None:
        corpo = json.dumps(objeto, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        from urllib.parse import parse_qs, urlparse
        rota = urlparse(self.path)
        if rota.path == "/":
            corpo = PAGINA.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
        elif rota.path == "/api/saude":
            self._json(200, {"ok": True, "servico": "ARA 483 Extrator",
                             "versao": VERSAO, "formatos": sorted(FORMATOS)})
        elif rota.path == "/api/demo":
            self._json(200, executar_demo())
        elif rota.path == "/api/amostra":
            nome = parse_qs(rota.query).get("nome", [""])[0]
            if nome in AMOSTRAS:
                self._json(200, {"nome": nome, "conteudo": AMOSTRAS[nome]})
            else:
                self._json(404, {"erro": f"amostra desconhecida: {nome}"})
        elif rota.path == "/api/analisar":
            self._json(405, {"erro": "use POST /api/analisar"})
        else:
            self._json(404, {"erro": f"rota não encontrada: {rota.path}"})

    def do_POST(self):
        from urllib.parse import urlparse
        if urlparse(self.path).path != "/api/analisar":
            self._json(404, {"erro": "rota não encontrada"})
            return
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            tamanho = 0
        if tamanho <= 0 or tamanho > LIMITE_BYTES * 2:
            self._json(400, {"erro": "corpo vazio ou grande demais"})
            return
        try:
            pedido = json.loads(self.rfile.read(tamanho).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._json(400, {"erro": "JSON inválido no corpo do pedido"})
            return
        if not isinstance(pedido, dict):
            self._json(400, {"erro": "o pedido deve ser um objeto JSON"})
            return
        try:
            if "caminho" in pedido:
                if not isinstance(pedido["caminho"], str) or not pedido["caminho"]:
                    raise ValueError("campo 'caminho' deve ser texto não vazio")
                resultado = analisar_caminho(pedido["caminho"])
            elif "conteudo_base64" in pedido:
                nome = pedido.get("nome", "arquivo.zip")
                dados = base64.b64decode(pedido["conteudo_base64"], validate=True)
                resultado = analisar_bytes(str(nome), dados)
            elif "conteudo" in pedido:
                if not isinstance(pedido["conteudo"], str):
                    raise ValueError("campo 'conteudo' deve ser texto")
                resultado = analisar_texto(str(pedido.get("nome", "documento.txt")),
                                           pedido["conteudo"])
            else:
                raise ValueError("informe 'conteudo', 'conteudo_base64' ou 'caminho'")
        except (ValueError, OSError) as erro:
            self._json(400, {"erro": str(erro)})
            return
        self._json(200, resultado)

    def _metodo_nao_permitido(self):
        self._json(405, {"erro": f"método {self.command} não permitido"})

    do_PUT = _metodo_nao_permitido
    do_DELETE = _metodo_nao_permitido
    do_PATCH = _metodo_nao_permitido


def servir(porta: int = PORTA_PADRAO) -> None:
    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Manipulador)
    print(f"ARA 483 Extrator escavando em http://127.0.0.1:{porta} (Ctrl+C para cobrir a quadra)")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nquadra coberta. até a próxima escavação.")
    finally:
        servidor.server_close()


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

AJUDA = """ARA 483 Extrator — escove a camada, leia o que o arquivo guardou.

Uso:
  python3 extrator.py demo                 demo determinística com 3 documentos
  python3 extrator.py analisar <arquivo>…  extrai texto, estrutura e entidades
  python3 extrator.py analisar --json <f>  idem, em JSON
  python3 extrator.py scan <pasta>         resume todos os arquivos suportados
  python3 extrator.py grafico [saida.svg]  gera o perfil SVG da demo
  python3 extrator.py serve [--porta N]    web local em 127.0.0.1:4830
  python3 extrator.py help                 esta ajuda

Formatos: txt, md, csv, json, zip, html, xml. Tudo local e privado:
nenhum dado sai da máquina e o zip é lido só na memória.
"""


def _resumo_cli(analise: dict) -> str:
    r = analise["resumo"]
    linhas = [f"▸ {analise['nome']} [{analise['formato']}] {analise['bytes']} bytes, "
              f"{r['palavras']} palavras ({r['palavras_unicas']} únicas), "
              f"{r['linhas']} linhas, {r['frases']} frases, {r['entidades']} entidades"]
    top = ", ".join(f"{f['palavra']}×{f['ocorrencias']}" for f in analise["frequentes"][:6])
    if top:
        linhas.append(f"  frequentes: {top}")
    for tipo, lista in analise["entidades"].items():
        if lista:
            linhas.append(f"  {tipo}: " + ", ".join(
                i["valor"] + (f" ×{i['ocorrencias']}" if i["ocorrencias"] > 1 else "")
                for i in lista))
    for aviso in analise["avisos"]:
        linhas.append(f"  aviso: {aviso}")
    linhas.append("  --- texto extraído ---")
    linhas.append(analise["texto"][:2000] or "(sem texto extraível)")
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("help", "--help", "-h"):
        print(AJUDA)
        return 0
    comando, resto = args[0], args[1:]
    try:
        if comando == "demo":
            print(texto_da_demo())
        elif comando == "grafico":
            destino = Path(resto[0]) if resto else Path("assets/grafico.svg")
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(gerar_grafico_svg(), encoding="utf-8")
            print(f"perfil gravado em {destino} ({destino.stat().st_size} bytes)")
        elif comando == "analisar":
            em_json = "--json" in resto
            arquivos = [a for a in resto if a != "--json"]
            if not arquivos:
                print("erro: informe ao menos um arquivo", file=sys.stderr)
                return 2
            analises = [analisar_caminho(a) for a in arquivos]
            if em_json:
                print(json.dumps(analises if len(analises) > 1 else analises[0],
                                 ensure_ascii=False, indent=2))
            else:
                print("\n\n".join(_resumo_cli(a) for a in analises))
        elif comando == "scan":
            if not resto:
                print("erro: informe a pasta", file=sys.stderr)
                return 2
            varredura = varrer_pasta(resto[0])
            for item in varredura["arquivos"]:
                print(f"{item['caminho']:<40} [{item['formato']}] "
                      f"{item['palavras']:>6} palavras  {item['entidades']:>3} entidades")
            for erro in varredura["erros"]:
                print(f"{erro['caminho']:<40} ERRO: {erro['erro']}")
            print(f"\n{len(varredura['arquivos'])} arquivos, "
                  f"{varredura['total_palavras']} palavras, "
                  f"{varredura['total_entidades']} entidades, "
                  f"{len(varredura['erros'])} erros")
        elif comando == "serve":
            porta = PORTA_PADRAO
            if "--porta" in resto:
                porta = int(resto[resto.index("--porta") + 1])
            servir(porta)
        else:
            print(f"erro: comando desconhecido: {comando}\n\n{AJUDA}", file=sys.stderr)
            return 2
    except (ValueError, OSError) as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
