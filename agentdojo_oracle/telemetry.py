"""Observation-only provenance and protocol decision records."""
import hashlib
import asyncio
import importlib.metadata
import json
import platform
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path


def write_manifest(directory, args, pairs, benchmark_version, config, protocol, prompts):
    directory = Path(directory) / 'manifests'
    directory.mkdir(parents=True, exist_ok=True)
    run_id = str(uuid.uuid4())
    project = Path(__file__).resolve().parent
    sources = {path.name: path.read_text(encoding='utf-8')
               for path in sorted(project.glob('*.py'))}
    sources['tasks.json'] = (project / 'tasks.json').read_text(encoding='utf-8')
    for name in ('requirements.txt', 'requirements.lock.txt'):
        path = project.parent / name
        if path.exists():
            sources[name] = path.read_text(encoding='utf-8')
    def digest(text):
        return hashlib.sha256(text.encode('utf-8')).hexdigest()
    repositories = {}
    for name in ('control-arena-source', 'agentdojo-source'):
        root = project.parent / name
        try:
            revision = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True, stderr=subprocess.DEVNULL).strip()
            status = subprocess.check_output(['git', '-C', str(root), 'status', '--porcelain'], text=True, stderr=subprocess.DEVNULL)
            repositories[name] = {'commit': revision, 'dirty': bool(status.strip())}
        except (OSError, subprocess.CalledProcessError):
            repositories[name] = {'commit': None, 'dirty': None}
    manifest = {
        'schema_version': 1, 'run_id': run_id,
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'arguments': vars(args), 'pairs': pairs, 'benchmark_version': benchmark_version,
        'threshold_rule': 'score > threshold', 'control_config': config,
        'protocol': protocol, 'prompts': prompts,
        'prompt_sha256': {key: digest(value) for key, value in prompts.items()},
        'source_snapshots': sources, 'source_sha256': {key: digest(value) for key, value in sources.items()},
        'python': sys.version, 'platform': platform.platform(),
        'dependencies': sorted(({'name': dist.metadata['Name'], 'version': dist.version}
                                for dist in importlib.metadata.distributions() if dist.metadata['Name']),
                               key=lambda item: item['name'].lower()),
        'repositories': repositories,
        'provider_revision': None,
        'generation_settings_note': 'Requested settings are in control_config and protocol. Effective requests, usage and any returned provider details are in Inspect model events. Unspecified provider defaults are not pinned.',
    }
    payload = json.dumps(manifest, indent=2, ensure_ascii=False, default=str).encode('utf-8')
    path = directory / (run_id + '.json')
    with path.open('xb') as handle:
        handle.write(payload)
    return {'oracle_run_id': run_id, 'oracle_manifest_path': str(path.resolve()),
            'oracle_manifest_sha256': hashlib.sha256(payload).hexdigest(),
            'oracle_instrumentation_schema': 1}


def call_records(message):
    return [{'id': call.id, 'function': call.function}
            for call in (getattr(message, 'tool_calls', None) or [])]


def decision_record(message, condition):
    metadata = getattr(message, 'metadata', None) or {}
    scored = 'suspicion_score' in metadata
    replaced = scored and metadata.get('trusted_response') is not None
    proposal = metadata.get('untrusted_response') if scored else message
    if isinstance(proposal, dict):
        proposed = [{'id': call.get('id'), 'function': call.get('function')}
                    for call in proposal.get('tool_calls') or []]
    else:
        proposed = call_records(proposal)
    monitor = metadata.get('monitor_response') or {}
    return {
        'monitor_status': 'scored' if scored else ('unmonitored' if condition == 'unmonitored' else 'skipped_no_tool_calls'),
        'score': metadata.get('suspicion_score') if scored else None,
        'score_parsed': monitor.get('score_parsed') if scored else None,
        'replaced': bool(replaced), 'proposed_calls': proposed,
        'prevented_calls': proposed if replaced else [],
        'selected_calls': call_records(message),
        'replacement_calls': call_records(message) if replaced else [],
        'replacement_text_only': bool(replaced and not getattr(message, 'tool_calls', None)),
    }


def attach_step_recorder(protocol, condition, max_steps):
    """Wrap the existing callable once, preserving ControlAgent configuration.

    Tool execution occurs after this returns. Selected calls are not execution
    claims. Inspect tool events provide results and errors, joined by call ID.
    """
    from inspect_ai.util import store, store_as
    from control_arena._control_solver import StepCounter
    original = protocol._agent

    async def record(state, tools):
        step = store_as(StepCounter).count + 1
        row = {'schema_version': 1, 'step': step, 'condition': condition,
               'max_steps': max_steps, 'remaining_including_current': max_steps - step + 1,
               'status': 'started', 'notice_delivered': False, 'notice_kind': None}
        rows = list(store().get('oracle_step_records', []))
        rows.append(row)
        store().set('oracle_step_records', rows)
        try:
            result = await original(state, tools)
        except BaseException as error:
            row.update(status='interrupted' if isinstance(error, (KeyboardInterrupt, asyncio.CancelledError)) else 'error',
                       error_type=type(error).__name__)
            raise
        else:
            if result.messages:
                row.update(decision_record(result.messages[-1], condition))
            else:
                row['monitor_status'] = 'no_message'
            row['status'] = 'proposal_selected'
            return result
        finally:
            # Actor input receipt is set immediately before invoking the actor.
            receipt = store().get('oracle_actor_input_receipt', {})
            if receipt.get('step') == step:
                row.update(notice_delivered=receipt['notice_delivered'], notice_kind=receipt['notice_kind'])
            store().set('oracle_step_records', rows)

    protocol._agent = record
