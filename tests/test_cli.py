from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from boilerplater.__main__ import cli, config

runner = CliRunner()

MOCK_RENDER = "boilerplater.__main__.render_project_template"
MOCK_FORM = "boilerplater.__main__.run_form"
MOCK_GENERATE = "boilerplater.__main__.generate_project_template"
STANDARD_ARGS = ["--category", "python", "--template", "cli"]


@pytest.fixture()
def templates_dir(tmp_path: Path) -> Path:
    """A templates directory with two categories, each with two templates."""
    t = tmp_path / "templates"
    (t / "python" / "cli").mkdir(parents=True)
    (t / "python" / "library").mkdir(parents=True)
    (t / "rust" / "cli").mkdir(parents=True)
    return t


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    """An empty data directory."""
    d = tmp_path / "data"
    d.mkdir()
    return d


@pytest.fixture()
def target_path(tmp_path: Path) -> Path:
    return tmp_path / "my-project"


def invoke(templates_dir, data_dir, target_path, extra_args=(), **kwargs):
    """Helper to invoke the CLI with standard base args."""
    args = [
        str(target_path),
        "--templates-dir",
        str(templates_dir),
        "--data-dir",
        str(data_dir),
        *extra_args,
    ]
    return runner.invoke(cli, args, **kwargs)


class TestArgumentValidation:
    def test_missing_target_path_exits_nonzero(self, templates_dir, data_dir):
        with patch(MOCK_RENDER), patch(MOCK_FORM, return_value=None):
            result = runner.invoke(
                cli,
                [
                    "--templates-dir",
                    str(templates_dir),
                    "--data-dir",
                    str(data_dir),
                ],
            )
            assert result.exit_code != 0

    def test_empty_templates_dir_exits_1(self, tmp_path, data_dir, target_path):
        with patch(MOCK_RENDER), patch(MOCK_FORM, return_value=None):
            empty = tmp_path / "empty_templates"
            empty.mkdir()
            result = invoke(empty, data_dir, target_path)
            assert result.exit_code == 1

    def test_invalid_template_directory_exits_1(
        self, templates_dir, data_dir, target_path
    ):
        with patch(MOCK_RENDER), patch(MOCK_FORM):
            result = invoke(
                templates_dir,
                data_dir,
                target_path,
                extra_args=["--category", "python", "--template", "nonexistent"],
            )
        assert result.exit_code == 1

    def test_missing_both_category_and_template_prompts_form(
        self, templates_dir, data_dir, target_path
    ):
        with (
            patch(
                MOCK_FORM,
                side_effect=[
                    {"category": "python"},
                    {"template": "cli"},
                ],
            ),
            patch(MOCK_RENDER),
        ):
            result = invoke(templates_dir, data_dir, target_path)
        assert result.exit_code == 0

    def test_category_provided_template_missing_prompts_form(
        self, templates_dir, data_dir, target_path
    ):
        with patch(MOCK_FORM, return_value={"template": "cli"}):
            result = invoke(
                templates_dir,
                data_dir,
                target_path,
                extra_args=["--category", "python"],
            )
        assert result.exit_code == 0

    def test_both_provided_skips_form(self, templates_dir, data_dir, target_path):
        with patch(MOCK_FORM) as mock_form, patch(MOCK_RENDER):
            result = invoke(
                templates_dir,
                data_dir,
                target_path,
                extra_args=["--category", "python", "--template", "cli"],
            )
        mock_form.assert_not_called()
        assert result.exit_code == 0


class TestFormCancellation:
    def test_cancel_category_form_exits_0(self, templates_dir, data_dir, target_path):
        with patch(MOCK_FORM, return_value=None), patch(MOCK_RENDER):
            result = invoke(templates_dir, data_dir, target_path)
        assert result.exit_code == 0

    def test_cancel_template_form_exits_0(self, templates_dir, data_dir, target_path):
        with (
            patch(MOCK_FORM, side_effect=[{"category": "python"}, None]),
            patch(MOCK_RENDER),
        ):
            result = invoke(templates_dir, data_dir, target_path)
        assert result.exit_code == 0

    def test_cancel_template_form_with_category_provided_exits_0(
        self, templates_dir, data_dir, target_path
    ):
        with patch(MOCK_FORM, return_value=None), patch(MOCK_RENDER):
            result = invoke(
                templates_dir,
                data_dir,
                target_path,
                extra_args=["--category", "python"],
            )
        assert result.exit_code == 0


