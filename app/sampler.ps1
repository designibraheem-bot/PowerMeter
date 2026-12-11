# يطبع سطر JSON كل فترة: طاقة المعالج، الكرت، البطارية، سطوع الشاشة، مع توقيت بالملي ثانية.
# يتوقف لحاله إذا انسكّرت العملية الأم (عشان ما يظل يتيم شغّال بالخلفية).
param([double]$Interval = 2, [int]$ParentPid = 0)
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Windows.Forms      # لمعرفة الشاحن موصول أو لا (يشتغل على كل الأجهزة)

# حالة الكرت من ويندوز مباشرة (أسرع بكثير من Get-PnpDeviceProperty وما بتصحّي الكرت)
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
public static class DevPower {
  [StructLayout(LayoutKind.Sequential)] struct DEVPROPKEY { public Guid fmtid; public uint pid; }
  [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)] static extern int CM_Locate_DevNodeW(out uint dev, string id, uint flags);
  [DllImport("cfgmgr32.dll")] static extern int CM_Get_DevNode_PropertyW(uint dev, ref DEVPROPKEY key, out uint type, byte[] buf, ref uint size, uint flags);
  // يرجع 1 = شغّال (D0)، 2–4 = نايم (D1–D3)، 0 = غير معروف
  public static int State(string id) {
    uint dev; if (CM_Locate_DevNodeW(out dev, id, 0) != 0) return 0;
    var k = new DEVPROPKEY { fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"), pid = 32 };
    var buf = new byte[64]; uint size = 64, type;
    if (CM_Get_DevNode_PropertyW(dev, ref k, out type, buf, ref size, 0) != 0 || size < 8) return 0;
    return BitConverter.ToInt32(buf, 4);
  }
}
'@

# عدّادات المعالج: كائنات ثابتة (قراءتها فورية). إذا ما زبطت نرجع لـ WMI (مستقل عن لغة ويندوز)
$pc = $null
try {
  $pc = @{
    mw   = New-Object Diagnostics.PerformanceCounter('Energy Meter', 'Power', 'rapl_package0_pkg', $true)
    pwh  = New-Object Diagnostics.PerformanceCounter('Energy Meter', 'Energy', 'rapl_package0_pkg', $true)
    util = New-Object Diagnostics.PerformanceCounter('Processor Information', '% Processor Utility', '_Total', $true)
  }
  if ($pc.pwh.RawValue -le 0) { $pc = $null } else { [void]$pc.util.NextValue(); [void]$pc.mw.NextValue() }
} catch { $pc = $null }

$gpuDev = Get-PnpDevice -Class Display -PresentOnly | Where-Object { $_.FriendlyName -match 'NVIDIA' } | Select-Object -First 1
$hasSmi = [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
$bright = $null; $n = 0
$gLast = $null; $gAt = -99999      # آخر قراءة للكرت ووقتها
$clock = [Diagnostics.Stopwatch]::StartNew()

while ($true) {
  if ($ParentPid -and -not (Get-Process -Id $ParentPid)) { exit }
  $t0 = $clock.ElapsedMilliseconds
  $o = [ordered]@{}

  # ── المعالج ──
  $ok = $false
  if ($pc) {
    try {
      $o.ts = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()     # لحظة قراءة عدّاد الطاقة
      $o.cpu_pwh = [double]$pc.pwh.RawValue
      $o.cpu_mw = [double]$pc.mw.NextValue()
      $o.cpu_util = [math]::Min(100, [double]$pc.util.NextValue())
      $ok = $o.cpu_pwh -gt 0
    } catch { $ok = $false }
  }
  if (-not $ok) {
    $o = [ordered]@{}
    $e = Get-CimInstance Win32_PerfFormattedData_PowerMeterCounter_EnergyMeter -Filter "Name='RAPL_Package0_PKG'"
    $o.ts = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    if ($e -and $e.Energy -gt 0) { $o.cpu_mw = [double]$e.Power; $o.cpu_pwh = [double]$e.Energy }
    $u = Get-CimInstance Win32_PerfFormattedData_Counters_ProcessorInformation -Filter "Name='_Total'"
    if ($u) { $o.cpu_util = [math]::Min(100, [double]$u.PercentProcessorUtility) }
  }

  # ── البطارية والشاحن ──
  $b = Get-CimInstance -Namespace root\wmi -ClassName BatteryStatus | Select-Object -First 1
  if ($b) {
    $o.online       = [bool]$b.PowerOnline
    $o.charging     = [bool]$b.Charging
    $o.discharging  = [bool]$b.Discharging
    $o.discharge_mw = [double]$b.DischargeRate
    $o.charge_mw    = [double]$b.ChargeRate
  }
  $w = Get-CimInstance Win32_Battery | Select-Object -First 1
  if ($w) { $o.battery_pct = [double]$w.EstimatedChargeRemaining }
  # الشاحن: مصدر ويندوز العام أولاً، وإذا ما عرف نرجع لقراءة البطارية؛ بدون بطارية = على الكهرباء
  $line = [System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus
  if ($line -eq 'Online') { $o.online = $true }
  elseif ($line -eq 'Offline') { $o.online = $false }
  elseif (-not $b -and $w) { $o.online = ($w.BatteryStatus -ne 1) }

  # ── كرت NVIDIA: إذا نايم سحبه ≈ صفر، وما نسأله لأن السؤال نفسه بيصحّيه وبيرفع الاستهلاك ──
  $state = if ($gpuDev) { [DevPower]::State($gpuDev.InstanceId) } else { 0 }
  if ($state -ge 2) { $o.gpu_w = 0.0; $o.gpu_util = 0.0; $o.gpu_sleep = $true }
  elseif ($hasSmi) {
    # الكرت صاحي: إذا شغّال نقرأه كل مرة؛ إذا فاضي نقرأه كل 10 ثواني بس عشان نخلّيه ينام
    if (-not $gLast -or $gLast[1] -gt 0 -or ($clock.ElapsedMilliseconds - $gAt) -ge 10000) {
      $g = & nvidia-smi --query-gpu=power.draw,utilization.gpu,temperature.gpu --format=csv,noheader,nounits 2>$null
      if ($g) {
        $p = (($g | Select-Object -First 1) -split ',') | ForEach-Object { $_.Trim() }
        if ($p.Count -ge 3) { $gLast = @([double]$p[0], [double]$p[1], [double]$p[2]); $gAt = $clock.ElapsedMilliseconds }
      }
    }
    if ($gLast) { $o.gpu_w = $gLast[0]; $o.gpu_util = $gLast[1]; $o.gpu_temp = $gLast[2] }
  }

  # ── سطوع الشاشة (أكبر شي بيغيّر سحبها) — كل 5 عينات بيكفي ──
  if ($n % 5 -eq 0) {
    $m = Get-CimInstance -Namespace root\wmi -ClassName WmiMonitorBrightness | Where-Object Active | Select-Object -First 1
    $bright = if ($m) { [double]$m.CurrentBrightness } else { $null }
  }
  if ($bright -ne $null) { $o.brightness = $bright }
  $n++

  try { [Console]::Out.WriteLine(($o | ConvertTo-Json -Compress)); [Console]::Out.Flush() } catch { exit }
  $wait = [int]($Interval * 1000) - ($clock.ElapsedMilliseconds - $t0)       # إيقاع ثابت مهما طوّلت القراءة
  if ($wait -gt 50) { Start-Sleep -Milliseconds $wait }
}
