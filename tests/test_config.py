from pathlib import Path

from boilerplater.__main__ import config


class TestDirectoryProperties:
    def test_manual_directories_are_used(self, tmp_path):
        config.manual_templates_directory = tmp_path / "templates"
        config.manual_data_directory = tmp_path / "data"
        config.manual_modules_directory = tmp_path / "modules"

        assert config.templates_directory == tmp_path / "templates"
        assert config.data_directory == tmp_path / "data"
        assert config.modules_directory == tmp_path / "modules"

    def test_string_directories_are_converted_to_paths(self, tmp_path):
        config.manual_templates_directory = str(tmp_path / "templates")
        assert config.templates_directory == tmp_path / "templates"

    def test_missing_manual_templates_directory_is_still_used(self, tmp_path):
        config.manual_templates_directory = tmp_path / "does_not_exist"
        assert config.templates_directory == tmp_path / "does_not_exist"

    def test_defaults_are_under_home_directory(self, tmp_path):
        config.manual_home_directory = tmp_path / "home"
        config.manual_templates_directory = None
        config.manual_data_directory = None
        config.manual_modules_directory = None

        assert config.templates_directory == tmp_path / "home" / "templates"
        assert config.data_directory == tmp_path / "home" / "data"
        assert config.modules_directory == tmp_path / "home" / "templates" / "modules"

    def test_default_home_directory_is_local_share(self):
        config.manual_home_directory = None
        assert config.home_directory == Path.home() / ".local/share/boilerplater"

    def test_log_path_is_none_unless_set(self, tmp_path):
        assert config.log_path is None
        config.manual_log_path = str(tmp_path / "log.txt")
        assert config.log_path == tmp_path / "log.txt"


class TestListCategories:
    def test_lists_sorted_directories(self):
        (config.templates_directory / "rust").mkdir()
        (config.templates_directory / "python").mkdir()
        assert config.list_categories() == ["python", "rust"]

    def test_excludes_files_and_modules_directory(self):
        (config.templates_directory / "python").mkdir()
        (config.templates_directory / "notes.txt").write_text("")
        config.manual_modules_directory = config.templates_directory / "modules"
        config.modules_directory.mkdir()
        assert config.list_categories() == ["python"]

    def test_missing_templates_directory_returns_empty(self, tmp_path):
        config.manual_templates_directory = tmp_path / "does_not_exist"
        assert config.list_categories() == []


class TestInit:
    def test_none_values_are_ignored(self):
        config.init(log_level=None, dry_run=None)
        assert config.log_level == "INFO"
        assert config.dry_run is False

    def test_kwargs_override_config_file(self, tmp_path):
        config_file = tmp_path / "config.yml"
        config_file.write_text("log_level: DEBUG\ndry_run: true\n")
        config.init(config_file=config_file, log_level="ERROR")
        assert config.log_level == "ERROR"
        assert config.dry_run is True

    def test_config_file_overrides_environment(self, tmp_path, monkeypatch):
        monkeypatch.setenv("BOILERPLATER_LOG_LEVEL", "WARNING")
        config_file = tmp_path / "config.yml"
        config_file.write_text("log_level: DEBUG\n")
        config.init(config_file=config_file)
        assert config.log_level == "DEBUG"

    def test_environment_is_loaded(self, monkeypatch):
        monkeypatch.setenv("BOILERPLATER_LOG_LEVEL", "WARNING")
        config.init()
        assert config.log_level == "WARNING"

    def test_empty_or_missing_config_file_is_ignored(self, tmp_path):
        empty_file = tmp_path / "empty.yml"
        empty_file.write_text("")
        config.init(config_file=empty_file)
        config.init(config_file=tmp_path / "missing.yml")
        assert config.log_level == "INFO"


def test_jinja2_keeps_trailing_newline_by_default():
    assert config.get_by_prefix("jinja2")["keep_trailing_newline"] is True
