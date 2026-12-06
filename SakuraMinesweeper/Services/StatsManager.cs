using System.IO;
using System.Text.Json;
using SakuraMinesweeper.Models;

namespace SakuraMinesweeper.Services;

/// <summary>
/// 统计与用户设置持久化（规格 §6/§7）。
/// 统计按三预设难度（初级/中级/高级）分别记录；自定义局（IsCustom）不计入统计（规格 §6 cmp esi,4 分支）。
/// 文件：%LocalAppData%\SakuraMinesweeper\stats.json、settings.json；读写失败静默兜底，绝不崩溃。
/// </summary>
public sealed class StatsManager
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        WriteIndented = true,
    };

    private readonly Dictionary<GameDifficulty, GameStats> _stats = new()
    {
        [GameDifficulty.Beginner] = new GameStats(),
        [GameDifficulty.Intermediate] = new GameStats(),
        [GameDifficulty.Advanced] = new GameStats(),
    };

    public StatsManager()
    {
        MigrateLegacyData();
        Load();
        LoadSettings();
    }

    private static string BaseDirectory => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SakuraMinesweeper");

    /// <summary>旧版本（更名前）数据目录：首次启动时一次性迁移，保留用户统计与设置。</summary>
    private static string LegacyBaseDirectory => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Win7Minesweeper");

    private static string StatsPath => Path.Combine(BaseDirectory, "stats.json");
    private static string SettingsPath => Path.Combine(BaseDirectory, "settings.json");

    /// <summary>旧目录存在而新目录不存在时，把旧目录文件整体复制到新目录（旧目录保留，不删除）。</summary>
    private static void MigrateLegacyData()
    {
        try
        {
            if (!Directory.Exists(LegacyBaseDirectory) || Directory.Exists(BaseDirectory))
                return;
            Directory.CreateDirectory(BaseDirectory);
            foreach (var file in Directory.GetFiles(LegacyBaseDirectory))
                File.Copy(file, Path.Combine(BaseDirectory, Path.GetFileName(file)), overwrite: true);
        }
        catch
        {
            // 迁移失败静默：使用空数据，绝不崩溃。
        }
    }

    public IReadOnlyDictionary<GameDifficulty, GameStats> Stats => _stats;
    public AppSettings Settings { get; private set; } = new();

    public GameStats Get(GameDifficulty difficulty) =>
        _stats.TryGetValue(difficulty, out var stats) ? stats : _stats[difficulty] = new GameStats();

    /// <summary>记一局胜利。返回是否刷新最快时间（破纪录）。自定义难度忽略。</summary>
    public bool RecordWin(GameDifficulty difficulty, int seconds)
    {
        if (!difficulty.IsPreset)
            return false; // 自定义局不计入统计
        var s = Get(difficulty);
        s.GamesPlayed++;
        s.GamesWon++;
        bool newBest = s.LowestScore == 0 || seconds < s.LowestScore;
        if (newBest)
        {
            s.LowestScore = seconds;
            s.BestTimeDate = DateTime.Today;
        }
        if (s.HighestScore == 0 || seconds > s.HighestScore)
            s.HighestScore = seconds;
        s.AverageScore = ((s.AverageScore * (s.GamesWon - 1)) + seconds) / s.GamesWon;
        s.CurrentStreak = s.CurrentStreakIsWin ? s.CurrentStreak + 1 : 1;
        s.CurrentStreakIsWin = true;
        if (s.CurrentStreak > s.LongestWinStreak)
            s.LongestWinStreak = s.CurrentStreak;
        Save();
        return newBest;
    }

    /// <summary>记一局失败。自定义难度忽略。</summary>
    public void RecordLoss(GameDifficulty difficulty)
    {
        if (!difficulty.IsPreset)
            return;
        var s = Get(difficulty);
        s.GamesPlayed++;
        s.CurrentStreak = s.CurrentStreakIsWin ? 1 : s.CurrentStreak + 1;
        s.CurrentStreakIsWin = false;
        if (s.CurrentStreak > s.LongestLoseStreak)
            s.LongestLoseStreak = s.CurrentStreak;
        Save();
    }

    /// <summary>重置指定难度统计。</summary>
    public void Reset(GameDifficulty difficulty)
    {
        if (difficulty.IsPreset)
            _stats[difficulty] = new GameStats();
        Save();
    }

    /// <summary>重置全部统计。</summary>
    public void ResetAll()
    {
        _stats[GameDifficulty.Beginner] = new GameStats();
        _stats[GameDifficulty.Intermediate] = new GameStats();
        _stats[GameDifficulty.Advanced] = new GameStats();
        Save();
    }

    // ---------- 统计持久化 ----------

    private void Save()
    {
        try
        {
            Directory.CreateDirectory(BaseDirectory);
            File.WriteAllText(StatsPath, JsonSerializer.Serialize(new StatsFile
            {
                Beginner = _stats[GameDifficulty.Beginner],
                Intermediate = _stats[GameDifficulty.Intermediate],
                Advanced = _stats[GameDifficulty.Advanced],
            }, JsonOptions));
        }
        catch
        {
            // 读写失败静默兜底
        }
    }

    private void Load()
    {
        try
        {
            if (!File.Exists(StatsPath))
                return;
            var file = JsonSerializer.Deserialize<StatsFile>(File.ReadAllText(StatsPath), JsonOptions);
            if (file is null)
                return;
            _stats[GameDifficulty.Beginner] = file.Beginner ?? new GameStats();
            _stats[GameDifficulty.Intermediate] = file.Intermediate ?? new GameStats();
            _stats[GameDifficulty.Advanced] = file.Advanced ?? new GameStats();
        }
        catch
        {
            // 损坏文件：使用空统计
        }
    }

    // ---------- 设置持久化 ----------

    public void SaveSettings()
    {
        try
        {
            Directory.CreateDirectory(BaseDirectory);
            File.WriteAllText(SettingsPath, JsonSerializer.Serialize(Settings, JsonOptions));
        }
        catch
        {
            // 静默兜底
        }
    }

    private void LoadSettings()
    {
        try
        {
            if (!File.Exists(SettingsPath))
                return;
            Settings = JsonSerializer.Deserialize<AppSettings>(File.ReadAllText(SettingsPath), JsonOptions) ?? new AppSettings();
        }
        catch
        {
            // 损坏文件：使用默认设置
        }
    }
}

/// <summary>stats.json 的根结构。</summary>
internal sealed class StatsFile
{
    public GameStats? Beginner { get; set; }
    public GameStats? Intermediate { get; set; }
    public GameStats? Advanced { get; set; }
}

/// <summary>
/// 用户设置（settings.json）。自动记住：皮肤名、难度（含自定义宽高雷数）、静音、问号开关。
/// </summary>
public sealed class AppSettings
{
    public string SkinName { get; set; } = "";
    public int DifficultyIndex { get; set; } = 1; // 0 初级 / 1 中级 / 2 高级
    public bool IsCustom { get; set; }
    public int CustomWidth { get; set; } = 9;
    public int CustomHeight { get; set; } = 9;
    public int CustomMines { get; set; } = 10;
    public bool SoundEnabled { get; set; } = true;
    public bool QuestionMarksEnabled { get; set; } = true;

    public GameDifficulty ToDifficulty() =>
        IsCustom
            ? GameDifficulty.CreateCustom(CustomWidth, CustomHeight, CustomMines)
            : DifficultyIndex switch
            {
                0 => GameDifficulty.Beginner,
                2 => GameDifficulty.Advanced,
                _ => GameDifficulty.Intermediate,
            };
}
