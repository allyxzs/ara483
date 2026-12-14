#!/usr/bin/env python3
"""Testes do ARA 483 Extrator — só biblioteca padrão (unittest)."""

import base64
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import extrator  # noqa: E402


def valores(analise, tipo):
    return [item["valor"] for item in analise["entidades"][tipo]]


class TestFormatos(unittest.TestCase):
    def test_txt_conta_palavras_e_frases(self):
        a = extrator.analisar_texto("notas.txt", "A conta saiu. Maria Clara fotografou a peça!")
        self.assertEqual(a["formato"], "txt")
        self.assertEqual(a["resumo"]["palavras"], 8)
        self.assertEqual(a["resumo"]["frases"], 2)
        self.assertIn("Maria Clara", valores(a, "nomes"))

    def test_md_titulos_lista_e_links(self):
        a = extrator.analisar_texto(
            "caderno.md",
            "# Título\n\n- um\n- dois\n\nVeja [o mapa](https://example.org/mapa).\n")
        self.assertEqual(a["estrutura"]["titulos"],
                         [{"nivel": 1, "texto": "Título"}])
        self.assertEqual(a["estrutura"]["itens_de_lista"], 2)
        self.assertEqual(a["estrutura"]["links"][0]["destino"],
                         "https://example.org/mapa")
        self.assertNotIn("#", a["texto"])
        self.assertIn("https://example.org/mapa", valores(a, "urls"))

    def test_csv_ponto_e_virgula_e_celula_vazia(self):
        a = extrator.analisar_texto("dados.csv", "peca;material\nborda;cerâmica\nconta;\n")
        self.assertEqual(a["estrutura"]["delimitador"], ";")
        self.assertEqual(a["estrutura"]["colunas"], ["peca", "material"])
        self.assertEqual(a["estrutura"]["linhas_de_dados"], 2)
        self.assertEqual(a["estrutura"]["celulas_vazias"], 1)

    def test_json_caminhos_e_tipos(self):
        a = extrator.analisar_texto("c.json", '{"a": {"b": [1, "dois"]}, "c": true}')
        self.assertEqual(a["estrutura"]["tipo_raiz"], "dict")
        self.assertIn("a.b", a["estrutura"]["caminhos"])
        self.assertEqual(a["estrutura"]["tipos"]["str"], 1)
        self.assertIn("dois", a["texto"])

    def test_json_invalido_levanta_erro_claro(self):
        with self.assertRaisesRegex(ValueError, "JSON inválido"):
            extrator.analisar_texto("c.json", "{quebrado")

    def test_html_ignora_script_e_style(self):
        a = extrator.analisar_texto("pagina.html", extrator.AMOSTRAS["pagina.html"])
        self.assertEqual(a["estrutura"]["titulo_da_pagina"], "Diário de campo")
        self.assertNotIn("não entra", a["texto"])
        self.assertNotIn("color", a["texto"])
        self.assertIn("38 cm", valores(a, "medidas"))

    def test_xml_raiz_tags_e_atributos(self):
        a = extrator.analisar_texto(
            "diario.xml",
            '<diario sitio="Boa Vista"><achado material="osso">conta</achado></diario>')
        self.assertEqual(a["estrutura"]["elemento_raiz"], "diario")
        self.assertEqual(a["estrutura"]["tags"]["achado"], 1)
        self.assertEqual(a["estrutura"]["atributos"], 2)
        self.assertIn("conta", a["texto"])

    def test_xml_invalido_levanta_erro_claro(self):
        with self.assertRaisesRegex(ValueError, "XML inválido"):
            extrator.analisar_texto("x.xml", "<aberto>")

    def test_zip_lido_na_memoria_com_subdocumentos(self):
        memoria = io.BytesIO()
        with zipfile.ZipFile(memoria, "w") as z:
            z.writestr("notas.txt", "Maria Clara achou cerâmica a 45 cm.")
            z.writestr("dados.csv", "peca,material\nborda,cerâmica\n")
            z.writestr("foto.png", b"\x89PNG binario")
        a = extrator.analisar_bytes("campo.zip", memoria.getvalue())
        self.assertEqual(a["formato"], "zip")
        self.assertEqual(a["estrutura"]["total_de_arquivos"], 3)
        self.assertEqual(a["estrutura"]["arquivos_lidos"], 2)
        self.assertTrue(any("foto.png" in aviso for aviso in a["avisos"]))
        self.assertIn("Maria Clara", a["texto"])

    def test_zip_corrompido_levanta_erro_claro(self):
        with self.assertRaisesRegex(ValueError, "ZIP inválido"):
            extrator.analisar_bytes("campo.zip", b"isto nao e zip")

    def test_binario_e_limite_de_tamanho(self):
        with self.assertRaisesRegex(ValueError, "binário"):
            extrator.analisar_bytes("x.txt", b"abc\x00def")
        with self.assertRaisesRegex(ValueError, "limite"):
            extrator.analisar_bytes("x.txt", b"a" * (extrator.LIMITE_BYTES + 1))

    def test_latin1_eh_decodificado(self):
        a = extrator.analisar_bytes("antigo.txt", "cerâmica e quartzo".encode("latin-1"))
        self.assertEqual(a["codificacao"], "latin-1")
        self.assertIn("cerâmica", a["texto"])


