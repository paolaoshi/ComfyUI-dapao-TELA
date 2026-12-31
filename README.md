# ComfyUI-dapao-TELA

**Windows RTX 50 系 · MAGI-2 本机自动安装版**。在正常使用 NVIDIA 显卡的 ComfyUI 中安装插件，按下表放好模型，运行整张工作流即可。第一次会准备运行库、查找模型、按需转换两份 VAE 并生成本机配置。后续只检查本地文件。默认在运行结束后由作者节点释放显存。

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
| DMD2 V3 加速 LoRA | loras/magi2_dmd2_v3_4-6step_WIP_g0042.safetensors | [LoRA 目录](https://huggingface.co/Alissonerdx/MAGI-2-ComfyUI/tree/main/loras) |

自动方案只使用 W4A8，不需要原始全精度权重。Wan 和 EAR 原档将用受限的 PyTorch CPU 权重读取方式转换为 safetensors，并逐张量核验。已存在匹配的 Wan2.2_VAE.safetensors 和 ear_vae_44k.safetensors 时直接使用。原始模型保留。

## 接线与操作

| 从这里接出 | 接到这里 | 作用 |
|---|---|---|
| dapao-TELA 的 server | TelaVideoRender 的 server | 自动启动或复用本机服务 |
| dapao-TELA 的 **释放控制** | TelaFreeVRAM 的 server | 勾选自动释放时才传递服务 |
| TelaVideoRender 的 video_path | TelaFreeVRAM 的 trigger | 等视频保存完成再释放 |
| TelaVideoRender 的 video_path | PreviewAny 的 source | 显示原片路径 |
| TelaFreeVRAM 的 status_json | 另一个 PreviewAny 的 source | 查看释放回执 |
| LoadImage 的 IMAGE | TelaVideoRender 的 ref_image | 可选的单张首帧，纯文生断开即可 |
| TelaAdvancedOptions 的 advanced | TelaVideoRender 的 advanced | 可设 Spark 为 on、spark_topk 为 0.25 |

服务固定只监听本机 127.0.0.1 的 8912 端口。两个作者节点的 server_url 可以填写 `http://127.0.0.1:8912`，连接 server 会优先使用自动提供的地址。保留 model 空白、audio 为 generate、seconds 为 0，使用上表 LoRA 时设 steps 为 6。25 fps 下 250 帧为 10 秒，宽高对齐 16 的倍数。output_path 留空时作者节点将文件保存到系统临时目录，保留作品请另存或指定新的完整 MP4 输出路径。

点击 **Run（运行）** 执行整张工作流。只运行选中的生成节点可能跳过显存释放。默认正常完成后作者节点会调用 /free，服务进程保留供下次使用。开启自动释放时，失败或中断后引擎会在实际空闲 45 秒后尝试自动卸载，停止前端轮询不保证立即中止后台计算。切换其他分支时一起停用此分支的所有输出节点。上述基础接线适用于文生和单图首帧，更多条件见下方多模态接线。

## 加速 LoRA

旧工作流在自动启动节点选择加速 LoRA。当前一体化版在 #21 选择文件、强度和步数。默认启用，保留原来的设置。停用时跳过该文件的加载和校验，下一次按开关重新判断，不改动本机配置或模型。首次建立模型配置仍按安装要求准备依赖。作者的采样步数与 Spark 独立保留。DMD2 V3 建议先用 6 步，细节可试 8 步，关闭加速 LoRA 做质量对照时建议在视频生成节点手动设 16 步。运行前先确认整张图的开关和步数。

切换 LoRA 需要在本机托管服务空闲时重新启动 TELA。节点核验队列、进程、文件和参数。若服务繁忙，先等任务完成。实际使用情况可在素材回执和日志中确认。

## 显存模式与释放

- 平时选 **自动** 并保留 **自动释放显存**。连接本包素材节点与作者的生成节点时，已验证的 R2 W4A8 运行库会在每次提交前，根据目标尺寸、时长、帧率、提示词、当前启用的参考素材以及空闲显存，在 1–6 GB 之间选择常驻权重预算。素材回执显示“按任务”与实际预算。小任务可多留权重，大任务为采样和解码留出空间。分辨率、时长、步数、Spark 和种子均保持原值。
- 权重预算只占总显存的一部分。空闲显存低于 26 GiB 时默认退到 1 GB。引擎还会根据实际工作区检查余量，过大的任务仍可能被拒绝。先试 512×288、4 秒和四步，再决定是否加大。多个程序同时抢显存时可手动选低显存。
- 上述规划仅适用于已核验的 R2 引擎和默认 2gb 配置。公开 v0.2.0 的 R1 引擎、其它版本、非标准接线、额外高级选项、读不到显存或关闭自动释放时沿用原策略，回执显示“沿用配置”。用户自定义的非默认预算仍然保留。低显存固定 1 GB，高显存按空闲 GiB 减 24 后取 1 到 6 GB，读数不可用时选 2 GB。手动档位不会按任务调整。
- 自动释放默认开启。关闭时必须把释放节点接到第二个输出「释放控制」，避免旧工作流继续卸载。关闭会跳过释放节点及其下游，不再启用 45 秒空闲卸载。计算结束后引擎可能已经为了视频解码腾出大块内存，保留的是可复用状态。需要手动释放时可将作者释放节点直接指向本机服务。
- 切档先核验服务进程、参数和任务队列。只在本地托管实例空闲时按需重启 TELA。其他服务、错误指纹、忙碌实例会返回明确错误。

## 多模态接线

版本要求为支持本机 V2 条件接口的适配引擎。公开 v0.2.0 版只支持基础接线。多模态和固定音轨还需要启用 [作者 MAGI-2-ComfyUI 编码节点](https://github.com/alisson-anjos/MAGI-2-ComfyUI)，保留上表 Qwen 和分词器、原始 Wan2.2_VAE.pth、ear_vae/pretrained_weight/ear_vae_44k.pyt 和音频统计文件。只有转换后的 VAE 时，请先补原始文件。该分支只调用编码器，视频采样仍由 TELA W4A8 完成。版本不匹配时明确停止。

在基础接线上加入 **dapao-TELA · MAGI-2 智能一体化@炮老师的小课堂**。原来接到生成节点的高级选项和首帧改接到此节点，或在节点内上传首帧。

| 来源 | 目标 |
|---|---|
| 自动启动的 server | 智能一体化的 server 和 TelaVideoRender 的 server |
| TelaAdvancedOptions 的 advanced | 智能一体化的 advanced |
| 智能一体化的首帧、高级选项、提示词、尺寸、帧数 | TelaVideoRender 的 ref_image、advanced、prompt、size、frames |
| 智能一体化的实际素材 | PreviewAny 的 source |

### 智能识别与选段

- 首帧 / 文生视频页不放图即可文生，放图固定开场，参考声音单独添加。选择全能参考可混合拖入图片、视频和音频，单张参考图只借外观。需要固定开场时，把开场图放进左侧「固定首帧」。
- 两页各自保存素材与提示词。默认识别已启用的素材。点缩略图将 ref_1 等编号插入光标位置，首帧和引导音轨单列。点文件名可设用途、替换配音、重排或停用。移除素材后请核对正文中的引用。
- 视频默认使用原声作参考，无声视频按静音处理。独立音频默认仅参考，可换成锁定整轨或前段续声。锁定整轨会裁切或补静音，前段原声＋续声在接缝处约 23 毫秒淡化。锁音为本机适配。
- 悬停素材点剪刀，可拖动两端或输入秒数、预览选段。运行时由本机 FFmpeg 截取需要的范围，保留原件。参考时长按选段检查。视频起止点会按帧率对齐。剪辑参数可随工作流保存，跨机器另带原始素材。
- 高级设置可改为手动指定模式或选择编码器。无本地提示词优化或在线提示词 API，文本原样送入模型。旧版手动模式仍能执行。

[公开推理参考格式与上限](https://github.com/SandAI-org/MAGI-2#references) 为 50 张参考图、10 段参考视频和 10 段独立音频，视频与独立音频各类总长分别不超过 60 秒，每段 2 到 30 秒。视频配对音轨不单独编号。目标、文本与参考条件总行数受引擎 262143 行及实际可用显存限制。无法保证一台机器能跑满所有素材。请勿分享包含私人素材的工作流、日志或本机 conditions 缓存。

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

## 独立 Spark 开关

将 **dapao-TELA · Spark 开关@炮老师的小课堂** 的输出接到 **TelaAdvancedOptions** 的 spark。点击开关可以直接在 on 与 off 间切换，原始高级选项的 spark_topk 保留不变。开启时按保留比例执行稀疏注意力，关闭时执行完整注意力。无需更换主模型和 LoRA。要比较出片质量，请固定种子和素材，只切开关。旧工作流未接该节点时仍按原有选项执行。

## MAGI-2 生成与精修（本地试用）

### 使用 #21 生成，再按需精修

1. 在 **#21** 选比例、尺寸、时长和种子，放入素材并填写提示词。工作流 (2) 保存为竖屏 480×848、25 帧/秒、15 秒。实际宽高按 16 对齐。
2. **#24 开启**时，点一次 **Run（运行）** 即可。**#27** 先保存原片，**#24** 自动精修，**#16** 保存精修片。原片已有匹配缓存时直接复用，不重跑主模型。两个保存节点使用各自的文件名前缀，默认保存在 ComfyUI/output。
3. **只要原片**时选中 **#24** 按 **Ctrl+B**，#21 显示「精修已关闭」，此时只保存 #27。满意后固定种子，保持生成输入一致，再按 Ctrl+B 开启 #24，点击运行即可复用原片精修。

**种子怎么选**　「随机一次并固定」换成一个新的固定数字。「每次随机」让 ComfyUI 每次提交后准备新的数字。「固定种子」保持当前数字，也可直接输入。「用上次种子」在出片后恢复上次实际执行的种子。换种子可以生成新片。

**素材怎么用**　#21 的「首帧 / 文生视频」页留空即可文生视频，放图固定开场。两页各自记住素材和提示词，只提交当前页。上传可点击、拖放，也可以把鼠标停在对应位置按 Ctrl+V。缩略图平时铺满，悬停时显示完整画面。点文件名可改用途、替换或停用。高级设置里保留智能识别即可。

**两张图要固定开场**　切到「全能参考」，第一张图放左侧「固定首帧」，第二张图放右侧「添加参考素材」。左图显示「首帧」，右图显示 ref_1，上方显示「首帧＋多模态」。如果已经把两张都放在右边，点开场图文件名，选择「设为首帧」。切页时也能点「沿用首帧页图片」。要自由构图，只借用人物或动作，可留空左栏。素材顺序和提示词里的“图 1”不能代替指定首帧。

**准备图和提示词**　先按成片比例做一张脸、手和动作起点清楚的开场图。用同一个人物、服装和光线再做一张表情或姿态参考。右侧启用的素材按顺序编号，点缩略图插入正文。例如“延续首帧的服装和光线。舞者听到两声脚步，转身像 ref_1 那样抬眼微笑。镜头轻轻向前。”参考图不保证在某一帧切入。四视图等多格素材放在右边。移除、排序或更改用途后复核编号。

**视频和声音**　点文件名选「截取与预览」，拖动端点或输入秒数，试听后点「应用选段」。单段参考音视频 2～30 秒，视频与音频分别累计最多 60 秒。素材栏上限为图片 50、视频 10、独立音频 10，实际用量还受时长、尺寸、提示词和总容量影响。点击容量提示检查预处理。只借动作可将视频设为静音，参考声音可选视频原声或替换配音。独立音频可选「声音参考」「锁定整轨」「前段续声」。

**#21 运行进度**　开始时检查素材、原片缓存和提示词，然后加载模型。进入采样后显示当前步、本步已用时间和上一步实际耗时。完成第一步后，按已完成各步的平均时间估算剩余采样时间，解码、精修和文件保存另计。控制台在同一行更新采样条，显示完成比例、步数、本步秒数、累计和预计剩余时间。普通文件重定向不支持覆盖时会逐步写日志。#21 状态栏下的细线按实际完成的步数前进。复用原片时直接显示复用提示，不重复计时。R2 引擎没有提供计时、无法确认日志归属或其他运行库不支持时，保留引擎百分比。原片在 #27，精修片在 #16。

**#21 生成模型**　主模型、文本编码器、图像 VAE、音频 VAE、视频解码器、加速 LoRA 权重和强度直接显示。下拉框按本机可用文件列出。当前支持适配的 W4A8 系列，不能放入任意模型混用。DMD2 V3 默认强度 1.0、6 步。细节可试 8 步，快速动作选 4 步易重影。V4 为实验版，初步对照中画面偏暗。文件名中的 4-6step 是训练信息。[作者的步数和版本建议](https://github.com/alisson-anjos/MAGI-2-ComfyUI/blob/main/DISTILL_LORAS.md#settings) 关闭加速 LoRA 可手动试 16 步。Spark 独立开启，默认 0.25，每次优先比较约四分之一最相关的画面块，帧数和分辨率不变。提高比例会增加计算量。关闭后保留比例不生效。更改显存模式不会改变原片。无需手填端口或提前启动 TELA。

**#24 精修输出尺寸**　控件下方实时显示原片和精修后的像素尺寸。480×848 选「按模型比例（不裁边）」输出 1024×1808，选「短边 1080P」输出 1080×1920，选「宽高各 2 倍」输出 960×1696。常规 16∶9 横屏选短边 1080P 得到 1920×1080，竖屏反向。其他比例保留宽高比，短边为 1080，长边取偶数。内部网格按 16 对齐，居中裁掉对齐余量。标准竖屏 1080P 会在精修阶段自动按 512×896 的训练输入尺寸进行处理，横屏对应 896×512。无需修改原片分辨率。720P 精修易重影，已停用。原片可用 12.5 或 25 帧/秒，精修片为 25 帧/秒。12.5 帧保留采样数据，25 帧复用原片编码。长片受素材容量和显存限制。

**#24 精修强度**　决定细节的重绘幅度。默认 220，想多保留原片纹理可试 120。只改精修强度、精修模型、精修 LoRA 或精修输出尺寸即可复用匹配原片。

**复用范围**　同一台机器上，种子、提示词、素材内容与选段、画面尺寸、时长、原片帧率、采样、LoRA 与模型选择相同才能复用。只改精修设置时，始终用原片。未启用精修时再次运行相同输入会重新保存该原片。有新输入且没有匹配记录时，先保存原片，精修已开启就继续处理。请保留 ComfyUI/output/MAGI-2/Refiner、MAGI2_Tela_Lab/rerun_cache、refiner_cache 和 conditions。普通 MP4 不能代替精修所需的记录和采样。记录丢失时，输入会被当作新任务处理。

**运行环境**　12.5 帧/秒使用节点自动运行的 TELA 命令行，完成后自动释放。25 帧/秒由节点自动准备或复用 127.0.0.1 的 8912 服务，调用作者的 TelaVideoRender，并按自动释放显存选项处理。当前专用版使用本机 R2 引擎、ABI 5、V2 条件接口、MAGI-2-ComfyUI 编码组件、独立 MAGI2_runtime/py313、Refiner 后端与模型。公开 v0.2.0 的基础安装程序不包含这些完整依赖。云端还需要适配 Linux 运行库，模型就位不代表部署完成。

所用 [Refiner 后端](https://github.com/alisson-anjos/MAGI-2-ComfyUI/tree/main/backend) 的 refiner.py、refiner_quant.py 及对应许可放在 MAGI2_Tela_Lab/refiner_backend，模块内容由 refine_worker.py 校验。更新引擎或后端时须重新核验接口与结果。底片阶段用 TELA 导出采样，精修阶段用 [Refiner](https://github.com/alisson-anjos/MAGI-2-ComfyUI/blob/main/docs/NODES.md#refiner) 单步重建，再由 TurboVAED 解码，复用底片的 AAC 音轨。

- [INT8 精修模型](https://huggingface.co/Alissonerdx/MAGI-2-ComfyUI/tree/main/magi2_refiner) 放在 ComfyUI/models/diffusion_models/magi2_refiner/。
- [一步精修 LoRA](https://huggingface.co/Alissonerdx/MAGI-2-ComfyUI/tree/main/loras) 放在 ComfyUI/models/loras/。这与 #21 控制的加速 LoRA 独立。模型菜单会扫描本机文件，只有进入只精修时才要求两份精修权重。

### 素材容量和预处理

点击 **#21** 底部的「容量」。先看目标占用，再看参考图、视频、音频和图文预留。默认「保留原参考」只显示估算。点击「应用预处理设置」后再保存画布，设置跟随当前素材页。停用的参考不计入。外接素材及浏览器没有读全的媒体以后台为准。

| 选择 | 对参考视频的影响 |
| --- | --- |
| 保留原参考 | 交由作者编码器正常处理。 |
| 接近上限时自动缩小参考视频 | 如果预计会超出行数预算，按可用容量缩小临时视频。优先保留时长和帧率，最低约 256 个空间单元，仍超限时需要手动减少参考。 |
| 面积上限减半 / 降到四分之一 | 分别将每一时刻的编码网格上限从 1792 调到 896 或 448 个单元。小于该档的参考不会放大。 |

输入文件保留不动，缩小只作用于模型读取的临时参考视频，处理后自动回收。按作者的 12.5 fps 参考采样时钟处理，保留选择的声音路径、顺序和原定输出尺寸。缩小空间尺寸会牺牲小字、表情和纹理。只压缩 PNG 或换低码率不能降低相同画面在模型中的占用。图片按长宽比进入固定规格，每张约 4000–4200 行。参考声音按时长计算，配对原声也有成本。如需减量，请先在素材卡选取必要片段或停用多余参考，检查 ref_ 编号。

当前 R2 适配层以 262143 行为单次上限，目标、声音、文字及参考共同占用。输入 848×480、25 fps、15 秒时，输出画面和声音约 151702 行。两个 15 秒参考视频的画面按 896×512 编码会再占 172032 行。用自动缩小后，本机实测 704×400 各 52800 行，另计一条音轨和短提示，共计 257970 行。该例经过 VAE、声音和文字编码核对，未执行主模型采样。不同素材和提示词的结果会变。容量允许不保证显存足够。图片、视频和独立音频的数量限制为 50、10、10，视频和独立音频各自总长不超过 60 秒，每段 2–30 秒。这些数量上限不代表能够同时用满。首帧和固定声音走专用条件。
