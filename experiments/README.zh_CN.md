[English](README.md) · 简体中文

# 实验区（Experiments）

AI Passport 的个人固件实验区：一个点子一个文件夹，各自可独立构建、烧录、丢弃。

这个目录只属于 fork：它不在上游模板里，不参与仓库门禁，也绝不能回传到
`FoloToy/ai-passport`。

## 目录结构

```text
experiments/
  _template/        脚手架：复制这个文件夹开始新实验
  001-<slug>/       一个实验一个文件夹
  notes/            跨实验的记录，例如真机验收结果
  tools/            本实验区的小工具
  README.md         英文版
```

每个实验文件夹都是一个独立的 ESP-IDF 工程，因此不会影响根目录的 `main/` 应用和根构建：

```text
001-<slug>/
  CMakeLists.txt    IDF 工程；复用 ../../components 与 ../../sdkconfig.defaults
  partitions.csv    根分区表的副本（分区路径按工程目录解析）
  main/
    CMakeLists.txt
    app.c            入口：app_main()
  README.md          做什么、怎么操作、如何验收
  README.zh_CN.md    中文版（仓库语言规则要求成对存在）
  notes/             可选，需要时自建：设计笔记、日志、截图
```

## 约定

- 一个实验一个文件夹，命名为 `NNN-kebab-slug`（如 `001-face-dice`）。
- 从 `_template` 起步，不要从 `main/` 起步：实验不得沿用 demo 测试菜单和页面。
- 硬件访问一律复用 `components/bsp`；不要复制引脚常量，也不要在实验里改 `main/`
  或 `components/bsp`。
- 硬件事实以 `components/bsp/include/bsp_pins.h` 为准。实验若需要新引脚、新地址或
  新总线，先停下来提出，不要先写代码。
- 每个实验都要有 `README.md` 和 `README.zh_CN.md`，并在首行互相链接——提交后的
  Markdown 会被 `tools/check_repo.py` 检查这个配对。
- 中文 UI 必须按
  [中文字体指南](../docs/development/engineering/lvgl-chinese-fonts.zh_CN.md)
  处理字形；默认 Montserrat 字体不含中文字形。
- 不得包含凭证、设备二维码密钥、私钥、个人数据或未脱敏日志，见
  [仓库 AI 规范](../AGENTS.zh_CN.md)。

## 构建与烧录

先激活 ESP-IDF 5.5.3，再用 `idf.py` 指向某个实验：

```bash
idf.py -C experiments/_template build
idf.py -C experiments/_template -p COM5 flash monitor
```

`-C` 让实验使用自己的构建目录，不碰根工程的 `build/` 与根 `sdkconfig`，因此上游
门禁和个人实验互不干扰。

## 门禁覆盖范围

`tools/validate.sh` 只构建根工程并运行 `tests/` 下的 host tests，**不覆盖**本目录：

- `check_glyphs.py` 默认只扫描 `main/` 与 `assets/fonts/`，不扫 `experiments/`。
- `tests/` 下的 host tests 不覆盖实验代码。

因此每个实验在真机跑通前都算未验证，结果记在它自己的 README 里。

### 提交前自检

`tools/check_repo.py` 已经覆盖已跟踪和未跟踪文件，但它会扫整个仓库；这个镜像脚本
只扫本目录，改一点就能立刻拿到反馈：

```bash
python experiments/tools/check_markdown.py
```

## 托管依赖

每个实验工程会按 `components/bsp/idf_component.yml` 自己解析 `lvgl`、
`esp_lvgl_port`、`button`、`esp_codec_dev`，并在本地生成 `dependencies.lock` 与
`managed_components/`。这两者都是生成物：`dependencies.lock` 已忽略，权威版本锁定
仍在仓库根的 [`dependencies.lock`](../dependencies.lock)。若要精确复现旧构建，把根
lock 文件拷进实验目录后再 configure。

## 索引

新实验落地时在这里加一行。

| 编号 | 实验 | 点子 | 状态 |
| --- | --- | --- | --- |
| _暂无_ | | | |
