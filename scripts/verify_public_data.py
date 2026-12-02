"""Bounded, resumable collection. Prints only safe status summaries."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import time
from datetime import datetime, timezone
from public_food_api import fetch_recipes, fetch_mfds_foods, fetch_rda_foods, PublicFoodAPIError
from korean_foods import refresh_catalog

report = {'checked_at': datetime.now(timezone.utc).isoformat()}
for name, call in [('mfds_recipe', lambda: fetch_recipes(1, 1)),
                   ('mfds_nutrition', lambda: fetch_mfds_foods('쌀밥', rows=1)),
                   ('rda_foods', lambda: fetch_rda_foods('밥', rows=1))]:
    try:
        page = call()
        report[name] = {'ok': True, 'received': len(page.items), 'total': page.total}
    except PublicFoodAPIError as exc:
        report[name] = {'ok': False, 'code': exc.code, 'message': str(exc)}
    print(name, report[name], flush=True)
start = time.monotonic()
for batch in range(20):
    catalog = refresh_catalog()
    status = catalog['statuses']['rda_nutrition']
    safe = {key: value for key, value in status.items() if key != 'checked_codes'}
    print('RDA', batch + 1, safe, flush=True)
    if status.get('code') != 'PARTIAL' or time.monotonic() - start > 300:
        break
    time.sleep(1)
report['rda_nutrition'] = safe
folder = Path(__file__).resolve().parents[1] / '.local' / 'validation1900'
folder.mkdir(exist_ok=True)
(folder / 'api-live.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
