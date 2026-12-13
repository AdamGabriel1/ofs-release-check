#!/usr/bin/env python3
"""Valida os projetos de primeiro nivel de uma raiz (ex.: linguagem-ofs/).

Checagens por projeto:
  ERRO  (bloqueante, exit 1): sem .git; sem arquivo de licenca; licenca do
        LICENSE diverge da declarada; licenca declarada de forma conflitante;
        versoes declaradas divergentes; arquivo versionado acima de 5 MB.
  AVISO (nao bloqueante): sem .gitignore; texto de licenca nao reconhecido;
        licenca declarada fora de Apache-2.0/MIT; licenca ou versao nao declaradas.

Heuristicas:
  - licenca do arquivo: texto de Apache-2.0 ("Apache License" + "Version 2.0")
    ou MIT ("MIT License" / "Permission is hereby granted, free of charge").
  - licenca declarada: campo "license" do package.json, "license =" do
    [package] do Cargo.toml e linhas com "licen" nos README*.
  - versao: VERSION (1a linha), "version" do package.json, version do [package]
    do Cargo.toml, e a primeira linha de README* com "versao"/"version" seguida
    de um numero X.Y.Z.
  - artefato: arquivo listado por `git ls-files` com tamanho > 5 MiB.

Uso: python3 ofs_release_check.py [--raiz DIR] [--saida ARQUIVO.md]
Somente biblioteca padrao. Exit 0 sem erros bloqueantes, 1 com erros, 2 uso invalido.
"""

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

LIMITE_ARTEFATO = 5 * 1024 * 1024
NOME_EXCLUIDO = "ofs-release-check"
ERRO = "ERRO"
AVISO = "AVISO"
LICENCAS_CONHECIDAS = ("Apache-2.0", "MIT")
CAMPOS = ("git", "licenca", "versao", "gitignore", "artefato")
TITULOS = {
    "git": ".git",
    "licenca": "Licenca",
    "versao": "Versao",
    "gitignore": ".gitignore",
    "artefato": "Artefatos",
}


@dataclass
class Achado:
    severidade: str
    campo: str
    mensagem: str


@dataclass
class Resultado:
    projeto: str
    tem_git: bool = False
    achados: List[Achado] = field(default_factory=list)
    detalhes: List[str] = field(default_factory=list)

    def add(self, severidade: str, campo: str, mensagem: str) -> None:
        self.achados.append(Achado(severidade, campo, mensagem))

    @property
    def bloqueado(self) -> bool:
        return any(a.severidade == ERRO for a in self.achados)

    @property
    def status(self) -> str:
        if self.bloqueado:
            return "BLOQUEADO"
        if any(a.severidade == AVISO for a in self.achados):
            return "AVISO"
        return "OK"

    def pior(self, campo: str) -> str:
        sev = [a.severidade for a in self.achados if a.campo == campo]
        if ERRO in sev:
            return ERRO
        if AVISO in sev:
            return AVISO
        return "OK"


def ler(arq: Path) -> Optional[str]:
    try:
        return arq.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def projetos(raiz: Path) -> List[Path]:
    return sorted(
        p for p in raiz.iterdir()
        if p.is_dir() and not p.name.startswith(".") and p.name != NOME_EXCLUIDO
    )


def licencas_de_arquivo(p: Path) -> List[Path]:
    return sorted(
        f for f in p.iterdir()
        if f.is_file() and f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING"))
    )


def identificar_licenca(texto: str) -> Optional[str]:
    if "Apache License" in texto and "Version 2.0" in texto:
        return "Apache-2.0"
    if "MIT License" in texto or "Permission is hereby granted, free of charge" in texto:
        return "MIT"
    return None


def normalizar_licenca(valor: str) -> Optional[str]:
    t = valor.lower()
    if "apache" in t:
        return "Apache-2.0"
    if re.search(r"\bmit\b", t):
        return "MIT"
    return valor.strip() or None


def licencas_declaradas(p: Path) -> List[Tuple[str, str]]:
    """Lista de (fonte, licenca). Licenca ja normalizada quando reconhecida."""
    saida: List[Tuple[str, str]] = []
    pkg = p / "package.json"
    if pkg.is_file():
        try:
            dados = json.loads(ler(pkg) or "{}")
            lic = dados.get("license")
            if isinstance(lic, dict):
                lic = lic.get("type")
            if isinstance(lic, str) and lic.strip():
                saida.append(("package.json", normalizar_licenca(lic)))
        except json.JSONDecodeError:
            pass
    cargo = p / "Cargo.toml"
    if cargo.is_file():
        m = re.search(r'^\s*license\s*=\s*"([^"]+)"', ler(cargo) or "", re.M)
        if m:
            saida.append(("Cargo.toml", normalizar_licenca(m.group(1))))
    for readme in sorted(p.glob("README*")):
        if not readme.is_file():
            continue
        for linha in (ler(readme) or "").splitlines():
            if "licen" not in linha.lower():
                continue
            if re.search(r"apache", linha, re.I):
                saida.append((readme.name, "Apache-2.0"))
            if re.search(r"\bmit\b", linha, re.I):
                saida.append((readme.name, "MIT"))
    return saida


