# ComfyUI-dapao-TELA

在 ComfyUI 中运行 MAGI-2 时，自动启动或复用本机 TELA 服务。生成视频、稀疏注意力和释放显存沿用 [TELA 上游节点](https://github.com/sfumato-ai/tela/tree/6aba3294f172ae2380f6e4bc250ae44f1aacb35d/comfyui)。

插件提供一个节点 **dapao-TELA · MAGI-2 自动启动@炮老师的小课堂**，类型为 `DapaoTelaMagi2AutoStart`。只有执行到这个节点时才会启动引擎。打开画布、启动 ComfyUI 和检查节点列表均不会加载模型。日常运行不检查网络更新。

## 安装前确认

- Windows x64、Python 3.11 或更高版本，已在 ComfyUI 的 Python 环境中安装 psutil。需要 NVIDIA GPU、与引擎匹配的 CUDA 运行库和可用的 FFmpeg。
- 已安装提供 `TelaVideoRender`、`TelaAdvancedOptions`、`TelaFreeVRAM` 的官方节点包。请使用同一套上游版本，避免注册重名节点。
- 需要支持 MAGI-2、W4A8 分片、`audio=generate` 和 HTTP 服务的 TELA 引擎。兼容基线为 [MAGI-2 引擎](https://github.com/sfumato-ai/tela/pull/630)、[服务路由修复](https://github.com/sfumato-ai/tela/pull/631) 所在的源码版本，当前适配 ABI 5。仅凭版本字符串 0.6.3 不能判断二进制包是否包含这些功能。
- 测试环境用的是基于上述源码独立编译、调整了显存工作区和声音参数兼容性的本地引擎。其他版本需单独验证，尤其在 32 GB 显存下请从短片开始。仓库不分发 TELA 二进制、引擎补丁、模型或私人工作流。
- 主权重示例为 [MAGI-2-ComfyUI](https://modelscope.cn/models/Alissonerdx/MAGI-2-ComfyUI/files) 的 w4a8_sharded。请自行准备匹配的编码器、解码器、音频统计文件与 LoRA。配置文件给出了示例路径。下载和使用各依赖前请查看各自许可。

## 安装

在 ComfyUI 的 custom_nodes 目录中运行以下命令。将 python 换成实际启动 ComfyUI 的解释器。

```powershell
git clone https://github.com/paolaoshi/ComfyUI-dapao-TELA.git
python -m pip install -r ./ComfyUI-dapao-TELA/requirements.txt
```

默认目录如下。可以通过本机环境变量 `DAPAO_TELA_MAGI2_HOME` 指向其他运行目录，重启 ComfyUI 后生效。工作流无法指定可执行文件或任意启动命令。

```text
工作目录/
├── ComfyUI/
│   └── custom_nodes/
│       ├── ComfyUI-dapao-TELA/
│       └── ComfyUI-Tela-Official/
└── MAGI2_Tela_Lab/
    ├── dapao-tela.json
    ├── runtime/bin/            放置可信的 tela.exe 和配套 DLL
    ├── models/w4a8_sharded/    分片索引和全部分片
    ├── aux/                    转成兼容格式的编码器文件
    └── versions/               可选的本地候选引擎
```

1. 将 [config.example.json](config.example.json) 复制到运行目录并改名为 `dapao-tela.json`。相对路径从这个运行目录开始解析。按实际位置修改所有模型路径和 CUDA 目录。若 CUDA 已在 PATH，可把 `cuda_bin` 设为空字符串。
2. 将 `comfy_port` 改成自己的 ComfyUI 端口。示例使用 8188。引擎只监听 127.0.0.1 的 8912 端口，遇到陌生进程占用会停止并提示。
3. `vram_budget` 控制常驻权重预算，`ram_budget` 控制锁页内存上限。还要为中间张量、系统和解码留空间。示例中的 2gb 与 38gb 是一台 32 GB 显存、96 GB 内存机器的测试配置。实际占用会随任务而变。
4. 重启 ComfyUI。在节点搜索中输入 dapao-TELA。如果服务器已由其他程序启动，只有在进程归属、启动参数、端口和状态都匹配时才会复用。

## 接线和运行

| 来源 | 接到 | 用途 |
|---|---|---|
| dapao-TELA 的 server | TelaVideoRender 的 server | 按需启动并提供本机地址 |
| 同一个 server | TelaFreeVRAM 的 server | 确保释放的是同一服务 |
| TelaVideoRender 的 video_path | TelaFreeVRAM 的 trigger | 视频写入完成后再释放 |
| TelaVideoRender 的 video_path | PreviewAny 的 source | 显示原片路径 |
| TelaFreeVRAM 的 status_json | 另一个 PreviewAny 的 source | 显示显存释放回执 |
| LoadImage 的 IMAGE | TelaVideoRender 的 ref_image | 可选的单张首帧，纯文生请断开 |
| TelaAdvancedOptions 的 advanced | TelaVideoRender 的 advanced | 可选的 Spark 设置 |

两个作者节点的 server_url 均可填写 `http://127.0.0.1:8912`。保持 model 空白、audio 为 generate，使用匹配的六步 LoRA 时可设 steps 为 6。按 25 fps 设置帧数，seconds 为 0 时取 frames。output_path 留空时作者节点将视频写入系统临时目录，需要保留的文件请另存。指定路径前注意同名文件可能被覆盖。

点击 **Run（运行）** 执行整张工作流。只运行选中的生成节点可能跳过下游释放节点。正常完成后由作者节点请求 `/free`，服务进程保留供下一次使用。出错或中断时，下游节点可能不执行，服务会在实际空闲 45 秒后尝试卸载。停止 ComfyUI 的轮询不保证后端渲染立即中断。切换其他分支前请将本分支的生成、释放和预览输出一起停用。

## 本地版本检查与回退

以下命令在本插件目录内执行。非默认安装位置请在子命令前指定 `--home "运行目录"`。只测试来源可信的本机可执行文件。

```powershell
python runtime_manager.py check runtime
python runtime_manager.py check candidate1
python runtime_manager.py stop
python runtime_manager.py activate candidate1
python runtime_manager.py ensure
```

- 保留当前 runtime 目录。将另一个版本装入 `versions/candidate1/bin`，包括对应 DLL。check 在临时回环端口检查 ABI、就绪状态、MAGI-2 参数校验和显存释放接口。使用刻意越界的 Spark 参数确认模型路由，预期收到参数错误。它不验证最终画质、性能或全部算子。
- stop 仅在 ComfyUI 与 TELA 都空闲并核对进程归属后关闭本机服务。若服务原本没有启动，跳过 stop。activate 会重新检查候选版本，成功后原子写入本地版本选择和文件摘要。检查失败不会切换。ensure 只负责启动或复用服务，日常直接从工作流运行即可。
- 切换后请实际跑一条短片。需要恢复时，在空闲状态下执行 `python runtime_manager.py stop`，然后执行 `python runtime_manager.py rollback`。请勿直接覆盖旧版本文件。
- 上游更改 ABI、CLI 或服务接口时，先审查并调整 runtime_manager.py。上游修改 ComfyUI 插槽时，检查 magi2.py 里的接口校验和接线。升级本插件前可在仓库目录手动运行 `git pull --ff-only`，然后重启 ComfyUI。引擎与插件分开升级。

## 验证和排错

本地单元测试使用模拟服务，运行 `python -m unittest discover -s tests`。实际运行日志在运行目录的 logs 文件夹中。查看 [本机服务状态](http://127.0.0.1:8912/health) 时，ready 表示服务可接收请求，vram_loaded 为 false 表示服务报告已卸载。其他程序仍可能占用显存。

[大炮 AI 主站](https://dapaoai.com/)
