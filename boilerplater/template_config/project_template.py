from boilerplater.template_config.base_template import BaseTemplateConfig


class ProjectTemplateConfig(BaseTemplateConfig):
    category: str
    add_ons: list[str] = []
