namespace SakuraMinesweeper.Models;

/// <summary>
/// 一局游戏的难度配置。预设尺寸/雷数来自规格 §3.1（原版索引 0/1/2，默认中级）；
/// 自定义范围与雷数上限见 §3.2：宽 9–30、高 9–24、雷 10–668，
/// 上限 min(668, ⌊94%×(宽×高−9)⌋)；IsCustom 用于统计隔离（自定义局不计入统计，规格 §6）。
/// </summary>
public sealed record GameDifficulty(int Width, int Height, int Mines, bool IsCustom = false)
{
    public const int MinWidth = 9;
    public const int MaxWidth = 30;
    public const int MinHeight = 9;
    public const int MaxHeight = 24;
    public const int MinMines = 10;
    public const int MaxMines = 668;
    public const double MaxMinesPercent = 0.94;

    public static GameDifficulty Beginner { get; } = new(9, 9, 10);
    public static GameDifficulty Intermediate { get; } = new(16, 16, 40);
    public static GameDifficulty Advanced { get; } = new(30, 16, 99);

    /// <summary>默认难度 = 中级（规格 §3.1：[game+0x114] = 1）。</summary>
    public static GameDifficulty Default => Intermediate;

    /// <summary>指定宽高的雷数上限：min(668, ⌊94%×(宽×高−9)⌋)（规格 §3.2）。</summary>
    public static int MaxMinesFor(int width, int height) =>
        Math.Min(MaxMines, (int)Math.Floor(MaxMinesPercent * (width * height - 9)));

    /// <summary>自定义难度：宽/高/雷数按规格 §3.2 钳制，结果永不越界。</summary>
    public static GameDifficulty CreateCustom(int width, int height, int mines)
    {
        int w = Math.Clamp(width, MinWidth, MaxWidth);
        int h = Math.Clamp(height, MinHeight, MaxHeight);
        int m = Math.Clamp(mines, MinMines, MaxMinesFor(w, h));
        return new GameDifficulty(w, h, m, IsCustom: true);
    }

    /// <summary>预设难度（自定义局不计入统计，规格 §6 中 cmp esi, 4 分支）。</summary>
    public bool IsPreset => !IsCustom && (this == Beginner || this == Intermediate || this == Advanced);

    public string DisplayName => this switch
    {
        _ when this == Beginner => "初级",
        _ when this == Intermediate => "中级",
        _ when this == Advanced => "高级",
        _ => "自定义",
    };
}
