using System.Windows;
using System.Windows.Media;
using SakuraMinesweeper.Services;
using SakuraMinesweeper.ViewModels;

namespace SakuraMinesweeper.Views;

/// <summary>
/// 胜/负结算弹窗。胜利：用时 + 历史最快（破纪录高亮）+ 胜率，【再玩一局】【退出游戏】；
/// 失败：用时 + 历史最快，【重玩本局】（Replay 同雷阵）【新游戏】【退出游戏】。
/// 【退出游戏】直接退出整个程序；点击右上角 ×（或 Alt+F4）直接重开一局（同难度新盘）。
/// 配色跟随当前皮肤。
/// </summary>
public partial class GameResultDialog : Window
{
    public event Action? PlayAgainRequested;
    public event Action? ReplayRequested;
    public event Action? NewGameRequested;

    private bool _closeHandled; // 按钮主动关闭/退出，不再触发 × 的新开局

    public GameResultDialog(GameResultInfo info, Skin skin)
    {
        InitializeComponent();
        Background = new SolidColorBrush(skin.BackgroundColor);
        Foreground = new SolidColorBrush(skin.TextColor);

        TitleText.Text = info.IsWin ? "游戏胜利！" : "游戏失败";
        TimeValue.Text = $"{info.Seconds} 秒";
        BestValue.Text = info.Stats.LowestScore > 0
            ? $"{info.Stats.LowestScore} 秒（{info.Stats.BestTimeDate:yyyy-MM-dd}）"
            : "—";
        CloseButton.Content = "退出游戏";

        if (info.IsWin)
        {
            NewRecordText.Visibility = info.NewBestTime ? Visibility.Visible : Visibility.Collapsed;
            NewRecordText.Text = "★ 新纪录！";
            WinRateValue.Text = $"{info.Stats.WinPercentage}%（胜 {info.Stats.GamesWon} / 共 {info.Stats.GamesPlayed}）";
            PlayAgainButton.Visibility = Visibility.Visible;
        }
        else
        {
            WinRateLabel.Visibility = Visibility.Collapsed;
            WinRateValue.Visibility = Visibility.Collapsed;
            ReplayButton.Visibility = Visibility.Visible;
            NewGameButton.Visibility = Visibility.Visible;
        }

        PlayAgainButton.Click += (_, _) => { _closeHandled = true; PlayAgainRequested?.Invoke(); Close(); };
        ReplayButton.Click += (_, _) => { _closeHandled = true; ReplayRequested?.Invoke(); Close(); };
        NewGameButton.Click += (_, _) => { _closeHandled = true; NewGameRequested?.Invoke(); Close(); };
        CloseButton.Click += (_, _) =>
        {
            _closeHandled = true;
            Application.Current?.Shutdown(); // 退出游戏：直接关闭整个程序
        };
        Closing += (_, _) =>
        {
            // 右上角 × / Alt+F4：直接重开一局，按钮路径由 _closeHandled 排除
            if (!_closeHandled)
                NewGameRequested?.Invoke();
        };
    }
}