def versao_cargo(texto: str) -> Optional[str]:
    secao = None
    for linha in texto.splitlines():
        s = linha.strip()
        m = re.match(r"^\[(.+?)\]", s)
        if m:
            secao = m.group(1).strip()
            continue
        if secao == "package":
            m = re.match(r'^version\s*=\s*"([^"]+)"', s)
            if m:
                return m.group(1)
    return None


def versao_readme(texto: str) -> Optional[str]:
    for linha in texto.splitlines():
        m = re.search(r"(?i)(?:vers[aã]o|version)\W{0,15}v?(\d+\.\d+\.\d+(?:[-+.\w]*\w)?)", linha)
        if m:
            return m.group(1)
    return None


def versoes_declaradas(p: Path) -> List[Tuple[str, str]]:
    saida: List[Tuple[str, str]] = []
    vf = p / "VERSION"
    if vf.is_file():
        for linha in (ler(vf) or "").splitlines():
            if linha.strip():
                saida.append(("VERSION", linha.strip()))
                break
    pkg = p / "package.json"
    if pkg.is_file():
        try:
            v = json.loads(ler(pkg) or "{}").get("version")
            if isinstance(v, str) and v.strip():
                saida.append(("package.json", v.strip()))
        except (json.JSONDecodeError, AttributeError):
            pass
    cargo = p / "Cargo.toml"
    if cargo.is_file():
        v = versao_cargo(ler(cargo) or "")
        if v:
            saida.append(("Cargo.toml", v))
    for readme in sorted(p.glob("README*")):
        if readme.is_file():
            v = versao_readme(ler(readme) or "")
            if v:
                saida.append((readme.name, v))
                break
    return [(f, v[1:] if v[:1] in "vV" and v[1:2].isdigit() else v) for f, v in saida]


def artefatos_grandes(p: Path) -> List[Tuple[str, int]]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(p), "ls-files", "-z"],
            capture_output=True, check=False,
        )
    except OSError as e:
        raise RuntimeError(str(e))
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace").strip() or "git ls-files falhou")
    grandes = []
    for nome in proc.stdout.decode("utf-8", "replace").split("\0"):
        if not nome:
            continue
        arq = p / nome
        if arq.is_file() and not arq.is_symlink():
            tam = arq.stat().st_size
            if tam > LIMITE_ARTEFATO:
                grandes.append((nome, tam))
    return grandes


def verificar(p: Path) -> Resultado:
    r = Resultado(p.name)

    # .git
    r.tem_git = (p / ".git").exists()
    if not r.tem_git:
        r.add(ERRO, "git", "sem diretorio .git (nao e repositorio versionado)")

    # licenca
    arquivos = licencas_de_arquivo(p)
    ids_arquivo: Dict[str, Optional[str]] = {f.name: identificar_licenca(ler(f) or "") for f in arquivos}
    distintas_arq = {v for v in ids_arquivo.values() if v}
    if not arquivos:
        r.add(ERRO, "licenca", "sem arquivo de licenca (LICENSE*, COPYING*)")
    for nome, lid in ids_arquivo.items():
        if lid is None:
            r.add(AVISO, "licenca", f"texto de {nome} nao identificado como Apache-2.0 ou MIT")
    if len(distintas_arq) > 1:
        r.add(ERRO, "licenca", f"arquivos de licenca diferentes entre si: {', '.join(sorted(distintas_arq))}")

    decl = licencas_declaradas(p)
    for fonte, lic in decl:
        if lic not in LICENCAS_CONHECIDAS:
            r.add(AVISO, "licenca", f"{fonte} declara licenca fora de Apache-2.0/MIT: {lic}")
    ids_decl = {lic for _, lic in decl if lic in LICENCAS_CONHECIDAS}
    if len(ids_decl) > 1:
        r.add(ERRO, "licenca", "licenca declarada de forma conflitante: "
              + ", ".join(f"{f}={l}" for f, l in decl if l in LICENCAS_CONHECIDAS))
    if arquivos and distintas_arq and ids_decl and distintas_arq != ids_decl:
        r.add(ERRO, "licenca", f"LICENSE ({', '.join(sorted(distintas_arq))}) diverge da declarada "
              f"({', '.join(sorted(ids_decl))})")
    if arquivos and distintas_arq and not decl:
        r.add(AVISO, "licenca", "licenca nao declarada em package.json, Cargo.toml ou README")
    r.detalhes.append("Licenca (arquivos): " + (", ".join(f"{k}={v or 'nao identificada'}" for k, v in ids_arquivo.items()) or "nenhum"))
    r.detalhes.append("Licenca (declarada): " + (", ".join(f"{f}={l}" for f, l in decl) or "nenhuma"))

    # versao
    vers = versoes_declaradas(p)
    if not vers:
        r.add(AVISO, "versao", "versao nao declarada em VERSION, package.json, Cargo.toml ou README")
    elif len({v for _, v in vers}) > 1:
        r.add(ERRO, "versao", "versoes divergentes: " + ", ".join(f"{f}={v}" for f, v in vers))
    r.detalhes.append("Versao (declarada): " + (", ".join(f"{f}={v}" for f, v in vers) or "nenhuma"))

    # .gitignore
    if not (p / ".gitignore").is_file():
        r.add(AVISO, "gitignore", "sem arquivo .gitignore")

    # artefatos grandes versionados
    if r.tem_git:
        try:
            for nome, tam in artefatos_grandes(p):
                r.add(ERRO, "artefato", f"arquivo versionado acima de 5 MB: {nome} ({tam / 1048576:.1f} MB)")
        except RuntimeError as e:
            r.add(AVISO, "artefato", f"nao foi possivel listar arquivos versionados: {e}")
    return r


