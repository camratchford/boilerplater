from pathlib import Path

from jinja2 import Environment
from yaml import safe_load

from boilerplater.__main__ import config
from boilerplater.generation import (
    escape_jinja_syntax,
    generate_output_data,
    generate_project_template,
    list_reference_files,
    set_tags_in_path,
    set_tags_in_text,
)

PNG_MAGIC = b"\x89PNG\r\n\x1a\n" + bytes(8)

REPLACE_MAP = {
    "module_name": "my_project",
    "package_name": "my-project",
    "capital_name": "My Project",
}


def write(path: Path, content: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def make_reference(tmp_path: Path) -> Path:
    reference = tmp_path / "my-project"
    write(reference / "README.md", "# My Project\nInstall my-project.\n")
    write(reference / "my_project" / "__init__.py", "import my_project\n")
    write(reference / ".git" / "HEAD", "ref: refs/heads/main\n")
    (reference / "logo.png").write_bytes(PNG_MAGIC)
    return reference


def generate(reference: Path, **overrides) -> Path:
    arguments = {
        "reference_directory": reference,
        "reference_module_name": "my_project",
        "reference_package_name": "my-project",
        "reference_capital_name": "My Project",
        "description": "A test template",
        "template_name": "cli",
        "category_name": "python",
        **overrides,
    }
    return generate_project_template(**arguments)


class TestListReferenceFiles:
    def test_without_gitignore_lists_all_files_except_git(self, tmp_path):
        reference = make_reference(tmp_path)
        assert list_reference_files(reference) == {
            "README.md",
            "my_project/__init__.py",
            "logo.png",
        }

    def test_gitignore_patterns_are_respected(self, tmp_path):
        reference = make_reference(tmp_path)
        write(reference / ".gitignore", "# comment\n\n*.png\nbuild/\n")
        write(reference / "build" / "output.txt")

        assert list_reference_files(reference) == {
            ".gitignore",
            "README.md",
            "my_project/__init__.py",
        }


class TestSetTagsInText:
    def test_all_names_replaced(self):
        text = "my_project my-project My Project"
        assert set_tags_in_text(text, REPLACE_MAP) == (
            "{{ module_name }} {{ package_name }} {{ capital_name }}"
        )

    def test_regex_characters_are_literal(self):
        assert (
            set_tags_in_text("a.b axb", {"module_name": "a.b"})
            == "{{ module_name }} axb"
        )

    def test_inserted_tags_are_not_replaced_again(self):
        replace_map = {"package_name": "foo", "module_name": "name"}
        assert (
            set_tags_in_text("foo name", replace_map)
            == "{{ package_name }} {{ module_name }}"
        )

    def test_longer_words_take_priority(self):
        replace_map = {"module_name": "app", "capital_name": "app_server"}
        assert set_tags_in_text("app_server app", replace_map) == (
            "{{ capital_name }} {{ module_name }}"
        )

    def test_duplicate_words_use_first_variable(self):
        replace_map = {"module_name": "app", "package_name": "app"}
        assert set_tags_in_text("app", replace_map) == "{{ module_name }}"

    def test_empty_words_are_ignored(self):
        assert set_tags_in_text("text", {"module_name": ""}) == "text"


class TestEscapeJinjaSyntax:
    def test_escaped_text_renders_to_original(self):
        original = "{{ value }} {% if x %} {# comment #} }}"
        escaped = escape_jinja_syntax(original)
        assert Environment().from_string(escaped).render() == original


class TestSetTagsInPath:
    def test_relative_path_is_tagged(self):
        assert set_tags_in_path("my_project/my-project.txt", REPLACE_MAP) == Path(
            "{{ module_name }}/{{ package_name }}.txt"
        )


class TestGenerateOutputData:
    def test_text_and_binary_files_are_separated(self, tmp_path):
        reference = make_reference(tmp_path)
        project_template = tmp_path / "templates" / "my_project" / "cli"
        output_data = generate_output_data(reference, project_template, REPLACE_MAP)

        templated = {
            file.output_path: file.content for file in output_data.templated_files
        }
        assert templated == {
            project_template
            / "README.md": "# {{ capital_name }}\nInstall {{ package_name }}.\n",
            project_template
            / "{{ module_name }}"
            / "__init__.py": "import {{ module_name }}\n",
        }
        assert [file.output_path for file in output_data.copied_files] == [
            project_template / "logo.png"
        ]

    def test_template_directory_is_not_tagged(self, tmp_path):
        reference = make_reference(tmp_path)
        project_template = tmp_path / "my_project"
        output_data = generate_output_data(reference, project_template, REPLACE_MAP)

        for file in output_data.templated_files + output_data.copied_files:
            assert file.output_path.is_relative_to(project_template)

    def test_explicit_include_paths_override_gitignore(self, tmp_path):
        reference = make_reference(tmp_path)
        write(reference / ".gitignore", "*.env\n")
        secret = write(reference / "example.env", "KEY=value\n")
        output_data = generate_output_data(
            reference, tmp_path / "out", REPLACE_MAP, explicit_include_paths=[secret]
        )

        reference_paths = [file.reference_path for file in output_data.templated_files]
        assert secret in reference_paths

    def test_force_copy_patterns_are_copied(self, tmp_path):
        reference = make_reference(tmp_path)
        write(reference / "page.html.j2", "{{ x }}")
        output_data = generate_output_data(reference, tmp_path / "out", REPLACE_MAP)

        assert reference / "page.html.j2" in [
            file.reference_path for file in output_data.copied_files
        ]


class TestGenerateProjectTemplate:
    def test_files_are_written(self, tmp_path):
        reference = make_reference(tmp_path)
        project_template = generate(reference)

        assert project_template == config.templates_directory / "python" / "cli"
        assert (project_template / "README.md").read_text() == (
            "# {{ capital_name }}\nInstall {{ package_name }}.\n"
        )
        assert (project_template / "{{ module_name }}" / "__init__.py").exists()
        assert (project_template / "logo.png").read_bytes() == PNG_MAGIC
        assert not (project_template / ".git").exists()

    def test_template_config_is_valid_yaml_mapping(self, tmp_path):
        project_template = generate(make_reference(tmp_path))
        template_config = safe_load((project_template / "boilerplater.yml").read_text())

        assert template_config == {
            "name": "cli",
            "category": "python",
            "description": "A test template",
            "exclude_patterns": ["boilerplater.yml"],
            "force_copy_patterns": ["*.j2"],
            "cleanup_patterns": [".placeholder", ".gitkeep"],
        }

    def test_file_permissions_are_preserved(self, tmp_path):
        reference = make_reference(tmp_path)
        script = write(reference / "run.sh", "#!/bin/sh\n")
        script.chmod(0o755)
        project_template = generate(reference)

        assert (project_template / "run.sh").stat().st_mode & 0o777 == 0o755

    def test_dry_run_writes_nothing(self, tmp_path):
        config.dry_run = True
        project_template = generate(make_reference(tmp_path))
        assert not project_template.exists()

    def test_generated_template_renders_back_to_reference(self, tmp_path):
        from boilerplater.dependency_manager import DependencyManager
        from boilerplater.rendering import render_project_template

        reference = make_reference(tmp_path)
        write(reference / "docs.html", "<p>{{ not_a_variable }}</p>\n")
        project_template = generate(reference)

        output = tmp_path / "rendered" / "my-project"
        config.target_path = output
        dependency_manager = DependencyManager(project_template)
        dependency_manager.load_project_template()
        dependency_manager.variables.update(REPLACE_MAP)
        render_project_template(dependency_manager)

        for relative_path in list_reference_files(reference):
            assert (output / relative_path).read_bytes() == (
                reference / relative_path
            ).read_bytes()
