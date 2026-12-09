"""
Tests de la interfaz de línea de comandos (rsfc.main).

Comprueban que el CLI distingue entre combinaciones de opciones válidas e
inválidas ANTES de lanzar la evaluación. ``start_assessment`` siempre está
mockeado: aquí solo nos interesa qué llega (o no llega) al núcleo.
"""

import json
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from rsfc.main import main
from rsfc.utils.exceptions import GithubRateLimitExceeded, RepositoryNotFoundError

REPO = "https://github.com/owner/repo"
FAKE_ASSESSMENT = {"checks": [{"test_id": "RSFC-01-1", "output": "true"}]}
FAKE_TABLE = "+---- tabla ----+"


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def mock_assessment():
    """Mockea el núcleo para que el CLI no haga nada real."""
    with patch(
        "rsfc.rsfc_core.start_assessment",
        return_value=(FAKE_ASSESSMENT, FAKE_TABLE),
    ) as m:
        yield m


@pytest.fixture
def local_repo(tmp_path):
    d = tmp_path / "mi_repo"
    d.mkdir()
    return str(d)


# --------------------------------------------------------------------------- #
# Combinaciones INVÁLIDAS: deben fallar con UsageError (exit code 2)
# y no llegar nunca a start_assessment.
# --------------------------------------------------------------------------- #
class TestInvalidInputs:

    def test_sin_repo_ni_local(self, runner, mock_assessment):
        result = runner.invoke(main, [])
        assert result.exit_code == 2
        assert "Either '--repo' or '--local' must be passed" in result.output
        mock_assessment.assert_not_called()

    def test_repo_y_local_a_la_vez(self, runner, mock_assessment, local_repo):
        result = runner.invoke(main, ["--repo", REPO, "--local", local_repo])
        assert result.exit_code == 2
        assert "at the same time" in result.output
        mock_assessment.assert_not_called()

    @pytest.mark.parametrize(
        "remote_opt",
        [["-b", "develop"], ["-v", "v1.0.0"], ["-t", "ghp_token"]],
        ids=["branch", "tag", "token"],
    )
    def test_opciones_remotas_con_local(self, runner, mock_assessment, local_repo, remote_opt):
        result = runner.invoke(main, ["--local", local_repo, *remote_opt])
        assert result.exit_code == 2
        assert "cannot be used with '--local'" in result.output
        mock_assessment.assert_not_called()

    def test_branch_y_tag_a_la_vez(self, runner, mock_assessment):
        result = runner.invoke(main, ["--repo", REPO, "-b", "main", "-v", "v1.0"])
        assert result.exit_code == 2
        assert "'-b' and '-v'" in result.output
        mock_assessment.assert_not_called()

    def test_local_ruta_inexistente(self, runner, mock_assessment, tmp_path):
        result = runner.invoke(main, ["--local", str(tmp_path / "no_existe")])
        assert result.exit_code == 2
        assert "does not exist" in result.output
        mock_assessment.assert_not_called()

    def test_local_es_un_fichero(self, runner, mock_assessment, tmp_path):
        f = tmp_path / "fichero.txt"
        f.write_text("hola")
        result = runner.invoke(main, ["--local", str(f)])
        assert result.exit_code == 2
        assert "is a file" in result.output
        mock_assessment.assert_not_called()

    def test_metadata_inexistente(self, runner, mock_assessment, tmp_path):
        result = runner.invoke(
            main, ["--repo", REPO, "--metadata", str(tmp_path / "nope.json")]
        )
        assert result.exit_code == 2
        mock_assessment.assert_not_called()

    def test_metadata_es_un_directorio(self, runner, mock_assessment, tmp_path):
        result = runner.invoke(main, ["--repo", REPO, "--metadata", str(tmp_path)])
        assert result.exit_code == 2
        assert "is a directory" in result.output
        mock_assessment.assert_not_called()

    def test_opcion_desconocida(self, runner, mock_assessment):
        result = runner.invoke(main, ["--repo", REPO, "--no-existe"])
        assert result.exit_code == 2
        mock_assessment.assert_not_called()


