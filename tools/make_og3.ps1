Add-Type -AssemblyName System.Drawing
$sp = Split-Path -Parent $MyInvocation.MyCommand.Path
$W = 1200; $H = 630
$bmp = New-Object System.Drawing.Bitmap $W, $H
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = 'AntiAlias'
$g.TextRenderingHint = 'AntiAliasGridFit'
$g.InterpolationMode = 'HighQualityBicubic'
$g.PixelOffsetMode = 'HighQuality'
function C($hex, $a = 255) { $c = [System.Drawing.ColorTranslator]::FromHtml($hex); [System.Drawing.Color]::FromArgb($a, $c.R, $c.G, $c.B) }

# ---------- 배경 ----------
$rect = New-Object System.Drawing.Rectangle 0, 0, $W, $H
$bg = New-Object System.Drawing.Drawing2D.LinearGradientBrush $rect, (C '#0a1222'), (C '#173f93'), 35.0
$g.FillRectangle($bg, $rect)
function Glow($cx, $cy, $r, $hex, $alpha) {
    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $path.AddEllipse($cx - $r, $cy - $r, $r * 2, $r * 2)
    $pgb = New-Object System.Drawing.Drawing2D.PathGradientBrush $path
    $pgb.CenterColor = C $hex $alpha
    $pgb.SurroundColors = @((C $hex 0))
    $g.FillPath($pgb, $path)
}
Glow 930 320 440 '#3b7cff' 105
Glow 1120 90 300 '#f95cb0' 80
Glow 760 560 260 '#22b8ff' 55

# ---------- 폰 목업 ----------
function RoundRect($x, $y, $w, $h, $r) {
    $p = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = $r * 2
    $p.AddArc($x, $y, $d, $d, 180, 90)
    $p.AddArc($x + $w - $d, $y, $d, $d, 270, 90)
    $p.AddArc($x + $w - $d, $y + $h - $d, $d, $d, 0, 90)
    $p.AddArc($x, $y + $h - $d, $d, $d, 90, 90)
    $p.CloseFigure()
    return $p
}
function Phone($imgPath, $cx, $cy, $w, $angle, $dim) {
    $h = $w * 844 / 390
    $img = [System.Drawing.Image]::FromFile($imgPath)
    $bz = [Math]::Max(5, $w * 0.028)        # 베젤 두께
    $state = $g.Save()
    $g.TranslateTransform($cx, $cy)
    $g.RotateTransform($angle)
    # 그림자
    for ($i = 1; $i -le 9; $i++) {
        $sp2 = RoundRect (-$w / 2 - $bz - $i * 2) (-$h / 2 - $bz + 6 + $i * 3) ($w + 2 * $bz + $i * 4) ($h + 2 * $bz + $i * 2) ($w * 0.15)
        $g.FillPath((New-Object System.Drawing.SolidBrush (C '#000000' 14)), $sp2)
    }
    # 본체(베젤)
    $body = RoundRect (-$w / 2 - $bz) (-$h / 2 - $bz) ($w + 2 * $bz) ($h + 2 * $bz) ($w * 0.15)
    $bb = New-Object System.Drawing.Drawing2D.LinearGradientBrush (New-Object System.Drawing.RectangleF((-$w / 2 - $bz), (-$h / 2 - $bz), ($w + 2 * $bz), ($h + 2 * $bz))), (C '#3a4660'), (C '#0b0f1c'), 60.0
    $g.FillPath($bb, $body)
    $g.DrawPath((New-Object System.Drawing.Pen (C '#6f7f9f' 150), 1.4), $body)
    # 화면
    $scr = RoundRect (-$w / 2) (-$h / 2) $w $h ($w * 0.12)
    $g.SetClip($scr)
    $g.DrawImage($img, (-$w / 2), (-$h / 2), $w, $h)
    if ($dim -gt 0) { $g.FillRectangle((New-Object System.Drawing.SolidBrush (C '#050912' $dim)), (-$w / 2), (-$h / 2), $w, $h) }
    # 유리 반사(대각선 하이라이트)
    $gl = New-Object System.Drawing.Drawing2D.GraphicsPath
    $gl.AddPolygon(@((New-Object System.Drawing.PointF((-$w / 2), (-$h / 2))), (New-Object System.Drawing.PointF(($w * 0.05), (-$h / 2))), (New-Object System.Drawing.PointF((-$w / 2), ($h * 0.18)))))
    $g.FillPath((New-Object System.Drawing.SolidBrush (C '#ffffff' 22)), $gl)
    $g.ResetClip()
    # 노치
    $nw = $w * 0.27; $nh = [Math]::Max(5, $w * 0.045)
    $notch = RoundRect (-$nw / 2) (-$h / 2 + $w * 0.03) $nw $nh ($nh / 2)
    $g.FillPath((New-Object System.Drawing.SolidBrush (C '#05070d')), $notch)
    $g.Restore($state)
    $img.Dispose()
}

# shots/ 스크린샷이 있으면 폰 목업을 합성하고, 없으면 텍스트만 그립니다
if (Test-Path "$sp\shots\lobby.png") {
    Phone "$sp\shots\lobby.png" 800 350 200 (-9) 72
    Phone "$sp\shots\rooms.png" 1112 352 200 9 72
    Phone "$sp\shots\modal.png" 958 330 246 0 0
}

# ---------- 텍스트 ----------
$white = [System.Drawing.Brushes]::White
$sky = New-Object System.Drawing.SolidBrush (C '#9fd0ff')
$pink = New-Object System.Drawing.SolidBrush (C '#ff7ac0')
$fTitle = New-Object System.Drawing.Font 'Malgun Gothic', 92, ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)
$fSub = New-Object System.Drawing.Font 'Malgun Gothic', 40, ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)
$fSmall = New-Object System.Drawing.Font 'Malgun Gothic', 30, ([System.Drawing.FontStyle]::Regular), ([System.Drawing.GraphicsUnit]::Pixel)
$fTag = New-Object System.Drawing.Font 'Malgun Gothic', 28, ([System.Drawing.FontStyle]::Bold), ([System.Drawing.GraphicsUnit]::Pixel)

$label = 'Roommate Draft'
$tw = [int]($g.MeasureString($label, $fTag).Width)
$pw = $tw + 30; $ph = 46; $px = 70; $py = 122
$lab = New-Object System.Drawing.Drawing2D.GraphicsPath
$lab.AddArc($px, $py, $ph, $ph, 90, 180)
$lab.AddArc($px + $pw - $ph, $py, $ph, $ph, 270, 180)
$lab.CloseFigure()
$g.FillPath((New-Object System.Drawing.SolidBrush (C '#f95cb0' 70)), $lab)
$g.DrawPath((New-Object System.Drawing.Pen (C '#f95cb0' 210), 2), $lab)
$g.DrawString($label, $fTag, $pink, $px + 16, $py + 4)

$g.DrawString('룸메 드래프트', $fTitle, $white, 64, 200)
$g.DrawString('2인 1실 방 배정 웹앱', $fSub, $sky, 72, 330)
$g.DrawString('이름 + 번호로 입장해서', $fSmall, $white, 74, 425)
$g.DrawString('나와 케미가 맞는 룸메를 찾아보세요', $fSmall, $white, 74, 470)

$out = Join-Path (Get-Location) 'og.v3.png'
$bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
"saved: " + (Get-Item $out).Length + " bytes"
