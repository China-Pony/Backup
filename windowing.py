"""Windows presentation and optional taskbar notification area."""
import base64
import os
from pathlib import Path
import queue
import subprocess
import threading
import webbrowser

from task_tools import system


def open_window(url, standalone=True):
    if standalone:
        for key in ('ProgramFiles(x86)','ProgramFiles'):
            if key not in os.environ:
                continue
            exe=Path(os.environ[key])/'Microsoft/Edge/Application/msedge.exe'
            if exe.is_file():
                try:
                    subprocess.Popen([str(exe),'--app='+url,'--no-first-run','--no-default-browser-check'],
                                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    return True
                except OSError:
                    pass
    return webbrowser.open(url)


SCRIPT="""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$icon=New-Object System.Windows.Forms.NotifyIcon
$menu=New-Object System.Windows.Forms.ContextMenuStrip
$timer=New-Object System.Windows.Forms.Timer
$reader=[System.IO.StreamReader]::new([Console]::OpenStandardInput())
$stop=$reader.ReadLineAsync()
try {
    $icon.Text='Backup · 相册备份助手'
    $icon.Icon=[System.Drawing.SystemIcons]::Application
    $open=$menu.Items.Add('打开备份助手')
    $quit=$menu.Items.Add('退出助手')
    $open.add_Click({[Console]::WriteLine('open')})
    $quit.add_Click({[Console]::WriteLine('quit')})
    $icon.add_DoubleClick({[Console]::WriteLine('open')})
    $icon.ContextMenuStrip=$menu
    $icon.Visible=$true
    $timer.Interval=300
    $timer.add_Tick({if($stop.IsCompleted){[System.Windows.Forms.Application]::ExitThread()}})
    $timer.Start()
    [Console]::WriteLine('ready')
    [System.Windows.Forms.Application]::Run()
} finally {
    $icon.Visible=$false
    $timer.Dispose()
    $icon.Dispose()
    $menu.Dispose()
}
"""


class Tray:
    def __init__(self):
        self.proc=None
        self.events=queue.Queue()
        self.failed=False

    def start(self):
        self.events=queue.Queue()
        encoded=base64.b64encode(SCRIPT.encode('utf-16le')).decode('ascii')
        self.proc=subprocess.Popen([system('WindowsPowerShell/v1.0/powershell.exe'),'-NoProfile',
                '-NonInteractive','-STA','-EncodedCommand',encoded],creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        def receive(pipe,events):
            with pipe:
                for line in pipe:
                    events.put(line.strip().decode('ascii','ignore'))
        threading.Thread(target=receive,args=(self.proc.stdout,self.events),daemon=True).start()

    def close(self):
        proc,self.proc=self.proc,None
        if not proc:
            return
        proc.stdin.close()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=3)

    def tick(self,controller,url,show=None):
        if not controller.state['tray']:
            self.failed=False
            if self.proc:
                self.close()
                controller.update(trayStatus='')
            return ''
        if self.failed:
            return ''
        if not self.proc:
            try:
                self.start()
            except OSError:
                self.failed=True
        if self.failed or self.proc.poll() is not None:
            self.failed=True
            self.close()
            controller.update(trayStatus='托盘不可用，请保持窗口打开。')
            return ''
        while not self.events.empty():
            event=self.events.get_nowait()
            if event=='ready':
                controller.update(trayStatus='正在托盘运行')
            if event=='quit':
                with controller.lock:
                    if not controller.busy and not controller.power.pending:
                        controller.exiting=True
                        return 'quit'
                    controller.update(trayStatus='请先停止任务或取消关机倒计时，然后退出。')
                event='open'
            if event=='open':
                if show:
                    show()
                else:
                    open_window(url,controller.state['standalone'])
        return 'active'