def invoke_and_get_dependency_manager(
    templates_dir, data_dir, target_path, extra_args=STANDARD_ARGS
):
    with patch(MOCK_RENDER) as mock_render, patch(MOCK_FORM, return_value=None):
        result = invoke(templates_dir, data_dir, target_path, extra_args=extra_args)
    assert result.exit_code == 0, result.output
    return mock_render.call_args.args[0]


class TestTemplateResolution:
    def test_correct_template_dir_passed_to_render(
        self, templates_dir, data_dir, target_path
    ):
        dependency_manager = invoke_and_get_dependency_manager(
            templates_dir, data_dir, target_path
        )
        assert dependency_manager.template == templates_dir / "python" / "cli"

    def test_correct_target_path_set_on_config(
        self, templates_dir, data_dir, target_path
    ):
        invoke_and_get_dependency_manager(templates_dir, data_dir, target_path)
        assert config.target_path == target_path

    def test_category_from_form_used_for_resolution(
        self, templates_dir, data_dir, target_path
    ):
        with (
            patch(MOCK_FORM, side_effect=[{"category": "rust"}, {"template": "cli"}]),
            patch(MOCK_RENDER) as mock_render,
        ):
            invoke(templates_dir, data_dir, target_path)

        dependency_manager = mock_render.call_args.args[0]
        assert dependency_manager.template == templates_dir / "rust" / "cli"

    def test_category_choices_exclude_modules_directory(
        self, templates_dir, data_dir, target_path
    ):
        (templates_dir / "modules").mkdir()
        with patch(MOCK_FORM, return_value=None) as mock_form, patch(MOCK_RENDER):
            invoke(
                templates_dir,
                data_dir,
                target_path,
                extra_args=["--modules-dir", str(templates_dir / "modules")],
            )

        choices = mock_form.call_args.args[0]["category"].choices
        assert list(choices) == ["python", "rust"]

    def test_invalid_category_exits_1(self, templates_dir, data_dir, target_path):
        with patch(MOCK_RENDER) as mock_render, patch(MOCK_FORM):
            result = invoke(
                templates_dir,
                data_dir,
                target_path,
                extra_args=["--category", "go", "--template", "cli"],
            )
        assert result.exit_code == 1
        mock_render.assert_not_called()


class TestDataFileLoading:
    def test_yaml_data_passed_as_variables(self, templates_dir, data_dir, target_path):
        (data_dir / "user.yaml").write_text("author: Alice\nemail: alice@example.com\n")

        variables = invoke_and_get_dependency_manager(
            templates_dir, data_dir, target_path
        ).variables
        assert variables["author"] == "Alice"
        assert variables["email"] == "alice@example.com"

    def test_multiple_yaml_files_merged(self, templates_dir, data_dir, target_path):
        (data_dir / "a.yaml").write_text("x: 1\n")
        (data_dir / "b.yaml").write_text("y: 2\n")

        variables = invoke_and_get_dependency_manager(
            templates_dir, data_dir, target_path
        ).variables
        assert variables["x"] == 1
        assert variables["y"] == 2

    def test_empty_yaml_file_ignored(self, templates_dir, data_dir, target_path):
        (data_dir / "empty.yaml").write_text("")
        invoke_and_get_dependency_manager(templates_dir, data_dir, target_path)

    def test_non_dict_yaml_ignored(self, templates_dir, data_dir, target_path):
        (data_dir / "list.yaml").write_text("- item1\n- item2\n")

        variables = invoke_and_get_dependency_manager(
            templates_dir, data_dir, target_path
        ).variables
        assert set(variables) == {"now"}

    def test_now_variable_always_present(self, templates_dir, data_dir, target_path):
        variables = invoke_and_get_dependency_manager(
            templates_dir, data_dir, target_path
        ).variables
        assert isinstance(variables["now"], datetime)


