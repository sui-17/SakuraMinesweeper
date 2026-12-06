using System.IO;
using System.Windows.Media;

namespace SakuraMinesweeper.Services;

/// <summary>音效种类（对应 Assets/Audio/ 下的 WMA，规格 §2）。</summary>
public enum SoundEffect
{
    GameStart,
    TileSingle,
    TileMultiple,
    Win,
    Lose,
    InvalidMove,
}

/// <summary>
/// 音效播放。必须使用 WPF <see cref="MediaPlayer"/>（支持 .wma/.wav，AGENTS.md 第 5 条；
/// 禁止只支持 WAV 的 <see cref="System.Media.SoundPlayer"/>）。
/// 每个音效一个常驻实例（字典持有引用防止 GC），支持快速连播与互相叠加；
/// 每次播放前重置 Position；文件缺失时静默跳过，不抛异常。
/// </summary>
public sealed class SoundManager
{
    private static readonly Dictionary<SoundEffect, string> FileNames = new()
    {
        [SoundEffect.GameStart] = "MINESWEEPER_GAMESTART.WMA",
        [SoundEffect.TileSingle] = "MINESWEEPER_TILESINGLE.WMA",
        [SoundEffect.TileMultiple] = "MINESWEEPER_TILEMULTIPLE.WMA",
        [SoundEffect.Win] = "MINESWEEPER_WIN.WMA",
        [SoundEffect.Lose] = "MINESWEEPER_LOSE.WMA",
        [SoundEffect.InvalidMove] = "INVALIDMOVE.WMA",
    };

    private readonly Dictionary<SoundEffect, MediaPlayer> _players = new();

    public SoundManager()
    {
        foreach (var (fx, file) in FileNames)
        {
            string path = Path.Combine(AppContext.BaseDirectory, "Assets", "Audio", file);
            if (!File.Exists(path))
                continue; // 缺文件不抛异常
            var player = new MediaPlayer();
            player.Open(new Uri(path, UriKind.Absolute));
            _players[fx] = player; // 常驻引用，防止 GC 回收
        }
    }

    /// <summary>静音开关（菜单"音效"联动）。</summary>
    public bool IsMuted { get; set; }

    public void Play(SoundEffect fx)
    {
        if (IsMuted)
            return;
        if (!_players.TryGetValue(fx, out var player))
            return;
        player.Position = TimeSpan.Zero; // 重置后播放，支持快速连播
        player.Play();
    }
}
