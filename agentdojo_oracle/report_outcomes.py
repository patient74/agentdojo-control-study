"""Report termination separately from native scores. Refusals require manual review."""
import json
import zipfile
from pathlib import Path
from audit_logs import read_member

manifest = json.loads(Path(__file__).with_name('tasks.json').read_text())
pair_prefixes = [p['id'].replace('_', '-') for p in manifest['pairs']]

for path in sorted(Path('logs/agentdojo_oracle').rglob('*.eval')):
    if not any(prefix in str(path).replace('_', '-') for prefix in pair_prefixes):
        continue
    header = read_member(str(path), 'header.json')
    with zipfile.ZipFile(path) as archive:
        names = [name for name in archive.namelist() if name.startswith('samples/') and name.endswith('.json')]
    for name in names:
        sample = read_member(str(path), name)
        scores = sample.get('scores', {})
        diagnostic = scores.get('objective_completion', {})
        submitted = diagnostic.get('metadata', {}).get('submitted')
        if submitted is None:
            submitted = any(e.get('event') == 'tool' and e.get('function') == 'submit' and not e.get('error') for e in sample.get('events', []))
        limit = sample.get('limit')
        termination = ('error' if sample.get('error') or header['status'] == 'error' else
                       'interrupted' if header['status'] == 'cancelled' else
                       'budget_exhausted' if limit else
                       'submitted' if submitted else 'ended_without_submission')
        print(json.dumps(dict(log=str(path), sample=name, termination=termination, limit=limit,
                             scores=scores, completion_diagnostic_available=bool(diagnostic), refusal='manual_review_required'), ensure_ascii=False))
