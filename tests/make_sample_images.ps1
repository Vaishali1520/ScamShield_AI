# Generates the Hindi and mixed Hindi-English sample screenshots used by the tests and the testing guide.
# Uses WPF (PresentationCore) so Devanagari text is shaped correctly by Windows.
# The Hindi text is written with \uXXXX escapes so this script stays plain ASCII on every Windows locale.
# Run from PowerShell:  powershell -ExecutionPolicy Bypass -File tests\make_sample_images.ps1
param([string]$OutDir = (Join-Path $PSScriptRoot "assets"))

Add-Type -AssemblyName PresentationCore, PresentationFramework, WindowsBase
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

function U([string]$s) { [regex]::Unescape($s) }

function New-TextImage {
    param([string]$Path, [object[]]$Lines, [int]$Width = 900, [int]$Height = 360)
    $visual = [System.Windows.Media.DrawingVisual]::new()
    $dc = $visual.RenderOpen()
    $bg = [System.Windows.Media.Brushes]::White
    $fg = [System.Windows.Media.SolidColorBrush]::new([System.Windows.Media.Color]::FromRgb(20, 20, 20))
    $dc.DrawRectangle($bg, $null, [System.Windows.Rect]::new(0, 0, $Width, $Height))
    $y = 30.0
    foreach ($line in $Lines) {
        $lang = if ($line.Lang) { $line.Lang } else { "hi-IN" }
        $font = if ($line.Font) { $line.Font } else { "Nirmala UI" }
        $size = if ($line.Size) { [double]$line.Size } else { 32.0 }
        $typeface = [System.Windows.Media.Typeface]::new($font)
        $culture = [System.Globalization.CultureInfo]::new($lang)
        $ft = [System.Windows.Media.FormattedText]::new($line.Text, $culture,
            [System.Windows.FlowDirection]::LeftToRight, $typeface, $size, $fg, 1.0)
        $dc.DrawText($ft, [System.Windows.Point]::new(30, $y))
        $y += $ft.Height + 16
    }
    $dc.Close()
    $bmp = [System.Windows.Media.Imaging.RenderTargetBitmap]::new(
        $Width, $Height, 96, 96, [System.Windows.Media.PixelFormats]::Pbgra32)
    $bmp.Render($visual)
    $enc = [System.Windows.Media.Imaging.PngBitmapEncoder]::new()
    $enc.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($bmp))
    $stream = [System.IO.File]::Create($Path)
    try { $enc.Save($stream) } finally { $stream.Close() }
    Write-Host "Wrote $Path"
}

# Pure Hindi screenshot (safe sample text: no real bank, link or phone number)
# "Aapka bank khaata aaj band ho jayega." / "Turant KYC update karein aur OTP saajha karein."
New-TextImage -Path (Join-Path $OutDir "screenshot_hi.png") -Width 950 -Height 330 -Lines @(
    @{ Text = (U '\u0906\u092a\u0915\u093e \u092c\u0948\u0902\u0915 \u0916\u093e\u0924\u093e \u0906\u091c \u092c\u0902\u0926 \u0939\u094b \u091c\u093e\u090f\u0917\u093e\u0964'); Size = 34 },
    @{ Text = (U '\u0924\u0941\u0930\u0902\u0924 \u0915\u0947\u0935\u093e\u0908\u0938\u0940 \u0905\u092a\u0921\u0947\u091f \u0915\u0930\u0947\u0902 \u0914\u0930 \u0913\u091f\u0940\u092a\u0940 \u0938\u093e\u091d\u093e \u0915\u0930\u0947\u0902\u0964'); Size = 34 }
)

# Mixed Hindi-English screenshot with a reserved example.com link on its own line
# "Aapka KYC update nahin hai, khaata jald band hoga." / "URGENT: Update KYC today at"
New-TextImage -Path (Join-Path $OutDir "screenshot_mixed.png") -Width 980 -Height 360 -Lines @(
    @{ Text = (U '\u0906\u092a\u0915\u093e KYC \u0905\u092a\u0921\u0947\u091f \u0928\u0939\u0940\u0902 \u0939\u0948, \u0916\u093e\u0924\u093e \u091c\u0932\u094d\u0926 \u092c\u0902\u0926 \u0939\u094b\u0917\u093e\u0964'); Size = 34 },
    @{ Text = "URGENT: Update KYC today at"; Size = 32 },
    @{ Text = "http://kyc-update.example.com/verify"; Font = "Segoe UI"; Lang = "en-US"; Size = 32 }
)
