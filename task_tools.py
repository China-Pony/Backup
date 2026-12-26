"""Local task history, optional Windows reminders and a single-use shutdown."""
import json
import os
from pathlib import Path
import subprocess
import time

import backup as b


def system(tool):
    return str(Path(os.environ['SystemRoot'])/'System32'/tool)


# The WebView, native host and notification area use the same artwork.
ICON_PATH = str(Path(__file__).resolve().parent/'web'/'logo.ico')
NOTIFY_INIT = """
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
try {
    $backupIcon=[System.Drawing.Icon]::new($env:BACKUP_ICON,[System.Windows.Forms.SystemInformation]::SmallIconSize)
} catch {
    $backupIcon=[System.Drawing.SystemIcons]::Application
}
"""


def notify(message):
    # Text is passed as data. Do not interpolate paths or errors into PowerShell.
    script = NOTIFY_INIT + """
    $n=New-Object System.Windows.Forms.NotifyIcon
    try {
        $n.Icon=$backupIcon
        $n.Visible=$true
        $n.ShowBalloonTip(8000,'相册备份助手',$env:ALBUM_ALERT,'Info')
        Start-Sleep -Seconds 10
    } finally { $n.Dispose() }
    """
    subprocess.run([system('WindowsPowerShell/v1.0/powershell.exe'), '-NoProfile',
                    '-NonInteractive', '-Command', script], timeout=25,
                   env=dict(os.environ, ALBUM_ALERT=message, BACKUP_ICON=ICON_PATH),
                   creationflags=subprocess.CREATE_NO_WINDOW, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def shutdown():
    # /t 0 avoids the implicit force-close associated with a positive timeout.
    subprocess.run([system('shutdown.exe'), '/s', '/t', '0'], timeout=10,
                   creationflags=subprocess.CREATE_NO_WINDOW, check=True)


class History:
    def __init__(self, path):
        self.path = path
        self.error = ''
        try:
            self.rows = json.loads(path.read_text(encoding='utf8'))[-500:]
            if not isinstance(self.rows, list):
                self.rows = []
        except (ValueError, OSError, TypeError):
            self.rows = []

    def add(self, kind, status, message, elapsed=0):
        self.rows.append(dict(date=time.strftime('%Y-%m-%d %H:%M:%S'), kind=kind,
                              status=status, message=str(message)[:800],
                              seconds=int(elapsed), destination=str(b.ROOT)))
        self.rows = self.rows[-500:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix('.tmp')
            temp.write_text(json.dumps(self.rows, ensure_ascii=False), encoding='utf8')
            os.replace(temp, self.path)
            self.error = ''
        except OSError:
            self.error = '日志写入失败，本次记录仅在内存中可用。'


class Countdown:
    def __init__(self):
        self.pending = False
        self.deadline = self.last = 0

    def begin(self):
        self.pending = True
        self.deadline = 0
        self.last = time.monotonic()

    def tick(self, now):
        # Only advance while the assistant continues to receive page heartbeats.
        if not self.pending:
            return ''
        if now - self.last > 75:
            self.pending = False
            return '页面已失去连接，自动关机已取消。'
        if not self.deadline:
            self.deadline = now + 120
        self.last = now
        if now < self.deadline:
            return ''
        self.pending = False
        try:
            shutdown()
            return '已请求 Windows 正常关机。'
        except (OSError, subprocess.SubprocessError):
            return '关机请求未成功，请手动关机。'
