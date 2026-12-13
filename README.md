# ofs-release-check

Ferramenta de linha de comando que verifica os projetos de primeiro nivel de uma raiz (por padrao, o diretorio pai desta ferramenta, `linguagem-ofs/`) antes de um release.

## Proposito

Para cada subdiretorio da raiz, checa:

- **.git** presente (ERRO se ausente);
- **Licenca**: arquivo de licenca reconhecido (Apache-2.0 ou MIT), licenca declarada em `package.json`, `Cargo.toml` ou `README*` consistente com o arquivo (ERRO se divergente);
- **Versao**: `VERSION`, `package.json`, `Cargo.toml` e `README*` com a mesma versao (AVISO/ERRO conforme o caso);
- **.gitignore** presente (AVISO);
- **Artefatos**: arquivos versionados acima de 5 MiB (ERRO).

Gera um relatorio Markdown com matriz de status por projeto e detalhes detectados. Usa apenas a biblioteca padrao do Python.

## Como rodar

```sh
python3 ofs_release_check.py                      # raiz padrao, relatorio no stdout
python3 ofs_release_check.py --raiz DIR           # outra raiz
python3 ofs_release_check.py --saida relatorio.md # grava em arquivo
```

Codigo de saida: `0` sem erros bloqueantes, `1` com erros bloqueantes, `2` uso invalido (raiz inexistente).

## Como testar

```sh
python3 -m pytest -q
# ou, sem pytest:
python3 -m unittest discover -s tests -v
```

Os testes usam fixtures em `tests/fixtures/` (casos `bom` e `ruim`).

## Limites

- Analisa apenas o primeiro nivel da raiz.
- Deteccao de licenca e versao por heuristica de texto e regex; nao interpreta SPDX completo nem outros formatos de manifesto.
- Licenca reconhecida apenas: Apache-2.0 e MIT. Outras geram AVISO.
- A checagem de artefatos depende de `git ls-files`; sem git o projeto e reportado como ERRO em `.git`.
- Nao corrige nada: apenas reporta.