class TestEntidadesEContagem(unittest.TestCase):
    def test_todos_os_tipos_de_entidade(self):
        a = extrator.analisar_texto(
            "notas.txt",
            "Em 14/12/2026 e 2026-12-15, Maria Clara da UFMG mediu 45 cm e 340 g; "
            "escreva para equipe@sitio.example ou veja https://example.org/q3.")
        self.assertEqual(valores(a, "emails"), ["equipe@sitio.example"])
        self.assertEqual(valores(a, "urls"), ["https://example.org/q3"])
        self.assertEqual(sorted(valores(a, "datas")), ["14/12/2026", "2026-12-15"])
        self.assertIn("Maria Clara", valores(a, "nomes"))
        self.assertIn("UFMG", valores(a, "siglas"))
        self.assertEqual(sorted(valores(a, "medidas")), ["340 g", "45 cm"])

    def test_nome_nao_atravessa_quebra_de_linha(self):
        a = extrator.analisar_texto("x.txt", "Boa Vista\nMaria Clara")
        self.assertEqual(sorted(valores(a, "nomes")), ["Boa Vista", "Maria Clara"])

    def test_frequentes_ignora_palavras_vazias(self):
        a = extrator.analisar_texto("x.txt", "a cerâmica e a cerâmica da quadra")
        self.assertEqual(a["frequentes"][0], {"palavra": "cerâmica", "ocorrencias": 2})

    def test_ocorrencias_sao_contadas(self):
        a = extrator.analisar_texto("x.txt", "UFMG UFMG UFMG")
        self.assertEqual(a["entidades"]["siglas"],
                         [{"valor": "UFMG", "ocorrencias": 3}])
        self.assertEqual(a["resumo"]["entidades"], 3)


class TestDemoEGrafico(unittest.TestCase):
    def test_demo_valores_ancora(self):
        demo = extrator.executar_demo()
        self.assertEqual(demo["totais"], {"documentos": 3, "palavras": 120,
                                          "entidades": 14, "caracteres": 706})
        caderno, inventario, catalogo = demo["documentos"]
        self.assertEqual((caderno["resumo"]["palavras"],
                          caderno["resumo"]["entidades"]), (81, 9))
        self.assertEqual((inventario["resumo"]["palavras"],
                          inventario["resumo"]["entidades"]), (26, 0))
        self.assertEqual((catalogo["resumo"]["palavras"],
                          catalogo["resumo"]["entidades"]), (13, 5))

    def test_demo_deterministica(self):
        self.assertEqual(extrator.texto_da_demo(), extrator.texto_da_demo())
        self.assertIn("120 palavras", extrator.texto_da_demo())

    def test_grafico_bate_byte_a_byte_com_o_asset(self):
        asset = (RAIZ / "assets" / "grafico.svg").read_bytes()
        self.assertEqual(extrator.gerar_grafico_svg().encode("utf-8"), asset)
        self.assertIn("120 palavras", asset.decode("utf-8"))


