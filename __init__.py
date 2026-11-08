from typing_extensions import override
from comfy_api.latest import ComfyExtension, io

from .magik_background_builder import MagikBackgroundBuilder

WEB_DIRECTORY = "js"


class MagikBackgroundBuilderExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return [MagikBackgroundBuilder]


async def comfy_entrypoint() -> MagikBackgroundBuilderExtension:
    return MagikBackgroundBuilderExtension()
