<#
.SYNOPSIS
Render every slide of a deck to PNG with PowerPoint and write audit.json (references/audit-schema.json).

.DESCRIPTION
Windows only (PowerPoint COM). Opens the deck read-only without a window, exports one PNG per slide
at -Width pixels, and records each shape's box, role, fill, text, laid-out text bounds and autofit
mode. Font sizes are not reported: check_font_sizes.py owns them, and COM's Font.Size returns the set
size rather than the size shrink-on-overflow renders.

Process ownership: the PowerPoint processes this script starts are written to owned-pids.txt in
-OutDir as soon as the COM object exists, so the outer scope can stop exactly those after a timeout.
PowerPoint is a single COM instance; when it holds presentations this script did not open (the user
opened PowerPoint meanwhile), the script neither quits nor stops it.

Exit codes: 0 audit written, 2 could not render (reason on stderr).
#>
param(
    [Parameter(Mandatory = $true)][string]$Path,
    [Parameter(Mandatory = $true)][string]$OutDir,
    [int]$Width = 1500,
    [int]$TimeoutSeconds = 300
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $OutDir | Out-Null
$pidFile = Join-Path $OutDir 'owned-pids.txt'
if (Test-Path $pidFile) { Remove-Item $pidFile -Force }
$deck = (Resolve-Path $Path).Path

$job = Start-Job -ScriptBlock {
    param($Deck, $OutDir, $Width, $PidFile)
    $ErrorActionPreference = 'Stop'
    $roles = @{ 1 = 'title'; 3 = 'title'; 5 = 'title'; 2 = 'body'; 4 = 'body'; 6 = 'body'; 7 = 'body';
                13 = 'slide-number'; 15 = 'footer'; 16 = 'date' }
    $autosize = @{ 0 = 'none'; 1 = 'shape-to-fit'; 2 = 'shrink' }
    $before = @(Get-Process POWERPNT -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    $pp = New-Object -ComObject PowerPoint.Application
    $mine = @(Get-Process POWERPNT -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id } | ForEach-Object { $_.Id })
    [System.IO.File]::WriteAllText($PidFile, ($mine -join "`n"), (New-Object System.Text.UTF8Encoding($false)))

    function Get-Leaves($shapes) {
        foreach ($sh in $shapes) { if ($sh.Type -eq 6) { Get-Leaves $sh.GroupItems } else { $sh } }
    }
    function New-Item-For($sh, $text, $bounds, $auto) {
        $role = 'other'
        try { if ($sh.Type -eq 14) { $t = [int]$sh.PlaceholderFormat.Type; if ($roles.ContainsKey($t)) { $role = $roles[$t] } } } catch { }
        $filled = $false
        try { $filled = [bool]($sh.Fill.Visible -and $sh.Fill.Transparency -lt 0.95) } catch { }
        [ordered]@{ name = [string]$sh.Name; role = $role; left = [double]$sh.Left; top = [double]$sh.Top
                    width = [double]$sh.Width; height = [double]$sh.Height; filled = $filled
                    picture = ($sh.Type -eq 13); text = $text; measured = ($null -ne $bounds)
                    text_bounds = $bounds; autosize = $auto }
    }
    function Get-Text($tf2) {
        if (-not $tf2.HasText) { return @('', $null) }
        $tr = $tf2.TextRange
        return @([string]$tr.Text, @([double]$tr.BoundLeft, [double]$tr.BoundTop, [double]$tr.BoundWidth, [double]$tr.BoundHeight))
    }
    $pres = $null
    try {
        $pres = $pp.Presentations.Open($Deck, -1, 0, 0)   # ReadOnly, Untitled=false, WithWindow=false
        $W = [double]$pres.PageSetup.SlideWidth; $H = [double]$pres.PageSetup.SlideHeight
        $height = [int][math]::Round($Width * $H / $W)
        $slides = New-Object System.Collections.ArrayList
        $i = 0
        foreach ($s in $pres.Slides) {
            $i++
            $png = Join-Path $OutDir ('s{0:D2}.png' -f $i)
            $s.Export($png, 'PNG', $Width, $height)
            $items = New-Object System.Collections.ArrayList
            foreach ($sh in (Get-Leaves $s.Shapes)) {
                if ($sh.HasTable) {
                    foreach ($row in $sh.Table.Rows) { foreach ($cell in $row.Cells) {
                        $t = Get-Text $cell.Shape.TextFrame2
                        [void]$items.Add((New-Item-For $sh $t[0] $t[1] 'none'))
                    } }
                    continue
                }
                $text = ''; $bounds = $null; $auto = 'none'
                if ($sh.HasTextFrame) {
                    $t = Get-Text $sh.TextFrame2; $text = $t[0]; $bounds = $t[1]
                    $a = [int]$sh.TextFrame2.AutoSize; if ($autosize.ContainsKey($a)) { $auto = $autosize[$a] }
                }
                [void]$items.Add((New-Item-For $sh $text $bounds $auto))
            }
            [void]$slides.Add([ordered]@{ index = $i; png = $png; shapes = @($items) })
        }
        $audit = [ordered]@{ schema_version = 1; renderer = 'powerpoint'; slide_width = $W; slide_height = $H; slides = @($slides) }
        $json = $audit | ConvertTo-Json -Depth 8
        [System.IO.File]::WriteAllText((Join-Path $OutDir 'audit.json'), $json, (New-Object System.Text.UTF8Encoding($false)))
        "OK $i"
    } catch {
        "ERROR $($_.Exception.Message)"
    } finally {
        if ($null -ne $pres) { try { $pres.Close() } catch { } }
        $others = 0
        try { $others = $pp.Presentations.Count } catch { }
        if ($mine.Count -gt 0 -and $others -eq 0) { try { $pp.Quit() } catch { } }
        [System.Runtime.InteropServices.Marshal]::ReleaseComObject($pp) | Out-Null
        [GC]::Collect()
        if ($others -eq 0) {
            foreach ($id in $mine) {
                $p = Get-Process -Id $id -ErrorAction SilentlyContinue
                if ($p) { if (-not $p.WaitForExit(5000)) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue } }
            }
        }
    }
} -ArgumentList $deck, $OutDir, $Width, $pidFile

$result = $null
if (Wait-Job $job -Timeout $TimeoutSeconds) { $result = Receive-Job $job }
else {
    Stop-Job $job
    if (Test-Path $pidFile) {
        foreach ($id in (Get-Content $pidFile)) {
            if ($id) { Stop-Process -Id ([int]$id) -Force -ErrorAction SilentlyContinue }
        }
    }
    $result = "ERROR rendering timed out after $TimeoutSeconds seconds"
}
Remove-Job $job -Force
$last = @($result)[-1]
if ($last -like 'OK *') { Write-Output "audited $($last.Substring(3)) slide(s)"; exit 0 }
[Console]::Error.WriteLine("render_powerpoint: $last")
exit 2
