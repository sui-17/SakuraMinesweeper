namespace SakuraMinesweeper.Models;

/// <summary>
/// 单个格子。状态编码对应原版规格 §6：0–8 已翻开数字、9 未翻开、10 旗、11 问号、12 已翻开空白。
/// 本类仅承载数据，翻开/布雷等行为由 GameEngine（阶段 3）实现。
/// </summary>
public sealed class Cell
{
    public int X { get; init; }
    public int Y { get; init; }

    /// <summary>是否为雷（原版 mine 字节数组，规格 §6）。</summary>
    public bool IsMine { get; set; }

    /// <summary>是否已翻开。</summary>
    public bool IsRevealed { get; set; }

    /// <summary>是否插旗（状态 10）。</summary>
    public bool IsFlagged { get; set; }

    /// <summary>是否问号标记（状态 11）。</summary>
    public bool IsQuestionMarked { get; set; }

    /// <summary>周围 8 邻雷数（已翻开时 0–8）。</summary>
    public int AdjacentMines { get; set; }

    /// <summary>判负时踩中的雷（爆炸格，规格 §5 错误和弦引爆）。</summary>
    public bool IsExploded { get; set; }

    public Cell(int x, int y)
    {
        X = x;
        Y = y;
    }

    /// <summary>已翻开时显示的数字；空白格为 0。</summary>
    public int RevealedNumber => IsRevealed ? AdjacentMines : 0;
}
