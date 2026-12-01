[English](README.md) · 简体中文

# 实验脚手架（模板）

把整个文件夹复制成 `experiments/NNN-your-idea/`，改掉 `CMakeLists.txt` 里的
`project()` 名字，再替换 `main/app.c` 中的 `build_ui()` 与 `ui_task()` 主体。
按键契约不要改：按键回调只负责入队，LVGL 任务之外的每个 `lv_*` 调用都必须包在
`bsp_lvgl_lock()` 里。

脚手架已经做了什么：初始化显示与 LVGL、背光 80%、显示一个标签，并把每个按键事件
打印成 `KEY EVENT`（`UP press`、`OK long`……）。

## 这个实验做什么

TODO：一段话，用用户视角描述。

## 操作方式

| 按键 | 手势 | 作用 |
| --- | --- | --- |
| UP | 单击 | TODO |
| DOWN | 单击 | TODO |
| OK | 单击 | TODO |
| OK | 长按 | TODO |
| OK | 双击 | TODO |

## 构建与烧录

```bash
idf.py -C experiments/NNN-your-idea build
idf.py -C experiments/NNN-your-idea -p COM5 flash monitor
```

## 真机验收

- [ ] 开机直达实验界面，没有白屏，也没有残留的 demo 菜单。
- [ ] 上表每个手势的行为与实际一致。
- [ ] 长按 OK 始终能回到本实验自己的主页。
- [ ] 连续运行 10 分钟，无看门狗复位、无冻帧。
- [ ] 若显示电量，读数与 `bsp_battery_*` 一致。

## 已知边界

TODO：这个实验刻意不做什么。
