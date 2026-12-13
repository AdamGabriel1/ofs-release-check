"""Testes com fixtures bom/ruim. Rodar: python3 -m unittest discover -s tests -v"""

import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import ofs_release_check as orc  # noqa: E402

FIX = HERE / "fixtures"


def preparar(origem: Path, destino: Path, git: bool = True) -> Path:
    """Copia a fixture; git init + git add para que git ls-files a enxergue."""
    shutil.copytree(origem, destino)
    if git:
        subprocess.run(["git", "init", "-q", str(destino)], check=True)
        subprocess.run(["git", "-C", str(destino), "add", "-A"], check=True)
    return destino


class Fixtures(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def verificar(self, grupo: str, nome: str, git: bool = True) -> orc.Resultado:
        p = preparar(FIX / grupo / nome, self.tmp / grupo / nome, git)
        return orc.verificar(p)

    def mensagens(self, r):
        return [a.mensagem for a in r.achados if a.severidade == orc.ERRO]

    def test_bom_projeto_apache_sem_erros(self):
        r = self.verificar("bom", "projeto-apache")
        self.assertFalse(r.bloqueado, self.mensagens(r))

    def test_bom_projeto_mit_sem_erros(self):
        r = self.verificar("bom", "projeto-mit")
        self.assertFalse(r.bloqueado, self.mensagens(r))
        self.assertEqual(r.status, "OK", [a.mensagem for a in r.achados])

    def test_ruim_sem_git(self):
        r = self.verificar("ruim", "sem-git", git=False)
        self.assertTrue(any("sem diretorio .git" in m for m in self.mensagens(r)))

    def test_ruim_sem_licenca(self):
        r = self.verificar("ruim", "sem-licenca")
        self.assertTrue(any("sem arquivo de licenca" in m for m in self.mensagens(r)))

    def test_ruim_licenca_divergente(self):
        r = self.verificar("ruim", "licenca-divergente")
        self.assertTrue(any("diverge da declarada" in m for m in self.mensagens(r)))

    def test_ruim_versao_divergente(self):
        r = self.verificar("ruim", "versao-divergente")
        self.assertTrue(any("versoes divergentes" in m for m in self.mensagens(r)))

    def test_ruim_sem_gitignore_e_so_aviso(self):
        r = self.verificar("ruim", "sem-gitignore")
        self.assertFalse(r.bloqueado, self.mensagens(r))
        self.assertTrue(any(a.campo == "gitignore" for a in r.achados))

    def test_ruim_artefato_grande(self):
        destino = preparar(FIX / "ruim" / "artefato-grande", self.tmp / "artefato-grande")
        (destino / "dados.bin").write_bytes(b"\0" * (orc.LIMITE_ARTEFATO + 1))
        subprocess.run(["git", "-C", str(destino), "add", "-A"], check=True)
        r = orc.verificar(destino)
        self.assertTrue(any("acima de 5 MB" in m for m in self.mensagens(r)))

    def test_main_codigo_de_saida(self):
        raiz_ok = self.tmp / "raiz-ok"
        raiz_ok.mkdir()
        for nome in ("projeto-apache", "projeto-mit"):
            preparar(FIX / "bom" / nome, raiz_ok / nome)
        raiz_ruim = self.tmp / "raiz-ruim"
        raiz_ruim.mkdir()
        preparar(FIX / "ruim" / "versao-divergente", raiz_ruim / "versao-divergente")
        saida = self.tmp / "relatorio.md"
        with redirect_stderr(io.StringIO()):
            self.assertEqual(orc.main(["--raiz", str(raiz_ok), "--saida", str(saida)]), 0)
            self.assertEqual(orc.main(["--raiz", str(raiz_ruim), "--saida", str(saida)]), 1)
        self.assertIn("BLOQUEADO", saida.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
