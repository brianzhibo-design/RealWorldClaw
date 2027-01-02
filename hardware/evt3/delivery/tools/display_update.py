"""Build a public application-only update. Never read merged images or NVS."""
from pathlib import Path
from hashlib import sha256
import zipfile

root=Path(__file__).resolve().parents[2]
delivery=root/'delivery'
entries={'应用升级.md':(delivery/'应用升级.md').read_bytes()}
for name in ('nova','prism'):
    filename='rwc_'+name+'.bin'
    data=(root/name/'firmware'/'build'/filename).read_bytes()
    if not (112<len(data)<=0x400000 and data[0]==0xe9 and data[23]==1 and
            data[80:112].split(b'\0')[0]==('rwc_'+name).encode() and
            b'1.2-evt3-studio' in data and sha256(data[:-32]).digest()==data[-32:]):
        raise ValueError('应用文件与目标机型或版本不符')
    entries[filename]=data
entries['SHA256SUMS']=''.join(sha256(blob).hexdigest()+'  '+name+'\n'
                               for name,blob in entries.items()).encode()
target=delivery/'Studio-EVT3-Display-Apps.zip'
with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=7) as z:
    for name,blob in entries.items():
        z.writestr(name,blob)
with zipfile.ZipFile(target) as z:
    assert not z.testzip() and len(z.infolist())==4
    for name,blob in entries.items():
        assert z.read(name)==blob
print(target.name,target.stat().st_size)
