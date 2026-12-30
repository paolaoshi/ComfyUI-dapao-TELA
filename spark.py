"""Expose an explicit on/off value to TelaAdvancedOptions.spark."""


class DapaoTelaMagi2Spark:
    CATEGORY = "dapao-TELA"
    FUNCTION = "value"
    DESCRIPTION = ("开关只传给 TELA 的 spark 选项。关闭使用完整注意力，保留比例仍可在作者的高级节点设置。"
                   "同一镜头比较时请固定种子、步数、素材与尺寸。")
    # Mirror the upstream combo so Comfy can validate the connection in old and new graph formats.
    RETURN_TYPES = (["", "on", "off"],)
    RETURN_NAMES = ("spark",)

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"enabled": ("BOOLEAN", {
            "default": True, "display_name": "Spark 加速",
            "label_on": "开启", "label_off": "关闭",
            "tooltip": "开启使用 Spark 稀疏注意力。关闭时不改变步数、模型和种子。"
        })}}

    def value(self, enabled=True):
        if not isinstance(enabled, bool):
            raise ValueError("Spark 开关需要布尔值。")
        return ("on" if enabled else "off",)
