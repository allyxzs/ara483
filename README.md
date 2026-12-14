<p align="center"><img src="assets/logo.svg" alt="Logo do ARA 483 Extrator: pincel escovando camadas de terra" width="180"></p>

<h1 align="center">ARA 483 Extrator</h1>

<p align="center"><em>Escove a camada, leia o que o arquivo guardou.</em></p>

<p align="center"><img src="assets/demo.gif" alt="Demonstração do Extrator: o pincel varre a superfície e revela contagens, palavras frequentes e artefatos etiquetados" width="820"></p>

O **Extrator** é uma escavação arqueológica para os seus arquivos locais: ele
abre **txt, md, csv, json, zip, html e xml**, retira a terra da marcação e
entrega o **texto limpo**, a **estrutura** de cada formato, a **contagem de
palavras** e os **artefatos** encontrados no caminho — e-mails, URLs, datas,
nomes próprios, siglas e medidas, cada um com sua etiqueta.

Tudo acontece **na sua máquina**: ferramenta 100% local e privada, em
português, só com a biblioteca padrão do Python. Nenhum dado é mandado para a
nuvem, nenhuma URL encontrada num documento é acessada, e o servidor web
escuta apenas em `127.0.0.1:4830`. O conteúdo de um zip é lido **só na
memória** — nada é extraído para o disco.

<p align="center"><img src="assets/print.png" alt="Print da escavação: placa de madeira, perfil estratigráfico e camadas de argila, areia, cascalho e rocha mãe" width="820"></p>

## A escavação (interface web)

A interface é o corte de uma trincheira de escavação, não um painel genérico:

- **Placa de madeira** pregada no céu da quadra Q-483, com o slogan entalhado.
- **Perfil estratigráfico** à esquerda, com profundidades (0 cm a −95 cm) —
  clique numa camada para descer até ela.
- **Superfície** de húmus escuro com a **grade de cordas** da quadra: cole o
  conteúdo, solte o arquivo sobre a grade, abra um “caixote” do disco ou
  carregue uma amostra de campo (`caderno.md`, `inventario.csv`,
  `catalogo.json`, `pagina.html`).
- O botão **“Escovar e extrair”** traz o pincel desenhado à mão; ao escovar,
  a poeira sobe e as camadas aparecem.
- **Camada I · argila** — as contagens incisas em **cacos de cerâmica**
  (palavras, únicas, linhas, frases, entidades, minutos de leitura).
- **Camada II · areia** — as palavras mais frequentes viram **seixos** de
  tamanhos proporcionais, acima do desenho da estrutura do arquivo.
- **Camada III · cascalho** — cada entidade vira uma **etiqueta de artefato**
  amarrada pelo furo, com tipo e valor.
- **Rocha mãe** — o texto extraído, pronto para copiar.

Sem fontes nem CDN externos: tipografia do sistema (Georgia, Verdana e
monoespaçada de ficha de campo), CSS e SVG desenhados à mão, tudo offline.

## O que cada formato revela

| Formato | Texto extraído | Estrutura levantada |
|---|---|---|
| `.txt` | o próprio texto | parágrafos |
| `.md` | texto sem marcação, links viram o rótulo | títulos com nível, links, itens de lista, blocos de código |
| `.csv` | células unidas por `·` | colunas, linhas de dados, delimitador detectado (`,` `;` tab `\|`), células vazias |
| `.json` | valores escalares, um por linha | caminhos (`pecas[0].material`), profundidade, contagem por tipo |
| `.zip` | texto dos arquivos internos suportados | inventário, quantos foram lidos, subdocumentos com palavras, avisos |
| `.html` | texto visível (sem `script`/`style`) | título da página, títulos, links, contagem de tags |
| `.xml` | textos e valores de atributos | elemento raiz, contagem de tags, total de elementos e atributos |

