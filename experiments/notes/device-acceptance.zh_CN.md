[English](device-acceptance.md) · 简体中文

# 真机验收记录

在实物上采集的证据。每条都写明确切镜像，回归时可以直接对照已知可用的那次烧录。

环境：Windows 10（10.0.26100）、ESP-IDF v5.5.3（`D:\esp`）、esptool 4.14.0，
设备走 USB-Serial/JTAG（`303A:1001`）。

## 镜像 A —— 上游基线

| 项 | 值 |
| --- | --- |
| 文件 | `build/FoloToy-AI-Passport-full.bin` |
| 大小 | 1,590,880 字节 |
| SHA-256 | `7a4222d0492d38afe9591168fbf8010e14ef3fd512491976958572cd612538c0` |
| 归档 | `build/firmware/7a4222d0.../`（verify PASS） |
| 写入 | `0x0`，合并镜像，esptool 自校验通过 |

实测：

- 启动日志：I2C 找到 ES8311（0x18）与 CW2017（0x63）；显示 240×320；LVGL 任务；按键；音频就绪；电量 `SOC=100% 4180 mV`；`Display=1 Button=1 Audio=1 Battery=1`。
- 屏幕显示测试菜单；UP/DOWN 移动选中，短按 OK 进入，长按 OK 返回。
- Battery 页读数与日志一致。
- Audio：短按 OK 播 1 kHz 提示音；短按 UP 录 3 秒并回放，能听到自己的声音。
- Wi-Fi：短按 OK 扫描并列出附近 AP。
- BLE：短按 OK 开始广播，手机能看到 `FoloPassport`。
- 低功耗：浅睡按 2 秒定时唤醒；深睡按任意键唤醒并重启应用。

结论：基线各硬件能力全部 PASS。

## 镜像 B —— 实验 001（语音桥 + 回声主机）

| 项 | 值 |
| --- | --- |
| 文件 | `experiments/001-dsh-voice/build/dsh-voice-full.bin` |
| 大小 | 1,355,280 字节 |
| SHA-256 | `7f79cbd09e14a22d...`（完整值见构建日志） |
| 写入 | `0x0`，合并镜像，esptool 自校验通过 |

用 `python bridge.py --echo`（假识别 + 假回答，不需要模型和 API key）实测：

- 设备连上 WPA2 个人热点并连到 8765；主机收到 `hello`（`proto: 1`、`fw: 001-dsh-voice`、`rate: 16000`）。
- 按住说话上传的字节数与录音时长精确一致：3.0 秒 → 96,000 字节，3.6 秒 → 115,200 字节，9.6 秒 → 307,200 字节，Wi-Fi 传输无丢块。
- 主机渲染后下发整页 38,400 字节；设备显示中文正常，无颜色反转、无撕裂。
- 翻页：9.6 秒的那次生成 5 页；UP/DOWN 依次请求第 1..5 页，两端夹紧不绕回。用户确认显示正确。

结论：线路、排版与面板绘制路径全部 PASS。

## 未验证

- 真实语音识别与真实 DSH 回答：本机因公司代理对 PyPI 返回 `407 Proxy Authentication Required`，`faster-whisper` 与 `deepseek-harness-sdk` 未能安装。
- DSH 回答的语音播报（TTS）——尚未实现。
- 超过 30 秒的录音按设计会被主机截断，未实测。
