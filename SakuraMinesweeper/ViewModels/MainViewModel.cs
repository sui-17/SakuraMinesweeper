using System.ComponentModel;
using System.Globalization;
using System.Runtime.CompilerServices;
using System.Windows;
using System.Windows.Input;
using SakuraMinesweeper.Models;
using SakuraMinesweeper.Services;

namespace SakuraMinesweeper.ViewModels;

/// <summary>胜负结算信息。</summary>
public sealed record GameResultInfo(bool IsWin, int Seconds, bool NewBestTime, GameDifficulty Difficulty, GameStats Stats);

/// <summary>
/// 主窗口视图模型：持有引擎/皮肤/音效/统计，暴露菜单命令与棋盘状态事件。
/// 负责胜负统计记录、进行中对局放弃提示、设置恢复与持久化。
/// 逐格渲染与鼠标交互由 MainWindow + TileControl 承担。
/// </summary>
public sealed class MainViewModel : INotifyPropertyChanged
{
    private readonly SoundManager _sound = new();
    private readonly StatsManager _stats = new();
    private GameEngine _engine;
    private Skin _currentSkin;
    private bool _isSoundEnabled;
    private bool _questionMarksEnabled;

    public MainViewModel()
    {
        AvailableSkins = SkinManager.Discover();
        _currentSkin = RestoreSkin();

        _isSoundEnabled = _stats.Settings.SoundEnabled;
        _sound.IsMuted = !_isSoundEnabled;
        _questionMarksEnabled = _stats.Settings.QuestionMarksEnabled;

        _engine = new GameEngine(_stats.Settings.ToDifficulty()) { QuestionMarksEnabled = _questionMarksEnabled };

        NewGameCommand = new RelayCommand(() => StartNewGame(GameDifficulty.Default));
        ReplayCommand = new RelayCommand(ReplayGame);
        DifficultyCommand = new RelayCommand<GameDifficulty>(StartNewGame);
        CustomCommand = new RelayCommand(() => CustomRequested?.Invoke());
        StatsCommand = new RelayCommand(() => StatsRequested?.Invoke());
        ExitCommand = new RelayCommand(() => Application.Current?.Shutdown());
    }

    // ---------- 状态 ----------

    public GameEngine Engine => _engine;
    public GameState State => _engine.State;
    public GameDifficulty Difficulty => _engine.Difficulty;
    public IReadOnlyList<Skin> AvailableSkins { get; }
    public StatsManager Stats => _stats;

    public Skin CurrentSkin
    {
        get => _currentSkin;
        set { _currentSkin = value; OnPropertyChanged(); }
    }

    /// <summary>音效开关（联动 SoundManager 静音，持久化）。</summary>
    public bool IsSoundEnabled
    {
        get => _isSoundEnabled;
        set
        {
            _isSoundEnabled = value;
            _sound.IsMuted = !value;
            _stats.Settings.SoundEnabled = value;
            _stats.SaveSettings();
            OnPropertyChanged();
        }
    }

    /// <summary>问号标记开关（联动引擎，持久化）。</summary>
    public bool QuestionMarksEnabled
    {
        get => _questionMarksEnabled;
        set
        {
            _questionMarksEnabled = value;
            _engine.QuestionMarksEnabled = value;
            _stats.Settings.QuestionMarksEnabled = value;
            _stats.SaveSettings();
            OnPropertyChanged();
        }
    }

    public string ElapsedSecondsText => ((int)_engine.ElapsedSeconds).ToString(CultureInfo.InvariantCulture);
    public string RemainingMinesText => _engine.RemainingMines.ToString(CultureInfo.InvariantCulture);

    // ---------- 命令 ----------

    public ICommand NewGameCommand { get; }
    public ICommand ReplayCommand { get; }
    public ICommand DifficultyCommand { get; }
    public ICommand CustomCommand { get; }
    public ICommand StatsCommand { get; }
    public ICommand ExitCommand { get; }

    // ---------- 操作 ----------

    /// <summary>开新局（默认难度或菜单指定难度/自定义）。进行中的预设难度对局先提示记失败。</summary>
    public void StartNewGame(GameDifficulty difficulty)
    {
        if (!TryAbandonCurrentRound("开始新游戏"))
            return;
        _engine = new GameEngine(difficulty) { QuestionMarksEnabled = _questionMarksEnabled };
        SaveDifficultySettings(difficulty);
        _sound.Play(SoundEffect.GameStart);
        OnPropertyChanged(nameof(Difficulty));
        OnPropertyChanged(nameof(State));
        OnPropertyChanged(nameof(RemainingMinesText));
        BoardChanged?.Invoke();
        GameChanged?.Invoke();
    }

    /// <summary>重玩本局（保留种子与首点，同雷阵）。</summary>
    public void ReplayGame()
    {
        if (!TryAbandonCurrentRound("重玩本局"))
            return;
        _engine.Replay();
        _sound.Play(SoundEffect.GameStart);
        OnPropertyChanged(nameof(State));
        OnPropertyChanged(nameof(RemainingMinesText));
        BoardChanged?.Invoke();
        GameChanged?.Invoke();
    }

    /// <summary>
    /// 中止当前进行中的对局：仅对 非自定义 且 已开始（Playing）的对局弹窗提示
    /// "本局将作为失败记入统计信息"（规格 §6），确认后记一局失败。返回是否允许继续操作。
    /// </summary>
    public bool TryAbandonCurrentRound(string action)
    {
        if (_engine.State != GameState.Playing || !_engine.Difficulty.IsPreset)
            return true;
        var r = MessageBox.Show(
            $"本局将作为失败记入统计信息。确定要{action}吗？",
            "樱花扫雷", MessageBoxButton.YesNo, MessageBoxImage.Warning);
        if (r != MessageBoxResult.Yes)
            return false;
        _stats.RecordLoss(_engine.Difficulty);
        return true;
    }

