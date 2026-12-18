from pathlib import Path
from unittest.mock import patch

from jinja2 import FileSystemLoader

from boilerplater.__main__ import config
from boilerplater.dependency_manager import DependencyManager
from boilerplater.environment import VariablePromptingEnvironment
from boilerplater.rendering import (
    cleanup_files_matching_cleanup_patterns,
    execute_run_on_complete_scripts,
    render_output_path,
    render_project_template,
    should_copy,
    should_skip,
)
from boilerplater.template_config import ModuleTemplateConfig


def make_env(tmp_path: Path) -> VariablePromptingEnvironment:
    return VariablePromptingEnvironment(loader=FileSystemLoader(str(tmp_path)))


def write(path: Path, content: str, mode: int = 0o644) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(mode)
    return path


def write_bytes(path: Path, content: bytes) -> Path:
    path.write_bytes(content)
    return path


# Minimal valid PNG header (magic bytes only — libmagic sniffs this)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n" + bytes(8)

# Minimal gzip/tar.gz header
GZIP_MAGIC = b"\x1f\x8b" + bytes(10)


class TestShouldRender:
    def test_plain_text_file(self, tmp_path):
        f = write(tmp_path / "readme.txt", "hello world")
        assert should_copy(f, set()) is False

    def test_python_file(self, tmp_path):
        f = write(tmp_path / "main.py", "print('hello')")
        assert should_copy(f, set()) is False

    def test_json_file(self, tmp_path):
        f = write(tmp_path / "config.json", '{"key": "value"}')
        assert should_copy(f, set()) is False

    def test_yaml_file(self, tmp_path):
        f = write(tmp_path / "config.yaml", "key: value\n")
        assert should_copy(f, set()) is False

    def test_toml_file(self, tmp_path):
        f = write(tmp_path / "pyproject.toml", "[tool.pytest]\n")
        assert should_copy(f, set()) is False

    def test_xml_file(self, tmp_path):
        f = write(tmp_path / "config.xml", "<?xml version='1.0'?><root/>")
        assert should_copy(f, set()) is False

    def test_markdown_file(self, tmp_path):
        f = write(tmp_path / "README.md", "# Hello")
        assert should_copy(f, set()) is False

    def test_html_file(self, tmp_path):
        f = write(tmp_path / "index.html", "<html></html>")
        assert should_copy(f, set()) is False

    def test_png_image_not_rendered(self, tmp_path):
        f = write_bytes(tmp_path / "image.png", PNG_MAGIC)
        assert should_copy(f, set()) is True

    def test_elf_binary_not_rendered(self, tmp_path):
        import shutil

        f = shutil.copy("/bin/sh", tmp_path / "sh")
        assert should_copy(Path(f), set()) is True

    def test_gzip_archive_not_rendered(self, tmp_path):
        f = write_bytes(tmp_path / "archive.tar.gz", GZIP_MAGIC)
        assert should_copy(f, set()) is True

    def test_shell_script(self, tmp_path):
        f = write(tmp_path / "run.sh", "#!/bin/bash\necho hello\n")
        assert should_copy(f, set()) is False

    def test_makefile(self, tmp_path):
        f = write(tmp_path / "Makefile", "all:\n\techo done\n")
        assert should_copy(f, set()) is False

    def test_dockerfile(self, tmp_path):
        f = write(tmp_path / "Dockerfile", "FROM python:3.12\n")
        assert should_copy(f, set()) is False

    def test_gitignore(self, tmp_path):
        f = write(tmp_path / ".gitignore", "*.pyc\n__pycache__/\n")
        assert should_copy(f, set()) is False

    def test_force_copy_pattern_copies_text_file(self, tmp_path):
        f = write(tmp_path / "base.html.j2", "{{ x }}")
        assert should_copy(f, {"*.j2"}) is True


class TestRenderOutputPath:
    def test_plain_template_name(self, tmp_path):
        target = tmp_path / "output"
        env = make_env(tmp_path)
        result = render_output_path(env, "main.py", target)
        assert result.render() == str(target / "main.py")

    def test_template_name_with_variable(self, tmp_path):
        target = tmp_path / "output"
        env = make_env(tmp_path)
        env.globals["project_name"] = "myapp"
        result = render_output_path(env, "{{ project_name }}/main.py", target)
        assert result.render() == str(target / "myapp" / "main.py")

    def test_nested_template_path(self, tmp_path):
        target = tmp_path / "output"
        env = make_env(tmp_path)
        result = render_output_path(env, "src/core/utils.py", target)
        assert result.render() == str(target / "src" / "core" / "utils.py")

    def test_variable_in_path_registers_as_undeclared(self, tmp_path):
        target = tmp_path / "output"
        env = make_env(tmp_path)
        render_output_path(env, "{{ project_name }}/main.py", target)
        assert "project_name" in env.undeclared_variables

    def test_returns_template_object(self, tmp_path):
        from jinja2 import Template

        target = tmp_path / "output"
        env = make_env(tmp_path)
        result = render_output_path(env, "main.py", target)
        assert isinstance(result, Template)


