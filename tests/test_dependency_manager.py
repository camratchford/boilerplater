from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from boilerplater.__main__ import config
from boilerplater.dependency_manager import (
    DependencyManager,
    default_names,
    load_yaml_mapping,
)

MOCK_FORM = "boilerplater.dependency_manager.run_form"


def write_module(name: str, content: str = "description: test module\n") -> Path:
    module_directory = config.modules_directory / name
    module_directory.mkdir(parents=True)
    (module_directory / "boilerplater.yml").write_text(content)
    return module_directory


def make_template(
    category: str = "python", name: str = "cli", content: str | None = None
) -> Path:
    template = config.templates_directory / category / name
    template.mkdir(parents=True)
    if content is not None:
        (template / "boilerplater.yml").write_text(content)
    return template


@pytest.fixture(autouse=True)
def target_path(tmp_path):
    config.target_path = tmp_path / "my-project"
    return config.target_path


class TestDefaultNames:
    def test_hyphenated_name(self):
        assert default_names("my-cool-project") == {
            "module_name": "my_cool_project",
            "package_name": "my-cool-project",
            "capital_name": "My Cool Project",
        }

    def test_underscored_name(self):
        names = default_names("my_project")
        assert names["module_name"] == "my_project"
        assert names["capital_name"] == "My Project"


class TestLoadYAMLMapping:
    def test_missing_file_returns_empty(self, tmp_path):
        assert load_yaml_mapping(tmp_path / "missing.yml") == {}

    def test_empty_file_returns_empty(self, tmp_path):
        path = tmp_path / "empty.yml"
        path.write_text("")
        assert load_yaml_mapping(path) == {}

    def test_mapping_is_returned(self, tmp_path):
        path = tmp_path / "data.yml"
        path.write_text("a: 1\n")
        assert load_yaml_mapping(path) == {"a": 1}

    def test_non_mapping_raises(self, tmp_path):
        path = tmp_path / "list.yml"
        path.write_text("- a\n")
        with pytest.raises(TypeError):
            load_yaml_mapping(path)


class TestInstanceState:
    def test_instances_do_not_share_state(self, tmp_path):
        first = DependencyManager(tmp_path / "a")
        second = DependencyManager(tmp_path / "b")
        first.variables["leak"] = 1
        first.exclude_patterns.add("leak")
        first.requirements.append("leak")
        first.module_configs["leak"] = None

        assert "leak" not in second.variables
        assert "leak" not in second.exclude_patterns
        assert "leak" not in second.requirements
        assert "leak" not in second.module_configs

    def test_now_variable_is_set(self, tmp_path):
        assert isinstance(DependencyManager(tmp_path).variables["now"], datetime)


class TestLoadProjectTemplate:
    def test_missing_config_file_uses_defaults(self):
        template = make_template()
        dependency_manager = DependencyManager(template)
        dependency_manager.load_project_template()

        project_config = dependency_manager.project_template_config
        assert project_config.name == "cli"
        assert project_config.category == "python"
        assert project_config.path == template
        assert dependency_manager.exclude_patterns == {"boilerplater.yml"}

    def test_empty_config_file_uses_defaults(self):
        dependency_manager = DependencyManager(make_template(content=""))
        dependency_manager.load_project_template()
        assert dependency_manager.project_template_config.name == "cli"

    def test_config_file_values_are_loaded(self):
        content = "description: hello\nexclude_patterns: ['*.bak']\nrun_on_complete_scripts: [setup.sh]\n"
        dependency_manager = DependencyManager(make_template(content=content))
        dependency_manager.load_project_template()

        assert dependency_manager.project_template_config.description == "hello"
        assert dependency_manager.exclude_patterns == {"*.bak"}
        assert dependency_manager.run_on_complete_scripts == [Path("setup.sh")]

    def test_requirements_are_resolved(self):
        make_template(category="python", name="placeholder")
        write_module("docker", "target_categories: '*'\n")
        dependency_manager = DependencyManager(
            make_template(content="requirements: [docker]\n")
        )
        dependency_manager.load_project_template()

        assert [module.name for module in dependency_manager.requirements] == ["docker"]


