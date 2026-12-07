using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;
using SakuraMinesweeper.Models;
using SakuraMinesweeper.Services;
using SakuraMinesweeper.ViewModels;

namespace SakuraMinesweeper.Views;

/// <summary>
/// 主窗口：菜单（游戏/外观）+ Viewbox 自适应棋盘 + 经典风格底部状态栏。
/// 鼠标交互：悬停 tile_hover、左键按下 tile_pressed 松开翻开、
/// 右键按下即标记循环、左右同按/中键 → 3×3 和弦预览与触发。
/// </summary>
public partial class MainWindow : Window
{
    private readonly MainViewModel _vm;
    private TileControl[,] _tiles = new TileControl[0, 0];
    private TileControl? _leftDownTile;
    private TileControl? _rightDownTile;
    private TileControl? _chordTile;

    // ---------- 隐蔽作弊（经典 xyzzy 暗码）：状态仅存内存，重启默认关，绝不落盘 ----------
    private bool _cheatEnabled;
    private bool _f9Held;                            // F9 透视按住中
    private readonly List<char> _keyBuffer = new();  // 最近 10 次按键
    private static readonly char[] CheatSequence = { 'X', 'Y', 'Z', 'Z', 'Y', '\r' };

    public MainWindow()
    {
        InitializeComponent();
        _vm = new MainViewModel();
        DataContext = _vm;
        _vm.BoardChanged += OnBoardChanged;
        _vm.GameChanged += OnGameChanged;
        _vm.SkinChanged += OnSkinChanged;
        _vm.CustomRequested += OpenCustomDialog;
        _vm.StatsRequested += OpenStatsDialog;
        _vm.ResultRequested += ShowResultDialog;

        var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(200) };
        timer.Tick += (_, _) => _vm.TickTimer();
        timer.Start();

