# 樱花扫雷 SakuraMinesweeper

经典扫雷的现代化重构：**C# / .NET 8 / WPF**，支持**多皮肤运行期热切换**、音效、统计记录与自定义棋盘。

## 功能

- 经典扫雷玩法：初级（9×9，10 雷）、中级（16×16，40 雷）、高级（16×30，99 雷）、自定义棋盘
- 右键循环标记：插旗 → 问号 → 清除（可关闭问号标记）
- 悬停预览、双击/连点快速展开（Chord）、F2 新游戏
- 胜负结算：本局用时、历史最快（破纪录高亮）、胜率；统计对话框按难度记录局数/胜率/最快/连胜连败
- 音效（`.wma`/`.wav`，WPF `MediaPlayer`），可开关
- **多皮肤热切换**：菜单「外观」即时切换，不中断当前对局

## 皮肤

| 目录 | 菜单显示名 | 风格 |
|---|---|---|
| `ForestSpirit` | 雨林叶灵 | 清新自然 |
| `Genshin` | 原神风格 | 深色奇幻 |
| `RetroDB` | 复古运维 | Win95 复古像素（Consolas） |
| `PinkGold` | 粉金甜心 | 粉金人像 |
| `PastelLace` | 粉彩猫耳 | 粉彩蕾丝 |
| `SteelMill` | 钢铁工业 | 深灰工业钢铁（Consolas） |

## 皮肤系统（约定优于配置）

- 每个皮肤是一个目录 `Skins/<皮肤名>/`，含 `skin.json` 与 21 张固定命名的 128×128 RGBA PNG：
  4 张格子底图（`tile_covered/hover/pressed/empty`）+ 5 张标记/雷 + 8 张数字（`num_1`~`num_8`）+ 4 张状态栏图标（`icon_clock/icon_mine_counter/icon_trophy/icon_restart`）
- `skin.json` 字段：`name`、`backgroundColor`、`textColor`、`tileCornerRadius`、`fontFamily`、`fontSize`、`tileSizePixels`
- 菜单下拉配色由程序按皮肤亮度自动适配（深色皮肤=深底亮字，浅色=浅底深字）
- 音效放 `Assets/Audio/`，支持 `.wma` 与 `.wav`
- 切图脚本在 `tools/`：由 `raw_sheet.png`（4×4 面板+图标）与 `raw_numbers.png`（2×4 数字）生成 21 张贴图；`split_steelmill_sheet.py` 为自包含实现（依赖的通用共享模块已移除），内含素材分析、BFS 泛洪去底、封闭空洞清理与逐张自检

## 构建与运行

```bash
# 构建（Debug）
dotnet build SakuraMinesweeper/SakuraMinesweeper.csproj

# 运行
dotnet run --project SakuraMinesweeper

# 自包含 Release（免安装 .NET 运行时，x64）
dotnet publish SakuraMinesweeper/SakuraMinesweeper.csproj -c Release -r win-x64 --self-contained true -o publish/SakuraMinesweeper-win-x64
```

要求：.NET 8 SDK（Windows 桌面工作负载）。

## 项目结构

```
SakuraMinesweeper/     WPF 主程序
  Models/              游戏引擎、难度、统计模型
  Services/            皮肤加载、音效、统计持久化
  ViewModels/          主窗口视图模型
  Views/               窗口与棋盘控件
  Skins/               皮肤资源（含切图原图 raw_*.png）
  Assets/Audio/        音效
  icon/                应用图标
tools/                 皮肤切图脚本（Python + Pillow）
docs/                  设计规格说明
```

## 结算弹窗行为

- 胜/负弹窗：`退出游戏` 直接退出程序；右上角 `×`（或 Alt+F4）直接重开一局（同难度）
- 失败弹窗另有 `重玩本局`（同雷阵）与 `新游戏`；胜利弹窗另有 `再玩一局`

## 隐藏暗码（致敬经典 xyzzy）

内置高度隐蔽的作弊暗码，正常游玩完全不可见：菜单、右键菜单、设置界面、标题栏与弹窗均无任何"作弊/Cheat"字样或入口。

- **零痕迹与默认关闭**：状态仅存内存，每次启动默认关闭，绝不写入设置文件；触发/关闭不弹窗、不发声
- **开启/关闭**：连续按 `X Y Z Z Y` + `Enter`（不区分大小写，需未打开模态对话框）静默切换；`Esc` 一键静默关闭
- **层 1 探测点**：开启后悬停未翻开格子，若为真雷，状态栏左下角 3×3 极微点变为半透明可见（颜色随皮肤文字色）；安全格/已翻开/移出棋盘立即熄灭
- **层 2 透视**：开启后按住 `F9`，所有未翻开真雷右下角显示 3×3 半透明微点；松开 `F9` 或窗口失焦立即隐藏
- 仅在进行中（已布雷、未结束）对局生效；切皮肤、切难度、重开新局不影响作弊状态

## 说明

- 程序窗口标题为 `PL/SQL`（项目名/程序集名仍为 SakuraMinesweeper）
- 仅支持 64 位 Windows（win-x64 发布目标）
- 发行包内含完整 .NET 运行时，解压即用，无需目标机器安装任何环境
- 本项目基于 [MIT 许可证](LICENSE) 开源
