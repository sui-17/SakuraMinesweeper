# 扫雷（6.1.7600.16385 原版）逆向规格说明

> 分析对象：`original/Minesweeper.exe`（主程序，含全部游戏逻辑）、`original/Minesweeper.dll`（纯资源容器，无代码段）、`original/zh-CN/Minesweeper.exe.mui`（本地化资源）。
> 依据：REA MCP（PE 资源解析 + Rizin 0.9.1 反汇编，Evidence 见下文标注地址）+ 本地解包脚本。
> 版本：`6.1.7600.16385`，x64 PE，VS2008 编译（Linker 09.00），ASLR/NX/canary。
> 约束：未分析 DirectX 渲染管线（`fcn.10003dce4` 等）与窗口消息循环主体；只覆盖资源与核心玩法逻辑。

---

## 1. 文件结构

| 文件 | 大小 | 角色 |
|---|---|---|
| `Minesweeper.exe` | 868 KB | 游戏本体：.text ≈640 KB 代码 + RTTI 类（Board/Game/GameStat/GameStats/HighScore/EngineHandler/Stash/DelayedExplosion/UIBoardCanvas 等，非多态类无 vtable） |
| `Minesweeper.dll` | 4.3 MB | 唯一节 `.rsrc`：全部图片/音效/XML 资源（147 个命名 DATA 资源） |
| `zh-CN/Minesweeper.exe.mui` | 2 KB | 菜单/对话框/字符串资源（中文），含隐藏 Debug 菜单（"Toggle Cheat Keys"、"Toggle Show Mines"） |

## 2. 资源盘点（PE 资源表）

`Minesweeper.dll` 的 `DATA` 类型下 147 个命名资源（语言 1033），分类如下：