class TestRequirementPatterns:
    def test_only_required_module_patterns_are_applied(self):
        write_module(
            "docker",
            "target_categories: '*'\nexclude_patterns: [Dockerfile.bak]\nrun_on_complete_scripts: [docker.sh]\n",
        )
        write_module(
            "unused",
            "target_categories: '*'\nexclude_patterns: ['*.unused']\nrun_on_complete_scripts: [unused.sh]\n",
        )
        dependency_manager = DependencyManager(
            make_template(content="requirements: [docker]\n")
        )
        dependency_manager.load_project_template()

        assert dependency_manager.exclude_patterns == {
            "boilerplater.yml",
            "Dockerfile.bak",
        }
        assert dependency_manager.run_on_complete_scripts == [Path("docker.sh")]

    def test_shared_scripts_are_not_duplicated(self):
        write_module(
            "base", "target_categories: '*'\nrun_on_complete_scripts: [setup.sh]\n"
        )
        write_module(
            "docker",
            "target_categories: '*'\nrequirements: [base]\nrun_on_complete_scripts: [setup.sh]\n",
        )
        dependency_manager = DependencyManager(
            make_template(
                content="requirements: [docker]\nrun_on_complete_scripts: [setup.sh]\n"
            )
        )
        dependency_manager.load_project_template()

        assert dependency_manager.run_on_complete_scripts == [Path("setup.sh")]


class TestGetRequirements:
    def test_nested_requirements_are_included(self):
        make_template()
        write_module("base", "target_categories: '*'\n")
        write_module("docker", "target_categories: '*'\nrequirements: [base]\n")
        dependency_manager = DependencyManager(
            make_template(name="library", content="requirements: [docker]\n")
        )
        dependency_manager.load_project_template()

        assert [module.name for module in dependency_manager.requirements] == [
            "base",
            "docker",
        ]

    def test_unknown_requirement_raises(self):
        dependency_manager = DependencyManager(
            make_template(content="requirements: [missing]\n")
        )
        with pytest.raises(KeyError):
            dependency_manager.load_project_template()

    def test_unsupported_category_raises(self):
        make_template(category="rust")
        write_module("docker", "target_categories: [rust]\n")
        dependency_manager = DependencyManager(
            make_template(content="requirements: [docker]\n")
        )
        with pytest.raises(ValueError):
            dependency_manager.load_project_template()


class TestLoadAddOns:
    def test_selected_add_ons_become_requirements(self):
        write_module("docker", "target_categories: '*'\n")
        write_module("ci", "target_categories: '*'\n")
        dependency_manager = DependencyManager(
            make_template(content="add_ons: [docker, ci]\n")
        )
        with patch(MOCK_FORM, return_value={"docker": True, "ci": False}) as mock_form:
            dependency_manager.load_project_template()

        assert mock_form.call_args.kwargs["variables"] == {"docker": bool, "ci": bool}
        assert [module.name for module in dependency_manager.requirements] == ["docker"]

    def test_cancelled_form_selects_nothing(self):
        write_module("docker", "target_categories: '*'\n")
        dependency_manager = DependencyManager(
            make_template(content="add_ons: [docker]\n")
        )
        with patch(MOCK_FORM, return_value=None):
            dependency_manager.load_project_template()
        assert dependency_manager.requirements == []

    def test_unknown_add_on_raises(self):
        write_module("docker", "target_categories: '*'\n")
        dependency_manager = DependencyManager(
            make_template(content="add_ons: [docker, missing]\n")
        )
        with patch(MOCK_FORM) as mock_form, pytest.raises(KeyError):
            dependency_manager.load_project_template()
        mock_form.assert_not_called()