def renderizar(raiz: Path, resultados: List[Resultado], quando: str) -> str:
    bloqueados = [r for r in resultados if r.bloqueado]
    avisos = sum(1 for r in resultados for a in r.achados if a.severidade == AVISO)
    erros = sum(1 for r in resultados for a in r.achados if a.severidade == ERRO)
    if bloqueados:
        geral = f"BLOQUEADO ({len(bloqueados)} projeto(s) com {erros} erro(s) bloqueante(s))"
    elif avisos:
        geral = f"APROVADO COM AVISOS ({avisos} aviso(s))"
    else:
        geral = "APROVADO"

    L = [
        "# Relatorio ofs-release-check", "",
        f"- Raiz: `{raiz}`",
        f"- Gerado em: {quando}",
        f"- Projetos verificados: {len(resultados)}",
        f"- Erros bloqueantes: {erros}",
        f"- Avisos: {avisos}", "",
        f"**Status geral:** {geral}", "",
        "## Matriz", "",
        "| Projeto | " + " | ".join(TITULOS[c] for c in CAMPOS) + " | Status |",
        "|---|" + "---|" * (len(CAMPOS) + 1),
    ]
    for r in resultados:
        celulas = []
        for c in CAMPOS:
            if c == "artefato" and not r.tem_git:
                celulas.append("N/A")
            else:
                celulas.append(r.pior(c))
        L.append(f"| {r.projeto} | " + " | ".join(celulas) + f" | {r.status} |")

    L += ["", "## Achados", ""]
    for r in resultados:
        L.append(f"### {r.projeto}")
        L.append("")
        if not r.achados:
            L.append("Nenhum achado.")
        for a in sorted(r.achados, key=lambda a: (a.severidade != ERRO, CAMPOS.index(a.campo))):
            L.append(f"- **{a.severidade}** [{TITULOS[a.campo]}] {a.mensagem}")
        L.append("")

    L += ["## Detalhes detectados", ""]
    for r in resultados:
        L.append(f"### {r.projeto}")
        L.append("")
        for d in r.detalhes:
            L.append(f"- {d}")
        L.append("")
    return "\n".join(L).rstrip() + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Checa os projetos de uma raiz antes de release.")
    ap.add_argument("--raiz", default=str(Path(__file__).resolve().parent.parent),
                    help="diretorio cujos subdiretorios sao os projetos (padrao: pai desta ferramenta)")
    ap.add_argument("--saida", help="arquivo Markdown de saida (padrao: stdout)")
    args = ap.parse_args(argv)

    raiz = Path(args.raiz).resolve()
    if not raiz.is_dir():
        print(f"erro: raiz nao e diretorio: {raiz}", file=sys.stderr)
        return 2

    resultados = [verificar(p) for p in projetos(raiz)]
    md = renderizar(raiz, resultados, datetime.now().strftime("%Y-%m-%d %H:%M"))
    if args.saida:
        Path(args.saida).write_text(md, encoding="utf-8")
    else:
        sys.stdout.write(md)

    bloqueados = sum(1 for r in resultados if r.bloqueado)
    print(f"{len(resultados)} projeto(s) verificado(s), {bloqueados} bloqueado(s)", file=sys.stderr)
    return 1 if bloqueados else 0


if __name__ == "__main__":
    sys.exit(main())
