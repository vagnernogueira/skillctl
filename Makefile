.DEFAULT_GOAL := help
.PHONY: help
help:
	@echo "help - Lista os alvos e seus parâmetros"
	@echo "install-cli - Instala o pacote oficial extraído em BUNDLE com VERSION e COMMIT"
	@echo "setup - Instala as dependências de desenvolvimento"
	@echo "dev - Exibe o uso do skillctl"
	@echo "test - Executa os testes"
	@echo "check - Executa testes e verificações do projeto"
	@echo "build-local - Gera e verifica o artefato local sem publicar"
	@echo "package - Gera o pacote em DIST com COMPONENT, VERSION e OUTPUT"
	@echo "test-package - Testa COMPONENT, VERSION e OUTPUT em DIST"

ifeq ($(OS),Windows_NT)
PYTHON ?= python
VENV = .venv/Scripts/python.exe
else
PYTHON ?= python3
VENV = .venv/bin/python
endif

.PHONY: setup dev test check build-local package test-package

setup: .venv/.ready
$(VENV):
	$(PYTHON) -m venv .venv
.venv/.ready: requirements.txt $(VENV)
	$(VENV) -m ensurepip --default-pip
	$(VENV) -m pip install --only-binary=:all: -r requirements.txt
	$(VENV) -c "from pathlib import Path; Path('.venv/.ready').touch()"

dev: setup
	$(VENV) -B skillctl.py --help

test: setup
	$(VENV) -B -m unittest discover -s tests

check: test
	$(VENV) -m compileall -q lifecycle skillctl.py install.py package_cli.py
	$(VENV) -B package_cli.py check

build-local:
	$(PYTHON) -B package_cli.py smoke

package test-package:
	$(PYTHON) -B package_cli.py $@

.PHONY: install-cli
install-cli:
	$(PYTHON) -I -B "$(BUNDLE)/install.py" --bundle --tag "v$(VERSION)" --commit "$(COMMIT)"
