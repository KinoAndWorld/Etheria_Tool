# 伊瑟助手 · Etheria Tool

面向《伊瑟》PC 客户端的 Windows 桌面工具，支持自动主线、冠军预言家和录像复盘。

**[下载 Windows x64 安装包](https://github.com/KinoAndWorld/Etheria_Tool/releases/latest)** · [使用说明](使用说明.md) · [构建安装包](launcher/发布说明.md)

## 快速开始

1. 从 Releases 下载以 `win64-Setup.exe` 结尾的安装程序。安装包自带 Python 和 OCR 模型。当前版本未签名，运行前请核对同页的 `SHA256SUMS.txt`。
2. 在游戏内编好四人队伍并启用自动战斗。打开助手时会请求管理员权限，以便向游戏窗口发送操作。
3. 在大厅或主线地图先点「只读识别」，识别正确后再点「开始推图」。运行中可按 **F8** 停止。主线支持普通、困难模式，按难度记录战绩和换阵。
4. 使用「冠军预言家」时打开游戏的「今日对阵图」，读取并校对阵容后进行模拟。预测按日期保存，模拟胜率仅供参考。

出现问题时点左下角「导出日志」。可选最近 1、3 或 5 次任务。发给维护者前请检查内容，尤其是可选的现场截图。

## 从源码运行

使用 Windows x64 和 Python 3.11，在项目根目录打开 PowerShell。首次安装依赖和下载识别模型需要联网。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\launcher\build.ps1
.\伊瑟助手.exe
```

启动器由本地 .NET Framework 4.x 编译器生成。开发时也可用 `.\.venv\Scripts\python.exe -m etheria_tool` 直接启动。

## 测试与数据

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m unittest discover
Remove-Item Env:QT_QPA_PLATFORM
```

- `etheria_tool/` 包含桌面界面、识别模板、自动主线和预测工作流。`launcher/` 包含启动器与打包脚本。
- `battle_data.py` 和 `battle_sim.py` 提供战斗数据与模拟逻辑。`p0/` 至 `p9/` 保留机制验证、回测与复盘工具。
- `fixtures/` 存放回归测试所需的阵容属性表与机制资料。依赖本地游戏录像或截图的测试在缺少素材时跳过。
- `automation-runs/`、`predictions/` 和 `复盘/` 为个人数据目录，默认不提交。迁移电脑或重新安装前请自行备份。