Para todos: caracteres, palavras, palavras únicas, linhas, parágrafos, frases,
tempo estimado de leitura (200 palavras/min), palavras frequentes (sem
palavras vazias do português) e entidades simples com ocorrências:
**e-mails, URLs** (incluindo destinos de links de md/html), **datas**
(`14/12/2026` e `2026-12-14`), **nomes próprios** compostos, **siglas** e
**medidas** (`45 cm`, `340 g`).

## Como rodar

Requer apenas Python 3.10+ (biblioteca padrão; Pillow só para regerar os
assets visuais).

```sh
python3 extrator.py demo                 # demo determinística
python3 extrator.py serve                # web em http://127.0.0.1:4830
./run.sh serve                           # idem, pelo lançador
python3 extrator.py analisar exemplos/caderno.md
python3 extrator.py analisar --json exemplos/catalogo.json
python3 extrator.py scan exemplos        # resume a pasta inteira
python3 extrator.py grafico              # regera assets/grafico.svg
python3 extrator.py help
make test                                # 25 testes
```

## Exemplos reais (valores conferidos)

A demo escava três documentos de campo embutidos no código — determinística,
sem depender de relógio, git ou data de checkout:

```text
$ python3 extrator.py demo
ARA 483 Extrator — demo determinística (3 documentos de campo)

▸ caderno.md [md] — 81 palavras, 60 únicas, 9 entidades, 7 linhas
  frequentes: quadra×3, equipe×2, example×2, sítio×1
  artefatos: emails: equipe@sitio.example; urls: https://example.org/quadra-q3; datas: 14/12/2026; nomes: Maria Clara; nomes: Sítio Boa Vista; siglas: UFMG; medidas: 12 cm; medidas: 340 g; medidas: 45 cm
▸ inventario.csv [csv] — 26 palavras, 23 únicas, 0 entidades, 5 linhas
  frequentes: cerâmica×2, peca×1, material×1, profundidade×1
  artefatos: nenhum
▸ catalogo.json [json] — 13 palavras, 13 únicas, 5 entidades, 11 linhas
  frequentes: boa×1, vista×1, maria×1, clara×1
  artefatos: datas: 2026-12-14; nomes: Boa Vista; nomes: Maria Clara; siglas: BV-001; siglas: BV-002

Total escavado: 3 documentos, 120 palavras, 14 entidades, 706 caracteres de texto.
```

Varrendo a pasta de exemplos que acompanha o projeto:

```text
$ python3 extrator.py scan exemplos
caderno.md                               [md]     81 palavras    9 entidades
catalogo.json                            [json]     13 palavras    5 entidades
diario.xml                               [xml]     16 palavras    3 entidades
inventario.csv                           [csv]     26 palavras    0 entidades
notas.txt                                [txt]     36 palavras    4 entidades
pagina.html                              [html]     20 palavras    2 entidades

6 arquivos, 192 palavras, 23 entidades, 0 erros
```

E um arquivo avulso, com os artefatos etiquetados:

```text
$ python3 extrator.py analisar exemplos/notas.txt
▸ notas.txt [txt] 202 bytes, 36 palavras (32 únicas), 2 linhas, 4 frases, 4 entidades
  frequentes: notas×1, campo×1, quadra×1, conta×1, osso×1, saiu×1
  emails: equipe@sitio.example
  nomes: Maria Clara
  siglas: BV-003
  medidas: 38 cm
```

<p align="center"><img src="assets/grafico.svg" alt="Gráfico do perfil da demo: palavras e entidades por documento, uma camada por arquivo" width="820"></p>

O gráfico acima é gerado pelo próprio código (`python3 extrator.py grafico`) e
conferido **byte a byte** contra `assets/grafico.svg` nos testes e no CI.

## Web e API JSON

Com `python3 extrator.py serve`, a escavação abre em
`http://127.0.0.1:4830` (só loopback; `--porta N` muda a porta, nunca o
endereço). A API responde JSON com `200`, `400` (pedido ou arquivo inválido),
`404` (rota/amostra desconhecida) e `405` (método errado):