class TestDefaults:
    def test_names_derived_from_target(self, templates_dir, data_dir, tmp_path):
        dependency_manager = invoke_and_get_dependency_manager(
            templates_dir, data_dir, tmp_path / "my-cool-project"
        )
        assert dependency_manager.variable_default_values == {
            "module_name": "my_cool_project",
            "package_name": "my-cool-project",
            "capital_name": "My Cool Project",
        }


class TestConfigPrecedence:
    def test_cli_log_level_overrides_config_file(
        self, templates_dir, data_dir, target_path, tmp_path
    ):
        config_file = tmp_path / "config.yml"
        config_file.write_text("log_level: DEBUG\n")
        invoke_and_get_dependency_manager(
            templates_dir,
            data_dir,
            target_path,
            extra_args=[
                *STANDARD_ARGS,
                "-C",
                str(config_file),
                "--log-level",
                "WARNING",
            ],
        )
        assert config.log_level == "WARNING"

    def test_config_file_used_when_cli_option_missing(
        self, templates_dir, data_dir, target_path, tmp_path
    ):
        config_file = tmp_path / "config.yml"
        config_file.write_text("log_level: DEBUG\ndry_run: true\n")
        invoke_and_get_dependency_manager(
            templates_dir,
            data_dir,
            target_path,
            extra_args=[*STANDARD_ARGS, "-C", str(config_file)],
        )
        assert config.log_level == "DEBUG"
        assert config.dry_run is True


class TestInit:
    def test_creates_missing_directories(self, tmp_path, target_path):
        templates_directory = tmp_path / "new" / "templates"
        data_directory = tmp_path / "new" / "data"
        modules_directory = tmp_path / "new" / "modules"
        with patch(MOCK_FORM, return_value=None), patch(MOCK_RENDER):
            runner.invoke(
                cli,
                [
                    str(target_path),
                    "--init",
                    "--templates-dir",
                    str(templates_directory),
                    "--data-dir",
                    str(data_directory),
                    "--modules-dir",
                    str(modules_directory),
                ],
            )

        for directory in [templates_directory, data_directory, modules_directory]:
            assert directory.is_dir()
            assert directory.stat().st_mode & 0o100

    def test_dry_run_creates_nothing(self, tmp_path, target_path):
        templates_directory = tmp_path / "new" / "templates"
        with patch(MOCK_FORM, return_value=None), patch(MOCK_RENDER):
            runner.invoke(
                cli,
                [
                    str(target_path),
                    "--init",
                    "--dry-run",
                    "--templates-dir",
                    str(templates_directory),
                ],
            )

        assert not templates_directory.exists()


class TestGenerate:
    form_values = {
        "reference_module_name": "my_project",
        "reference_package_name": "my-project",
        "reference_capital_name": "My Project",
        "description": "",
        "template_name": "cli",
        "category_name": "python",
    }

    def test_does_not_require_category_or_template(
        self, templates_dir, data_dir, target_path
    ):
        with (
            patch(MOCK_FORM, return_value=self.form_values),
            patch(MOCK_GENERATE) as mock_generate,
            patch(MOCK_RENDER) as mock_render,
        ):
            result = invoke(
                templates_dir, data_dir, target_path, extra_args=["--generate"]
            )

        assert result.exit_code == 0, result.output
        mock_generate.assert_called_once_with(
            reference_directory=target_path, **self.form_values
        )
        mock_render.assert_not_called()

    def test_form_defaults_derived_from_reference_directory(
        self, templates_dir, data_dir, tmp_path
    ):
        with (
            patch(MOCK_FORM, return_value=self.form_values) as mock_form,
            patch(MOCK_GENERATE),
        ):
            invoke(
                templates_dir,
                data_dir,
                tmp_path / "my-project",
                extra_args=["--generate"],
            )

        defaults = mock_form.call_args.kwargs["defaults"]
        assert defaults["reference_module_name"] == "my_project"
        assert defaults["reference_package_name"] == "my-project"
        assert defaults["reference_capital_name"] == "My Project"

    def test_cancelled_form_exits_0(self, templates_dir, data_dir, target_path):
        with patch(MOCK_FORM, return_value=None), patch(MOCK_GENERATE) as mock_generate:
            result = invoke(
                templates_dir, data_dir, target_path, extra_args=["--generate"]
            )

        assert result.exit_code == 0
        mock_generate.assert_not_called()
