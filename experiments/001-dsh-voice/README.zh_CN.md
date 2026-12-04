[English](README.md) · 简体中文

# 001 - DSH 语音桥

在 Passport 上按住 OK 说话，松开：录音走 Wi-Fi 到 PC 桥接进程，本地
faster-whisper 转成文字，交给一个独立的 DeepSeek Harness 实例回答，答案以分页
灰度图的形式显示在 240×320 屏幕上。

```text
AI Passport                    PC 桥接（Python）                DSH
+--------------+   Wi-Fi/TCP   +---------------------+   Python SDK   +-----------+
| 按住 OK 录音 | --- PCM --->  | faster-whisper 识别 | -------------> | harness   |
| 240×320 屏   | <-- I4 -----  | Pillow 排版 + DSH   | <------------- |  .run()   |
+--------------+               +---------------------+                +-----------+
```

中文由主机渲染，不在设备上渲染：板子没有中文字体、也没有 PSRAM 放帧缓冲，所以
一屏只收一张 4 位灰度图（38,400 字节，按 16 条 2,400 字节的条带流式写入）。线协议
见 [notes/protocol.zh_CN.md](notes/protocol.zh_CN.md)。

## 为什么是这个形状

| 决定 | 原因 |
| --- | --- |
| Wi-Fi + TCP，不用 BLE | 16 kHz 原始 PCM 是 32 KB/s，而这块板子的 BLE 实测约 3 KB/s |
| 按住说话，不做 VAD | 三键无触摸、板上跑不了模型，按住即录音是最省事又可靠的闸门 |
| 排版放主机 | 中文排版正确、Markdown 结构可保留，Flash 里一个字体字节都不用放 |
| 裸面板条带绘制，不用 LVGL 图像 | 一条 9,600 字节的缓冲，而不是 153,600 字节的 RGB565 帧缓冲 |

## 环境要求

- 固件：ESP-IDF 5.5.3
- PC：Python 3.10+，与设备同一局域网
- `DEEPSEEK_API_KEY`（以及一个 DeepSeek 兼容端点）

## 主机侧

```powershell
cd experiments/001-dsh-voice/host
python -m pip install -r requirements.txt
$env:DEEPSEEK_API_KEY = "sk-..."
python bridge.py --dsh-home C:/work/dsh-voice --workspace C:/work/scratch
```

`--echo` 既不下载模型也不用 SDK：它伪造识别结果和回答，用来先把整条线路跑通。

```powershell
python bridge.py --echo
python tests/test_host.py
python tests/test_loopback.py
```

## 设备侧

```powershell
# 1. 凭证不入库
Copy-Item main/secrets.h.example main/secrets.h
# 2. 填好 SSID、密码和 PC 的局域网地址，然后构建
idf.py -C experiments/001-dsh-voice build
idf.py -C experiments/001-dsh-voice -p COM5 flash monitor
```

`main/secrets.h` 已被 gitignore。没有它也能编译，屏幕上会显示 `WIFI FAILED`。

## 操作方式

| 按键 | 手势 | 作用 |
| --- | --- | --- |
| OK | 按住（待机时） | 录音；松开即发送 |
| OK | 单击（回答中） | 回到状态页 |
| UP | 单击（回答中） | 上一页 |
| DOWN | 单击（回答中） | 下一页 |

不使用「长按 OK」：按住说话 500 毫秒就会触发长按事件，所以这个实验只用按下/抬起。

## 分阶段验收顺序

按顺序做，每一步只引入一个变量。

1. **只验线路**——主机 `--echo`，烧好固件。按住 OK 说两句再松手，应看到
   `THINKING`，随后出现可翻页的回答。不需要模型和 key。
2. **接真识别**——主机 `--stt-only`。识别结果直接当作「回答」显示，于是语音识别
   和中文排版一起验证，仍然不需要 key。控制台的 `asr 0.8s -> "..."` 会打印听写内容。
3. **接真 DSH**——设好 `DEEPSEEK_API_KEY`，去掉两个 `--` 标志。问一句短的，控制台
   应出现 `asr ... -> answer ..., N page(s)`，屏幕出现分页回答。

## 真机验收

每一项都在实物上记录结果。

- [ ] 开机出现状态页且可读；没有白屏，也没有残留的 demo 菜单。
- [ ] Wi-Fi 与桥接都连通后显示 `READY`。
- [ ] 按住 OK 显示 `LISTENING`，松开后显示 `THINKING`。
- [ ] 误触一下能回到 `READY`，不报错。
- [ ] 回答页铺满屏幕、不被裁切，页码与实际页数一致。
- [ ] UP/DOWN 能翻页，首页和末页夹紧而不绕回。
- [ ] 短按 OK 回到 `READY`；再按住可开始新问题。
- [ ] 杀掉主机后显示 `OFFLINE`，约 3 秒内自动重连。
- [ ] 连续问答 10 分钟：无看门狗复位、无内存分配失败、空闲堆不持续下降。

## 已知风险

| 风险 | 现象 | 先查什么 |
| --- | --- | --- |
| Wi-Fi 发射挤占 I2S 读取 | 识别文本里有爆音或丢字 | 调大 `EXP_CHUNK_MS`，或改成录完再上传 |
| LVGL 重绘盖掉第一条带 | 首页先白一下才出现 | `main/ui.c` 里的 `UI_QUIESCE_MS` |
| SPI 字节序 | 灰度发白或反相 | `main/ui.c` 顶部关于 `swap_bytes` 的注释 |
| 堆不足 | 页面不出现、出现条带绘制告警 | `sdkconfig.defaults` 里已关掉 NimBLE |
| 回答过长 | 等待期间屏幕像卡住 | 缩短系统提示词，或后续加流式状态 |

## 状态

- 主机侧：已通过语法检查、18 项单元测试，并用 `--echo` 在真实 socket 上端到端跑通。
- 固件：用 ESP-IDF v5.5.3 构建通过——0 警告，镜像 1,290,736 字节，DRAM 占用
  145,032 / 321,296 字节（45%），7.9 MB 应用分区剩余 85%。
- 固件上板：**从未运行**。上面验收清单的每一项都还是未验证状态，目前只证明了能编译。
