# Changelog

## 1.0.0 — 2026-12-14

- Primeira escavação: extração de texto e estrutura de txt, md, csv, json,
  zip (lido só na memória), html e xml, 100% local e só com a biblioteca
  padrão do Python.
- Contagem de palavras, palavras frequentes e entidades simples (e-mails,
  URLs, datas, nomes próprios, siglas e medidas).
- CLI com `demo` determinística, `analisar`, `scan`, `grafico`, `serve` e `help`.
- Interface web de escavação arqueológica em 127.0.0.1:4830, com perfil
  estratigráfico, grade de cordas, pincel e etiquetas de artefatos.
- API JSON com respostas 200/400/404/405.
- 25 testes automatizados, incluindo o gráfico SVG conferido byte a byte.
