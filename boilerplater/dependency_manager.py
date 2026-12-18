import logging
from datetime import datetime
from pathlib import Path
from pprint import pformat
from typing import Any

from slugify import slugify
from yaml import safe_load

from boilerplater.config import BoilerplaterConfig
from boilerplater.form import run_form
from boilerplater.template_config import (
    BaseTemplateConfig,
    ModuleTemplateConfig,
    ProjectTemplateConfig,
)

logger = logging.getLogger(__name__)


def default_names(reference_name: str) -> dict[str, str]:
    return {
        "module_name": slugify(reference_name, separator="_"),
        "package_name": reference_name,
        "capital_name": " ".join(
            word.capitalize()
            for word in slugify(reference_name, separator=" ").split(" ")
        ),
    }


def load_yaml_mapping(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}

    with open(path, "r") as file:
        data = safe_load(file)

    if data is None:
        return {}
    if not isinstance(data, dict):
        raise TypeError(
            f"YAML file '{path}' top-level data structure must be a mapping."
        )
    return data


class DependencyManager:
    def __init__(self, project_template: Path):
        self.template = project_template
        self.module_configs: dict[str, ModuleTemplateConfig] = {}
        self.project_template_config: ProjectTemplateConfig | None = None
        self.variables: dict[str, Any] = {"now": datetime.now()}
        self.variable_default_values: dict[str, Any] = {}

        self.exclude_patterns: set[str] = set()
        self.force_copy_patterns: set[str] = set()
        self.cleanup_patterns: set[str] = set()
        self.run_on_complete_scripts: list[Path] = []

        self.requirements: list[ModuleTemplateConfig] = []

    def load_project_template(self):
        self.load_defaults()
        self.load_variables()
        self.load_modules()

        template_config_data = load_yaml_mapping(self.template / "boilerplater.yml")
        self.project_template_config = ProjectTemplateConfig(
            **{
                "name": self.template.name,
                **template_config_data,
                "path": self.template,
                "category": self.template.parent.name,
            }
        )
        self.add_patterns(self.project_template_config)

        self.project_template_config.requirements.extend(self.load_add_ons())
        self.requirements.extend(self.get_requirements(self.project_template_config))
        for requirement in self.requirements:
            self.add_patterns(requirement)

    def add_patterns(self, template_config: BaseTemplateConfig):
        self.exclude_patterns.update(template_config.exclude_patterns or [])
        self.force_copy_patterns.update(template_config.force_copy_patterns or [])
        self.cleanup_patterns.update(template_config.cleanup_patterns or [])
        for script in template_config.run_on_complete_scripts or []:
            if script not in self.run_on_complete_scripts:
                self.run_on_complete_scripts.append(script)

    def get_requirements(
        self,
        template_config: BaseTemplateConfig,
        requirements: list[ModuleTemplateConfig] | None = None,
        category: str | None = None,
    ):
        self.load_modules()
        if requirements is None:
            requirements = []
        if category is None:
            category = template_config.category

        for requirement in template_config.requirements:
            if requirement not in self.module_configs:
                raise KeyError(f"No module with name: {requirement}")

            if requirement in requirements:
                continue

            module_config = self.module_configs[requirement]
            if module_config.requirements:
                self.get_requirements(module_config, requirements, category)

            if category not in module_config.target_categories:
                raise ValueError(
                    f"Listed required module '{module_config.name}' "
                    f"does not support the selected template's category."
                )

            requirements.append(module_config)

        return requirements

    def load_add_ons(self) -> list[str]:
        if not self.project_template_config.add_ons:
            return []

        for add_on in self.project_template_config.add_ons:
            if add_on not in self.module_configs:
                raise KeyError(
                    f"Cannot process add-ons for project template {self.project_template_config.name}. "
                    f"No module with name '{add_on}' exists."
                )

        available_add_ons = {
            add_on: bool for add_on in self.project_template_config.add_ons
        }
        selected_add_ons = run_form(
            variables=available_add_ons, title="Select Add-ons", defaults={}
        )
        if not selected_add_ons:
            return []
        return [add_on for add_on, enabled in selected_add_ons.items() if enabled]

    def load_modules(self):
        config = BoilerplaterConfig()
        if not config.modules_directory.is_dir():
            logger.debug(
                f"Modules dir '{config.modules_directory}' does not exist. Skipping."
            )
            return

        for module in config.modules_directory.iterdir():
            if module.name in self.module_configs:
                continue

            module_data = load_yaml_mapping(module / "boilerplater.yml")
            if not module_data:
                continue

            module_config = ModuleTemplateConfig(
                **{"name": module.name, **module_data, "path": module}
            )
            self.module_configs[module.name] = module_config

    def load_defaults(self):
        config = BoilerplaterConfig()
        defaults = default_names(Path(config.target_path).stem)
        logger.debug(f"Defaults: {pformat(defaults, indent=2, width=100)}")
        self.variable_default_values = defaults

    def load_variables(self):
        config = BoilerplaterConfig()
        if not config.data_directory.is_dir():
            logger.debug(
                f"Data dir '{config.data_directory}' does not exist. Skipping."
            )
            return

        for data_file in sorted(config.data_directory.iterdir()):
            if data_file.suffix not in [".yml", ".yaml"]:
                continue
            logger.info(f"Loading variables from: {data_file}")
            try:
                self.variables.update(load_yaml_mapping(data_file))
            except TypeError as error:
                logger.warning(f"Skipping data file: {error}")
