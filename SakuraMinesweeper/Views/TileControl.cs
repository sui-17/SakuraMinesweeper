using System.Globalization;
using System.Windows;
using System.Windows.Media;
using SakuraMinesweeper.Models;
using SakuraMinesweeper.Services;

namespace SakuraMinesweeper.Views;

/// <summary>
/// 单个格子的渲染控件：OnRender 按 格子状态 + 皮肤 + 交互标志 直接绘制
/// （底图 → 旗/问号/雷叠加图 → 数字文字），720 个实例（30×24）仍可流畅渲染。
/// 叠加规则：
///   未翻开：tile_covered（悬停 tile_hover / 按下或和弦预览 tile_pressed）+ flag/question 叠加；
///   已翻开：tile_empty + num_1~8（皮肤缺数字图 → 皮肤字体 + 经典配色文字兜底）；
///   判负：引爆格 mine_exploded、未旗真雷 mine、错旗 mine_wrong；判胜：未旗真雷自动补旗显示。
/// </summary>
public sealed class TileControl : FrameworkElement
{
    private Skin? _skin;
    private Cell? _cell;
    private GameState _gameState;
    private bool _isHovered;
    private bool _isPressed;
    private bool _isChordPreview;
    private bool _showMineHint;
    private SolidColorBrush? _hintBrush;   // 层 2 透视点画刷（皮肤文字色 ≈0.55 半透明，懒建缓存）
    private Color _hintBrushColor;

    public Skin? Skin
    {
        get => _skin;
        set
        {
            _skin = value;
            if (value is not null && (_hintBrush is null || value.TextColor != _hintBrushColor))
            {
                var c = value.TextColor;
                _hintBrush = new SolidColorBrush(Color.FromArgb(140, c.R, c.G, c.B)); // ≈0.55
                _hintBrushColor = c;
            }
            InvalidateVisual();
        }
    }

    public Cell? Cell
    {
        get => _cell;
        set { _cell = value; InvalidateVisual(); }
    }

    public GameState GameState
    {
        get => _gameState;
        set { _gameState = value; InvalidateVisual(); }
    }

    public bool IsHovered
    {
        get => _isHovered;
        set { _isHovered = value; InvalidateVisual(); }
    }

    public bool IsPressed
    {
        get => _isPressed;
        set { _isPressed = value; InvalidateVisual(); }
    }

    public bool IsChordPreview
    {
        get => _isChordPreview;
        set { _isChordPreview = value; InvalidateVisual(); }
    }

    /// <summary>隐蔽透视标记（xyzzy 暗码层 2）：true 时未翻开真雷右下角画 3×3 半透明微点。
    /// 由 MainWindow 在 F9 按下/松开/失焦时统一置位，仅进行中状态参与绘制。</summary>
    public bool ShowMineHint
    {
        get => _showMineHint;
        set { _showMineHint = value; InvalidateVisual(); }
    }

    /// <summary>经典数字配色（1蓝/2绿/3红/4深蓝/5棕红/6青/7黑/8灰）。</summary>
    private static readonly Color[] NumberColors =
    {
        Color.FromRgb(0, 0, 255), Color.FromRgb(0, 128, 0), Color.FromRgb(255, 0, 0),
        Color.FromRgb(0, 0, 128), Color.FromRgb(128, 0, 0), Color.FromRgb(0, 128, 128),
        Color.FromRgb(0, 0, 0), Color.FromRgb(128, 128, 128),
    };

    protected override void OnRender(DrawingContext dc)
    {
        if (_skin is not { } skin || _cell is not { } cell)
            return;
        double w = ActualWidth, h = ActualHeight;
        if (w <= 0 || h <= 0)
            return;

        string baseName;
        string? overlay = null;

        if (!cell.IsRevealed)
        {
            if (_gameState == GameState.Won && cell.IsMine && !cell.IsFlagged)
            {
                baseName = "tile_covered.png";
                overlay = "flag.png"; // 胜局：未旗真雷自动补旗显示
            }
            else if (_gameState == GameState.Lost && cell.IsMine && !cell.IsFlagged)
            {
                baseName = "tile_covered.png";
                overlay = "mine.png"; // 判负：未旗真雷
            }
            else if (_gameState == GameState.Lost && cell.IsFlagged && !cell.IsMine)
            {
                baseName = "tile_covered.png";
                overlay = "mine_wrong.png"; // 判负：错旗
            }
            else
            {
                baseName = _isChordPreview || _isPressed ? "tile_pressed.png"
                    : _isHovered ? "tile_hover.png"
                    : "tile_covered.png";
                if (cell.IsFlagged) overlay = "flag.png";
                else if (cell.IsQuestionMarked) overlay = "question.png";
            }
        }
        else
        {
            baseName = "tile_empty.png";
            if (_gameState == GameState.Lost && cell.IsExploded)
                overlay = "mine_exploded.png";
        }

        var rect = new Rect(0, 0, w, h);
        var baseImage = skin.GetTile(baseName);
        if (baseImage is not null)
            dc.DrawImage(baseImage, rect);
        if (overlay is not null && skin.GetTile(overlay) is { } ov)
            dc.DrawImage(ov, rect);

        if (cell.IsRevealed && !cell.IsMine)
        {
            int num = cell.RevealedNumber;
            if (num is >= 1 and <= 8)
            {
                string numName = $"num_{num}.png";
                if (skin.HasRealTile(numName))
                {
                    if (skin.GetTile(numName) is { } numImage)
                        dc.DrawImage(numImage, rect);
                }
                else
                {
                    DrawNumber(dc, skin, num, w, h); // 缺数字图：皮肤字体 + 经典配色文字
                }
            }
        }

        // 隐蔽透视点：F9 按住 + 作弊开启 + 进行中，未翻开真雷右下角 3×3 半透明微点（1px 内缩不贴边）
        if (_showMineHint && _gameState == GameState.Playing && !cell.IsRevealed && cell.IsMine)
            dc.DrawRectangle(_hintBrush, null, new Rect(w - 4, h - 4, 3, 3));
    }

    private static void DrawNumber(DrawingContext dc, Skin skin, int num, double w, double h)
    {
        var text = new FormattedText(
            num.ToString(CultureInfo.CurrentUICulture),
            CultureInfo.CurrentUICulture,
            FlowDirection.LeftToRight,
            new Typeface(new FontFamily(skin.FontFamily), FontStyles.Normal, FontWeights.Bold, FontStretches.Normal),
            h * 0.62,
            new SolidColorBrush(NumberColors[num - 1]),
            VisualTreeHelper.GetDpi(new DrawingVisual()).PixelsPerDip);
        dc.DrawText(text, new Point((w - text.Width) / 2, (h - text.Height) / 2));
    }
}
