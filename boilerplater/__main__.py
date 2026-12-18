import logging
from pathlib import Path
from typing import Annotated

from click import Choice
from typer import Argument, Context, Option, Typer

from boilerplater.config import BoilerplaterConfig
from boilerplater.dependency_manager import DependencyManager, default_names
from boilerplater.form import run_form
from boilerplater.generation import generate_project_template
from boilerplater.logging_init import configure_logging
from boilerplater.rendering import render_project_template

cli = Typer(pretty_exceptions_enable=False)
config = BoilerplaterConfig()
logger = logging.getLogger(__name__)


def load_templates_directory(ctx: Context):
    templates_directory = ctx.params.get("templates_directory")
    if isinstance(templates_directory, Path) and templates_directory.is_dir():
        config.manual_templates_directory = templates_directory


def complete_category(ctx: Context, incomplete: str):
    load_templates_directory(ctx)
    for category in config.list_categories():
        if category.startswith(incomplete):
            yield category.replace(" ", r"\ ")


def list_templates(category_directory: Path) -> list[str]:
    return sorted(path.name for path in category_directory.iterdir() if path.is_dir())


def complete_template(ctx: Context, incomplete: str):
    load_templates_directory(ctx)
    category = ctx.params.get("category")
    if not category:
        return

    category_directory = config.templates_directory / category
    if not category_directory.is_dir():
        return

    for template in list_templates(category_directory):
        if template.startswith(incomplete):
            yield template.replace(" ", r"\ ")


def prompt_for_choice(name: str, choices: list[str]) -> str:
    if not choices:
        logger.error(f"No {name} choices found in {config.templates_directory}")
        raise SystemExit(1)

    form_values = run_form({name: Choice(choices)})
    if form_values is None:
        logger.info("Cancelled form input. Exiting.")
        raise SystemExit(0)
    return form_values[name]


def resolve_project_template(
    category: str | None, project_template: str | None
) -> Path:
    if not category:
        category = prompt_for_choice("category", config.list_categories())

    category_directory = config.templates_directory / category
    if not category_directory.is_dir():
        logger.error(f"Category '{category_directory}' does not exist")
        raise SystemExit(1)

    if not project_template:
        project_template = prompt_for_choice(
            "template", list_templates(category_directory)
        )

    template_directory = category_directory / project_template
    if not template_directory.is_dir():
        logger.error(f"Template '{template_directory}' does not exist")
        raise SystemExit(1)

    return template_directory


def create_missing_directories():
    for label, directory in [
        ("templates-dir", config.templates_directory),
        ("data-dir", config.data_directory),
        ("modules-dir", config.modules_directory),
    ]:
        if directory.is_dir():
            continue
        logger.info(f"{label} {directory} does not exist. Creating directory")
        if not config.dry_run:
            directory.mkdir(parents=True)


def prompt_for_generated_project(reference_directory: Path) -> dict[str, str]:
    required_variables = {
        "reference_module_name": str,
        "reference_package_name": str,
        "reference_capital_name": str,
        "description": str,
        "template_name": str,
        "category_name": str,
    }
    names = default_names(reference_directory.resolve().name)
    defaults = {
        "reference_module_name": names["module_name"],
        "reference_package_name": names["package_name"],
        "reference_capital_name": names["capital_name"],
        "description": "",
        "template_name": names["package_name"],
    }
    form_values = run_form(
        required_variables,
        defaults=defaults,
        title="Generate Template - Collect Variables",
    )
    if form_values is None:
        logger.info("Cancelled form input. Exiting.")
        raise SystemExit(0)
    return form_values


@cli.command()
def main(
    target_path: Annotated[
        Path,
        Argument(
            dir_okay=True,
            help="The destination of the rendered project template. "
            "If the --generate flag is used, the reference directory that a template will be made from.",
        ),
    ],
    category: Annotated[
        Path | None,
        Option(
            "-c",
            "--category",
            autocompletion=complete_category,
            help="Select which language / framework the templates belong to. "
            "[dim](Will prompt if none is provided.)",
            dir_okay=True,
        ),
    ] = None,
    project_template: Annotated[
        Path | None,
        Option(
            "-t",
            "--template",
            autocompletion=complete_template,
            help="Select a project template [dim](Will prompt if none is provided.)",
            dir_okay=True,
        ),
    ] = None,
    templates_directory: Annotated[
        Path,
        Option(
            "--templates-dir",
            help="Location of your project templates.",
            dir_okay=True,
        ),
    ] = None,
    data_directory: Annotated[
        Path,
        Option(
            "--data-dir",
            help="Location of your YAML variable files.",
            dir_okay=True,
        ),
    ] = None,
    modules_directory: Annotated[
        Path,
        Option(
            "--modules-dir",
            help="Location of template modules.",
            dir_okay=True,
        ),
    ] = None,
    config_file: Annotated[
        Path | None,
        Option(
            "-C",
            "--config-file",
            help="Location of the boilerplater config file",
            dir_okay=False,
            file_okay=True,
        ),
    ] = None,
    log_level: Annotated[
        str | None,
        Option(
            "--log-level",
            help="The stdlib logging module's log level "
            f"[dim](default: {config.log_level})",
        ),
    ] = None,
    init: Annotated[
        bool,
        Option(
            "--init",
            help="Creates the templates-dir, modules-dir, and data-dir directories if they do not already exist.",
        ),
    ] = False,
    generate: Annotated[
        bool,
        Option(
            "--generate",
            help="Create project template from existing project",
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        Option(
            "--dry-run",
            help="Do not copy or render templates",
        ),
    ] = False,
):
    config.init(
        config_file=config_file,
        manual_templates_directory=templates_directory,
        manual_data_directory=data_directory,
        manual_modules_directory=modules_directory,
        target_path=target_path,
        log_level=log_level,
        dry_run=dry_run or None,
    )
    configure_logging()

    if init:
        create_missing_directories()

    if generate:
        generate_project_template(
            reference_directory=target_path,
            **prompt_for_generated_project(target_path),
        )
        return

    template = resolve_project_template(
        str(category) if category else None,
        str(project_template) if project_template else None,
    )
    dependency_manager = DependencyManager(project_template=template)
    dependency_manager.load_project_template()
    render_project_template(dependency_manager)


if __name__ == "__main__":
    cli()
