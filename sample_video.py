"""Offline video sample shared by the package and UI smoke tests."""


def make_clip():
    """Build a one-second WebM from ten Pillow VP8 intra frames."""
    import io
    import struct
    from PIL import Image
    def tag(code,data):
        return bytes.fromhex(code)+(0x4000+len(data)).to_bytes(2,'big')+data
    header=tag('1a45dfa3',tag('4282',b'webm')+tag('4287',b'\x02')+tag('4285',b'\x02'))
    info=tag('1549a966',tag('2ad7b1',bytes.fromhex('0f4240'))+tag('4489',struct.pack('>d',1000))
             +tag('4d80',b'qa')+tag('5741',b'qa'))
    video=tag('e0',tag('b0',b'\x80')+tag('ba',b'\x60'))
    track=tag('ae',tag('d7',b'\x01')+tag('73c5',b'\x01')+tag('83',b'\x01')+tag('86',b'V_VP8')+video)
    frames=tag('e7',b'\0')
    for n in range(10):
        buf=io.BytesIO()
        Image.new('RGB',(128,96),(20*n,100,120)).save(buf,'WEBP')
        raw=buf.getvalue()
        assert raw[12:16]==b'VP8 '
        frames+=tag('a3',struct.pack('>BHB',129,n*100,128)+raw[20:20+int.from_bytes(raw[16:20],'little')])
    return header+tag('18538067',info+tag('1654ae6b',track)+tag('1f43b675',frames))
