.PHONY: demo serve test grafico assets scan clean

demo:
	python3 extrator.py demo

serve:
	python3 extrator.py serve

test:
	python3 -m unittest discover -s tests -v

grafico:
	python3 extrator.py grafico assets/grafico.svg

assets:
	python3 tools/gerar_assets.py

scan:
	python3 extrator.py scan exemplos

clean:
	rm -rf __pycache__ tests/__pycache__ tools/__pycache__