class TestScanECLI(unittest.TestCase):
    def test_scan_resume_pasta_e_ignora_ocultos(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            (raiz / "a.txt").write_text("Maria Clara escavou.", encoding="utf-8")
            (raiz / "b.md").write_text("# Título\n\ncerâmica cerâmica", encoding="utf-8")
            (raiz / ".oculto.txt").write_text("não entra", encoding="utf-8")
            (raiz / "foto.png").write_bytes(b"\x89PNG")
            varredura = extrator.varrer_pasta(raiz)
            self.assertEqual([f["caminho"] for f in varredura["arquivos"]],
                             ["a.txt", "b.md"])
            self.assertEqual(varredura["total_palavras"], 6)

    def test_cli_demo_help_e_erro(self):
        self.assertEqual(extrator.main(["demo"]), 0)
        self.assertEqual(extrator.main(["help"]), 0)
        self.assertEqual(extrator.main(["comando-que-nao-existe"]), 2)
        self.assertEqual(extrator.main(["analisar"]), 2)


class TestServidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servidor = ThreadingHTTPServer(("127.0.0.1", 0), extrator.Manipulador)
        cls.porta = cls.servidor.server_address[1]
        cls.fio = threading.Thread(target=cls.servidor.serve_forever, daemon=True)
        cls.fio.start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()

    def _pedir(self, rota, metodo="GET", corpo=None):
        dados = json.dumps(corpo).encode() if corpo is not None else None
        pedido = urllib.request.Request(
            f"http://127.0.0.1:{self.porta}{rota}", data=dados, method=metodo,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(pedido, timeout=5) as resposta:
                return resposta.status, resposta.read().decode("utf-8")
        except urllib.error.HTTPError as erro:
            return erro.code, erro.read().decode("utf-8")

    def test_pagina_e_saude(self):
        codigo, corpo = self._pedir("/")
        self.assertEqual(codigo, 200)
        self.assertIn("Escove a camada", corpo)
        self.assertIn("camada III", corpo)
        codigo, corpo = self._pedir("/api/saude")
        self.assertEqual(codigo, 200)
        self.assertTrue(json.loads(corpo)["ok"])

    def test_analisar_conteudo_e_base64(self):
        codigo, corpo = self._pedir("/api/analisar", "POST",
                                    {"nome": "x.txt", "conteudo": "Maria Clara escavou."})
        self.assertEqual(codigo, 200)
        self.assertEqual(json.loads(corpo)["resumo"]["palavras"], 3)
        memoria = io.BytesIO()
        with zipfile.ZipFile(memoria, "w") as z:
            z.writestr("a.txt", "cerâmica antiga")
        codigo, corpo = self._pedir("/api/analisar", "POST", {
            "nome": "campo.zip",
            "conteudo_base64": base64.b64encode(memoria.getvalue()).decode()})
        self.assertEqual(codigo, 200)
        self.assertEqual(json.loads(corpo)["estrutura"]["arquivos_lidos"], 1)

    def test_erros_400_404_405(self):
        self.assertEqual(self._pedir("/api/analisar", "POST", {"nome": "x.txt"})[0], 400)
        self.assertEqual(self._pedir("/api/analisar", "POST",
                                     {"nome": "x.json", "conteudo": "{quebrado"})[0], 400)
        self.assertEqual(self._pedir("/rota-que-nao-existe")[0], 404)
        self.assertEqual(self._pedir("/api/amostra?nome=nada.txt")[0], 404)
        self.assertEqual(self._pedir("/api/analisar")[0], 405)
        self.assertEqual(self._pedir("/api/saude", "DELETE")[0], 405)

    def test_demo_e_amostra_via_api(self):
        codigo, corpo = self._pedir("/api/demo")
        self.assertEqual(codigo, 200)
        self.assertEqual(json.loads(corpo)["totais"]["palavras"], 120)
        codigo, corpo = self._pedir("/api/amostra?nome=caderno.md")
        self.assertEqual(codigo, 200)
        self.assertIn("Sítio Boa Vista", json.loads(corpo)["conteudo"])


if __name__ == "__main__":
    unittest.main()
