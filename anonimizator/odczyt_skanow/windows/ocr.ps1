# Odczyt tekstu z obrazów silnikiem wbudowanym w Windows (bez internetu). Wejscie: folder z plikami *.png.
# Wyjscie: folder\wynik.json - lista {plik, linie}; przy braku jezyka polskiego kod wyjscia 3.
param([string]$Folder)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
[void][Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
[void][Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Czekaj($op, $typ) { $t = $asTask.MakeGenericMethod($typ).Invoke($null, @($op)); $t.Wait(); $t.Result }

$silnik = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('pl'))
if ($null -eq $silnik) { exit 3 }
$wynik = @()
foreach ($p in Get-ChildItem -LiteralPath $Folder -Filter *.png | Sort-Object Name) {
    $plik = Czekaj ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p.FullName)) ([Windows.Storage.StorageFile])
    $str = Czekaj ($plik.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $dek = Czekaj ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($str)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bmp = Czekaj ($dek.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $r = Czekaj ($silnik.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
    # ramka wiersza pozwala programowi zlozyc z wierszy akapity
    $linie = @(foreach ($l in $r.Lines) {
        $x0 = ($l.Words | ForEach-Object { $_.BoundingRect.X } | Measure-Object -Minimum).Minimum
        $x1 = ($l.Words | ForEach-Object { $_.BoundingRect.X + $_.BoundingRect.Width } | Measure-Object -Maximum).Maximum
        $y0 = ($l.Words | ForEach-Object { $_.BoundingRect.Y } | Measure-Object -Minimum).Minimum
        $y1 = ($l.Words | ForEach-Object { $_.BoundingRect.Y + $_.BoundingRect.Height } | Measure-Object -Maximum).Maximum
        @{ t = $l.Text; x = [double]$x0; x1 = [double]$x1; y0 = [double]$y0; y1 = [double]$y1 }
    })
    $wynik += @{ plik = $p.Name; linie = $linie }
    $str.Dispose()
}
[IO.File]::WriteAllText((Join-Path $Folder 'wynik.json'), (ConvertTo-Json @($wynik) -Depth 5 -Compress), [Text.UTF8Encoding]::new($false))
