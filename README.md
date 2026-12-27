# Z6-Xbox

用一根 USB-C 数据线，把 **尼康 Z6（一代）** 用作 Windows 上的虚拟 Xbox 360 手柄。支持前后拨轮、机身快门和副选择器小摇杆，适用于支持 XInput 的单机或离线游戏。

**[下载完整 ZIP](https://github.com/felix2019714/Z6-Xbox/archive/refs/heads/main.zip)** · 解压到可写目录 · 双击 **`Start-Z6.cmd`**

> **注意**　全按机身快门会真实拍照并写入存储卡，开启静音摄影也一样。拨轮会改变光圈和快门速度。软件不会遥控拍照、修改曝光参数或移动对焦框。主启动脚本会临时开启 USB Live View，退出时关闭。

## 相机与手柄键位

| Z6 机身操作 | Xbox 360 输出 | 实际行为 |
| --- | --- | --- |
| 前拨轮向左一格 | D-Pad ↑ | 光圈数值减小 |
| 前拨轮向右一格 | D-Pad ↓ | 光圈数值增大 |
| 后拨轮向左一格 | D-Pad ← | 曝光时间变长 |
| 后拨轮向右一格 | D-Pad → | 曝光时间变短 |
| 快门全按并完成拍摄 | RT 右扳机 | 255 → 0，默认 100 ms 脉冲。半按不触发 |
| 小摇杆向左 / 右 | Left Stick 左 / 右 | LX 负 / 正 |
| 小摇杆向上 / 下 | Left Stick 上 / 下 | LY 正 / 负 |
| 停止移动对焦框 | Left Stick 回中 | 最后一次坐标变化后约 180 ms 归零 |

小摇杆按移动方向输出全幅值，不感应推力。连续移动会刷新输出。十字键或其他操作若移动同一个对焦框，也可能驱动左摇杆。

**未绑定**　测试中没有找到 Fn1、Fn2、Menu、OK、释放模式、播放、删除或十字键的独立 USB 按键信号。需要 A/B/X/Y、LT、LB/RB、Start、Back 或 Guide 的游戏，请使用键盘或游戏内重映射补充。

## 第一次使用

本项目在 Windows 11 64 位、Python 3.12、初代 Nikon Z6（USB `04B0:0443`）上实测。Z6 II、Z6 III 及其他机型不在当前支持范围。需要可传数据的 USB-C 线，建议直连电脑。

1. 安装 [Python 3.12 x64](https://www.python.org/downloads/release/python-31210/)，选择 **Windows installer (64-bit)**，保留 Python Launcher。启动脚本也能使用 PATH 中的 64 位 Python 3.12，编号诊断脚本需要 `py -3.12`。
2. 确认电脑已有 **ViGEmBus**。已有可用驱动就直接使用。如果启动时提示缺少驱动，请从 [ViGEmBus 官方发布页](https://github.com/nefarius/ViGEmBus/releases/tag/v1.22.0) 的 **Assets** 获取安装程序，按系统提示安装并在需要时重启。该项目已归档，驱动安装需要管理员权限。开发机复用的驱动版本为 1.21.442.0。
3. 下载并完整解压 ZIP。请勿从压缩包内直接运行，也不要复制其他电脑的 `.venv`。保留 Windows 自带的 MTP/WPD 相机驱动，无需 Zadig、WSL 或尼康联机软件。
4. 按下表准备相机，打开电源并连接 USB。关闭可能占用相机的照片导入、联机拍摄或直播软件。
5. 双击 **`Start-Z6.cmd`**。第一次会联网从 PyPI 安装 [vgamepad 0.2.0](https://pypi.org/project/vgamepad/0.2.0/) 到项目内的 `.venv`，并设置 `VGAMEPAD_SKIP_VIGEMBUS_INSTALL=true` 跳过捆绑驱动安装。后续直接复用本地环境。

## 相机建议设置

| 设置 | 建议值 |
| --- | --- |
| 拍摄模式 | 照片、M 档、FX 全画幅、退出取景放大 |
| 静音摄影 / 释放模式 | 开启 / 单张 |
| 光圈 / 快门速度 | f/8、1/125 秒，给两个拨轮预留双向调节空间 |
| 对焦模式 / AF 区域 | AF-S、单点 AF，确认副选择器能移动对焦框 |
| [a9 对焦点循环方式](https://onlinemanual.nikonimglib.com/z7_z6/zh-cn-prc/09_menu_guide_05_a09.html) | 选择“循环”，以便越过画面边界后继续移动 |
| 电源与存储卡 | 电量充足，卡内有可用空间。长时间使用取景时留意温度 |

## 日常运行和退出

1. 连接相机并开机，双击 **`Start-Z6.cmd`**。同一时间只运行一个脚本。
2. 看到 `Xbox 360 已连接` 和 `ready` 后，保持终端运行，启动游戏。可最小化终端，无需打开 `joy.cpl`、IDE 或其他软件。主启动脚本没有测试倒计时。
3. 游戏结束后切回终端按 **Q**。等 `lv_restored usb=00` 并正常退出后，再关闭相机或拔线。也可以按 Ctrl+C。若意外断线或进程被强制终止，请检查机身状态，必要时手动关机。

## 首次验证与故障排查

想先测试按键，可在手柄已连接时按 Win + R 输入 `joy.cpl`，选 Xbox 360 控制器 → 属性 → 测试。拨轮看 POV，快门看 Z 轴，左摇杆看 X/Y 十字标记。关闭面板不会停止手柄。

| 现象 | 处理方法 |
| --- | --- |
| 找不到 Z6 | 确认仅连接一台初代 Z6，换数据线或接口，关闭其他联机程序，运行 `01-check.cmd` |
| 找不到 Python 或虚拟环境失效 | 检查 64 位 Python 3.12。若移动过项目，关闭脚本，将项目下的 `.venv` 改名为 `.venv-old` 后重新启动 |
| 找不到虚拟手柄 | 确认 ViGEmBus 已安装，关闭多余手柄程序，保留空闲 XInput 槽位。先启动手柄再启动游戏 |
| 拨轮不响应或方向相反 | 检查光圈和快门是否已到边界，是否交换过主副拨轮。运行 `02-wheels.cmd` 查看增减方向 |
| 快门没触发或响应慢 | RT 依赖拍摄完成事件。检查合焦、存储卡和单张模式，避免慢门和连拍 |
| 左摇杆不动或取景格式不符 | 恢复 FX 照片模式、正常取景倍率和单点 AF。若机身无法移动对焦框或取景流不兼容，退出后改用 `05-joy.cmd`，保留拨轮和 RT |
| 持续推时偶尔回中 | 先确认 a9 开启循环，再适当增加 `stick_hold_ms`。保持时间越长，松开后回中越慢 |

## 可选诊断脚本

日常玩游戏只需 **`Start-Z6.cmd`**。下列脚本各自独立运行。使用虚拟手柄的脚本需要先完成依赖安装。

| 文件 | 用途 |
| --- | --- |
| `01-check.cmd` | 读取 USB 设备和机型名称 |
| `02-wheels.cmd` | 采集静止基线和四个拨轮方向 |
| `03-shutter.cmd` | 观察半按和两次机身拍摄，终端模拟 RT |
| `04-buttons.cmd` | 两轮独立按键信号探测，删除键建议跳过 |
| `05-joy.cmd` | 启动拨轮和 RT，打开测试面板，不启动取景 |
| `06-focus.cmd` | 只读检查对焦属性和现有取景流 |
| `07-live-focus.cmd` | 启动 USB 取景并采集六个位置，比较坐标候选 |
| `08-stick.cmd` | 打开完整手柄及测试面板，180 秒后退出 |

## 配置和开发

修改 `settings.json` 后重启。保留原文件备份，使用合法 JSON。

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `poll_ms` | 25 | 目标事件轮询间隔，最小 10 ms |
| `sample_ms` / `live_sample_ms` | 250 / 60 | 探测 / 游戏模式的属性补采样间隔，最小 50 ms |
| `pulse_ms` / `debounce_ms` | 100 / 25 | 拨轮、RT 脉冲 80–150 ms。防抖时间非负且小于脉冲时长 |
| `stick_hold_ms` | 180 | 左摇杆保持 50–500 ms |
| `front` / `rear` | `0x5007` / `0xD100` | 左转时数值变小选 `dec`，变大选 `inc`。若对调了拨轮，交换对应属性并重新验证方向 |
| `shutter` | `0x400D` | 只绑定单个拍摄完成事件，避免新增文件重复触发。设为空字符串可关闭 |
| `verified` | `{}` | 仅添加有实测依据的独立事件签名 |

相机通过 `wpd.py` 使用 Windows WPD。读取属性和事件后，由 `signals.py`、`focus.py` 生成标准化输入，`output_pad.py` 独立处理 Xbox 输出和定时归零。游戏模式只对已开启的左摇杆功能使用 `0x9201` / `0x9202` 启停 USB 取景，通过 `0x9203` 读取取景帧。当前只解析实测的 384 字节数据头和 6048×4024 坐标布局，X/Y 分别为从零起算偏移 28 和 30 的大端 16 位整数。不同固件或相机设置可能影响兼容性。

使用 PowerShell 在项目目录执行以下可选命令。

```powershell
# 准备依赖、检查驱动并运行离线测试，不连接相机或创建手柄
.\Start-Z6.cmd --check

# 只启用拨轮和 RT，不打开测试面板
.\.venv\Scripts\python.exe play.py --enable-xbox

# 使用当前配置回放本地日志，不输出手柄
.\.venv\Scripts\python.exe probe.py --replay events.log
```

`events.log` 和 `focus.log` 仅写入本地，包含相机属性、操作时间、文件句柄或坐标。不会保存取景照片或视频。日志会追加，退出后可自行清理。提交问题前请检查日志，避免公开私人数据。

协议和兼容性参考见 [Microsoft WPD MTP 扩展](https://learn.microsoft.com/en-us/windows/win32/wpd_sdk/supporting-mtp-extensions)、[libgphoto2 PTP 定义](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/ptp.h)、[尼康事件格式](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/ptp-pack.c) 和 [Windows XInput](https://learn.microsoft.com/en-us/windows/win32/api/xinput/nf-xinput-xinputgetstate)。
