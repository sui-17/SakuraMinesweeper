using SakuraMinesweeper.Models;

namespace SakuraMinesweeper.Services;

/// <summary>当局状态（规格 §6：Ready 未开局 / Playing 已布雷 / Won 胜 / Lost 负）。</summary>
public enum GameState { Ready, Playing, Won, Lost }

/// <summary>操作结果；Invalid = 无效操作（UI 据此播 INVALIDMOVE.WMA，规格 §5）。</summary>
public enum ActionResult { Ok, Invalid, Won, Lost }

/// <summary>
/// 游戏核心引擎，严格按规格 docs/minesweeper_spec.md 实现：
/// §4 延迟布雷 + 首点 3×3 安全 + 种子/首点重玩、§6 翻开/BFS 洪泛/标记循环/胜负计时、
/// §5 和弦（旗数相符 + 旗全在真雷 → 开邻；旗有错 → 引爆判负）。
/// </summary>
public sealed class GameEngine
{
    private Board _board;
    private int _seed;
    private GameState _state = GameState.Ready;
    private int _revealedCount;
    private int _flagCount;
    private (int X, int Y)? _firstClick;
    private long _startTick;
    private double _elapsedAtEnd;

    public GameEngine(GameDifficulty difficulty, int? seed = null)
    {
        Difficulty = difficulty;
        _seed = seed ?? Random.Shared.Next();
        _board = new Board(difficulty);
    }

    public GameDifficulty Difficulty { get; }
    public Board Board => _board;
    public GameState State => _state;

    /// <summary>本局种子（布雷与后续随机性的来源，支持重玩同一局）。</summary>
    public int Seed => _seed;

    /// <summary>首点坐标（null = 尚未开局）。</summary>
    public (int X, int Y)? FirstClick => _firstClick;

    /// <summary>剩余雷数 = 总雷数 − 已插旗数（可负，规格 §6）。</summary>
    public int RemainingMines => Difficulty.Mines - _flagCount;

    /// <summary>已翻开格数（判胜依据：达 宽×高−雷数，规格 §6）。</summary>
    public int RevealedCount => _revealedCount;

    /// <summary>右键循环是否启用问号（规格 §6，对应经典版设置 QuestionMarkEnabled）。</summary>
    public bool QuestionMarksEnabled { get; set; } = true;

    /// <summary>当局用时（秒）：首点起、胜/负即停（规格 §6，round+0x20 浮点秒）。</summary>
    public double ElapsedSeconds => _state switch
    {
        GameState.Playing => (Environment.TickCount64 - _startTick) / 1000.0,
        GameState.Won or GameState.Lost => _elapsedAtEnd,
        _ => 0,
    };

    // ---------- 左键翻开 ----------

    /// <summary>左键翻开；首点触发延迟布雷（规格 §4）。</summary>
    public ActionResult Reveal(int x, int y)
    {
        if (!_board.InBounds(x, y) || _state is GameState.Won or GameState.Lost)
            return ActionResult.Invalid;

        var cell = _board[x, y];

        if (_state == GameState.Ready)
        {
            if (cell.IsFlagged)
                return ActionResult.Invalid; // 旗格不是有效首点（规格：状态 9/11）
            PlaceMines(x, y);
            _state = GameState.Playing;
            _firstClick = (x, y);
            _startTick = Environment.TickCount64; // 计时从首点开始
        }

        if (cell.IsFlagged || cell.IsRevealed)
            return ActionResult.Ok; // 被旗格跳过 / 已翻开无操作

        if (cell.IsMine)
        {
            cell.IsExploded = true; // 踩中的雷（爆炸格）
            cell.IsRevealed = true;
            _revealedCount++;
            Lose();
            return ActionResult.Lost;
        }

        RevealCell(cell);
        return CheckWin() ? ActionResult.Won : ActionResult.Ok;
    }

    // ---------- 和弦（左右键同按） ----------

    /// <summary>和弦规则（规格 §5）。</summary>
    public ActionResult Chord(int x, int y)
    {
        if (!_board.InBounds(x, y) || _state is GameState.Won or GameState.Lost)
            return ActionResult.Invalid;

        var cell = _board[x, y];

        // 前提 A：必须是已翻开的数字格（1–8；空格 0 与未翻开 9/旗 10/问号 11 不触发）
        if (!cell.IsRevealed || cell.RevealedNumber == 0)
            return ActionResult.Invalid;

        var neighbors = Neighbors(cell).ToList();
        int flags = neighbors.Count(n => n.IsFlagged);

        // 前提 B：周围旗数 != 数字 → 无效操作（UI 播 INVALIDMOVE.WMA）
        if (flags != cell.RevealedNumber)
            return ActionResult.Invalid;

        // 前提 C：旗子必须全部插在真雷上；有错旗 → 引爆 3×3 内未插旗的真雷判负
        if (neighbors.Any(n => n.IsFlagged && !n.IsMine))
        {
            var unflaggedMine = neighbors.FirstOrDefault(n => n.IsMine && !n.IsFlagged);
            if (unflaggedMine is null)
                throw new InvalidOperationException("Couldn't find unflagged mine tile on secondary reveal failure");
            unflaggedMine.IsExploded = true;
            unflaggedMine.IsRevealed = true;
            _revealedCount++;
            Lose();
            return ActionResult.Lost;
        }

        // 旗全在真雷上：翻开全部未翻开且未插旗的邻居（空格继续洪泛）
        foreach (var n in neighbors)
            if (!n.IsRevealed && !n.IsFlagged)
                RevealCell(n);

        return CheckWin() ? ActionResult.Won : ActionResult.Ok;
    }