        BuildSkinMenu();
        ApplySkinVisuals(_vm.CurrentSkin);
        RebuildBoard();
        // 启动即按棋盘自动适配窗口（未显示时用估算开销，Loaded 后精确校正）
        ResizeWindowToFitBoard();
        Loaded += (_, _) => ResizeWindowToFitBoard();
    }

    private bool CanInteract => _vm.State is GameState.Ready or GameState.Playing;

    // ---------- 窗口尺寸适配（紧凑观感，还原原版 LockWindowAspect） ----------

    /// <summary>棋盘区四周紧凑边距（与 Viewbox Margin 一致，DIPs）。</summary>
    private const double BoardMarginL = 16;
    private const double BoardMarginT = 14;
    /// <summary>最小单格像素（MinWidth/MinHeight 基准）。</summary>
    private const double MinTilePx = 18;
    /// <summary>未布局前的子栏高度估算（Loaded 后精确实测覆盖）。</summary>
    private const double MenuBarHeightEstimate = 26;
    private const double StatusBarHeight = 48;

    /// <summary>非棋盘开销（DIPs）：chromeW = 非客户区宽 + 棋盘左右 Margin；
    /// chromeH = 非客户区高 + 菜单栏 + 状态栏 + 棋盘上下 Margin。</summary>
    private double _chromeW = BoardMarginL * 2;
    private double _chromeH;
    private bool _chromeMeasured;

    private static double BoardTileFor(GameDifficulty d) =>
        d == GameDifficulty.Beginner ? 38 : d == GameDifficulty.Intermediate ? 32 : 28;

    /// <summary>按当前棋盘计算目标窗口尺寸并设置 Width/Height 与 MinWidth/MinHeight。
    /// 目标单格像素：初级 38 / 中级 32 / 高级与自定义 28；超出屏幕工作区 85% 时等比缩小。</summary>
    private void ResizeWindowToFitBoard()
    {
        if (WindowState == WindowState.Maximized)
            return; // 最大化时保持整屏，由 Viewbox 居中缩放
        if (!_chromeMeasured)
            MeasureChrome();

        var d = _vm.Difficulty;
        int w = d.Width, h = d.Height;
        double tile = BoardTileFor(d);
        double boardW = w * tile, boardH = h * tile;

        // 屏幕工作区 85% 上限：超出则整体等比缩小防超屏
        double availW = SystemParameters.WorkArea.Width * 0.85 - _chromeW;
        double availH = SystemParameters.WorkArea.Height * 0.85 - _chromeH;
        double scale = Math.Min(1.0, Math.Min(availW / boardW, availH / boardH));
        boardW *= scale;
        boardH *= scale;

        // 先放宽 MinWidth/MinHeight 再设目标尺寸：否则从大棋盘切小棋盘时，
        // 旧的 MinWidth（如高级 30×18+48）会钳制新宽度导致无法缩小。
        MinWidth = w * MinTilePx + _chromeW;
        MinHeight = h * MinTilePx + _chromeH;
        Width = boardW + _chromeW;
        Height = boardH + _chromeH;
    }

    /// <summary>测量非棋盘开销：Loaded 后有句柄时用 GetWindowRect/GetClientRect 精确
    /// 求非客户区，叠加菜单栏/状态栏实测高度与棋盘 Margin；未显示前用系统参数估算。</summary>
    private void MeasureChrome()
    {
        var hwnd = new WindowInteropHelper(this).Handle;
        if (hwnd != IntPtr.Zero && GetWindowRect(hwnd, out var win) && GetClientRect(hwnd, out var client))
        {
            double dpi = VisualTreeHelper.GetDpi(this).PixelsPerDip;
            double nonClientW = (win.Right - win.Left - (client.Right - client.Left)) / dpi;
            double nonClientH = (win.Bottom - win.Top - (client.Bottom - client.Top)) / dpi;
            _chromeW = nonClientW + BoardMarginL * 2;
            _chromeH = nonClientH + MainMenu.ActualHeight + StatusBar.ActualHeight + BoardMarginT * 2;
            _chromeMeasured = true;
        }
        else
        {
            double nonW = SystemParameters.WindowNonClientFrameThickness.Left
                          + SystemParameters.WindowNonClientFrameThickness.Right
                          + SystemParameters.ResizeFrameVerticalBorderWidth * 2;
            double nonH = SystemParameters.WindowCaptionHeight
                          + SystemParameters.WindowNonClientFrameThickness.Bottom
                          + SystemParameters.ResizeFrameHorizontalBorderHeight;
            _chromeW = nonW + BoardMarginL * 2;
            _chromeH = nonH + MenuBarHeightEstimate + StatusBarHeight + BoardMarginT * 2;
        }
    }

    // ---------- 拖拽锁定棋盘纵横比（WM_SIZING） ----------

    private const int WM_SIZING = 0x0214;
    private const int WMSZ_LEFT = 1, WMSZ_RIGHT = 2, WMSZ_TOP = 3, WMSZ_TOPLEFT = 4,
                      WMSZ_TOPRIGHT = 5, WMSZ_BOTTOM = 6, WMSZ_BOTTOMLEFT = 7, WMSZ_BOTTOMRIGHT = 8;

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);
        if (PresentationSource.FromVisual(this) is HwndSource source)
            source.AddHook(WndProc);
    }

    private IntPtr WndProc(IntPtr hwnd, int msg, IntPtr wParam, IntPtr lParam, ref bool handled)
    {
        if (msg == WM_SIZING && WindowState != WindowState.Maximized && _chromeMeasured)
        {
            var rect = Marshal.PtrToStructure<RECT>(lParam);
            int w = rect.Right - rect.Left, h = rect.Bottom - rect.Top;
            double dpi = VisualTreeHelper.GetDpi(this).PixelsPerDip; // 高分屏：RECT 为物理像素
            double chromeW = _chromeW * dpi, chromeH = _chromeH * dpi;
            double ratio = (double)BoardGrid.Columns / BoardGrid.Rows;
            int minW = (int)(MinWidth * dpi), minH = (int)(MinHeight * dpi);

            // 先钳制最小尺寸（系统在 WM_SIZING 自处理时也会做，此处自处理需自行保证）
            if (w < minW) w = minW;
            if (h < minH) h = minH;

            // 拖拽方向决定以哪边为锚：按"被拖动维度不变、另一维度按棋盘比例推导"修正 RECT，
            // 保证 (客户区宽 / 客户区高) 严格等于 board.Width / board.Height。
            double cw = w - chromeW, ch = h - chromeH;
            int dir = wParam.ToInt32();
            switch (dir)
            {
                case WMSZ_LEFT:   // 锚定右边：宽 = 高 × 比例
                    rect.Left = rect.Right - (int)Math.Round(ch * ratio + chromeW);
                    break;
                case WMSZ_RIGHT:
                    rect.Right = rect.Left + (int)Math.Round(ch * ratio + chromeW);
                    break;
                case WMSZ_TOP:    // 锚定下边：高 = 宽 ÷ 比例
                    rect.Top = rect.Bottom - (int)Math.Round(cw / ratio + chromeH);
                    break;
                case WMSZ_BOTTOM:
                    rect.Bottom = rect.Top + (int)Math.Round(cw / ratio + chromeH);
                    break;
                case WMSZ_TOPLEFT:     // 四角：宽保持拖拽值，高按比例推导，双锚移动
                    rect.Left = rect.Right - (int)Math.Round(cw + chromeW);
                    rect.Top = rect.Bottom - (int)Math.Round(cw / ratio + chromeH);
                    break;
                case WMSZ_TOPRIGHT:
                    rect.Right = rect.Left + (int)Math.Round(cw + chromeW);
                    rect.Top = rect.Bottom - (int)Math.Round(cw / ratio + chromeH);
                    break;
                case WMSZ_BOTTOMLEFT:
                    rect.Left = rect.Right - (int)Math.Round(cw + chromeW);
                    rect.Bottom = rect.Top + (int)Math.Round(cw / ratio + chromeH);
                    break;
                case WMSZ_BOTTOMRIGHT:
                    rect.Right = rect.Left + (int)Math.Round(cw + chromeW);
                    rect.Bottom = rect.Top + (int)Math.Round(cw / ratio + chromeH);
                    break;
            }

            // 修正后再次钳制最小尺寸（保住锚边）
            w = rect.Right - rect.Left;
            h = rect.Bottom - rect.Top;
            if (w < minW)
            {
                if (dir == WMSZ_LEFT || dir == WMSZ_TOPLEFT || dir == WMSZ_BOTTOMLEFT) rect.Left = rect.Right - minW;
                else rect.Right = rect.Left + minW;
            }
            if (h < minH)
            {
                if (dir == WMSZ_TOP || dir == WMSZ_TOPLEFT || dir == WMSZ_TOPRIGHT) rect.Top = rect.Bottom - minH;
                else rect.Bottom = rect.Top + minH;
            }

            Marshal.StructureToPtr(rect, lParam, false);
            handled = true;
        }
        return IntPtr.Zero;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct RECT { public int Left, Top, Right, Bottom; }

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);


    // ---------- 皮肤 ----------

    private void BuildSkinMenu()
    {
        SkinMenu.Items.Clear();
        foreach (var skin in _vm.AvailableSkins)
        {
            var item = new MenuItem { Header = skin.Name, IsCheckable = true, IsChecked = skin == _vm.CurrentSkin };
            item.Click += (_, _) => ApplySkin(skin);
            SkinMenu.Items.Add(item);
        }
    }

    private void ApplySkin(Skin skin)
    {
        _vm.ApplySkin(skin); // 不重启、不中断当前牌局
        foreach (var item in SkinMenu.Items.OfType<MenuItem>())
            item.IsChecked = item.Header as string == skin.Name;
    }

    private void OnSkinChanged()
    {
        ApplySkinVisuals(_vm.CurrentSkin);
        foreach (var tile in _tiles)
        {
            if (tile is null) continue;
            tile.Skin = _vm.CurrentSkin;
            tile.Width = tile.Height = _vm.CurrentSkin.TileSizePixels;
        }
        // 皮肤切换可能改变格子边长 → 同步显式网格尺寸，维持 1:1 正方形。
        BoardGrid.Width = BoardGrid.Columns * _vm.CurrentSkin.TileSizePixels;
        BoardGrid.Height = BoardGrid.Rows * _vm.CurrentSkin.TileSizePixels;
    }

    private void ApplySkinVisuals(Skin skin)
    {
        Background = new SolidColorBrush(skin.BackgroundColor);
        MainMenu.Background = new SolidColorBrush(skin.BackgroundColor);
        MainMenu.Foreground = new SolidColorBrush(skin.TextColor);
        StatusBar.Background = new SolidColorBrush(Blend(skin.BackgroundColor, Colors.Black, 0.35));
        TimeText.Foreground = MinesText.Foreground = new SolidColorBrush(skin.TextColor);
        TimeText.FontFamily = MinesText.FontFamily = new FontFamily(skin.FontFamily);
        ClockIcon.Source = skin.GetTile("icon_clock.png");
        MineIcon.Source = skin.GetTile("icon_mine_counter.png");
        RestartIcon.Source = skin.GetTile("icon_restart.png");
        MineProbeDot.Fill = new SolidColorBrush(skin.TextColor); // 层 1 探测点随皮肤文字色

        // 下拉菜单配色（MainWindow.xaml 模板内 DynamicResource 引用，此处替换即时生效）：
        // 弹出框底色 = 皮肤背景略深/略浅的纯色；文字 = 皮肤 textColor；
        // 悬停高亮 = 底色向白/黑再偏一档；边框 = 底色与文字混合。深色皮肤=深底亮字，
        // 浅色皮肤=浅底深字，均保持高对比。
        double lum = 0.299 * skin.BackgroundColor.R + 0.587 * skin.BackgroundColor.G
                   + 0.114 * skin.BackgroundColor.B;
        bool dark = lum < 128;
        var popupBg = Blend(skin.BackgroundColor, dark ? Colors.White : Colors.Black, dark ? 0.12 : 0.06);
        var hover = Blend(popupBg, dark ? Colors.White : Colors.Black, dark ? 0.22 : 0.10);
        var border = Blend(popupBg, skin.TextColor, dark ? 0.35 : 0.25);
        Resources["MenuPopupBgBrush"] = new SolidColorBrush(popupBg);
        Resources["MenuPopupFgBrush"] = new SolidColorBrush(skin.TextColor);
        Resources["MenuHoverBgBrush"] = new SolidColorBrush(hover);
        Resources["MenuBorderBrush"] = new SolidColorBrush(border);
    }

    private static Color Blend(Color a, Color b, double factor) => Color.FromRgb(
        (byte)Math.Round(a.R + (b.R - a.R) * factor),
        (byte)Math.Round(a.G + (b.G - a.G) * factor),
        (byte)Math.Round(a.B + (b.B - a.B) * factor));

    // ---------- 棋盘构建与刷新 ----------

    private void RebuildBoard()
    {
        BoardGrid.Children.Clear();
        var engine = _vm.Engine;
        int w = engine.Board.Width, h = engine.Board.Height;
        BoardGrid.Rows = h;
        BoardGrid.Columns = w;
        _tiles = new TileControl[w, h];
        double size = _vm.CurrentSkin.TileSizePixels;
        // 显式网格宽高 = 列数×格子边长、行数×格子边长：无论窗口怎么拉伸、难度怎么变，
        // 每格在屏幕上始终是严格的 1:1 正方形（Viewbox Stretch=Uniform 等比缩放整板，
        // 不依赖子控件 DesiredSize 汇总）。
        // UniformGrid 行优先排布：先从左到右填满一行（x），再换下一行。
        // 必须外层 y、内层 x，否则 30×16 等非方阵会按列优先添加导致棋盘撕裂、点击错位。
        for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++)
        {
            var tile = new TileControl
            {
                Cell = engine.Board[x, y],
                Skin = _vm.CurrentSkin,
                GameState = engine.State,
                Width = size,
                Height = size,
            };
            Wire(tile);
            _tiles[x, y] = tile;
            BoardGrid.Children.Add(tile);
        }
        BoardGrid.Width = w * size;
        BoardGrid.Height = h * size;
    }

    private void OnBoardChanged()
    {
        RebuildBoard();
        RefreshTiles();
        // 切换难度/自定义/新局 → 窗口自动适配棋盘，消除左右大片留白
        ResizeWindowToFitBoard();
    }

    private void OnGameChanged()
    {
        RefreshTiles();
        UpdateDifficultyChecks();
    }

    private void RefreshTiles()
    {
        var state = _vm.State;
        var skin = _vm.CurrentSkin;
        foreach (var tile in _tiles)
        {
            if (tile is null) continue;
            tile.GameState = state;
            if (tile.Skin != skin) tile.Skin = skin;
            tile.InvalidateVisual();
        }
        ClearInteraction();
        ApplyMineHints(); // 难度/新局重建后按 F9 状态重建透视标记（若仍按住）
    }

    private void UpdateDifficultyChecks()
    {
        var d = _vm.Difficulty;
        BeginnerItem.IsChecked = d == GameDifficulty.Beginner;
        IntermediateItem.IsChecked = d == GameDifficulty.Intermediate;
        AdvancedItem.IsChecked = d == GameDifficulty.Advanced;
    }

    // ---------- 鼠标交互 ----------

    private void Wire(TileControl tile)
    {
        tile.MouseEnter += (_, _) => OnEnter(tile);
        tile.MouseLeave += (_, _) => OnLeave(tile);
        tile.MouseLeftButtonDown += (_, e) => { e.Handled = true; OnLeftDown(tile); };
        tile.MouseLeftButtonUp += (_, e) => { e.Handled = true; OnLeftUp(tile); };
        tile.MouseRightButtonDown += (_, e) => { e.Handled = true; OnRightDown(tile); };
        tile.MouseRightButtonUp += (_, e) => { e.Handled = true; OnRightUp(tile); };
        tile.MouseDown += (_, e) => { if (e.ChangedButton == MouseButton.Middle) { e.Handled = true; OnMiddleDown(tile); } };
        tile.MouseUp += (_, e) => { if (e.ChangedButton == MouseButton.Middle) { e.Handled = true; OnMiddleUp(tile); } };
    }

    private void OnEnter(TileControl tile)
    {
        if (!CanInteract) return;
        if (_leftDownTile is not null && !tile.Cell!.IsRevealed && _chordTile is null)
        {
            // 按住左键拖入：按下预览跟随光标（经典行为）
            _leftDownTile!.IsPressed = false;
            _leftDownTile = tile;
            tile.IsPressed = true;
        }
        if (!tile.Cell!.IsRevealed)
            tile.IsHovered = true;
        UpdateProbeDot(tile); // 层 1：按悬停格是否真雷点亮/熄灭状态栏探测点
    }

    private void OnLeave(TileControl tile)
    {
        tile.IsHovered = false;
        tile.IsPressed = false; // 按住移出 → 取消按下预览，松开不触发翻开
        MineProbeDot.Opacity = 0; // 层 1：移出棋盘即熄灭
    }

    private void OnLeftDown(TileControl tile)
    {
        if (!CanInteract) return;
        _leftDownTile = tile;
        if (!tile.Cell!.IsRevealed)
            tile.IsPressed = true;
        if (_rightDownTile == tile)
            StartChord(tile);
    }

    private void OnLeftUp(TileControl tile)
    {
        if (!CanInteract) return;
        if (_chordTile is not null)
        {
            ChordExecute();
            return;
        }
        _leftDownTile = null;
        tile.IsPressed = false;
        _vm.Reveal(tile.Cell!.X, tile.Cell!.Y); // 松开才触发翻开
    }

    private void OnRightDown(TileControl tile)
    {
        if (!CanInteract) return;
        if (_leftDownTile == tile)
        {
            if (tile.Cell!.IsRevealed)
                StartChord(tile); // 左右同按数字格 → 和弦预览
            else
                _vm.ToggleMark(tile.Cell.X, tile.Cell.Y); // 未翻开格同按 → 仅标记
        }
        else
        {
            _vm.ToggleMark(tile.Cell!.X, tile.Cell!.Y); // 右键按下即循环标记
        }
        _rightDownTile = tile;
    }

    private void OnRightUp(TileControl tile)
    {
        if (_chordTile is not null)
        {
            ChordExecute(); // 松开任意一键触发和弦
            return;
        }
        _rightDownTile = null;
    }

    private void OnMiddleDown(TileControl tile)
    {
        if (!CanInteract) return;
        StartChord(tile);
    }

    private void OnMiddleUp(TileControl tile)
    {
        if (_chordTile is not null)
            ChordExecute();
    }

    private void StartChord(TileControl anchor)
    {
        _chordTile = anchor;
        if (!anchor.Cell!.IsRevealed)
            return; // 未翻开格无预览（和弦触发时由引擎判 Invalid）
        var board = _vm.Engine.Board;
        for (int dx = -1; dx <= 1; dx++)
        for (int dy = -1; dy <= 1; dy++)
        {
            int nx = anchor.Cell.X + dx, ny = anchor.Cell.Y + dy;
            if (!board.InBounds(nx, ny)) continue;
            var c = board[nx, ny];
            if (!c.IsRevealed && !c.IsFlagged)
                _tiles[nx, ny].IsChordPreview = true; // 3×3 未翻开且未插旗格高亮
        }
    }

    private void ChordExecute()
    {
        if (_chordTile is null)
            return;
        var anchor = _chordTile;
        foreach (var tile in _tiles)
            if (tile is not null)
                tile.IsChordPreview = false;
        _chordTile = null;
        _leftDownTile = null;
        _rightDownTile = null;
        if (CanInteract)
            _vm.Chord(anchor.Cell!.X, anchor.Cell!.Y); // Invalid → VM 播放 INVALIDMOVE.WMA
    }

    private void ClearInteraction()
    {
        foreach (var tile in _tiles)
        {
            if (tile is null) continue;
            tile.IsHovered = false;
            tile.IsPressed = false;
            tile.IsChordPreview = false;
        }
        _leftDownTile = null;
        _rightDownTile = null;
        _chordTile = null;
        MineProbeDot.Opacity = 0; // 新局/胜负切换后悬停状态失效 → 探测点熄灭
    }

    private void RestartButton_Click(object sender, RoutedEventArgs e) =>
        _vm.StartNewGame(_vm.Difficulty);

    // ---------- 隐蔽作弊（xyzzy 暗码）：键盘监听与两层提示 ----------

    /// <summary>键盘监听：X Y Z Z Y + Enter（不区分大小写）静默切换 _cheatEnabled 并清缓冲；
    /// Esc 一键静默关闭；F9 按住 → 层 2 透视。模态对话框打开时窗口被禁用，按键不达此处，
    /// 且 IsEnabled=false 时一律不处理。</summary>
    protected override void OnKeyDown(KeyEventArgs e)
    {
        base.OnKeyDown(e);
        if (!IsEnabled)
            return;

        if (e.Key == Key.Escape)
        {
            _cheatEnabled = false; // 随时一键静默关闭（不弹窗、不发声）
            _keyBuffer.Clear();
            _f9Held = false;
            ApplyMineHints();
            MineProbeDot.Opacity = 0;
            return;
        }

        if (e.Key == Key.F9)
        {
            _f9Held = _cheatEnabled; // 仅作弊开启时按住 F9 生效
            ApplyMineHints();
            return;
        }

        // 非字母/回车键也入缓冲（记 '\0'）：中途插入任意键即打断"连续依次"序列
        char c = e.Key switch
        {
            Key.Enter => '\r',
            >= Key.A and <= Key.Z => (char)('A' + (e.Key - Key.A)),
            _ => '\0',
        };
        _keyBuffer.Add(c);
        if (_keyBuffer.Count > 10)
            _keyBuffer.RemoveAt(0); // 仅保留最近 10 次按键

        if (TailMatches(CheatSequence))
        {
            _cheatEnabled = !_cheatEnabled; // 静默切换 开 ↔ 关
            _keyBuffer.Clear();
            if (!_cheatEnabled)
            {
                _f9Held = false;
                ApplyMineHints();
            }
            MineProbeDot.Opacity = 0;
        }
    }

    protected override void OnKeyUp(KeyEventArgs e)
    {
        base.OnKeyUp(e);
        if (e.Key == Key.F9)
        {
            _f9Held = false;
            ApplyMineHints(); // 松开 F9 → 立即撤掉全部透视点并重绘
        }
    }

    /// <summary>窗口失焦：立即撤掉 F9 透视并清空按键缓冲（保证"连续依次"语义）。</summary>
    protected override void OnDeactivated(EventArgs e)
    {
        base.OnDeactivated(e);
        _f9Held = false;
        _keyBuffer.Clear();
        ApplyMineHints();
    }

    private bool TailMatches(IReadOnlyList<char> sequence)
    {
        int n = _keyBuffer.Count;
        if (n < sequence.Count)
            return false;
        for (int i = 0; i < sequence.Count; i++)
            if (_keyBuffer[n - sequence.Count + i] != sequence[i])
                return false;
        return true;
    }

    /// <summary>层 2：F9 按住时给全部未翻开真雷 TileControl 打透视标记（仅进行中有效）。</summary>
    private void ApplyMineHints()
    {
        bool show = _cheatEnabled && _f9Held && _vm.State == GameState.Playing;
        foreach (var tile in _tiles)
            if (tile is not null)
                tile.ShowMineHint = show;
    }

    /// <summary>层 1：悬停未翻开真雷 → 状态栏左下角 3×3 微点 0.55；安全/已翻开/未布雷 → 0。</summary>
    private void UpdateProbeDot(TileControl tile)
    {
        bool show = _cheatEnabled && _vm.State == GameState.Playing
                    && !tile.Cell!.IsRevealed && tile.Cell.IsMine;
        MineProbeDot.Opacity = show ? 0.55 : 0;
    }

    // ---------- 弹窗与退出 ----------

    private void OpenCustomDialog()
    {
        var d = _vm.Difficulty;
        var dialog = new CustomGameDialog(
            d.IsCustom ? d.Width : GameDifficulty.MinWidth,
            d.IsCustom ? d.Height : GameDifficulty.MinHeight,
            d.IsCustom ? d.Mines : GameDifficulty.MinMines)
        { Owner = this };
        if (dialog.ShowDialog() == true && dialog.Result is { } custom)
            _vm.StartNewGame(custom);
    }

    private void OpenStatsDialog()
    {
        var dialog = new StatsDialog(_vm.Stats, _vm.CurrentSkin) { Owner = this };
        dialog.ShowDialog();
    }

    private void ShowResultDialog(GameResultInfo info)
    {
        var dialog = new GameResultDialog(info, _vm.CurrentSkin) { Owner = this };
        dialog.PlayAgainRequested += () => _vm.StartNewGame(info.Difficulty);
        dialog.ReplayRequested += () => _vm.ReplayGame();
        dialog.NewGameRequested += () => _vm.StartNewGame(info.Difficulty);
        dialog.ShowDialog();
    }

    /// <summary>退出确认：进行中的预设难度对局弹"本局将作为失败记入统计信息"（规格 §6）。</summary>
    protected override void OnClosing(System.ComponentModel.CancelEventArgs e)
    {
        if (!_vm.TryAbandonCurrentRound("退出"))
            e.Cancel = true;
        base.OnClosing(e);
    }
}
