import logging
from pathlib import Path
from typing import Annotated

from byoconfig import BYOConfig
from byoconfig.singleton import SingletonMetaclass

logger = logging.getLogger(__name__)
home = Path().home()
this_dir = Path(__file__).parent
base_module: Annotated[str, "excluded"] = __name__.split(".")[0]


class BoilerplaterConfig(BYOConfig, metaclass=SingletonMetaclass):
    """App Config, a singleton object"""

    app_name: Annotated[str, "excluded"] = base_module.replace("_", "-")
    env_prefix: Annotated[str, "excluded"] = base_module.upper()
    config_file: Annotated[Path, "excluded"] = None
    project_root: Annotated[Path, "excluded"] = (
        Path().home() / ".local/share" / app_name
    )

    log_level: str = "INFO"
    log_datefmt: str = "[%Y/%m/%d-%H:%M:%S]"
    log_ignore_warnings: bool = True

    manual_home_directory: Path | None = None
    manual_templates_directory: Path | None = None
    manual_data_directory: Path | None = None
    manual_modules_directory: Path | None = None
    manual_log_path: Path | None = None

    dry_run: bool = False
    target_path: Path | None = None

    jinja2_block_start_string: str = "{%"
    jinja2_block_end_string: str = "%}"
    jinja2_variable_start_string: str = "{{"
    jinja2_variable_end_string: str = "}}"
    jinja2_comment_start_string: str = "{#"
    jinja2_comment_end_string: str = "#}"
    jinja2_line_statement_prefix: str = None
    jinja2_line_comment_prefix: str = None
    jinja2_trim_blocks: bool = False
    jinja2_lstrip_blocks: bool = False
    jinja2_newline_sequence: str = "\n"
    jinja2_keep_trailing_newline: bool = True

    def __init__(self, **kwargs):
        self.init(**kwargs)

    def init(self, **kwargs):
        kwargs = {key: value for key, value in kwargs.items() if value is not None}
        self.load_from_environment(prefix=kwargs.get("env_prefix", self.env_prefix))
        config_file = kwargs.get("config_file", self.config_file)
        if (
            config_file
            and Path(config_file).is_file()
            and Path(config_file).read_text()
        ):
            self.load_from_file(Path(config_file))
        self.update(kwargs)

    @property
    def log_path(self):
        if self.manual_log_path:
            return Path(self.manual_log_path)
        return None

    @property
    def home_directory(self):
        if self.manual_home_directory:
            return Path(self.manual_home_directory)
        return self.project_root

    @property
    def templates_directory(self):
        if self.manual_templates_directory:
            return Path(self.manual_templates_directory)
        return self.home_directory / "templates"

    @property
    def data_directory(self):
        if self.manual_data_directory:
            return Path(self.manual_data_directory)
        return self.home_directory / "data"

    @property
    def modules_directory(self):
        if self.manual_modules_directory:
            return Path(self.manual_modules_directory)
        return self.templates_directory / "modules"

    def list_categories(self) -> list[str]:
        if not self.templates_directory.is_dir():
            return []
        return sorted(
            path.name
            for path in self.templates_directory.iterdir()
            if path.is_dir() and path.resolve() != self.modules_directory.resolve()
        )
