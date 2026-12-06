using System.Windows;
using System.Windows.Controls;
using SakuraMinesweeper.Models;
using SakuraMinesweeper.Services;

namespace SakuraMinesweeper.Views;

/// <summary>
/// 统计信息对话框（规格 §7 字段）：三预设难度切换显示，
/// 提供"重置统计"（当前难度，需二次确认）。
/// "最快时间"行显示当前皮肤 icon_trophy.png 奖杯图标。
/// </summary>
public partial class StatsDialog : Window
{
    private readonly StatsManager _stats;

    public StatsDialog(StatsManager stats, Skin skin)
    {
        InitializeComponent();
        _stats = stats;
        BestIcon.Source = skin.GetTile("icon_trophy.png"); // 缺图时为 null，图标不显示
        Refresh();
    }

    private GameStats Current => _stats.Get(PresetFor(Tabs.SelectedIndex));

    private static GameDifficulty PresetFor(int index) => index switch
    {
        0 => GameDifficulty.Beginner,
        1 => GameDifficulty.Intermediate,
        _ => GameDifficulty.Advanced,
    };

    private void Refresh()
    {
        var s = Current;
        PlayedValue.Text = s.GamesPlayed.ToString();
        WonValue.Text = s.GamesWon.ToString();
        WinRateValue.Text = s.GamesPlayed == 0 ? "N/A" : $"{s.WinPercentage}%";
        BestValue.Text = s.GamesPlayed == 0 || s.LowestScore == 0 ? "N/A" : $"{s.LowestScore} 秒";
        BestDateValue.Text = s.BestTimeDate?.ToString("yyyy-MM-dd") ?? "—";
        LongestWinValue.Text = s.LongestWinStreak.ToString();
        LongestLoseValue.Text = s.LongestLoseStreak.ToString();
        CurrentValue.Text = s.CurrentStreak == 0
            ? "—"
            : s.CurrentStreakIsWin ? $"连胜 {s.CurrentStreak} 局" : $"连败 {s.CurrentStreak} 局";
    }

    private void Tabs_SelectionChanged(object sender, SelectionChangedEventArgs e) => Refresh();

    private void ResetButton_Click(object sender, RoutedEventArgs e)
    {
        if (MessageBox.Show("确定要重置当前难度的统计信息吗？", "统计信息",
                MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes)
            return;
        if (MessageBox.Show("重置后将清空该难度的全部记录，且无法恢复。再次确认？", "统计信息",
                MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes)
            return;
        _stats.Reset(PresetFor(Tabs.SelectedIndex));
        Refresh();
    }

    private void CloseButton_Click(object sender, RoutedEventArgs e) => Close();
}
