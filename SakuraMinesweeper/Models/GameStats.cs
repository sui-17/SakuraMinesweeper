using System.Text.Json.Serialization;

namespace SakuraMinesweeper.Models;

/// <summary>
/// 单难度统计。字段与规格 §7 的 GameStat 结构一一对应；
/// 持久化为 %LocalAppData%\SakuraMinesweeper\stats.json（由 StatsManager 读写）。
/// </summary>
public sealed class GameStats
{
    public int GamesWon { get; set; }
    public int GamesPlayed { get; set; }

    /// <summary>最慢时间（整数秒，原版 HighestScore 取 max）。</summary>
    public int HighestScore { get; set; }

    /// <summary>最快时间（整数秒，原版 LowestScore 取 min，Math.Floor 取整）。</summary>
    public int LowestScore { get; set; }

    /// <summary>平均时间（秒，滚动平均 (n−1)·avg+t)/n，规格 §7）。</summary>
    public double AverageScore { get; set; }

    public int LongestWinStreak { get; set; }
    public int LongestLoseStreak { get; set; }
    public int CurrentStreak { get; set; }
    public bool CurrentStreakIsWin { get; set; }

    /// <summary>最快时间达成日期。</summary>
    public DateTime? BestTimeDate { get; set; }

    [JsonIgnore]
    public int WinPercentage => GamesPlayed == 0 ? 0 : (int)Math.Round(100.0 * GamesWon / GamesPlayed);
}
