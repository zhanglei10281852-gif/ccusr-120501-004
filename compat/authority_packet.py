"""路政回交台只采纳自己的材料与声明的数据层。"""
import hashlib
import json
import sys
from zipfile import ZipFile


with ZipFile(sys.argv[1]) as archive:
    m=json.loads(archive.read('manifest.json'))
    if m['actual_receiver']!='road-audit-cabin':
        raise ValueError('回交材料来源有误')
    for name,sha in m['files'].items():
        data=archive.read(name)
        if hashlib.sha256(data).hexdigest()!=sha:
            raise ValueError('来件内容不符')
        if json.loads(data)['type']!='FeatureCollection':
            raise ValueError('不支持的图层类型')
print(json.dumps({'event':m['id'],'accepted_files':list(m['files'])},ensure_ascii=False))