    // ---------- 右键标记循环 ----------

    /// <summary>右键循环：未翻开 → 旗 → 问号（可配置）→ 未翻开（规格 §6）。</summary>
    public void ToggleMark(int x, int y)
    {
        if (!_board.InBounds(x, y) || _state is GameState.Won or GameState.Lost)
            return;
        var cell = _board[x, y];
        if (cell.IsRevealed)
            return; // 已翻开格不可标记

        if (!cell.IsFlagged && !cell.IsQuestionMarked)
        {
            cell.IsFlagged = true; // 未翻开 → 旗
            _flagCount++;
        }
        else if (cell.IsFlagged)
        {
            cell.IsFlagged = false; // 旗 → 问号（未启用问号则直接回未翻开）
            _flagCount--;
            if (QuestionMarksEnabled)
                cell.IsQuestionMarked = true;
        }
        else
        {
            cell.IsQuestionMarked = false; // 问号 → 未翻开
        }
    }

    // ---------- 重开 / 重玩 ----------

    /// <summary>重开新局（随机新种子，或指定种子）。</summary>
    public void Restart(int? seed = null)
    {
        _seed = seed ?? Random.Shared.Next();
        _board = new Board(Difficulty);
        _state = GameState.Ready;
        _revealedCount = 0;
        _flagCount = 0;
        _firstClick = null;
        _startTick = 0;
        _elapsedAtEnd = 0;
    }

    /// <summary>重玩同一局（规格 §4 F2）：保留种子与首点坐标；
    /// 同种子 + 同首点 → 布雷随机流一致 → 复用同一雷阵。</summary>
    public void Replay()
    {
        _board = new Board(Difficulty);
        _state = GameState.Ready;
        _revealedCount = 0;
        _flagCount = 0;
        _startTick = 0;
        _elapsedAtEnd = 0;
    }

    // ---------- 内部 ----------

    /// <summary>延迟布雷（规格 §4）：排除首点及其 3×3（|dx|≤1 且 |dy|≤1）共 9 格，
    /// 其余候选池 rand()%剩余数 抽选 + 尾部交换收缩，抽出 Mines 个位置。
    /// 布雷使用独立 Random(seed) 流，等价于规格中布雷后 srand(原种子) 还原主 RNG 状态。</summary>
    private void PlaceMines(int firstX, int firstY)
    {
        int w = _board.Width, h = _board.Height;
        var candidates = new List<(int X, int Y)>(w * h);
        for (int x = 0; x < w; x++)
        for (int y = 0; y < h; y++)
        {
            if (Math.Abs(x - firstX) <= 1 && Math.Abs(y - firstY) <= 1)
                continue; // 首点 3×3 安全区
            candidates.Add((x, y));
        }

        var mineRng = new Random(_seed);
        for (int i = 0; i < Difficulty.Mines; i++)
        {
            int idx = mineRng.Next(candidates.Count - i);
            var (mx, my) = candidates[idx];
            candidates[idx] = candidates[candidates.Count - 1 - i]; // 尾部交换收缩
            _board[mx, my].IsMine = true;
        }
    }

    /// <summary>翻开一格；空格用队列 BFS 洪泛展开（规格 §6，禁止递归防大棋盘栈溢出）。</summary>
    private void RevealCell(Cell cell)
    {
        var queue = new Queue<Cell>();
        cell.IsRevealed = true;
        cell.IsQuestionMarked = false;
        _revealedCount++;
        CountAdjacentMines(cell);
        queue.Enqueue(cell);

        while (queue.Count > 0)
        {
            var current = queue.Dequeue();
            if (current.AdjacentMines > 0)
                continue; // 数字格不再扩散
            foreach (var neighbor in Neighbors(current))
            {
                if (neighbor.IsRevealed || neighbor.IsFlagged)
                    continue; // 已翻开 / 被旗格跳过
                neighbor.IsRevealed = true;
                neighbor.IsQuestionMarked = false;
                _revealedCount++;
                CountAdjacentMines(neighbor);
                queue.Enqueue(neighbor);
            }
        }
    }

    private void CountAdjacentMines(Cell cell)
    {
        int count = 0;
        foreach (var n in Neighbors(cell))
            if (n.IsMine)
                count++;
        cell.AdjacentMines = count;
    }

    private IEnumerable<Cell> Neighbors(Cell cell)
    {
        for (int dy = -1; dy <= 1; dy++)
        for (int dx = -1; dx <= 1; dx++)
        {
            if (dx == 0 && dy == 0)
                continue;
            int nx = cell.X + dx, ny = cell.Y + dy;
            if (_board.InBounds(nx, ny))
                yield return _board[nx, ny];
        }
    }

    private bool CheckWin()
    {
        if (_revealedCount >= _board.Width * _board.Height - Difficulty.Mines)
        {
            _state = GameState.Won;
            _elapsedAtEnd = (Environment.TickCount64 - _startTick) / 1000.0;
            return true;
        }
        return false;
    }

    private void Lose()
    {
        _state = GameState.Lost;
        _elapsedAtEnd = (Environment.TickCount64 - _startTick) / 1000.0;
    }
}
