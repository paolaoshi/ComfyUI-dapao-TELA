"""ComfyUI-dapao-TELA. No service work during extension discovery."""
from .magi2 import DapaoTelaMagi2AutoStart

WEB_DIRECTORY = "./web"
NODE_CLASS_MAPPINGS = {"DapaoTelaMagi2AutoStart": DapaoTelaMagi2AutoStart}
NODE_DISPLAY_NAME_MAPPINGS = {
    "DapaoTelaMagi2AutoStart": "dapao-TELA · MAGI-2 自动启动@炮老师的小课堂",
}
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