def make_source(tmp_path: Path) -> Path:
    source = tmp_path / "category" / "src"
    source.mkdir(parents=True)
    return source


def render(source: Path, output: Path, variables: dict | None = None, **attributes):
    config.target_path = output
    dependency_manager = DependencyManager(source)
    dependency_manager.load_project_template()
    dependency_manager.variables.update(variables or {})
    for name, value in attributes.items():
        setattr(dependency_manager, name, value)
    render_project_template(dependency_manager)
    return dependency_manager


class TestRenderTemplateDirectory:
    def test_renders_simple_text_template(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "hello.txt", "Hello {{ name }}")
        output = tmp_path / "out"
        render(source, output, {"name": "world"})

        assert (output / "hello.txt").read_text() == "Hello world"

    def test_copies_binary_file_unchanged(self, tmp_path):
        source = make_source(tmp_path)
        write_bytes(source / "image.png", PNG_MAGIC)
        output = tmp_path / "out"
        render(source, output)

        assert (output / "image.png").read_bytes() == PNG_MAGIC

    def test_preserves_file_permissions_on_render(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "script.sh", "#!/bin/bash\n", mode=0o755)
        output = tmp_path / "out"
        render(source, output)

        assert (output / "script.sh").stat().st_mode & 0o777 == 0o755

    def test_creates_nested_output_directories(self, tmp_path):
        source = make_source(tmp_path)
        (source / "a" / "b").mkdir(parents=True)
        write(source / "a" / "b" / "file.txt", "content")
        output = tmp_path / "out"
        render(source, output)

        assert (output / "a" / "b" / "file.txt").exists()

    def test_template_variable_in_filename(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "{{ project_name }}.py", "# {{ project_name }}")
        output = tmp_path / "out"
        render(source, output, {"project_name": "myapp"})

        assert (output / "myapp.py").read_text() == "# myapp"

    def test_multiple_templates_all_rendered(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "a.txt", "{{ x }}")
        write(source / "b.txt", "{{ y }}")
        output = tmp_path / "out"
        render(source, output, {"x": "hello", "y": "world"})

        assert (output / "a.txt").read_text() == "hello"
        assert (output / "b.txt").read_text() == "world"

    def test_typed_variable_in_template(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "f.txt", "{{ count: int }}")
        output = tmp_path / "out"

        with patch("boilerplater.rendering.run_form", return_value={"count": 42}):
            render(source, output)
        assert (output / "f.txt").read_text() == "42"

    def test_form_defaults_include_target_names(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "f.txt", "{{ module_name }}")
        output = tmp_path / "my-project"

        with patch(
            "boilerplater.rendering.run_form", return_value={"module_name": "chosen"}
        ) as mock_form:
            render(source, output)

        assert mock_form.call_args.kwargs["defaults"]["module_name"] == "my_project"
        assert (output / "f.txt").read_text() == "chosen"

    def test_dry_run_creates_no_output(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "hello.txt", "Hello {{ name }}")
        write_bytes(source / "image.png", PNG_MAGIC)
        output = tmp_path / "out"
        config.dry_run = True
        render(source, output, {"name": "world"})

        assert not output.exists()

    def test_requirements_rendered_alongside_project_template(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "main.txt", "primary")
        module_source = tmp_path / "module_src"
        module_source.mkdir()
        write(module_source / "extra.txt", "extra")
        output = tmp_path / "out"
        render(
            source,
            output,
            requirements=[ModuleTemplateConfig(name="mod", path=module_source)],
        )

        assert (output / "main.txt").read_text() == "primary"
        assert (output / "extra.txt").read_text() == "extra"

    def test_template_config_file_is_not_rendered(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "boilerplater.yml", "description: test\n")
        write(source / "main.txt", "content")
        output = tmp_path / "out"
        render(source, output)

        assert not (output / "boilerplater.yml").exists()
        assert (output / "main.txt").exists()

    def test_excluded_file_is_not_rendered(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "keep.txt", "kept")
        write(source / "skip.txt", "skipped")
        output = tmp_path / "out"
        render(source, output, exclude_patterns={"skip.txt"})

        assert (output / "keep.txt").exists()
        assert not (output / "skip.txt").exists()

    def test_cleanup_patterns_removed_after_render(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "main.txt", "content")
        output = tmp_path / "out"
        output.mkdir()
        (output / ".placeholder").touch()
        render(source, output)

        assert not (output / ".placeholder").exists()
        assert (output / "main.txt").exists()

    def test_run_on_complete_scripts_invoked_after_render(self, tmp_path):
        source = make_source(tmp_path)
        write(source / "main.txt", "content")
        output = tmp_path / "out"

        with patch(
            "boilerplater.rendering.execute_run_on_complete_scripts"
        ) as mock_run_scripts:
            dependency_manager = render(source, output)

        mock_run_scripts.assert_called_once_with(dependency_manager)