class TestLoadModules:
    def test_loading_modules_does_not_apply_their_patterns(self, tmp_path):
        write_module("docker", "run_on_complete_scripts: [setup.sh]\n")
        dependency_manager = DependencyManager(tmp_path)
        dependency_manager.load_modules()

        assert dependency_manager.cleanup_patterns == set()
        assert dependency_manager.run_on_complete_scripts == []

    def test_second_call_does_not_reload_known_module(self, tmp_path):
        write_module("docker")
        dependency_manager = DependencyManager(tmp_path)
        dependency_manager.load_modules()
        first_config = dependency_manager.module_configs["docker"]
        dependency_manager.load_modules()

        assert dependency_manager.module_configs["docker"] is first_config

    def test_modules_without_config_are_skipped(self, tmp_path):
        (config.modules_directory / "empty").mkdir()
        write_module("blank", "")
        dependency_manager = DependencyManager(tmp_path)
        dependency_manager.load_modules()
        assert dependency_manager.module_configs == {}

    def test_non_mapping_module_config_raises(self, tmp_path):
        write_module("broken", "- a\n")
        with pytest.raises(TypeError):
            DependencyManager(tmp_path).load_modules()

    def test_missing_modules_directory_is_skipped(self, tmp_path):
        config.manual_modules_directory = tmp_path / "missing"
        dependency_manager = DependencyManager(tmp_path)
        dependency_manager.load_modules()
        assert dependency_manager.module_configs == {}


class TestLoadVariables:
    def test_yaml_files_are_merged(self, tmp_path):
        (config.data_directory / "a.yaml").write_text("x: 1\n")
        (config.data_directory / "b.yml").write_text("y: 2\n")
        (config.data_directory / "c.txt").write_text("z: 3\n")
        dependency_manager = DependencyManager(tmp_path)
        dependency_manager.load_variables()

        assert dependency_manager.variables["x"] == 1
        assert dependency_manager.variables["y"] == 2
        assert "z" not in dependency_manager.variables

    def test_empty_and_non_mapping_files_are_skipped(self, tmp_path, caplog):
        (config.data_directory / "empty.yaml").write_text("")
        (config.data_directory / "list.yaml").write_text("- a\n")
        dependency_manager = DependencyManager(tmp_path)
        with caplog.at_level("WARNING"):
            dependency_manager.load_variables()

        assert set(dependency_manager.variables) == {"now"}
        assert "list.yaml" in caplog.text

    def test_missing_data_directory_is_skipped(self, tmp_path):
        config.manual_data_directory = tmp_path / "missing"
        dependency_manager = DependencyManager(tmp_path)
        dependency_manager.load_variables()
        assert set(dependency_manager.variables) == {"now"}


class TestLoadDefaults:
    def test_defaults_derived_from_target_path(self, tmp_path):
        dependency_manager = DependencyManager(tmp_path)
        dependency_manager.load_defaults()
        assert dependency_manager.variable_default_values == default_names("my-project")
        assert isinstance(
            dependency_manager.variable_default_values["capital_name"], str
        )


class TestConfigFileOverrides:
    def test_name_in_template_config_overrides_directory_name(self):
        dependency_manager = DependencyManager(make_template(content="name: custom\n"))
        dependency_manager.load_project_template()
        assert dependency_manager.project_template_config.name == "custom"

    def test_category_and_path_always_come_from_directory(self):
        template = make_template(content="category: other\npath: /elsewhere\n")
        dependency_manager = DependencyManager(template)
        dependency_manager.load_project_template()
        assert dependency_manager.project_template_config.category == "python"
        assert dependency_manager.project_template_config.path == template

    def test_name_in_module_config_overrides_directory_name(self, tmp_path):
        write_module("docker", "name: container\n")
        dependency_manager = DependencyManager(tmp_path)
        dependency_manager.load_modules()
        assert dependency_manager.module_configs["docker"].name == "container"
