# AlphaKeep 桌面版 2.0.3

## 安装与首次使用

从 [v2.0.3 发布页](https://github.com/CuilbNacl/AlphaKeep/releases/tag/v2.0.3) 下载 Windows x64 安装包。可用 PowerShell 的 `Get-FileHash` 命令计算安装包的 SHA-256，与[校验清单](../SHA256SUMS.txt)中的同名行核对。安装包未签名。

打开「组件管理」，选择组件存储位置并下载 Python 运行环境和模型。也可导入已有的受信任环境及模型目录。选择图片和输出位置后可以预检、放大或压缩。在任务中心打开对比预览，「成品 100%」用于检查真实像素。

普通卸载默认保留用户数据。交互式卸载支持分别选择清理托管模型、运行环境及缓存、设置与任务记录。

## 构建

在 Windows x64 上安装 .NET 8 SDK，准备项目指定的 8.0.12 Windows x64 自包含运行时包。在本目录的 `tools/Inno/` 放置 Inno Setup 6 编译器及其配套文件，包括简体中文语言文件。运行：

```powershell
.\build.ps1
```

程序发布到 `build/app/`，安装包和自动生成的 SHA256SUMS.txt 位于 `dist/`。校验清单涵盖该目录内的 AlphaKeep x64 安装包。

## 回归验证

使用已配置图像依赖的 Python 运行 tests/regression.py、tests/preview202.py 和 tests/tasks.py。tests/run.ps1 使用独立配置启动实际桌面程序，验证 GPU 放大、压缩和预览。它需要本地 data 目录下有模型和兼容的 CUDA 环境，以及 build 下的测试安装目录。组件安装和清理测试见 tests/TestPackages.csproj。

2.0.3 的命令行预检、桌面放大预检和正式放大共用已有成品的跳过判断。超出体积上限会重跑。预览会核对原图、成品及影响输出的参数，无法确认旧成品对应关系时会提示。
