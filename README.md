<!-- 欢迎阅读 UniLoom 说明文档 -->
<!-- 仓库：https://github.com/isHarryh/UniLoom -->

<!--suppress HtmlDeprecatedAttribute -->
<div align="center" style="text-align:center">
   <h1> UniLoom </h1>
   <p>
      Unified Unity Assets Analyzing Platform | 通用 Unity 游戏资源分析工作台 <br>
      <code><b> v0 </b></code>
   </p>
   <p>
      <img alt="GitHub Top Language" src="https://img.shields.io/github/languages/top/isHarryh/UniLoom?label=Python">
      <img alt="GitHub License" src="https://img.shields.io/github/license/isHarryh/UniLoom?label=License"/>
   </p>
   <sub>
      <i> This project only supports Chinese docs. If you are an English user, feel free to contact us. </i>
   </sub>
</div>

## 介绍 <sub>Intro</sub>

**UniLoom** 是一个可扩展的泛用型 Unity 游戏资源解包、预览、检索与版本管理工作台，旨在为玩家、创作者、Wiki 编辑与工具开发者提供结构化的游戏资源分析与统筹能力。

### 背景

本项目曾用名 ArkStudio，它的前身是 [ArkUnpacker](https://github.com/isHarryh/Ark-Unpacker)，一个专门为《明日方舟》设计的资源解包工具。本项目的开发因故长期停滞后，作者于 2026 年底重新启动了本项目、将其更名为 UniLoom，并对其功能进行了重新规划，以下是主要考量：

- **泛用**：和先前的仅用于《明日方舟》的资源解包工具不同，本项目旨在不仅能处理单个具体游戏的资源，还能通过插件化的方式实现对其他 Unity 游戏的兼容、泛化和定制。

- **语义聚合**：社区关于游戏资产对象（例如散乱分布的立绘、人物模型和剧情文本等）如何程序化地聚合为语义级对象（例如某个具体的角色）一直没有一套在资产解析侧实现的、统一的、完善的解决方案。因此，对游戏对象的语义化聚合是本项目的一个重要目标。

- **多途径交互**：在项目先前停滞期间，LLM Agent 已取得了长足发展。本项目计划除了提供面向人类用户的 GUI 和 CLI 界面外，还会额外提供面向机器的 API 和 MCP 交互途径。

总而言之，在新的规划中，UniLoom 将采用“微内核 + 插件扩展 + 统一契约”的三层解耦架构重新构建，通过插件机制适配不同 Unity 游戏，并覆盖 WebAPI、Web GUI、CLI 与 MCP 等多种使用方式。

### 开发进度

- [x] 搭建基础设施和最小可运行的 Web API 系统

## 免责声明 <sub>Disclaimer</sub>

UniLoom 本体仅提供通用资产解析之基础设施，不包含任何受版权保护的游戏资产或专有解密逻辑。用户应当在合理的范围内使用本项目，严禁将提取的游戏内容用于商业用途或损害版权方的相关利益。由于不正确地使用本项目而产生的相关法律责任，与本项目的开发者无关。

## 使用方法 <sub>Usage</sub>

本项目后端基于 Python 3.12+ 与 [FastAPI](https://fastapi.tiangolo.com/) 构建，采用 [uv](https://docs.astral.sh/uv/#installation) Workspace 管理多包依赖。

当前仓库处于早期开发阶段，暂未提供图形界面。开发者可通过以下命令初始化环境并启动本地接口服务：

```bash
uv sync
uv run uniloom-server
```

服务默认监听 `http://127.0.0.1:7999`，启动后可访问 `/docs` 查看交互式 OpenAPI 文档。

或使用以下命令运行检查和测试：

```bash
uv run ruff check --fix
uv run ruff format
uv run pytest
```

## 许可证 <sub>Licensing</sub>

本项目基于 **BSD-3 开源协议**。任何人都可以自由地使用和修改项目内的源代码，前提是要在源代码或版权声明中保留作者说明和原有协议，且不可以使用本项目名称或作者名称进行宣传推广。
