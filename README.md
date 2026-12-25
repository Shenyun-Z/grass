# 生草机 (Grass Machine)

![CI](https://github.com/Shenyun-Z/grass/actions/workflows/ci.yml/badge.svg)

多语种中转翻译，制造"生草"文本。当前版本：**v2.1**（`python main.py --version` 可查看）。

> **v2.1（2026-12 例行维护）**：安全与稳定性修复，不改变界面与用法。
> ① 有 `.safetensors` 权重时强制走 safetensors（此前只有 README 承诺、代码未落地）；
> ② 依赖下限收紧：`sentencepiece>=0.2.1`（修堆溢出）、`transformers>=5.10`（修 save_pretrained 路径穿越）、`torch>=2.13`（修多条权重加载/内存破坏公告），并移除运行期并不需要的 `setuptools`；
> ③ 停止翻译后保留已翻译部分到历史（此前会整段丢失）；再次开始改用全新停止事件，避免上一轮被停的线程被"复活"继续抢算力；
> ④ 分词器临时镜像拒绝软链接并收紧到 0700，`history.json` 等落盘文件权限收到 0600；随机模式传入非法值改为显式报错而不是静默按高强度随机；
> ⑤ 停止/出错后不再把段落永久留在"翻译中"状态；结果区追加不再把正在翻看前文的用户拽回底部；`history.json` 增加 400 万字符总量预算；
> ⑥ 配置名拒绝 Windows 保留设备名（CON/PRN/AUX/NUL/COM1-9/LPT1-9）；读文件支持记事本"Unicode"另存的 UTF-16（带 BOM）；打包版 `grass.exe --version` 不再因无 stdout 崩溃。

> **v2.0：只支持小米 MiLMMT-46 一个模型**，M2M-100 与 Hy-MT2 的后端代码、语言表、预设与打包项全部移除，代码更短、启动路径更简单。
>
> **v2.0 起界面用 PySide6（Qt）完全重写**：分块预览与对照视图改成虚拟化列表，拖动窗口、滚动、流式出结果都不再重排整棵控件树；并新增 Ctrl+滚轮调字号。

## 原理

输入文本按逗号、句号切分，以设定字数为阈值：累计到阈值后，在最近的标点处切段。每个段依次经过多种语言翻译（如 中文→英语→法语→俄语→日语→...→中文），每经过一种语言词义就产生一次漂移，最终得到面目全非但莫名能读通的"生草"文本。

## 环境

```bash
conda create -n grass python=3.10 -y
conda activate grass
pip install -r requirements.txt
```

模型本地部署，只支持一个模型：

| 模型 | 默认目录 | 参数 | 语种 | 许可 |
|---|---|---|---|---|
| **MiLMMT-46-1B** | `milmmt_model/` | 1B | 46（含繁体中文/粤语，无藏/维/蒙） | Gemma |

下载（ModelScope，国内直连）：

```bash
pip install modelscope
modelscope download --model xiaomi-research/MiLMMT-46-1B-v1.0 --local_dir .\milmmt_model
```

> MiLMMT-46 的指令跟随能力在后训练阶段被大幅削弱，官方要求用固定提示词并显式写出源语言（没有自动识别模式）。程序已按官方格式拼 `Translate this from <源语言> to <目标语言>:`，并给语言名做了官方的英文名映射，不要自己改提示词。

> **安全提示**：模型目录的 `config.json` 由 `transformers` 解析，请只使用可信来源的模型；
> 目录内若存在 `*.safetensors` 权重，程序会强制优先使用，避免 pickle 反序列化带来的代码执行风险。
> 程序不开启 `trust_remote_code`。

**自定义模型路径**：设置环境变量 `GRASS_MODEL_PATH` 可指定模型位置，例如：
```bash
set GRASS_MODEL_PATH=D:\models\milmmt_model    # Windows
export GRASS_MODEL_PATH=/path/to/milmmt_model  # Linux/macOS
```

**设备与精度**：程序自动检测 CUDA，有显卡时用 GPU + bfloat16（不支持时退 float16）推理；CPU 则按可用内存自动选精度——
可用内存 ≥ 6GB 用 float32，不足 6GB（如 4GB 内存的小机器，float32 加载 1B 权重会被系统直接 OOM 杀掉且无任何报错）
自动改用 bfloat16，内存减半、解码质量等价。每段翻译后自动释放显存缓存。也可用 `GRASS_DEVICE` 强制指定设备，
用 `GRASS_DTYPE` 强制指定精度（可选 `auto`/`float32`/`bfloat16`/`float16`，也接受 `fp32`/`fp16`/`bf16`；默认 `auto`，非法取值会在状态栏报配置错误）：
```bash
set GRASS_DEVICE=cpu        # 强制使用 CPU
set GRASS_DEVICE=cuda       # 强制使用 GPU（无显卡时会报错）
set GRASS_DTYPE=bfloat16    # 强制指定精度（默认 auto：CPU 按可用内存自动选）
```

> 提示：MiLMMT-46 是解码器模型，逐 token 生成，CPU 上较慢；生草流程一次要跑几十上百次翻译，段落多时会明显等。
>
> **CPU 实测参考**（Ryzen 9 7950X / 32 线程 / 无 GPU / float32）：
> 加载约 3 秒、单句 2.8–4.3 秒、3 轮中转约 14 秒、5 轮约 22 秒。
>
> **低内存实测参考**（2 核 / 4GB 内存 / 无 GPU / 自动 bfloat16）：加载约 22 秒；force float32 会被 OOM 杀掉，auto 可正常加载并完成翻译。

## Windows 免安装版（exe）

Release 里附带的 `grass-v<版本>-win64.zip` 解压后双击 **`grass.exe`** 即可运行，**不需要装 Python**。解压到中文目录（如 `生草机\`）或纯英文目录都可以。

- 包里**不含模型权重**（约 2.0GB）。首次运行前把 `milmmt_model\` 放到 `grass.exe` 同级目录，
  或用 `GRASS_MODEL_PATH` 指向模型目录；详细步骤见包内 `模型下载说明.txt`
- 下载：`modelscope download --model xiaomi-research/MiLMMT-46-1B-v1.0 --local_dir .\milmmt_model`
- 默认 CPU 推理（构建的 exe 不带 CUDA 运行库）；有显卡想用 GPU 的走源码安装路径
- 自己打包：`powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1`
  （需先 `pip install pyinstaller`，产物在 `dist\`）

> **可执行文件名不要用中文**：中文名的 `生草机.exe` 在部分 Windows 11 机器上会在创建窗口时直接退出（事件日志里是 `0xC0000409` / `ucrtbase.dll`，实际是 Qt 在非 ASCII 进程名下初始化失败）。本版 exe 名是纯 ASCII 的 `grass.exe`，窗口标题仍是“生草机”；手动改名也请保持 ASCII。

## 用法

```bash
conda activate grass
python main.py
```

启动后按以下步骤操作：

| 步骤 | 操作 | 对应区域 |
|------|------|----------|
| 1 | 输入文本（或点击"从文件读取"/"读剪贴板"，或拖放 .txt 文件） | **输入**：支持原文/去空格切换；一键读入剪贴板；可拖动下边界调整高度；聚焦时边框高亮 |
| 2 | 设置中转轮数（1-30）、每段字数（5-100）、最终译回语言、翻译模式 | **参数**：紧凑一行布局，支持固定/低强度/高强度三种模式 |
| 3 | 选择中转语言序列（点击"语言预设"可快速选择分组） | **中转语言**：流式展示语言序列；完整翻译链显示（中文→英语→法语→...→中文）；点击可修改；支持配置保存/加载/导入/导出/删除 |
| 4 | 查看分块预览确认分段；点击"切分符..."可配置分段标点 | **分块预览**：实时显示文本分段；支持逗号/句号/叹号/问号/分号/冒号/顿号及自定义分隔符；段号醒目；默认并排显示原文与翻译结果；可拖动下边界调整高度；翻译时也可缩放；自动跟随当前翻译段 |
| 5 | 点击"开始翻译"或按 Ctrl+Enter（输入框内不触发） | **控制**：开始/停止按钮（模型加载期间禁用）；状态文字 |
| 6 | 实时查看进度和当前翻译步骤 | **进度**：严格逐句翻译（一段完成前不开始下一段），平滑动画进度条、段完成计数、当前步骤，段落逐句实时变绿 |
| 7 | 翻译完成后点击段落卡片查看完整翻译过程 | 弹出翻译过程详情窗口 |
| 8 | 复制或保存结果；切换"对照"视图按段对比 | **结果**：结果/对照双视图；对照视图支持"原文 vs 当前结果"或"任意历史结果 vs 当前结果"按段对比 |
| 9 | 点击"历史"回看最近 N 次处理结果 | **历史**：内存保留最近 20 次记录；查看原文/结果/参数详情；支持复制结果、删除单条、清空、一键对照查看 |

> 提示：拖放由 Qt 原生支持，拖入 .txt 文件即可读入；不需要额外安装插件。
>
> 提示：翻译完成后默认**不自动覆盖剪贴板**。若需完成后自动复制结果，勾选控制栏"完成后自动复制"开关。
>
> 提示：历史记录会持久化到本地 `history.json`，程序退出后重新打开仍可回看；总量超过约 400 万字符时自动丢弃最旧记录，避免文件无限膨胀。
>
> 提示：单次文本最多 200 万字符、分段最多 20,000 段；段数超过上限时不会渲染预览也不会开始翻译，状态栏会提示增大「每段字数」或缩短文本。
>
> 提示：一段话如果连续超过 2 倍「每段字数」都没有出现切分标点（例如整段长文只在末尾有一个句号），会按「每段字数」自动硬切、句末标点并入最后一段，避免整段超过模型单次输入上限被静默截断；调整轮数时会保留你已经改过的中转语言，缩短只截尾、加长在末尾续接默认序列。
>
> 提示：仓库已配 GitHub Actions（`.github/workflows/ci.yml`），每次推送自动离屏跑全部用例并做 `--version` 冒烟。

## 翻译模式

| 模式 | 说明 |
|------|------|
| 固定 | 按设定的中转语言序列依次翻译 |
| 低强度 | 每轮从大语种中随机选择一种语言翻译 |
| 高强度 | 每轮从全部 46 个语种中随机选择一种翻译 |

随机模式下可点击"排除语言..."按钮，勾选不想参与随机的语言（如英语翻译太准确，排除后生草效果更显著）。

## 快捷键

| 快捷键 | 功能 |
|--------|------|
| Ctrl+Enter | 开始/停止翻译（输入框内不拦截） |
| Ctrl+S | 保存结果 |
| Ctrl+Shift+V | 从剪贴板读入输入区 |
| Ctrl+H | 打开历史记录 |
| Ctrl+滚轮 / Ctrl+= / Ctrl+- | 调字号（80%~180%，圆角与间距等比缩放） |
| Ctrl+0 | 字号恢复 100% |
| Escape | 停止翻译 |

## 界面性能（v2.0）

v1.x 的卡顿来自「一个 Canvas 里塞整棵控件树 + 每段一套卡片控件 + 每次更新全量重排」。v2.0 的对应改动：

| 问题 | v2.0 做法 |
|------|-----------|
| 滚动整棵树重绘 | 分块/对照列表改为 `QListView` + 自绘 delegate，只画视口内 1~2 屏 |
| 每段一个复合控件 | 不再有控件，行是绘制出来的矩形 + 文字 |
| 每次结果全量重排 | 某段到达时只对该行发 `dataChanged`，其余行不动 |
| 拖动窗口一顿一顿 | 行高按「行号 + 32px 宽度桶 + 内容版本」缓存，跨桶才重算；布局由 Qt 增量完成 |
| 滚轮发涩 | 逐像素滚动，滚轮步长固定 66px（可感知 Ctrl+滚轮缩放） |
| 500ms 防抖重排 | 去掉防抖，缩放/拉伸实时跟随 |

离屏实测（600 段、单窗口 900×420 列表）：首次布局 8.5ms，600 段逐段更新合计 2.4ms，
连续 60 次拉伸平均 13ms/次（200 段约 7ms/次）；整窗拉伸平均约 7ms/次。

## 开发与测试

```bash
pip install -r requirements-dev.txt
pytest            # 145 个用例：分段/语言链/提示词/输出清理/配置名/历史规整/文件读取/权重格式/界面冒烟
```

界面测试用 `QT_QPA_PLATFORM=offscreen` 离屏运行，不需要显示器；也不会加载真实模型权重
（设 `GRASS_SKIP_MODEL_LOAD=1` 跳过加载，`GRASS_DATA_DIR` 指定临时数据目录，避免写仓库里的 history.json）。

## 项目结构

```
grass/
├── main.py              # 入口（--version 打印版本、打包版日志重定向）
├── version.py           # 版本号唯一来源
├── grass_ui/            # 界面层（PySide6）
│   ├── app.py           # QApplication 创建、调色板与主题
│   ├── mainwindow.py    # 主窗口：状态、输入、翻译流程、历史、配置
│   ├── panes.py         # 七个功能面板（输入/参数/语言/分块/控制/进度/结果）
│   ├── splitview.py     # 分块与对照的虚拟化列表（模型 + delegate）
│   ├── dialogs.py       # 七个弹窗（语言/排除/预设/过程/删配置/历史/切分符）
│   ├── widgets.py       # 卡片、流式布局、分段按钮、Toast、拖高手柄
│   ├── theme.py         # 配色、字体、QSS（支持整体缩放）
│   └── paths.py         # 数据目录（exe 同级 / 仓库根）
├── engine.py            # 翻译流程编排（分段、语言链、进度事件）
├── milmmt.py            # MiLMMT-46 本地推理封装（官方固定提示词、语言名映射、输出清理）
├── modelpath.py         # 模型目录定位（GRASS_MODEL_PATH / milmmt_model / model）
├── pathmirror.py        # 非 ASCII 路径下的分词器镜像
├── langdata.py          # 语言表、分组、预设与简称
├── languages.py         # 语言白名单
├── validators.py        # 输入校验与安全辅助（无 GUI/torch 依赖，可单测）
├── tests/               # pytest 用例
├── requirements.txt     # 运行依赖（已加版本区间）
├── LICENSE              # 代码许可（MIT）
└── configs/             # 用户保存的配置文件
```

**架构说明**：业务逻辑（`engine` / `milmmt` / `languages` / `validators`）与界面完全解耦，
`grass_ui` 只负责呈现与交互；因此换界面框架不影响翻译流程，反之亦然。

## 预设语言

| 预设 | 语言 |
|------|------|
| 大语种 | 英语、法语、俄语、日语、西班牙语、德语、阿拉伯语 |
| 亚洲 | 日语、韩语、泰语、越南语、印尼语、印地语、阿拉伯语 |
| 欧洲 | 英语、法语、德语、西班牙语、俄语、意大利语、葡萄牙语 |
| 华语变体 | 中文、繁体中文、粤语 |
| 中亚民族 | 哈萨克语、乌兹别克语、阿塞拜疆语、土耳其语 |
| 随机混合 | 从 5 个地区各随机抽 1 个语言 |

## 支持语言（46 个）

中文、繁体中文、粤语、日语、韩语、泰语、越南语、印尼语、马来语、菲律宾语、缅甸语、高棉语、老挝语、印地语、孟加拉语、泰米尔语、乌尔都语、阿拉伯语、希伯来语、波斯语、土耳其语、哈萨克语、阿塞拜疆语、乌兹别克语、英语、法语、德语、西班牙语、葡萄牙语、意大利语、俄语、荷兰语、波兰语、捷克语、斯洛伐克语、斯洛文尼亚语、克罗地亚语、保加利亚语、罗马尼亚语、匈牙利语、希腊语、丹麦语、瑞典语、芬兰语、挪威语、加泰罗尼亚语

没有藏语、维吾尔语、蒙古语、乌克兰语等（MiLMMT-46 官方语种表里就没有）。

## 许可

- 本仓库代码：MIT，见 [LICENSE](LICENSE)。
- 模型权重：`xiaomi-research/MiLMMT-46-1B-v1.0`，由小米 MiLM Plus 开源，遵循 **Gemma 许可**（基于 `google/gemma-3-1b-pt`）。商用与再分发请阅读模型卡与 Gemma 条款，并保留出处。
- MiLMMT 模型引用：

```bibtex
@misc{han2026referencefreeposttrainingopenlarge,
  title={Reference-Free Post-Training of Open Large Language Models for Multilingual Machine Translation},
  author={Chris Han and Pengzhi Gao and Pei Fu and Jian Luan},
  year={2026},
  eprint={2608.10812},
  archivePrefix={arXiv},
  primaryClass={cs.CL},
  url={https://arxiv.org/abs/2608.10812}
}
```
