# Ally Gazette – optional Windows pop-up at 7:05 AM (only when the PC is on).
# One-time setup (run in PowerShell, edit the URL first):
#   $act = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PWD\widgets\windows_toast.ps1`""
#   $trg = New-ScheduledTaskTrigger -Daily -At 7:05am
#   $set = New-ScheduledTaskSettingsSet -StartWhenAvailable
#   Register-ScheduledTask -TaskName "Ally Gazette" -Action $act -Trigger $trg -Settings $set
# "StartWhenAvailable" shows the pop-up as soon as the PC wakes if 7:05 was missed.

$SiteURL = "https://YOUR-GITHUB-USERNAME.github.io/ally-gazette"

try {
    $lines = (Invoke-WebRequest -UseBasicParsing -Uri "$SiteURL/latest.txt" -TimeoutSec 20).Content -split "`n"
    $edition = $lines[1]; $h1 = $lines[2]; $h2 = $lines[3]
} catch {
    $edition = "Today's edition"; $h1 = "Open Ally Gazette for today's briefing"; $h2 = ""
}
function Esc($s) { [System.Security.SecurityElement]::Escape($s) }

[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = @"
<toast activationType="protocol" launch="$SiteURL/" scenario="reminder">
  <visual><binding template="ToastGeneric">
    <text>Ally Gazette · $(Esc $edition)</text>
    <text>$(Esc $h1)</text>
    <text>$(Esc $h2)</text>
  </binding></visual>
  <actions>
    <action content="Open Ally Gazette" activationType="protocol" arguments="$SiteURL/"/>
    <action content="Later" activationType="system" arguments="dismiss"/>
  </actions>
</toast>
"@
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$doc.LoadXml($xml)
$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show([Windows.UI.Notifications.ToastNotification]::new($doc))
