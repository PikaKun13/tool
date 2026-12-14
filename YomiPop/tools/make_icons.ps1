# トレイ用のアイコン（assets\YomiPop.ico と、一時停止中の assets\YomiPop-paused.ico）と、
# 右クリックメニューの拡張機能用の PNG（integrations\chrome\icon*.png、integrations\vscode\icon.png）を作る。
# 藍色の角丸の四角に白い「ア」。16〜256 の 8 サイズを 1 つの .ico に入れる（YomiPop がその時の DPI に合う大きさを選ぶ）。
# 使い方：powershell -ExecutionPolicy Bypass -File tools\make_icons.ps1
# 出来上がった .ico は git に入れてあるので、ふだんは実行しなくてよい（絵を変えたときだけ）。

$ErrorActionPreference = 'Stop'
$assets = Join-Path (Split-Path -Parent $PSScriptRoot) 'assets'
New-Item -ItemType Directory -Force $assets | Out-Null

Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;

public static class YomiPopIcon
{
    static readonly Color Indigo = Color.FromArgb(0x1F, 0x4E, 0x8C);
    static readonly Color Paused = Color.FromArgb(0x8A, 0x8A, 0x8A);

    static Bitmap Render(int size, bool paused)
    {
        var bitmap = new Bitmap(size, size, PixelFormat.Format32bppArgb);
        using (var g = Graphics.FromImage(bitmap))
        {
            g.Clear(Color.Transparent);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;

            float s = size;
            float inset = size <= 24 ? 0.5f : s * 0.04f;
            using (var box = Rounded(new RectangleF(inset, inset, s - inset * 2, s - inset * 2), s * 0.22f))
            using (var brush = new SolidBrush(paused ? Paused : Indigo))
                g.FillPath(brush, box);

            // 文字は輪郭（パス）にしてから、実際の外形が中央に来るように置く（フォントの行送りの余白に左右されない）
            using (var family = PickFamily())
            using (var glyph = new GraphicsPath())
            {
                glyph.AddString("ア", family, (int)FontStyle.Bold, 100f, PointF.Empty, StringFormat.GenericTypographic);
                var bounds = glyph.GetBounds();
                float scale = s * 0.6f / Math.Max(bounds.Width, bounds.Height);
                using (var m = new Matrix())
                {
                    m.Translate(s / 2f, s / 2f);
                    m.Scale(scale, scale);
                    m.Translate(-(bounds.X + bounds.Width / 2f), -(bounds.Y + bounds.Height / 2f));
                    glyph.Transform(m);
                }
                g.FillPath(Brushes.White, glyph);
            }
        }
        return bitmap;
    }

    static FontFamily PickFamily()
    {
        foreach (var name in new[] { "Yu Gothic UI", "Yu Gothic", "Meiryo UI", "MS Gothic" })
        {
            try { return new FontFamily(name); }
            catch (ArgumentException) { }
        }
        return new FontFamily(System.Drawing.Text.GenericFontFamilies.SansSerif);
    }

    static GraphicsPath Rounded(RectangleF r, float radius)
    {
        float d = radius * 2;
        var path = new GraphicsPath();
        path.AddArc(r.Left, r.Top, d, d, 180, 90);
        path.AddArc(r.Right - d, r.Top, d, d, 270, 90);
        path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
        path.AddArc(r.Left, r.Bottom - d, d, d, 90, 90);
        path.CloseFigure();
        return path;
    }

    /// <summary>ICO 形式：256 は PNG、それより小さいものは 32bpp の DIB（アルファ付き）で格納する。</summary>
    public static void Save(string path, bool paused)
    {
        var images = new[] { 16, 20, 24, 32, 40, 48, 64, 256 }.Select(size => Render(size, paused)).ToList();
        try
        {
            var blobs = images.Select(image => image.Width >= 256 ? Png(image) : Dib(image)).ToList();
            using (var stream = File.Create(path))
            using (var writer = new BinaryWriter(stream))
            {
                writer.Write((short)0);
                writer.Write((short)1);
                writer.Write((short)images.Count);
                int offset = 6 + 16 * images.Count;
                for (int i = 0; i < images.Count; i++)
                {
                    writer.Write((byte)(images[i].Width >= 256 ? 0 : images[i].Width));
                    writer.Write((byte)(images[i].Height >= 256 ? 0 : images[i].Height));
                    writer.Write((byte)0);
                    writer.Write((byte)0);
                    writer.Write((short)1);
                    writer.Write((short)32);
                    writer.Write(blobs[i].Length);
                    writer.Write(offset);
                    offset += blobs[i].Length;
                }
                foreach (var blob in blobs)
                    writer.Write(blob);
            }
        }
        finally
        {
            images.ForEach(image => image.Dispose());
        }
    }

    /// <summary>右クリックメニューの拡張機能（Chrome・VS Code）用の PNG。</summary>
    public static void SavePng(string path, int size)
    {
        using (var image = Render(size, false))
            image.Save(path, ImageFormat.Png);
    }

    static byte[] Png(Bitmap image)
    {
        using (var stream = new MemoryStream())
        {
            image.Save(stream, ImageFormat.Png);
            return stream.ToArray();
        }
    }

    static byte[] Dib(Bitmap image)
    {
        int w = image.Width, h = image.Height;
        int maskStride = (w + 31) / 32 * 4;
        using (var stream = new MemoryStream())
        using (var writer = new BinaryWriter(stream))
        {
            // BITMAPINFOHEADER（高さは 2 倍で書く：色 + マスク）
            writer.Write(40);
            writer.Write(w);
            writer.Write(h * 2);
            writer.Write((short)1);
            writer.Write((short)32);
            writer.Write(0);
            writer.Write(w * h * 4 + maskStride * h);
            writer.Write(0);
            writer.Write(0);
            writer.Write(0);
            writer.Write(0);

            var data = image.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            var mask = new byte[maskStride * h];
            try
            {
                var row = new byte[w * 4];
                for (int y = h - 1; y >= 0; y--)          // DIB は下の行から
                {
                    System.Runtime.InteropServices.Marshal.Copy(data.Scan0 + y * data.Stride, row, 0, row.Length);
                    writer.Write(row);
                    for (int x = 0; x < w; x++)
                        if (row[x * 4 + 3] == 0)          // 完全に透明な画素はマスクでも透明に（アルファを見ない古い描画向け）
                            mask[(h - 1 - y) * maskStride + x / 8] |= (byte)(0x80 >> (x % 8));
                }
            }
            finally
            {
                image.UnlockBits(data);
            }
            writer.Write(mask);
            writer.Flush();
            return stream.ToArray();
        }
    }
}
'@

[YomiPopIcon]::Save((Join-Path $assets 'YomiPop.ico'), $false)
[YomiPopIcon]::Save((Join-Path $assets 'YomiPop-paused.ico'), $true)
Get-ChildItem $assets -Filter *.ico | ForEach-Object { '{0}  {1:N0} bytes' -f $_.Name, $_.Length }

$integrations = Join-Path (Split-Path -Parent $PSScriptRoot) 'integrations'
New-Item -ItemType Directory -Force (Join-Path $integrations 'chrome'), (Join-Path $integrations 'vscode') | Out-Null
foreach ($size in 16, 32, 48, 128) {
    [YomiPopIcon]::SavePng((Join-Path $integrations "chrome\icon$size.png"), $size)
}
[YomiPopIcon]::SavePng((Join-Path $integrations 'vscode\icon.png'), 128)
Get-ChildItem $integrations -Recurse -Filter *.png | ForEach-Object { '{0}  {1:N0} bytes' -f $_.FullName.Substring($integrations.Length + 1), $_.Length }
