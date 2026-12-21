ifeq ($(OS),Windows_NT)
PYTHON ?= python
VENV = .venv/Scripts/python.exe
else
PYTHON ?= python3
VENV = .venv/bin/python
endif

.PHONY: help setup dev test check build-local package test-package
help:
	@echo "setup dev test check build-local package test-package"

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
