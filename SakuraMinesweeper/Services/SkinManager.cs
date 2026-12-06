using System.Globalization;
using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace SakuraMinesweeper.Services;

/// <summary>
/// 皮肤贴图固定命名约定（21 张，约定优于配置，AGENTS.md 第 5 条）：
/// 4 张格子底图 + 8 张数字 + 5 张标记/雷 + 4 张状态栏图标。
/// </summary>
public static class SkinTiles
{
    public static readonly string[] FileNames =
    {
        "tile_covered.png",          // 未翻开
        "tile_hover.png",            // 未翻开（悬停高亮）
        "tile_pressed.png",          // 未翻开（按下）
        "tile_empty.png",            // 翻开空白
        "num_1.png", "num_2.png", "num_3.png", "num_4.png",
        "num_5.png", "num_6.png", "num_7.png", "num_8.png",
        "flag.png",                  // 旗
        "question.png",              // 问号
        "mine.png",                  // 普通雷
        "mine_exploded.png",         // 判负时踩中的雷（爆炸格）
        "mine_wrong.png",            // 判负后插错的旗
        "icon_clock.png",            // 状态栏：计时器
        "icon_mine_counter.png",     // 状态栏：剩余雷数
        "icon_trophy.png",           // 状态栏：最佳成绩
        "icon_restart.png",          // 状态栏：重开按钮
    };
}

/// <summary>一套已加载的皮肤。</summary>
public sealed class Skin
{
    public string Name { get; set; } = "未命名皮肤";
    public string SourceDirectory { get; set; } = "";
    public Color BackgroundColor { get; set; } = Colors.Silver;
    public Color TextColor { get; set; } = Colors.Black;
    public double TileCornerRadius { get; set; } = 2;
    public string FontFamily { get; set; } = "Segoe UI";
    public double FontSize { get; set; } = 14;
    public int TileSizePixels { get; set; } = 18;

    /// <summary>文件名 → 图像。缺图时为生成的纯色/文字兜底图，永不为 null。</summary>
    public IReadOnlyDictionary<string, ImageSource> Tiles { get; set; } =
        new Dictionary<string, ImageSource>(StringComparer.OrdinalIgnoreCase);

    /// <summary>原图缺失（或损坏）的文件名集合。</summary>
    public IReadOnlySet<string> MissingTiles { get; set; } =
        new HashSet<string>(StringComparer.OrdinalIgnoreCase);

    /// <summary>取格子贴图（缺图时为兜底图；文件名不在约定清单内返回 null）。</summary>
    public ImageSource? GetTile(string fileName) =>
        Tiles.TryGetValue(fileName, out var image) ? image : null;

    /// <summary>该贴图是否由真实 PNG 提供（非兜底）。</summary>
    public bool HasRealTile(string fileName) => !MissingTiles.Contains(fileName);
}

/// <summary>skin.json 的 JSON 结构（字段名大小写不敏感）。</summary>
internal sealed class SkinJson
{
    public string? Name { get; set; }
    public string? BackgroundColor { get; set; }
    public string? TextColor { get; set; }
    public double? TileCornerRadius { get; set; }
    public string? FontFamily { get; set; }
    public double? FontSize { get; set; }
    public int? TileSizePixels { get; set; }
}

/// <summary>
/// 皮肤加载器：扫描运行目录 Skins/ 下每个含 skin.json 的子目录，
/// 读取配置并加载 21 张固定命名 PNG；任何缺图/坏图/坏配置都走兜底，绝不抛异常。
/// 需在 STA/UI 线程调用（生成 WPF 位图）。
/// </summary>
public static class SkinManager
{
    private static readonly JsonSerializerOptions JsonOptions = new() { PropertyNameCaseInsensitive = true };

    /// <summary>皮肤根目录（随程序复制的输出目录）。</summary>
    public static string SkinsRoot => Path.Combine(AppContext.BaseDirectory, "Skins");

    /// <summary>发现并加载全部皮肤（无皮肤时返回空列表）。</summary>
    public static IReadOnlyList<Skin> Discover()
    {
        var result = new List<Skin>();
        try
        {
            if (!Directory.Exists(SkinsRoot))
                return result;

            foreach (var dir in Directory.EnumerateDirectories(SkinsRoot)
                         .OrderBy(d => d, StringComparer.OrdinalIgnoreCase))
            {
                var skin = TryLoadSkin(dir);
                if (skin != null)
                    result.Add(skin);
            }
        }
        catch (Exception)
        {
            // 目录不可读等情况：返回已收集部分，绝不抛异常。
        }
        return result;
    }

    /// <summary>按名称查找皮肤（忽略大小写），找不到返回 null。</summary>
    public static Skin? Find(string skinName)
    {
        var skins = Discover();
        return skins.FirstOrDefault(s => string.Equals(s.Name, skinName, StringComparison.OrdinalIgnoreCase));
    }

    /// <summary>默认皮肤 = ForestSpirit（约定目录名优先）；缺失时取扫描结果第一个；无皮肤时返回内置兜底皮肤。</summary>
    public static Skin DefaultSkin
    {
        get
        {
            var skins = Discover();
            if (skins.Count == 0)
                return CreateFallbackSkin();
            var forest = skins.FirstOrDefault(s =>
                string.Equals(Path.GetFileName(s.SourceDirectory), "ForestSpirit", StringComparison.OrdinalIgnoreCase)
                || string.Equals(s.Name, "ForestSpirit", StringComparison.OrdinalIgnoreCase));
            return forest ?? skins[0];
        }
    }