**音效（9 个 WMA，ASF 容器，非 WAV/OGG）** — `DATA\AUDIO\SFX\`
| 资源名 | 字节 |
|---|---|
| `MINESWEEPER_WIN.WMA` / `MINESWEEPER_LOSE.WMA` / `MINESWEEPER_GAMESTART.WMA` | 各 76,559 |
| `MINESWEEPER_TILESINGLE.WMA` / `MINESWEEPER_TILEMULTIPLE.WMA` | 各 13,923 |
| `FLOWERGARDEN_LOSELONG/LOSEMEDIUM/LOSESHORT.WMA` | 228,675 / 183,935 / 121,299 |
| `INVALIDMOVE.WMA` | 9,583 |

**皮肤贴图（3 套主题 × JPG + BMP.CAB 成对）** — `DATA\SHEETS\`
| 主题 | 基础图 | 高分屏 (X2) | 宽屏 (X21–X24) |
|---|---|---|---|
| Blue（蓝色经典） | `BLUESHEET1.JPG/.BMP.CAB` | `BLUESHEET1X2.JPG` | `BLUESHEET1X21..X24.JPG` |
| Green（绿色花园） | `GREENSHEET3` | `GREENSHEET3X2` | `GREENSHEET3X21..X24` |
| Other（自定义边框） | `OTHERSHEET6` | `OTHERSHEET6X2` | `OTHERSHEET6X21..X24` |
| 辅助 | `MINESWEEPERSHEET11`、`HIGHLIGHTSHEET10`、`TIPSSHEET13`（各带 X2） | | |

JPG 均为 D3DX 保存的 1024² 以内贴图（如 BLUESHEET1 1017×603）；`.BMP.CAB` 为 CAB 压缩的 BMP 副本。

**配置与 UI（XML/PNG）**
- `ENGINE.XML`：仅窗口/渲染开关（AllowMaximize、LockWindowAspect、SnapDistance、ForceFilter、AllowMediaCenter、MinSizeIsNative）——无难度参数。
- `SPLITLIST.XML`：大贴图拆分表（blueSheet1/greenSheet3/otherSheet6 → 1024²）。
- `UI\MINESWEEPER.XML`（约 12 KB）：**全局限值与共享配置**（见 §3.2），引用全部 `UI\*.XML` 控件/动画定义（BLUE_/GREEN_/FLOWERGARDEN_/MINESWEEPER_ 瓦片、PANEL_CUSTOM_*、PANEL_CLOCK、SCANBAR、animationAlphaQuick*、animationMinesweeper_MineTrip/MineDisarm/ScanBar 等）。
- `TIPS\STYLES\GREEN\` 与 `WHITE\`：提示框样式 XML + 8 个气泡尖角 PNG。
- `UI\IMAGES\`：BLUE_BOARDTHUMB / GREEN_BOARDTHUMB / MINESWEEPER_GAMETHUMB / FLOWERGARDEN_GAMETHUMB PNG；根目录 `RGMH_THUMBNAIL_MINESWEEPER.PNG`（存档缩略图）。

**EXE 图标**：2 组 RT_GROUP_ICON（110/111），各含 48/32/16 px × 4/8/32 bpp 共 10 幅（ID 1–10、11–20）。

### 提取结果
全部 148 个资源已按原始路径结构解包至 `original/extracted/`（`AUDIO/SFX/*.WMA`、`SHEETS/*.JPG`+`*.BMP.CAB`、`UI/*.XML`+`UI/IMAGES/*.PNG`、`ENGINE.XML`、`SPLITLIST.XML`、`VERSION/`），另将两组图标导出为 `icons/icon_110.ico`、`icons/icon_111.ico`。清单见 `original/extracted/_manifest.json`（含每项 SHA-256）。

## 3. 棋盘尺寸与雷数

### 3.1 预设难度（代码 + 菜单文本双源确认）

`Minesweeper.exe` 三个存取器函数（difficulty 0/1/2，经 `fcn.10002da54/daa0/dae8`，非法值抛 "Invalid difficulty"）：

| 难度 | 索引 | GetWidth | GetHeight | GetMines | 菜单（MUI，`9 x 9`/`16 x 16`/`16 x 30`） |
|---|---|---|---|---|---|
| 初级 Beginner | 0 | 9 | 9 | 10 | "(&B) 10 雷 9 x 9" |
| 中级 Intermediate | 1 | 16 | 16 | 40 | "(&I) 40 雷 16 x 16" |
| 高级 Advanced | 2 | 30 | 16 | 99 | "(&A) 99 雷 16 x 30" |

- 原版正式名称为 **高级（Advanced）**，非"专家"（`|57645|UI_DIFFICULTY|Advanced`）。
- 默认难度 = 中级（`fcn.100028c54` 中 `[game+0x114] = 1`）。
- 游戏每局以 `srand(time(NULL))` 播种，种子存全局 `data.1000aab7c`（`fcn.100028c54`、`fcn.10002ad0c`）。

### 3.2 自定义棋盘（数据驱动，非硬编码）

自定义面板的上下限来自资源 `UI\MINESWEEPER.XML` 的 `<Shared>` 段，由 `fcn.10002fb70` 读取：

| 键 | 值 |
|---|---|
| `MinBoardWidth` / `MaxBoardWidth` | **9 / 30** |
| `MinBoardHeight` / `MaxBoardHeight` | **9 / 24** |
| `MinMines` / `MaxMines` | **10 / 668** |
| `MaxMinesPercent` | **94**（%） |
| `TileSizePixels` | 18 |

自定义对话框校验（`fcn.100033d78`，rcx=含限值对象）：
- 高度超出 `[MaxBoardHeight]` 或低于 `[MinBoardHeight]` → 重置输入并重弹；
- 雷数上限 = `min(MaxMines, ⌊MaxMinesPercent% × (宽×高 − 9)⌋)`；下限 = `MinMines`；越界弹 `|58436|OPTIONS|The number of mines must be between %1!d! and %2!d! based on your current width and height settings.`
- 注：`30×24` 时 ⌊94%×(720−9)⌋ = ⌊668.34⌋ = **668**，即 MaxMines 的由来。

难度构造器（`fcn.100026cb8`，Board/round 对象）还有一道硬性钳制：`mines = min(mines, 宽×高 − 9)`，超限弹 "Too many mines for tile count"（`data.100002470`）。

> 结论：自定义 = 宽 9–30、高 9–24、雷 10–668（并再钳至 宽×高−9）。

## 4. 首次点击安全机制

**保证首点及其 3×3 邻域（9 格）全部无雷。**（不是只保首点本身）

实现（`fcn.100027614` = 布雷函数，参数：round、首点 Y/X）：
1. `srand(seed)` 后遍历全部 `宽×高` 个格子，对每个格子计算 `dx=x−首点X`、`dy=y−首点Y`；当 `|dx|≤1` 且 `|dy|≤1`（Chebyshev 距离 ≤1）时**跳过**该格（不进入雷位候选池）；
2. 候选池用 `rand() % 剩余数` 抽选 + 尾部交换收缩，抽出 `雷数` 个位置，在 `[round+0x58]` 的 mine 字节数组标记为 1；
3. 结束后 `srand(原种子)` 还原 RNG 状态，保证同一局其余随机行为可复现。

触发时机：**布雷发生在第一次有效点击时**，而非开局时——点击处理 `fcn.100027230` 中，若本局尚未开始（`[round+0x1c]==0`）且点到未翻开格（状态 9/11），先调 `fcn.100027614` 布雷（排除 3×3）再翻开，并记录 `[round+0x28/0x2c]` = 首点坐标。F2 重开同局（arg 标志=1）会沿用旧首点坐标复用同一雷阵。上述 `−9` 钳制与此呼应：任何自定义雷数都留得出首点 3×3。

## 5. 左右键同时按（和弦/Chord）触发条件

和弦处理 `fcn.1000318d8`（经辅助 `fcn.100027328` 数旗、`fcn.1000273e4` 验旗）：

1. **前提 A：目标格必须已是翻开的数字格**（状态 1–8；0 与未翻开 9/旗 10/问号 11 都不触发）；不满足 → 只播无效操作音（`fcn.1000390b0` id 0，对应 `INVALIDMOVE.WMA`）。
2. **前提 B：周围 3×3 内旗子数 == 该格数字**（`fcn.100027328` 统计状态==10 的邻居数并比较）；不相等 → 同样仅播无效音。
3. **前提 C（原版特有）：周围旗子必须全部插在真雷上**（`fcn.1000273e4`：任一被旗格的非雷格 → 判定失败）。
   - C 通过 → **翻开全部 8 个邻居**（逐格调 `fcn.1000277f8` 递归翻开，空格继续洪泛）；
   - C 失败 → **“错误和弦引爆”**：在 3×3 内寻找“未插旗的雷”并对其执行左键翻开 → 触发爆炸判负；若不存在这样的雷（旗数对但旗位错且恰好无未旗雷，理论不可达），抛内部断言 `"Couldn't find unflagged mine tile on secondary reveal failure"`。

> 结论：和弦 = 翻开数字格 + 周围旗数等于数字 + 旗全在真雷上 → 开邻；旗有错则直接引爆判负（原版的标志性行为，区别于经典版"旗不对就什么都不做"）。

## 6. 胜负判定与计时器

**格子状态编码**（`[round+0x50]` 状态数组）：0–8 已翻开并显示周围雷数；**9 = 未翻开；10 = 插旗；11 = 问号；12 = 已翻开的空格（触发洪泛）**。雷标记独立存于 `[round+0x58]` 字节数组。

- **翻开/洪泛** `fcn.1000277f8` + `fcn.100027b58`：读状态，算 8 邻雷数（`[round+0x58]`），写回 1–8 或 12；结果为 12 时递归 8 方向；被旗格跳过；每翻开一格 `[round+0x18]++`。
- **判负**：进行中的局点到未旗雷（输入层检测 mine 字节）→ 触发爆炸序列（`DelayedExplosion` 类 + 音效 id 3 = `MINESWEEPER_LOSE.WMA`），弹"Game Lost"对话框；游戏中退出会提示"本局将作为失败记入统计信息"（MUI `(&N)\n本局将作为失败记入统计信息。`）。
- **判胜**：全部非雷格翻开（翻开计数达 宽×高−雷数）→ 胜利序列：拆雷动画（`fcn.10002b134`，rand 选路径 + sqrt/cos 螺旋，音效 id 4 = `MINESWEEPER_WIN.WMA`），弹"Game Won"对话框，并记录统计（`fcn.10002a65c`）。
- **统计记录门槛**：`[game+0x38]==1` 才记录；**自定义难度（4）不计入统计**（`cmp esi, 4; jz 跳过`）。

**计时器**：
- 每局开局/重开捕获 `GetTickCount64` 基值（`fcn.100028c54` → `[game+0xe0]`）；当局用时以浮点秒存于 round 对象 `[round+0x20]`（统计处 `floorf` 取整秒）。
- 计时从**首次点击（布雷生效、`[round+0x1c]` 从 0 变 1）**开始——本局"开始"的唯一时点即首点；胜/负即停。UI 侧每分钟更新 "Time" 面板与无障碍文本 "Time elapsed: %1"（`|43410|ACC|`）。
- [INFERENCE]：逐帧换算 `now−startTick→[round+0x20]` 的具体指令位于 UI 更新层，未逐条定位；起止时点由上述代码路径确定。

## 7. 本地统计数据字段

**每难度 GameStat 结构**（`[game+0x100]` 指向 4 槽数组，下标 0–2 = 初级/中级/高级；win 记录 `fcn.10002a65c`）：

| 偏移 | 字段 | 说明 |
|---|---|---|
| +0x08 | GamesWon | 该难度胜场 |
| +0x0c | GamesPlayed | 该难度总局数 |
| +0x10 | HighestScore | 最慢时间（取 max） |
| +0x14 | LowestScore | 最快时间（取 min） |
| +0x18 | AverageScore | 平均时间（滚动平均 `(n−1)·avg+t)/n`） |
| +0x1c | LongestWinStreak | 最长连胜 |
| +0x20 | LongestLoseStreak | 最长连败 |
| +0x24 | CurrentStreak | 当前连胜/连败数 |
| +0x28 | CurrentStreakTypeIsWin | 当前连胜类型标志（0=胜 1=负，字节） |

字段名与存档格式互证：EXE 内 XML 字段名 `GamesPlayed/GamesWon/LowestScore/HighestScore/AverageScore/HighScores/Score/Time/LongestWinStreak/LongestLoseStreak/CurrentStreak/CurrentStreakTypeIsWin/IndividualStats`（0x1000144f0 起）；`+0x10/+0x14/+0x18` 即 Lowest/Highest/AverageScore。

**统计文件格式**（WGX_STATS，`|740|N|…` 模板串，0x100002540 区）：
`|740|0|WGX_STATS|Beginner` / `|1|Intermediate` / `|2|Advanced`（三难度最快时间）、`|3|Best Time`、`|4|Games Played`、`|5|Games Won`、`|6|Win Percentage`、`|7|Longest Streak`、`|8|Longest Losing Streak`、`|9|Current Streak`，缺记录值为 `N/A`；另有 `|549|22|ACC|…` 段。文件经 `Stash` 类（Rich Game Media 头 + `RGMH_Thumbnail_Minesweeper.png`）写入 `%USERPROFILE%\Saved Games\Microsoft Games\Minesweeper\`（GDF 指定 known folder `{4C5C32FF-…}`、路径 `Microsoft Games\Minesweeper`），非注册表（RegOpenKeyEx 仅用于 MUI/系统查询）。

**对话框字段**（本地化资源）：
- 统计对话框（UI_STATSDLG）：Games played / Games won / Win percentage / Longest winning streak / Longest losing streak / Current streak；
- 胜/负对话框（UI_WINDLG / UI_LOSEDLG）：Games played、Games won、Percentage、Best time（秒）、Date、Time（秒，本局用时）；
- 设置文件（XML，`|740|…|WGX_STATS|` 之外的 settings）：`PreferDifficulty`、`CustomWidth/CustomHeight/CustomMines`、`BoardStyleIndex/GameStyleIndex`、`AutoSaveGameOnExit`、`WinLoseDialogX/Y`、`SoundEnabled/AnimationEnabled/QuestionMarkEnabled/TipsEnabled/UseRandomArt/AutoContinueSaveGames` 等（0x100002528 起）。

## 8. 结论速查

| 项目 | 结论 |
|---|---|
| 初级 / 中级 / 高级 | 9×9/10、16×16/40、30×16/99（"高级"非"专家"） |
| 自定义范围 | 宽 9–30，高 9–24，雷 10–668（94%×(宽×高−9) 再钳制 宽×高−9） |
| 首点安全 | 首点 3×3（9 格）全部无雷；布雷延后到首次点击 |
| 和弦 | 翻开数字格 + 周围旗数==数字 + 旗全在真雷上 → 开 8 邻；旗错 → 引爆判负 |
| 胜负 | 点到雷=负（爆炸序列）；非雷全开=胜（拆雷动画）；自定义局不计统计 |
| 计时 | 首点起、胜/负止，浮点秒存 round 对象，`floorf` 取整 |
| 统计字段 | GamesPlayed、GamesWon、每级 Lowest/Highest/Average Score、LongestWin/LoseStreak、CurrentStreak(+TypeIsWin)，WGX_STATS 文件持久化 |

## 9. 分析备注

- 分析工具链：REA MCP `inspect_pe_resources`（资源清单）+ `execute_rizin_command`（Rizin 0.9.1，`aaa; aar; axt/pdf`）。REA 默认 Ghidra provider 因本机仅 JDK 23（需 ≥25）不可用，故以 rizin 完成反汇编；rizin 由 winget 源 portable zip 部署至 `Python39\Scripts`（已在 PATH）。
- 结论均来自实际反汇编/资源字节；无法逐条定位的两处（计时逐帧更新指令、胜判定比较指令的精确地址）已标注 `[INFERENCE]`，其行为路径由相邻已验证代码确定。
- 未分析：D3D9 渲染（`RenderManager.cpp`、Present/BeginScene）与窗口消息循环主体（`fcn.1000371b8` 输入分发仅引用其和弦/点击分支的调用关系）。
