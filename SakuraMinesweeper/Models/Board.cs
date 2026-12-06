namespace SakuraMinesweeper.Models;

/// <summary>
/// 棋盘：尺寸、雷数与格子数组。布雷、首点 3×3 安全区等逻辑由 GameEngine（阶段 3，规格 §4）实现。
/// </summary>
public sealed class Board
{
    public int Width { get; }
    public int Height { get; }
    public int Mines { get; }
    public Cell[,] Cells { get; }

    public Board(GameDifficulty difficulty)
    {
        Width = difficulty.Width;
        Height = difficulty.Height;
        Mines = difficulty.Mines;
        Cells = new Cell[Width, Height];
        for (int x = 0; x < Width; x++)
        for (int y = 0; y < Height; y++)
            Cells[x, y] = new Cell(x, y);
    }

    public Cell this[int x, int y] => Cells[x, y];

    /// <summary>坐标是否在棋盘内。</summary>
    public bool InBounds(int x, int y) => x >= 0 && x < Width && y >= 0 && y < Height;
}
