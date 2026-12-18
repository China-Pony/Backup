"""Read-only local disk telemetry, always mapped from the chosen drive."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import destinations
import backup

ATTR = {5:'重映射扇区', 187:'报告不可纠正错误', 188:'命令超时', 197:'待处理扇区',
        198:'离线不可纠正扇区', 199:'接口 CRC 错误'}


def read_json(args):
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW, timeout=22)
    return json.loads(proc.stdout.decode('utf-8-sig'))


def measure(root, volume, notice=''):
    destinations.check(root, volume)
    if str(volume).startswith('nas-'):
        raise ValueError('映射的网络驱动器不提供本地 SMART，请到 NAS 管理界面检查。')
    if not re.fullmatch('[A-Za-z]:', root.drive):
        raise ValueError('无法定位物理磁盘。')
    cmd = r"""
    [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
    $d=Get-Partition -DriveLetter LETTER | Get-Disk
    if (@($d).Count -ne 1) {exit 1}
    $c=$d | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue
    $events=Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='disk';Id=7,51,153;StartTime=(Get-Date).AddDays(-30)} -MaxEvents 500 -ErrorAction SilentlyContinue
    $hits=@($events | Where-Object {$_.Message -match ('Harddisk'+$d.Number+'(?!\d)')})
    @{number=$d.Number;model=$d.FriendlyName;status=[string]$d.HealthStatus;temp=$c.Temperature;
      hours=$c.PowerOnHours;errors=$c.ReadErrorsUncorrected;events=$hits.Count;
      recent=@($hits | Select-Object -First 5 | ForEach-Object {$_.TimeCreated.ToString('yyyy-MM-dd HH:mm')+' · ID '+$_.Id})} | ConvertTo-Json -Compress
    """.replace('LETTER',root.drive[0])
    shell = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    data = read_json([str(shell), '-NoProfile', '-NonInteractive', '-Command', cmd])
    tool = backup.HERE/'.local/smart/smartctl.exe'
    if tool.exists():
        if hashlib.sha256(tool.read_bytes()).hexdigest() != 'b5db94e5082c042be44994b7a4fa8f7b5c8e713b2ab1c9a560d8f7a7995ea27d':
            raise ValueError('本地 SMART 工具校验失败。')
    else:
        tool = shutil.which('smartctl.exe')
    smart = {}
    if tool:
        try:
            smart = read_json([str(tool), '-a', '-j', '-q', 'noserial', '/dev/pd'+str(int(data['number']))])
        except (ValueError, OSError, subprocess.TimeoutExpired):
            pass
    destinations.check(root, volume)
    return report(data, smart, notice)


def report(data, smart, notice):
    attrs = {row['id']:row['raw']['value'] for row in smart.get('ata_smart_attributes',{}).get('table',[])}
    nvme = smart.get('nvme_smart_health_information_log',{})
    values = {f'{key} · {label}': attrs[key] for key,label in ATTR.items() if key in attrs}
    for key,label in [('critical_warning','NVMe 严重警告'),('media_errors','介质错误'),('percentage_used','寿命已用 %')]:
        if key in nvme:
            values[label] = nvme[key]
    passed = smart.get('smart_status',{}).get('passed')
    temp = smart.get('temperature',{}).get('current',data['temp'])
    hot = isinstance(temp,(int,float)) and temp >= 55
    risk = bool(notice or data['status'] != 'Healthy' or passed is False or hot or data['events']
                or data['errors'] or any(attrs.get(k) for k in (5,187,197,198))
                or nvme.get('critical_warning') or nvme.get('media_errors'))
    reasons = []
    if passed is False:
        reasons.append('SMART 总体检查未通过')
    if data['events']:
        reasons.append(f"最近的 Windows 日志中有 {data['events']} 条磁盘异常记录")
    if data['errors'] or nvme.get('media_errors'):
        reasons.append('检测到未纠正的读取错误或介质错误')
    if nvme.get('critical_warning'):
        reasons.append('NVMe 严重警告')
    for key in (5, 187, 197, 198):
        if attrs.get(key):
            reasons.append(f'SMART {key} {ATTR[key]}原始值为 {attrs[key]}')
    if hot:
        reasons.append(f'当前温度 {temp} °C，达到提醒值 55 °C')
    if data['status'] != 'Healthy':
        reasons.append('Windows 磁盘状态异常')
    return dict(**data, reasons=reasons, temperature=temp, powerHours=smart.get('power_on_time',{}).get('hours',data['hours']),
                smart=passed, attributes=values, risk=risk, hot=hot, notice=notice,
                checked=time.strftime('%Y-%m-%d %H:%M:%S'))
