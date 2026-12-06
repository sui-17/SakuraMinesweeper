using System.Windows;
using SakuraMinesweeper.Models;

namespace SakuraMinesweeper.Views;

/// <summary>
/// 自定义棋盘对话框（规格 §3.2）：宽 9–30、高 9–24、雷 10–668，
/// 上限 min(668, ⌊94%×(宽×高−9)⌋)；实时显示合法雷数范围；
/// 确定时校验并应用 <see cref="GameDifficulty.CreateCustom"/>（越界重置输入并重弹）。
/// </summary>
public partial class CustomGameDialog : Window
{
    public CustomGameDialog(int width, int height, int mines)
    {
        InitializeComponent();
        WidthBox.Text = width.ToString();
        HeightBox.Text = height.ToString();
        MinesBox.Text = mines.ToString();
        UpdateRange();
    }

    /// <summary>确定后返回的难度（钳制后的自定义配置）。</summary>
    public GameDifficulty? Result { get; private set; }

    private void UpdateRange()
    {
        int w = TryParse(WidthBox.Text, GameDifficulty.MinWidth, GameDifficulty.MaxWidth);
        int h = TryParse(HeightBox.Text, GameDifficulty.MinHeight, GameDifficulty.MaxHeight);
        RangeText.Text = $"合法雷数：{GameDifficulty.MinMines} ~ {GameDifficulty.MaxMinesFor(w, h)}";
    }

    private static int TryParse(string text, int min, int max) =>
        int.TryParse(text, out var v) ? Math.Clamp(v, min, max) : min;

    private void Input_TextChanged(object sender, System.Windows.Controls.TextChangedEventArgs e) => UpdateRange();

    private void Ok_Click(object sender, RoutedEventArgs e)
    {
        if (!int.TryParse(WidthBox.Text, out int w)
            || !int.TryParse(HeightBox.Text, out int h)
            || !int.TryParse(MinesBox.Text, out int m))
        {
            MessageBox.Show("请输入有效的整数。", "自定义游戏", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        int maxMines = GameDifficulty.MaxMinesFor(w, h);
        if (w < GameDifficulty.MinWidth || w > GameDifficulty.MaxWidth
            || h < GameDifficulty.MinHeight || h > GameDifficulty.MaxHeight
            || m < GameDifficulty.MinMines || m > maxMines)
        {
            // 规格 §3.2：越界 → 重置输入并重弹（不关闭对话框）
            WidthBox.Text = Math.Clamp(w, GameDifficulty.MinWidth, GameDifficulty.MaxWidth).ToString();
            HeightBox.Text = Math.Clamp(h, GameDifficulty.MinHeight, GameDifficulty.MaxHeight).ToString();
            MinesBox.Text = Math.Clamp(m, GameDifficulty.MinMines, maxMines).ToString();
            MessageBox.Show(
                $"雷数必须在 {GameDifficulty.MinMines} ~ {maxMines} 之间（基于当前宽高设置）。",
                "自定义游戏", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        Result = GameDifficulty.CreateCustom(w, h, m);
        DialogResult = true;
    }

    private void Cancel_Click(object sender, RoutedEventArgs e) => DialogResult = false;
}
