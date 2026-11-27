"""Inspect PyAV capture capabilities without opening the desktop."""
import importlib
import json
import platform
import sys

result = {'python':sys.executable, 'platform':platform.platform(), 'packages':{}, 'missing':[]}
for name in ('av', 'numpy', 'PIL'):
    try:
        module = importlib.import_module(name)
        result['packages'][name] = module.__version__
    except ImportError:
        result['missing'].append(name)
if 'av' not in result['missing']:
    import av
    result['capabilities'] = {
        'lavfi': 'lavfi' in av.formats_available,
        'ddagrab': 'ddagrab' in av.filter.filters_available,
        'h264_nvenc': 'h264_nvenc' in av.codecs_available,
        'libx264': 'libx264' in av.codecs_available,
    }
    result['missing'].extend(k for k,v in result['capabilities'].items() if not v)
result['capture_ready_by_registration'] = sys.platform == 'win32' and not result['missing']
print(json.dumps(result, indent=2))
sys.exit(0 if result['capture_ready_by_registration'] else 1)