    /// <summary>热切换皮肤：不重启、不中断当前牌局；持久化皮肤名。</summary>
    public void ApplySkin(Skin skin)
    {
        CurrentSkin = skin;
        _stats.Settings.SkinName = skin.Name;
        _stats.SaveSettings();
        SkinChanged?.Invoke();
    }

    public ActionResult Reveal(int x, int y)
    {
        int before = _engine.RevealedCount;
        var result = _engine.Reveal(x, y);
        PlaySoundForResult(result, before, _engine.RevealedCount);
        NotifyState();
        GameChanged?.Invoke();
        if (result is ActionResult.Won or ActionResult.Lost)
            RaiseResult(result);
        return result;
    }

    public ActionResult Chord(int x, int y)
    {
        int before = _engine.RevealedCount;
        var result = _engine.Chord(x, y);
        PlaySoundForResult(result, before, _engine.RevealedCount);
        NotifyState();
        GameChanged?.Invoke();
        if (result is ActionResult.Won or ActionResult.Lost)
            RaiseResult(result);
        return result;
    }

    public void ToggleMark(int x, int y)
    {
        _engine.ToggleMark(x, y);
        OnPropertyChanged(nameof(RemainingMinesText));
        GameChanged?.Invoke();
    }

    /// <summary>DispatcherTimer 定时回调：刷新计时显示。</summary>
    public void TickTimer() => OnPropertyChanged(nameof(ElapsedSecondsText));

    public event Action? BoardChanged;   // 新局/重玩：棋盘结构变化，需重建格子
    public event Action? GameChanged;    // 任意状态变化：重绘格子
    public event Action? SkinChanged;    // 皮肤切换
    public event Action? CustomRequested; // 打开自定义棋盘弹窗
    public event Action? StatsRequested;  // 打开统计弹窗
    public event Action<GameResultInfo>? ResultRequested; // 胜/负结算

    // ---------- 内部 ----------

    private Skin RestoreSkin()
    {
        var name = _stats.Settings.SkinName;
        var skin = AvailableSkins.FirstOrDefault(s => string.Equals(s.Name, name, StringComparison.OrdinalIgnoreCase));
        if (skin != null)
            return skin;
        // 已保存皮肤名不存在（旧版本删除的皮肤等）：回退默认皮肤并更新保存，绝不兜底白块/报错。
        var fallback = SkinManager.DefaultSkin;
        _stats.Settings.SkinName = fallback.Name;
        _stats.SaveSettings();
        return fallback;
    }

    private void SaveDifficultySettings(GameDifficulty difficulty)
    {
        var s = _stats.Settings;
        s.IsCustom = difficulty.IsCustom;
        if (difficulty.IsCustom)
        {
            s.CustomWidth = difficulty.Width;
            s.CustomHeight = difficulty.Height;
            s.CustomMines = difficulty.Mines;
        }
        else
        {
            s.DifficultyIndex = difficulty == GameDifficulty.Beginner ? 0
                : difficulty == GameDifficulty.Advanced ? 2 : 1;
        }
        _stats.SaveSettings();
    }

    private void NotifyState()
    {
        OnPropertyChanged(nameof(State));
        OnPropertyChanged(nameof(RemainingMinesText));
    }

    private void PlaySoundForResult(ActionResult result, int before, int after)
    {
        switch (result)
        {
            case ActionResult.Won: _sound.Play(SoundEffect.Win); break;
            case ActionResult.Lost: _sound.Play(SoundEffect.Lose); break;
            case ActionResult.Invalid: _sound.Play(SoundEffect.InvalidMove); break;
            case ActionResult.Ok:
                if (after > before)
                    _sound.Play(after - before > 1 ? SoundEffect.TileMultiple : SoundEffect.TileSingle);
                break;
        }
    }

    /// <summary>终局统计记录并通知视图弹结算窗（规格 §6）。</summary>
    private void RaiseResult(ActionResult result)
    {
        int seconds = (int)Math.Floor(_engine.ElapsedSeconds);
        bool newBest = result == ActionResult.Won && _stats.RecordWin(_engine.Difficulty, seconds);
        if (result == ActionResult.Lost)
            _stats.RecordLoss(_engine.Difficulty);
        ResultRequested?.Invoke(new GameResultInfo(
            result == ActionResult.Won, seconds, newBest, _engine.Difficulty, _stats.Get(_engine.Difficulty)));
    }

    public event PropertyChangedEventHandler? PropertyChanged;

    private void OnPropertyChanged([CallerMemberName] string? name = null) =>
        PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
}

/// <summary>简单无参命令。</summary>
public sealed class RelayCommand : ICommand
{
    private readonly Action _execute;

    public RelayCommand(Action execute) => _execute = execute;

    // 命令始终可执行，CanExecute 恒为 true，事件无需通知
    public event EventHandler? CanExecuteChanged { add { } remove { } }
    public bool CanExecute(object? parameter) => true;
    public void Execute(object? parameter) => _execute();
}

/// <summary>简单带参命令。</summary>
public sealed class RelayCommand<T> : ICommand
{
    private readonly Action<T> _execute;

    public RelayCommand(Action<T> execute) => _execute = execute;

    // 命令始终可执行，CanExecute 恒为 true，事件无需通知
    public event EventHandler? CanExecuteChanged { add { } remove { } }
    public bool CanExecute(object? parameter) => true;
    public void Execute(object? parameter) => _execute(parameter is T t ? t : default!);
}
