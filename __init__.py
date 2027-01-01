"""ComfyUI-dapao-TELA. No downloads, CUDA work or server startup on import."""
from .original import DapaoMagi2OriginalStudio, DapaoMagi2OriginalRefine
from .quick import DapaoTelaMagi2Generate, DapaoTelaMagi2Video, DapaoTelaMagi2Studio, DapaoTelaMagi2Refine
from .magi2 import DapaoTelaMagi2AutoStart

from .media import DapaoTelaMagi2Media
from .refinement import DapaoTelaMagi2Refiner
from .spark import DapaoTelaMagi2Spark

WEB_DIRECTORY = "./web"
NODE_CLASS_MAPPINGS = {"DapaoMagi2OriginalStudio": DapaoMagi2OriginalStudio,
                       "DapaoMagi2OriginalRefine": DapaoMagi2OriginalRefine,
                       "DapaoTelaMagi2Refine": DapaoTelaMagi2Refine,
                       "DapaoTelaMagi2Studio": DapaoTelaMagi2Studio,
                       "DapaoTelaMagi2Generate": DapaoTelaMagi2Generate,
                       "DapaoTelaMagi2Video": DapaoTelaMagi2Video,
                       "DapaoTelaMagi2Refiner": DapaoTelaMagi2Refiner,
                       "DapaoTelaMagi2Spark": DapaoTelaMagi2Spark,
                       "DapaoTelaMagi2AutoStart": DapaoTelaMagi2AutoStart,
                       "DapaoTelaMagi2Media": DapaoTelaMagi2Media}
NODE_DISPLAY_NAME_MAPPINGS = {
    "DapaoMagi2OriginalStudio": "大炮 MAGI-2 原版一体化@炮老师的小课堂",
    "DapaoMagi2OriginalRefine": "大炮 MAGI-2 原版精修@炮老师的小课堂",
    "DapaoTelaMagi2Refine": "dapao-TELA · Refiner 二次精修@炮老师的小课堂",
    "DapaoTelaMagi2Studio": "dapao-TELA · MAGI-2 视频生成@炮老师的小课堂",
    "DapaoTelaMagi2Generate": "dapao-TELA · 生成参数@炮老师的小课堂",
    "DapaoTelaMagi2Video": "dapao-TELA · 视频与精修参数@炮老师的小课堂",
    "DapaoTelaMagi2Refiner": "dapao-TELA · 底片与精修@炮老师的小课堂",
    "DapaoTelaMagi2Spark": "dapao-TELA · Spark 开关@炮老师的小课堂",
    "DapaoTelaMagi2Media": "dapao-TELA · MAGI-2 智能一体化@炮老师的小课堂",
    "DapaoTelaMagi2AutoStart": "dapao-TELA · MAGI-2 自动启动@炮老师的小课堂",
}


def _register_upstream():
    # Prefer the user's own TELA nodes. Do not copy into sibling custom_nodes folders.
    import nodes
    wanted = ("TelaVideoRender", "TelaAdvancedOptions", "TelaFreeVRAM")
    if all(name in nodes.NODE_CLASS_MAPPINGS for name in wanted):
        return
    from . import vendor
    for name in wanted:
        if name not in nodes.NODE_CLASS_MAPPINGS:
            NODE_CLASS_MAPPINGS[name] = vendor.NODE_CLASS_MAPPINGS[name]
            NODE_DISPLAY_NAME_MAPPINGS[name] = vendor.NODE_DISPLAY_NAME_MAPPINGS[name]


_register_upstream()
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
