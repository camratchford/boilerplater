import logging
from dataclasses import dataclass
from pathlib import Path
from shutil import copy2
from subprocess import PIPE, run

from jinja2 import FileSystemLoader, Template
from magic import from_file

from boilerplater.config import BoilerplaterConfig
from boilerplater.dependency_manager import DependencyManager
from boilerplater.environment import VariablePromptingEnvironment
from boilerplater.form import run_form
from boilerplater.template_config import BaseTemplateConfig

boilerplater_config = BoilerplaterConfig()
logger = logging.getLogger(__name__)


@dataclass()
class RenderingOutputData:
    output_path_template: Template
    subtemplate_path: Path
    subtemplate: Template = None
    will_copy: bool = False


def should_copy(path: Path, force_copy_patterns: set[str]) -> bool:
    mimetype = from_file(str(path), mime=True)
    force_copy_paths = [
        file for pattern in force_copy_patterns for file in path.parent.glob(pattern)
    ]

    return (
        path in force_copy_paths
        or not mimetype.startswith("text/")
        and mimetype
        not in {
            "application/json",
            "application/xml",
            "application/x-yaml",
            "application/toml",
        }
        and path.suffix
        not in {
            ".md",
            ".html",
        }
    )


def should_skip(path: Path, exclude_patterns: set[str]) -> bool:
    return path in [
        file for pattern in exclude_patterns for file in path.parent.glob(pattern)
    ]


def render_output_path(
    env: VariablePromptingEnvironment,
    template: str,
    target_path: Path,
):
    """output_path may contain a template tag '{{ var }}' that needs rendering as well"""
    name_path = Path(target_path) / template
    env.from_string(name_path.resolve().as_posix())
    return env.from_string(str(name_path))


def render_template_data(
    project_template_config: BaseTemplateConfig,
    dependency_manager: DependencyManager,
) -> list[RenderingOutputData]:
    template_loader = FileSystemLoader(project_template_config.path)
    jinaj2_settings = boilerplater_config.get_by_prefix("jinja2")
    template_env = VariablePromptingEnvironment(
        loader=template_loader, **jinaj2_settings
    )
    template_env.globals.update(dependency_manager.variables)
    defaults = {
        **dependency_manager.variable_default_values,
        **project_template_config.variable_default_values,
    }

    payload_data = []
    for sub_template in template_env.list_templates():
        subtemplate_path = project_template_config.path / sub_template
        if should_skip(subtemplate_path, dependency_manager.exclude_patterns):
            continue

        will_copy = should_copy(
            subtemplate_path, dependency_manager.force_copy_patterns
        )
        output_data = RenderingOutputData(
            output_path_template=render_output_path(
                template_env, sub_template, boilerplater_config.target_path
            ),
            subtemplate_path=subtemplate_path,
            subtemplate=template_env.get_template(sub_template)
            if not will_copy
            else None,
            will_copy=will_copy,
        )

        payload_data.append(output_data)

    if template_env.undeclared_variables:
        new_variables = run_form(
            variables=template_env.undeclared_variables, defaults=defaults
        )
        if new_variables is None:
            logger.info("Operation cancelled")
            raise SystemExit(0)
        dependency_manager.variables.update(new_variables)
        template_env.globals.update(dependency_manager.variables)

    return payload_data


def execute_run_on_complete_scripts(dependency_manager: DependencyManager):
    for script in dependency_manager.run_on_complete_scripts:
        script_path = boilerplater_config.target_path / script
        if not script_path.exists():
            logger.warning(
                f"run_on_complete_scripts script {script_path} does not exist"
            )
            continue
        script_process = run(
            args=f"./{script}",
            cwd=boilerplater_config.target_path.as_posix(),
            text=True,
            stdout=PIPE,
            stderr=PIPE,
        )
        if script_process.returncode:
            output = script_process.stdout or script_process.stderr or ""
            logger.warning(
                f"run_on_complete_scripts script {script_path} exited with error "
                f"code {script_process.returncode}: {output}"
            )
            return

        print(script_process.stdout)


def cleanup_files_matching_cleanup_patterns(dependency_manager: DependencyManager):
    if dependency_manager.project_template_config:
        cleanup_paths = {
            file
            for pattern in dependency_manager.cleanup_patterns
            for file in boilerplater_config.target_path.glob(pattern)
        }
        for file in cleanup_paths:
            file.unlink()


def render_project_template(dependency_manager: DependencyManager):
    template_list = [
        template_config
        for template_config in [
            dependency_manager.project_template_config,
            *dependency_manager.requirements,
        ]
        if template_config
    ]
    payload_data = [
        output_data
        for template_config in template_list
        for output_data in render_template_data(template_config, dependency_manager)
    ]

    for output_data in payload_data:
        output_path = Path(output_data.output_path_template.render())
        if not boilerplater_config.dry_run:
            output_path.parent.mkdir(parents=True, exist_ok=True)

        if output_data.will_copy:
            logger.debug(f"Copying: {output_data.subtemplate_path} to {output_path}")
            if boilerplater_config.dry_run:
                continue

            copy2(output_data.subtemplate_path, output_path)
            continue

        logger.debug(f"Rendering: {output_data.subtemplate_path} to {output_path}")
        if boilerplater_config.dry_run:
            continue

        output_path.write_text(
            output_data.subtemplate.render(output_path=output_path), encoding="utf-8"
        )
        output_path.chmod(mode=output_data.subtemplate_path.stat().st_mode)

    execute_run_on_complete_scripts(dependency_manager)
    cleanup_files_matching_cleanup_patterns(dependency_manager)