| Rota | O que faz |
|---|---|
| `GET /` | a interface da escavação |
| `GET /api/saude` | `{ok, servico, versao, formatos}` |
| `GET /api/demo` | a demo completa (totais: 3 documentos, 120 palavras, 14 entidades) |
| `GET /api/amostra?nome=caderno.md` | conteúdo de uma amostra de campo |
| `POST /api/analisar` | analisa `{nome, conteudo}`, `{nome, conteudo_base64}` (zip) ou `{caminho}` (arquivo local) |

```sh
curl -s -X POST http://127.0.0.1:4830/api/analisar \
  -H 'Content-Type: application/json' \
  -d '{"nome":"notas.txt","conteudo":"Maria Clara mediu 45 cm em 14/12/2026."}'
# → {"nome": "notas.txt", "formato": "txt", ..., "resumo": {"palavras": 9,
#    "entidades": 3, ...}, "entidades": {"datas": [{"valor": "14/12/2026",
#    "ocorrencias": 1}], "nomes": [{"valor": "Maria Clara", ...}],
#    "medidas": [{"valor": "45 cm", ...}]}, ...}
```

Como a API aceita `caminho` de arquivo local, ela é propositalmente
**só-loopback**: quem não está na sua máquina não alcança a quadra.

## Testes

```sh
make test   # ou: python3 -m unittest discover -s tests -v
```

**25 testes**, todos com a biblioteca padrão, cobrindo: cada formato
(inclusive CSV com `;`, HTML sem script/style, XML com atributos e zip lido na
memória com avisos), erros claros para JSON/XML/ZIP inválidos, binário e
limite de tamanho, decodificação Latin-1, os seis tipos de entidade, nomes que
não atravessam quebra de linha, os valores-âncora da demo (120 palavras, 14
entidades, 706 caracteres), o gráfico byte a byte, o `scan` ignorando ocultos
e o servidor real respondendo 200/400/404/405. O CI roda em `ubuntu-24.04`
com Python 3.12.

## Estrutura

```text
ara483/
├── extrator.py            # núcleo, CLI, servidor e a interface da escavação
├── run.sh                 # lançador (./run.sh serve)
├── exemplos/              # caderno.md, inventario.csv, catalogo.json,
│                          # pagina.html, diario.xml, notas.txt
├── assets/
│   ├── logo.svg           # pincel sobre as camadas
│   ├── demo.gif           # 820×460, o pincel revelando as camadas
│   ├── print.png          # 820×460, a escavação completa
│   └── grafico.svg        # perfil da demo, gerado pelo código
├── tools/gerar_assets.py  # desenha print.png e demo.gif com PIL
├── tests/test_extrator.py # 25 testes (unittest)
├── Makefile · CHANGELOG.md · LICENSE (MIT)
└── .github/workflows/ci.yml
```

## Limitações honestas

- **Entidades são expressões regulares, não NER**: nomes só são achados quando
  compostos e capitalizados (“Maria Clara”, “Sítio Boa Vista”); um nome
  sozinho no começo da frase pode escapar, e códigos como `BV-003` contam
  como sigla. É uma peneira, não um laboratório.
- **Sem PDF, DOCX, imagens ou OCR** — só os sete formatos de texto/zip acima.
  Arquivo binário é recusado com erro claro.
- **Limites de segurança**: 5 MiB por arquivo; num zip, até 20 arquivos
  internos de até 1 MiB cada (o resto vira aviso, nunca gravação em disco).
- **CSV** assume a primeira linha como cabeçalho; **JSON** extrai os valores
  escalares (as chaves vivem na estrutura); **HTML** não executa JavaScript —
  página que só existe depois do script vem vazia, como deve ser numa
  ferramenta que não chama a rede.
- **Codificação**: tenta UTF-8 (com/sem BOM) e cai para Latin-1; um arquivo
  em outra codificação pode sair com acentos trocados.
- O tempo de leitura é uma estimativa simples (200 palavras/min).

## Licença

MIT © 2026 allyxzs — veja [LICENSE](LICENSE).
