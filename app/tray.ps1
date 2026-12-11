# أيقونة بجانب الساعة تعرض الواط الحالي. نقر مزدوج = فتح اللوحة، ويمين = قائمة.
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -MemberDefinition '[DllImport("user32.dll")] public static extern bool DestroyIcon(IntPtr h);' -Name Native -Namespace Win32

# نسخة وحدة بس (لو انفتح الاختصار مرتين ما تطلع أيقونتين)
$created = $false
$mutex = New-Object System.Threading.Mutex($true, 'Local\PowerMeterTray', [ref]$created)
if (-not $created) { exit }

# المنفذ من config.json (نفس اللي يستخدمه العداد)
$port = 8765
try { $port = [int]((Get-Content (Join-Path $PSScriptRoot '..\config.json') -Raw -Encoding UTF8 | ConvertFrom-Json).port) } catch {}
$base = "http://127.0.0.1:$port"
$root = Split-Path $PSScriptRoot -Parent
$dataDir = if ($env:METER_DATA) { $env:METER_DATA } else { Join-Path $root 'data' }
$flag = Join-Path $dataDir 'stopped.flag'
$script:lastStart = [datetime]::MinValue

# يشغّل العداد مخفي (لو مش شغّال). المراقب بيستدعيه أول مرة، وكل ما العداد يوقف لحاله
function Start-Meter {
  if (([datetime]::Now - $script:lastStart).TotalSeconds -lt 30) { return }     # ما نعيد بسرعة ورا بعض
  $script:lastStart = [datetime]::Now
  $py = Join-Path $root 'runtime\python\pythonw.exe'                            # بايثون المدمج مع البرنامج أول
  if (-not (Test-Path $py)) { $py = (Get-Command pythonw -ErrorAction SilentlyContinue).Source }
  if (-not $py) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
  if ($py) { Start-Process -FilePath $py -ArgumentList ('"' + (Join-Path $PSScriptRoot 'meter.py') + '"') -WorkingDirectory $root -WindowStyle Hidden }
}

$ni = New-Object System.Windows.Forms.NotifyIcon
$script:handle = [IntPtr]::Zero
$script:fails = 0
$green = [System.Drawing.Color]::FromArgb(76, 211, 138)
$amber = [System.Drawing.Color]::FromArgb(235, 177, 41)
$red = [System.Drawing.Color]::FromArgb(255, 93, 93)
$gray = [System.Drawing.Color]::FromArgb(150, 156, 170)

function Set-TrayIcon([string]$text, [System.Drawing.Color]$color) {
  $bmp = New-Object System.Drawing.Bitmap 32, 32
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.TextRenderingHint = 'AntiAliasGridFit'
  $size = if ($text.Length -ge 3) { 13 } else { 18 }          # 3 أرقام لازم خط أصغر عشان ما ينقص
  $font = New-Object System.Drawing.Font('Segoe UI', $size, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
  $fmt = New-Object System.Drawing.StringFormat
  $fmt.Alignment = 'Center'; $fmt.LineAlignment = 'Center'
  $g.DrawString($text, $font, (New-Object System.Drawing.SolidBrush $color), (New-Object System.Drawing.RectangleF -2, 0, 36, 32), $fmt)
  $h = $bmp.GetHicon()
  $ni.Icon = [System.Drawing.Icon]::FromHandle($h)
  if ($script:handle -ne [IntPtr]::Zero) { [Win32.Native]::DestroyIcon($script:handle) | Out-Null }   # ما نسرّب مقابض
  $script:handle = $h
  $g.Dispose(); $bmp.Dispose(); $font.Dispose()
}

function Update-Tray {
  try {
    $s = Invoke-RestMethod "$base/api/state" -TimeoutSec 2
    $script:fails = 0
    $w = [math]::Round($s.now.total_w)
    $today = '{0:N3} kWh' -f ($s.today.wh / 1000)
    if ($s.now.mode -eq 'battery') {
      Set-TrayIcon ([string]$w) $gray
      $ni.Text = "Power Meter: on battery (paused) | today $today"
    } else {
      $color = if ($w -ge 100) { $red } elseif ($w -ge 60) { $amber } else { $green }
      Set-TrayIcon ([string]$w) $color
      $ni.Text = "Power Meter: $w W | today $today"
    }
  } catch {
    $script:fails++
    if (Test-Path $flag) { Close-Tray; return }               # انوقف بقصد (STOP.bat أو الصفحة): نسكّر الأيقونة كمان
    Set-TrayIcon '?' $gray
    $ni.Text = 'Power Meter: starting...'
    if ($script:fails -ge 2) { Start-Meter }                  # وقف لحاله (أو لسا ما اشتغل): نرجّعه
  }
}

function Close-Tray { $timer.Stop(); $ni.Visible = $false; $ni.Dispose(); [System.Windows.Forms.Application]::Exit() }

function T([int[]]$codes) { -join ($codes | ForEach-Object { [char]$_ }) }   # نص عربي بدون مشاكل ترميز الملف
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$open = $menu.Items.Add((T 0x641,0x62A,0x62D,0x20,0x627,0x644,0x644,0x648,0x62D,0x629))                            # فتح اللوحة
$open.add_Click({ Start-Process $base })
$stop = $menu.Items.Add((T 0x625,0x64A,0x642,0x627,0x641,0x20,0x627,0x644,0x639,0x62F,0x627,0x62F))                # إيقاف العداد
$stop.add_Click({ try { Invoke-RestMethod "$base/api/shutdown" -Method Post -TimeoutSec 3 | Out-Null } catch {}; Close-Tray })
[void]$menu.Items.Add('-')
$ig = $menu.Items.Add('Instagram: @ibraheem__designer')
$ig.add_Click({ Start-Process 'https://www.instagram.com/ibraheem__designer/' })
$ni.ContextMenuStrip = $menu
$ni.add_DoubleClick({ Start-Process $base })

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 3000
$timer.add_Tick({ Update-Tray })
$ni.Visible = $true
try { Invoke-RestMethod "$base/api/state" -TimeoutSec 2 | Out-Null } catch { Start-Meter }
Update-Tray
$timer.Start()
[System.Windows.Forms.Application]::Run()
$mutex.ReleaseMutex()