    private static Skin? TryLoadSkin(string directory)
    {
        string jsonPath = Path.Combine(directory, "skin.json");
        if (!File.Exists(jsonPath))
            return null; // 无 skin.json 的目录不算皮肤

        var json = new SkinJson();
        try
        {
            json = JsonSerializer.Deserialize<SkinJson>(File.ReadAllText(jsonPath), JsonOptions) ?? new SkinJson();
        }
        catch (Exception)
        {
            // 配置损坏：全部走默认值，不让程序崩溃。
        }

        var skin = new Skin
        {
            Name = string.IsNullOrWhiteSpace(json.Name) ? Path.GetFileName(directory) : json.Name,
            SourceDirectory = directory,
            BackgroundColor = ParseColor(json.BackgroundColor, Colors.Silver),
            TextColor = ParseColor(json.TextColor, Colors.Black),
            TileCornerRadius = json.TileCornerRadius is > 0 ? json.TileCornerRadius.Value : 2,
            FontFamily = string.IsNullOrWhiteSpace(json.FontFamily) ? "Segoe UI" : json.FontFamily,
            FontSize = json.FontSize is > 0 ? json.FontSize.Value : 14,
            TileSizePixels = json.TileSizePixels is >= 8 and <= 64 ? json.TileSizePixels.Value : 18,
        };

        var tiles = new Dictionary<string, ImageSource>(StringComparer.OrdinalIgnoreCase);
        var missing = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var fileName in SkinTiles.FileNames)
        {
            string path = Path.Combine(directory, fileName);
            try
            {
                if (File.Exists(path))
                {
                    var bitmap = new BitmapImage();
                    bitmap.BeginInit();
                    bitmap.CacheOption = BitmapCacheOption.OnLoad;
                    bitmap.UriSource = new Uri(path, UriKind.Absolute);
                    bitmap.EndInit();
                    bitmap.Freeze();
                    tiles[fileName] = bitmap;
                }
                else
                {
                    tiles[fileName] = CreateFallbackTile(skin, fileName);
                    missing.Add(fileName);
                }
            }
            catch (Exception)
            {
                // 坏图/权限错误：兜底。
                tiles[fileName] = CreateFallbackTile(skin, fileName);
                missing.Add(fileName);
            }
        }

        skin.Tiles = tiles;
        skin.MissingTiles = missing;
        return skin;
    }

    private static Color ParseColor(string? text, Color fallback)
    {
        if (string.IsNullOrWhiteSpace(text))
            return fallback;
        try
        {
            if (ColorConverter.ConvertFromString(text) is Color color)
                return color;
        }
        catch (Exception)
        {
            // 非法颜色字符串：用兜底色。
        }
        return fallback;
    }

    /// <summary>生成纯色 + 文字兜底贴图（缺图时的替代品）。</summary>
    private static ImageSource CreateFallbackTile(Skin skin, string fileName)
    {
        int size = skin.TileSizePixels;
        bool covered = fileName.StartsWith("tile_covered", StringComparison.Ordinal)
            || fileName.StartsWith("tile_hover", StringComparison.Ordinal)
            || fileName.StartsWith("tile_pressed", StringComparison.Ordinal);
        var fill = covered
            ? Blend(skin.BackgroundColor, Colors.Black, 0.25)
            : Blend(skin.BackgroundColor, Colors.White, 0.5);

        var visual = new DrawingVisual();
        using (var dc = visual.RenderOpen())
        {
            dc.DrawRectangle(new SolidColorBrush(fill), null, new Rect(0, 0, size, size));
            string label = TileLabel(fileName);
            if (label.Length > 0)
            {
                var text = new FormattedText(
                    label,
                    CultureInfo.CurrentUICulture,
                    FlowDirection.LeftToRight,
                    new Typeface(skin.FontFamily),
                    size * 0.6,
                    new SolidColorBrush(skin.TextColor),
                    VisualTreeHelper.GetDpi(visual).PixelsPerDip);
                text.TextAlignment = TextAlignment.Center;
                dc.DrawText(text, new Point(size / 2 - text.Width / 2, size / 2 - text.Height / 2));
            }
        }

        var bitmap = new RenderTargetBitmap(size, size, 96, 96, PixelFormats.Pbgra32);
        bitmap.Render(visual);
        bitmap.Freeze();
        return bitmap;
    }

    private static string TileLabel(string fileName)
    {
        string stem = Path.GetFileNameWithoutExtension(fileName);
        if (stem.StartsWith("num_", StringComparison.Ordinal)
            && stem.Length == 5 && stem[4] is >= '1' and <= '8')
            return stem[4].ToString();
        return stem switch
        {
            "flag" => "F",
            "question" => "?",
            "mine" => "M",
            "mine_exploded" => "X",
            "mine_wrong" => "!",
            "icon_clock" => "C",
            "icon_mine_counter" => "#",
            "icon_trophy" => "T",
            "icon_restart" => "R",
            _ => "",
        };
    }

    private static Color Blend(Color a, Color b, double factor) => Color.FromRgb(
        (byte)Math.Round(a.R + (b.R - a.R) * factor),
        (byte)Math.Round(a.G + (b.G - a.G) * factor),
        (byte)Math.Round(a.B + (b.B - a.B) * factor));

    private static Skin CreateFallbackSkin()
    {
        var skin = new Skin
        {
            Name = "默认皮肤",
            SourceDirectory = "",
            BackgroundColor = Colors.Silver,
            TextColor = Colors.Black,
            TileCornerRadius = 2,
            FontFamily = "Segoe UI",
            FontSize = 14,
            TileSizePixels = 18,
        };
        var tiles = new Dictionary<string, ImageSource>(StringComparer.OrdinalIgnoreCase);
        var missing = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var fileName in SkinTiles.FileNames)
        {
            tiles[fileName] = CreateFallbackTile(skin, fileName);
            missing.Add(fileName);
        }
        skin.Tiles = tiles;
        skin.MissingTiles = missing;
        return skin;
    }
}
