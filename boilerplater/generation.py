import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from shutil import copy2
from typing import Sequence

from pathspec import PathSpec
from pathspec.patterns.gitignore.basic import GitIgnoreBasicPattern
from yaml import safe_dump

from boilerplater.config import BoilerplaterConfig
from boilerplater.rendering import should_copy

config = BoilerplaterConfig()
logger = logging.getLogger(__name__)

DEFAULT_EXCLUDE_PATTERNS = ["boilerplater.yml"]
DEFAULT_FORCE_COPY_PATTERNS = ["*.j2"]
DEFAULT_CLEANUP_PATTERNS = [".placeholder", ".gitkeep"]


@dataclass()
class CopiedFile:
    reference_path: Path
    output_path: Path


@dataclass()
class TemplatedFile:
    reference_path: Path
    output_path: Path
    content: str


@dataclass()
class GenerationOutputData:
    copied_files: list[CopiedFile] = field(default_factory=list)
    templated_files: list[TemplatedFile] = field(default_factory=list)


def list_reference_files(reference_directory: Path) -> set[str]:
    ignore_lines = ["/.git/"]
    gitignore = reference_directory / ".gitignore"
    if gitignore.is_file():
        ignore_lines.extend(gitignore.read_text().splitlines())
    spec = PathSpec(map(GitIgnoreBasicPattern, ignore_lines))
    return set(spec.match_tree_files(reference_directory.as_posix(), negate=True))


def escape_jinja_syntax(text: str) -> str:
    start_strings = [
        config.jinja2_variable_start_string,
        config.jinja2_block_start_string,
        config.jinja2_comment_start_string,
    ]
    pattern = "|".join(re.escape(start_string) for start_string in start_strings)
    variable_start = config.jinja2_variable_start_string
    variable_end = config.jinja2_variable_end_string
    return re.sub(
        pattern,
        lambda match: f"{variable_start} '{match.group()}' {variable_end}",
        text,
    )


def make_tag(variable_name: str) -> str:
    return f"{config.jinja2_variable_start_string} {variable_name} {config.jinja2_variable_end_string}"


def set_tags_in_text(text: str, replace_map: dict[str, str]) -> str:
    tags_by_word = {}
    for variable_name, word in replace_map.items():
        if word and word not in tags_by_word:
            tags_by_word[word] = make_tag(variable_name)
    if not tags_by_word:
        return text

    words = sorted(tags_by_word, key=len, reverse=True)
    pattern = "|".join(re.escape(word) for word in words)
    return re.sub(pattern, lambda match: tags_by_word[match.group()], text)


def set_tags_in_file(file: Path, replace_map: dict[str, str]) -> str:
    return set_tags_in_text(escape_jinja_syntax(file.read_text()), replace_map)


def set_tags_in_path(relative_path: str, replace_map: dict[str, str]) -> Path:
    return Path(set_tags_in_text(relative_path, replace_map))


def generate_output_data(
    reference_directory: Path,
    project_template: Path,
    replace_map: dict[str, str],
    explicit_include_paths: Sequence[Path] = (),
) -> GenerationOutputData:
    relative_paths = list_reference_files(reference_directory)
    relative_paths.update(
        path.relative_to(reference_directory).as_posix()
        for path in explicit_include_paths
    )

    output_data = GenerationOutputData()
    for relative_path in sorted(relative_paths):
        path = reference_directory / relative_path
        if not path.is_file():
            continue

        output_path = project_template / set_tags_in_path(relative_path, replace_map)
        if should_copy(path, set(DEFAULT_FORCE_COPY_PATTERNS)):
            output_data.copied_files.append(
                CopiedFile(reference_path=path, output_path=output_path)
            )
            continue

        output_data.templated_files.append(
            TemplatedFile(
                reference_path=path,
                output_path=output_path,
                content=set_tags_in_file(path, replace_map),
            )
        )

    return output_data


def build_template_config(
    template_name: str, category_name: str, description: str
) -> dict:
    return {
        "name": template_name,
        "category": category_name,
        "description": description,
        "exclude_patterns": DEFAULT_EXCLUDE_PATTERNS,
        "force_copy_patterns": DEFAULT_FORCE_COPY_PATTERNS,
        "cleanup_patterns": DEFAULT_CLEANUP_PATTERNS,
    }


def write_output_data(output_data: GenerationOutputData):
    for templated_file in output_data.templated_files:
        logger.info(
            f"Create template: ({templated_file.reference_path})->{templated_file.output_path}"
        )
        if config.dry_run:
            continue
        templated_file.output_path.parent.mkdir(parents=True, exist_ok=True)
        templated_file.output_path.write_text(templated_file.content)
        templated_file.output_path.chmod(templated_file.reference_path.stat().st_mode)

    for copied_file in output_data.copied_files:
        if copied_file.output_path.exists() and copied_file.output_path.samefile(
            copied_file.reference_path
        ):
            continue
        logger.info(
            f"Copy file: ({copied_file.reference_path})->{copied_file.output_path}"
        )
        if config.dry_run:
            continue
        copied_file.output_path.parent.mkdir(parents=True, exist_ok=True)
        copy2(copied_file.reference_path, copied_file.output_path)


def generate_project_template(
    reference_directory: Path,
    reference_module_name: str,
    reference_package_name: str,
    reference_capital_name: str,
    description: str,
    template_name: str,
    category_name: str,
    explicit_include_paths: Sequence[Path] = (),
) -> Path:
    project_template = config.templates_directory / category_name / template_name
    replace_map = {
        "module_name": reference_module_name,
        "package_name": reference_package_name,
        "capital_name": reference_capital_name,
    }
    output_data = generate_output_data(
        reference_directory,
        project_template,
        replace_map,
        explicit_include_paths,
    )

    template_config_path = project_template / "boilerplater.yml"
    logger.info(f"Create template config: {template_config_path}")
    if not config.dry_run:
        project_template.mkdir(parents=True, exist_ok=True)
        template_config = build_template_config(
            template_name, category_name, description
        )
        template_config_path.write_text(safe_dump(template_config, sort_keys=False))

    write_output_data(output_data)
    return project_template
