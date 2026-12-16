"""Explicit Android wireless debugging. Pairing codes never enter argv or preferences."""
import ipaddress
import re

import backup as b


def address(value):
    host,sep,port=str(value).rpartition(':')
    b.check(sep and re.fullmatch('[0-9]{1,5}',port) and 0<int(port)<65536,'请填写手机显示的 IPv4 地址和端口。')
    ip=ipaddress.IPv4Address(host)
    b.check(any(ip in ipaddress.ip_network(cidr) for cidr in (
        '10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','169.254.0.0/16')),
        '仅支持手机显示的局域网私有地址。')
    return f'{ip}:{int(port)}'


def configure(data):
    adb=b.adb_path()
    b.check(adb,'请先安装 ADB。')
    action=data['action']
    if action=='usb':
        prior=b.WIRELESS
        b.WIRELESS=None
        if prior:
            b.tool([adb,'disconnect',prior],timeout=12)
        return
    target=address(data.get('address'))
    if action=='pair':
        code=data.get('code')
        b.check(isinstance(code,str) and re.fullmatch('[0-9]{6}',code),'请输入六位配对码。')
        try:
            out=b.tool([adb,'pair',target],(code+'\n').encode(),timeout=40)
        except ValueError:
            raise ValueError('无线配对失败，请检查配对码及配对端口。') from None
        b.check(b'successfully paired' in out.lower(),'配对失败，请更新配对码。')
        return
    b.check(action=='connect','未知连接方式。')
    b.tool([adb,'connect',target],timeout=20)
    prior=b.WIRELESS
    try:
        b.WIRELESS=target
        b.connect()
    except Exception:
        b.WIRELESS=prior
        raise
