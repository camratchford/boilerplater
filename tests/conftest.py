import os

import pytest

from boilerplater.__main__ import config


@pytest.fixture(autouse=True)
def isolate_boilerplater_dirs(tmp_path, monkeypatch):
    """
    Point the templates, data, and modules directories at empty, per-test directories.

    Without this, the singleton config falls back to whatever BOILERPLATER_*
    env vars or ~/.local/share/boilerplater directories happen to exist on the
    machine running the tests.
    """
    for name in list(os.environ):
        if name.startswith(config.env_prefix):
            monkeypatch.delenv(name)

    templates_directory = tmp_path / "conftest_templates"
    templates_directory.mkdir()
    data_directory = tmp_path / "conftest_data"
    data_directory.mkdir()
    modules_directory = tmp_path / "conftest_modules"
    modules_directory.mkdir()

    config.manual_home_directory = tmp_path / "conftest_home"
    config.manual_templates_directory = templates_directory
    config.manual_data_directory = data_directory
    config.manual_modules_directory = modules_directory
    config.manual_log_path = None
    config.config_file = None
    config.target_path = None
    config.dry_run = False
    config.log_level = "INFO"

    yield
