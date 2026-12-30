# ComfyUI-dapao-TELA

**Windows RTX 50 系 · MAGI-2 本机自动安装版**。在正常使用 NVIDIA 显卡的 ComfyUI 中安装插件，按下表放好模型，运行整张工作流即可。第一次会准备运行库、查找模型、按需转换两份 VAE 并生成本机配置。后续只检查本地文件。运行结束由作者节点释放显存。

> **许可与来源**　这是独立社区适配。随插件提供的 [原版 TELA 节点](vendor/ORIGIN.md) 以及独立下载的 [引擎](https://github.com/paolaoshi/ComfyUI-dapao-TELA/releases/tag/v0.2.0) 适用 [Business Source License 1.1 全文](vendor/LICENSE) 与 [第三方声明](vendor/THIRD_PARTY_NOTICES.txt)。请先阅读生产使用条件和限制。模型、CUDA 和媒体工具各自遵循原许可。发布包不含模型，也不代用户接受其他软件的协议。

## 安装

1. 使用支持 Git 地址的 ComfyUI-Manager 安装本仓库。也可以在 ComfyUI 的 custom_nodes 目录执行下方命令。请将 python 换成启动 ComfyUI 的 Python。
2. 重启 ComfyUI，搜索 **dapao-TELA · MAGI-2 自动启动@炮老师的小课堂**。支持 install.py 的管理器会在首装时准备引擎。手动克隆或管理器跳过安装脚本时，第一次运行该节点会自动补齐。首次下载需要网络，也可以使用离线包。
3. 放好下表的模型，按接线说明运行。有同名官方节点时优先复用，缺少的三个节点由固定版本的上游源码补齐。无需再装 H3 或手动启动服务。只有实际运行本分支才会加载模型。

```powershell
git clone https://github.com/paolaoshi/ComfyUI-dapao-TELA.git
python -m pip install -r ./ComfyUI-dapao-TELA/requirements.txt
```

### 适用范围

- Windows x64、Python 3.11+、可用的 NVIDIA RTX 50 系 SM 12.0 显卡及 CUDA 13 兼容驱动。安装器检查 nvidia-smi、驱动版本和 [Microsoft VC++ x64 运行库](https://aka.ms/vs/17/release/vc_redist.x64.exe)。缺少系统驱动或 VC++ 时给出提示，不自动提权或改系统设置。
- 在 RTX 5090 D 32 GB、96 GB 内存机器上开发测试。相同架构的其他卡也要考虑显存、内存和磁盘容量。先用小尺寸短片测试。暂未覆盖 30/40 系、Linux、macOS 或多 GPU 调度。
- W4A8 主模型约 275 GB。建议使用高速 SSD。运行库下载约 112 MB。没有匹配依赖时，另需下载约 423 MB 的 [NVIDIA cuBLAS 包](https://pypi.org/project/nvidia-cublas/13.8.0.4/) 和约 198 MB 的 [FFmpeg 与 FFprobe](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-11-30-12-45)。解压、缓存和两份 VAE 转换请额外留足空间，建议至少预留 8 GB。
- 只从固定来源获取运行文件，优先复用通过校验的本机依赖。缺失时尝试直连，超时后可使用系统已有网络配置并续传。不会改代理、系统 PATH 或 H3 的引擎。安装时会验证发布包和文件 SHA-256。模型不在自动下载范围内。

## 模型放置

推荐按下表相对 **ComfyUI/models/** 放置。本插件会检查标准模型目录和 ComfyUI 配置的其他模型路径，也支持在 models/magi2 内按对应子目录放置。首次缺文件时会列出缺项。请使用可信的原始模型文件。

| 组件 | 建议位置 | 来源 |
|---|---|---|
| W4A8 主模型 | diffusion_models/w4a8_sharded/ 内保留 model.safetensors.index.json 和 41 个分片 | [魔搭](https://modelscope.cn/models/Alissonerdx/MAGI-2-ComfyUI/files) |
| 音频统计 | diffusion_models/audio_latent_stats.safetensors | [魔搭](https://modelscope.cn/models/Alissonerdx/MAGI-2-ComfyUI/files) |
| 文本编码器 | text_encoders/qwen3.5_27b_w4a8_int.safetensors | [魔搭](https://modelscope.cn/models/Alissonerdx/MAGI-2-ComfyUI/files) |
| 分词器 | text_encoders/Qwen3.5-27B/tokenizer.json | [Qwen 官方仓库](https://modelscope.cn/models/Qwen/Qwen3.5-27B/files) |
| 首帧编码器 | vae/Wan2.2_VAE.pth | [Wan2.2](https://modelscope.cn/models/Wan-AI/Wan2.2-TI2V-5B/files) |
| 视频解码 | vae/turbo_vae/model.safetensors | [MAGI-2-TurboVAED](https://huggingface.co/sand-ai/MAGI-2-TurboVAED/tree/main) |
| 音频编解码 | vae/ear_vae/pretrained_weight/ear_vae_44k.pyt | [EAR VAE](https://modelscope.cn/models/earlab/EAR_VAE/files) |
| V3 六步 LoRA | loras/magi2_dmd2_v3_4-6step_WIP_g0042.safetensors | [LoRA 目录](https://huggingface.co/Alissonerdx/MAGI-2-ComfyUI/tree/main/loras) |

自动方案只使用 W4A8，不需要原始全精度权重。Wan 和 EAR 原档将用受限的 PyTorch CPU 权重读取方式转换为 safetensors，并逐张量核验。已存在匹配的 Wan2.2_VAE.safetensors 和 ear_vae_44k.safetensors 时直接使用。原始模型保留。

## 接线与操作

| 从这里接出 | 接到这里 | 作用 |
|---|---|---|
| dapao-TELA 的 server | TelaVideoRender 的 server | 自动启动或复用本机服务 |
| 同一个 server | TelaFreeVRAM 的 server | 指定释放同一服务 |
| TelaVideoRender 的 video_path | TelaFreeVRAM 的 trigger | 等视频保存完成再释放 |
| TelaVideoRender 的 video_path | PreviewAny 的 source | 显示原片路径 |
| TelaFreeVRAM 的 status_json | 另一个 PreviewAny 的 source | 查看释放回执 |
| LoadImage 的 IMAGE | TelaVideoRender 的 ref_image | 可选的单张首帧，纯文生断开即可 |
| TelaAdvancedOptions 的 advanced | TelaVideoRender 的 advanced | 可设 Spark 为 on、spark_topk 为 0.25 |

服务固定只监听本机 127.0.0.1 的 8912 端口。两个作者节点的 server_url 可以填写 `http://127.0.0.1:8912`，连接 server 会优先使用自动提供的地址。保留 model 空白、audio 为 generate、seconds 为 0，使用上表 LoRA 时设 steps 为 6。25 fps 下 250 帧为 10 秒，宽高对齐 16 的倍数。output_path 留空时作者节点将文件保存到系统临时目录，保留作品请另存或指定新的完整 MP4 输出路径。

点击 **Run（运行）** 执行整张工作流。只运行选中的生成节点可能跳过显存释放。正常完成后作者节点会调用 /free，服务进程保留供下次使用。失败或中断时引擎在实际空闲 45 秒后尝试自动卸载，停止前端轮询不保证立即中止后台计算。切换其他分支时一起停用此分支的所有输出节点。当前验证的条件为纯文生和单图首帧，作者通用节点上的其他控件不代表 MAGI-2 已支持相应模式。

## 本地目录与离线安装

默认运行目录为与 ComfyUI 同级的 MAGI2_Tela_Lab。也可以在启动 ComfyUI 前设置 `DAPAO_TELA_MAGI2_HOME` 指向可写目录。不要放在 web 目录内。配置和缓存独立于插件源码。

- runtime/bin 保存本机引擎，downloads 保存下载包，deps 保存独立依赖，aux 保存已转换的 VAE，logs 保存启动日志。
- dapao-tela.json 记录模型路径和预算。已有手工配置不会自动改写。更换模型位置后可以修改该文件，或将其另存改名，待下次执行重新识别。高级用户可参考 [配置示例](config.example.json)。vram_budget 控制常驻权重，ram_budget 控制锁页内存上限，另需显存工作区。
- [运行包清单](runtime_release.json) 固定本次版本。离线时把原名引擎 ZIP 和缺失依赖的原包放入运行目录的 downloads，或通过 `DAPAO_TELA_ARCHIVES` 指向离线包目录。依赖名称和校验值见 [依赖清单源码](runtime_deps.py)。设置 `DAPAO_TELA_OFFLINE=1` 可禁止下载。
- 引擎仅把自动下载的依赖注入自己的进程。确需使用自备媒体工具时，可通过 `TELA_FFMPEG`、`TELA_FFPROBE` 指定可信程序的绝对路径。请勿使用来源不明的文件。
- 在插件目录运行 `python install.py` 可单独执行环境准备。使用 `python install.py --offline` 可检查离线安装。已装版本不会被覆盖。

## 手动适配更新

日常不查上游更新。当前引擎基于 [MAGI-2 支持](https://github.com/sfumato-ai/tela/pull/630) 和 [服务路由修复](https://github.com/sfumato-ai/tela/pull/631) 后的 [6aba3294](https://github.com/sfumato-ai/tela/tree/6aba3294f172ae2380f6e4bc250ae44f1aacb35d)。针对 W4A8 临时显存和 audio=generate 做了适配，包内附说明与补丁。上游原始 0.6.3 发行包与此社区构建不同。

更新插件后可把它当前固定的发行包准备到一个新候选目录。以下命令在插件目录运行，python 仍使用 ComfyUI 的解释器。

```powershell
git pull --ff-only
python install.py --candidate test1
python runtime_manager.py check test1
python runtime_manager.py stop
python runtime_manager.py activate test1
```

也可将另一个可信引擎手动放在运行目录下的 versions/test1/bin，再从 check 开始。check 使用临时回环端口检查 ABI、服务就绪、MAGI-2 参数路由和释放接口。它会提交故意越界的 Spark 参数，预期在推理前被拒绝。未启动主服务时跳过 stop。仅在 TELA 与 ComfyUI 都无任务时切换。切换完成后请跑短片复核，接口预检不代表画质或性能验证。恢复时先停止服务，再运行 `python runtime_manager.py rollback`。不要覆盖旧引擎。

## 验证

运行 `python -m unittest discover -s tests` 进行离线测试。服务状态可在 [本机 health](http://127.0.0.1:8912/health) 查看。请结合队列和实际显存占用判断任务状态。

[大炮 AI 主站](https://dapaoai.com/)
