from pathlib import Path
import control
import uuid

root = Path('/exports/recovered')
data = root / 'data-1'
data.mkdir(parents=True)
(data / 'evidence').write_text('volume-restore-ok')
(root / 'restored-manifest.json').write_text('{}')
result = control.req('provision', {'id': uuid.uuid4().hex, 'target': root.name, 'index': 1})
print(result['volume'])