class TestShouldSkip:
    def test_no_patterns_returns_false(self, tmp_path):
        f = write(tmp_path / "boilerplater.yml", "name: test")
        assert should_skip(f, set()) is False

    def test_file_matching_exclude_pattern(self, tmp_path):
        f = write(tmp_path / "boilerplater.yml", "name: test")
        assert should_skip(f, {"boilerplater.yml"}) is True

    def test_file_matching_glob_pattern(self, tmp_path):
        f = write(tmp_path / "notes.bak", "")
        assert should_skip(f, {"*.bak"}) is True

    def test_file_not_matching_exclude_pattern(self, tmp_path):
        f = write(tmp_path / "main.py", "print(1)")
        assert should_skip(f, {"boilerplater.yml"}) is False


def make_dependency_manager(tmp_path: Path, **attributes) -> DependencyManager:
    config.target_path = tmp_path
    dependency_manager = DependencyManager(tmp_path / "template")
    for name, value in attributes.items():
        setattr(dependency_manager, name, value)
    return dependency_manager


class TestCleanupFilesMatchingCleanupPatterns:
    def test_matching_files_are_removed(self, tmp_path):
        write(tmp_path / ".placeholder", "")
        dependency_manager = make_dependency_manager(
            tmp_path,
            project_template_config=ModuleTemplateConfig(name="template"),
            cleanup_patterns={".placeholder"},
        )
        cleanup_files_matching_cleanup_patterns(dependency_manager)

        assert not (tmp_path / ".placeholder").exists()

    def test_non_matching_files_are_kept(self, tmp_path):
        write(tmp_path / "keep.txt", "content")
        dependency_manager = make_dependency_manager(
            tmp_path,
            project_template_config=ModuleTemplateConfig(name="template"),
            cleanup_patterns={".placeholder"},
        )
        cleanup_files_matching_cleanup_patterns(dependency_manager)

        assert (tmp_path / "keep.txt").exists()

    def test_no_project_template_config_skips_cleanup(self, tmp_path):
        write(tmp_path / ".placeholder", "")
        dependency_manager = make_dependency_manager(
            tmp_path, cleanup_patterns={".placeholder"}
        )
        cleanup_files_matching_cleanup_patterns(dependency_manager)

        assert (tmp_path / ".placeholder").exists()


class TestExecuteRunOnCompleteScripts:
    def test_missing_script_is_skipped_with_warning(self, tmp_path, caplog):
        dependency_manager = make_dependency_manager(
            tmp_path, run_on_complete_scripts=[Path("does_not_exist.sh")]
        )
        with caplog.at_level("WARNING"):
            execute_run_on_complete_scripts(dependency_manager)

        assert "does not exist" in caplog.text

    def test_successful_script_output_is_printed(self, tmp_path, capsys):
        write(tmp_path / "post.sh", "#!/bin/sh\necho done\n", mode=0o755)
        dependency_manager = make_dependency_manager(
            tmp_path, run_on_complete_scripts=[Path("post.sh")]
        )
        execute_run_on_complete_scripts(dependency_manager)

        assert "done" in capsys.readouterr().out

    def test_failing_script_logs_warning(self, tmp_path, caplog):
        write(tmp_path / "post.sh", "#!/bin/sh\necho boom\nexit 1\n", mode=0o755)
        dependency_manager = make_dependency_manager(
            tmp_path, run_on_complete_scripts=[Path("post.sh")]
        )
        with caplog.at_level("WARNING"):
            execute_run_on_complete_scripts(dependency_manager)

        assert "exited with error code" in caplog.text
        assert "boom" in caplog.text

    def test_failing_script_with_no_output_still_logs_prefix(self, tmp_path, caplog):
        write(tmp_path / "post.sh", "#!/bin/sh\nexit 1\n", mode=0o755)
        dependency_manager = make_dependency_manager(
            tmp_path, run_on_complete_scripts=[Path("post.sh")]
        )
        with caplog.at_level("WARNING"):
            execute_run_on_complete_scripts(dependency_manager)

        assert "exited with error code" in caplog.text

    def test_all_scripts_run_in_sequence(self, tmp_path, capsys):
        write(tmp_path / "first.sh", "#!/bin/sh\necho first\n", mode=0o755)
        write(tmp_path / "second.sh", "#!/bin/sh\necho second\n", mode=0o755)
        dependency_manager = make_dependency_manager(
            tmp_path, run_on_complete_scripts=[Path("first.sh"), Path("second.sh")]
        )
        execute_run_on_complete_scripts(dependency_manager)

        output = capsys.readouterr().out
        assert output.index("first") < output.index("second")