# --------------------------------------------------------------------------- #
# Combinaciones VÁLIDAS: llegan a start_assessment con los argumentos correctos
# --------------------------------------------------------------------------- #
class TestValidInputs:

    def test_repo_remoto_minimo(self, runner, mock_assessment):
        result = runner.invoke(main, ["--repo", REPO])
        assert result.exit_code == 0, result.output
        mock_assessment.assert_called_once_with(
            REPO, None, None, False, None, None, None, False, "remote"
        )

    def test_repo_remoto_con_todas_las_opciones(self, runner, mock_assessment, tmp_path):
        md = tmp_path / "somef.json"
        md.write_text("{}")
        result = runner.invoke(
            main,
            ["--repo", REPO, "-b", "dev", "--ftr", "--id", "RSFC-01-1",
             "--metadata", str(md), "-t", "tok", "-s"],
        )
        assert result.exit_code == 0, result.output
        mock_assessment.assert_called_once_with(
            REPO, "dev", None, True, "RSFC-01-1", str(md), "tok", True, "remote"
        )

    def test_repo_con_tag(self, runner, mock_assessment):
        result = runner.invoke(main, ["--repo", REPO, "-v", "v2.0.0"])
        assert result.exit_code == 0
        assert mock_assessment.call_args.args[2] == "v2.0.0"

    def test_local(self, runner, mock_assessment, local_repo):
        result = runner.invoke(main, ["--local", local_repo])
        assert result.exit_code == 0, result.output
        args = mock_assessment.call_args.args
        assert args[0] == local_repo
        assert args[-1] == "local"

    def test_se_quita_el_sufijo_git(self, runner, mock_assessment):
        result = runner.invoke(main, ["--repo", REPO + ".git"])
        assert result.exit_code == 0
        assert mock_assessment.call_args.args[0] == REPO

    def test_w3id_se_resuelve(self, runner, mock_assessment):
        with patch(
            "rsfc.utils.rsfc_helpers.resolve_w3id", return_value=REPO + ".git"
        ) as resolve:
            result = runner.invoke(main, ["--repo", "https://w3id.org/mi-soft"])
        assert result.exit_code == 0
        resolve.assert_called_once_with("https://w3id.org/mi-soft")
        assert mock_assessment.call_args.args[0] == REPO


# --------------------------------------------------------------------------- #
# Salida y errores del núcleo
# --------------------------------------------------------------------------- #
class TestOutputAndErrors:

    def test_guarda_el_json_y_muestra_la_tabla(self, runner, mock_assessment, isolated_cwd):
        result = runner.invoke(main, ["--repo", REPO])
        assert result.exit_code == 0
        out = isolated_cwd / "rsfc_output" / "rsfc_assessment.json"
        assert json.loads(out.read_text()) == FAKE_ASSESSMENT
        assert FAKE_TABLE in result.output

    def test_sobrescribe_un_json_anterior(self, runner, mock_assessment, isolated_cwd):
        out_dir = isolated_cwd / "rsfc_output"
        out_dir.mkdir()
        (out_dir / "rsfc_assessment.json").write_text('{"viejo": true}')
        runner.invoke(main, ["--repo", REPO])
        assert json.loads((out_dir / "rsfc_assessment.json").read_text()) == FAKE_ASSESSMENT

    def test_rate_limit_sale_con_codigo_1(self, runner):
        with patch(
            "rsfc.rsfc_core.start_assessment",
            side_effect=GithubRateLimitExceeded("GitHub rate limit exceeded."),
        ):
            result = runner.invoke(main, ["--repo", REPO])
        assert result.exit_code == 1
        assert "rate limit" in result.output
        assert "token" in result.output.lower()
        
    def test_repo_not_found_exits_without_traceback(self, runner):
        msg = "Repository 'https://github.com/o/nope' not found (HTTP 404)."
        with patch("rsfc.rsfc_core.start_assessment", side_effect=RepositoryNotFoundError(msg)):
            result = runner.invoke(main, ["--repo", "https://github.com/o/nope"])
        assert result.exit_code == 1
        assert msg in result.output
        assert "Traceback" not in result.output
        assert isinstance(result.exception, SystemExit)  # controlled exit, not an uncaught exception


# --------------------------------------------------------------------------- #
# Huecos actuales en la validación (fallan hoy -> xfail).
# Cuando se arreglen, pytest avisará (strict=True) para quitar la marca.
# --------------------------------------------------------------------------- #
class TestKnownGaps:

    @pytest.mark.xfail(strict=True, reason="Si el w3id no se resuelve, main sigue con target=None")
    def test_w3id_que_no_resuelve_se_rechaza(self, runner, mock_assessment):
        with patch("rsfc.utils.rsfc_helpers.resolve_w3id", return_value=None):
            result = runner.invoke(main, ["--repo", "https://w3id.org/roto"])
        mock_assessment.assert_not_called()
        assert result.exit_code != 0

    @pytest.mark.xfail(strict=True, reason="--repo no valida que sea una URL de GitHub/GitLab")
    def test_repo_que_no_es_url_se_rechaza(self, runner, mock_assessment):
        result = runner.invoke(main, ["--repo", "esto-no-es-una-url"])
        mock_assessment.assert_not_called()
        assert result.exit_code == 2
