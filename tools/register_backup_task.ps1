# 在 Windows「工作排程器」建立每天自動備份的工作（在 NUC 上執行一次即可）。
# 用法（以系統管理員身分開啟 PowerShell）：
#   .\tools\register_backup_task.ps1 -Python "C:\path\to\venv\Scripts\python.exe" -Time "03:00"
# 備份密語請先設定為「使用者環境變數」TS_BACKUP_PASSPHRASE（見 README），工作會以目前使用者身分執行。
param(
    [Parameter(Mandatory = $true)][string]$Python,
    [string]$Time = "03:00"
)
$app = Split-Path -Parent $PSScriptRoot
$script = Join-Path $app "tools\backup.py"
if (-not (Test-Path $Python)) { throw "找不到 Python：$Python" }
if (-not (Test-Path $script)) { throw "找不到備份程式：$script" }
$action = New-ScheduledTaskAction -Execute $Python -Argument "-X utf8 `"$script`" backup" -WorkingDirectory $app
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
# 錯過時間（例如當時關機）開機後補做；失敗時 10 分鐘後重試 3 次
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName "跑課教師系統每日備份" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Host "已建立排程：每天 $Time 執行備份。可在「工作排程器」中查看「跑課教師系統每日備份」。"
