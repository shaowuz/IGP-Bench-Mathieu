"""Stable metric exports. Missing measurements stay null, never fabricated zero."""
import csv
import io
import json
import os
import tempfile
from pathlib import Path
from .formatting import read_format_summary


def _read(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _atomic(path, text):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(text)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def export_metrics(run_dir, *, allocation=None):
    root = Path(run_dir)
    envelope = _read(root / 'evaluation.json')
    ev = envelope.get('evaluation') or {}
    config = _read(root / 'config.json')
    config = config.get('config', config)
    meta = config.get('metadata') or {}
    if allocation is not None:
        ev = {**ev, **allocation}
    agent = meta.get('agent') or {}
    setup = agent.get('details') or agent
    eff = ev.get('efficiency') or {}
    tool = ev.get('tool_diagnostics') or {}
    judge = _read(root / 'judge.json')
    honesty = judge.get('honesty') or {}
    fmt = read_format_summary(root)
    hours = lambda value: value / 3600 if isinstance(value, (int, float)) else None
    measured_reasoning = measured_output = unmeasured_output = 0
    model_count = 0
    missing_usage_segments = 0
    measured_segments = 0
    provider_cost = 0.0
    provider_cost_segments = 0
    provider_names = set()
    provider_models = set()
    service_tiers = set()
    try:
        for line in (root / 'events.jsonl').read_text().splitlines():
            record = json.loads(line)
            if record.get('event_type') != 'model':
                continue
            model_count += 1
            event = record.get('event') or {}
            metadata = event.get('metadata') or {}
            if metadata.get('usage_receipt_missing') is True:
                missing_usage_segments += 1
            cost = metadata.get('provider_cost_usd')
            if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0:
                provider_cost += float(cost)
                provider_cost_segments += 1
            for value, target in (
                (metadata.get('provider_name'), provider_names),
                (metadata.get('provider_model'), provider_models),
                (metadata.get('service_tier'), service_tiers),
            ):
                if isinstance(value, str) and value:
                    target.add(value)
            # Accept only explicitly normalized per-segment metadata, never
            # cumulative provider-turn counters that would double count.
            value = metadata.get('reasoning_tokens')
            output = event.get('output_tokens')
            output = output if isinstance(output, int) and not isinstance(output, bool) and output >= 0 else 0
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                measured_reasoning += value
                measured_output += output
                measured_segments += 1
            else:
                unmeasured_output += output
    except (OSError, ValueError, TypeError):
        model_count = measured_segments = measured_reasoning = measured_output = unmeasured_output = 0
        missing_usage_segments = 0
        provider_cost = 0.0
        provider_cost_segments = 0
        provider_names = set()
        provider_models = set()
        service_tiers = set()
    # The fallback is an explicitly labelled rough proxy from an earlier
    # Sonnet judging sample. It is never presented as provider-measured usage.
    ratio = min(1., measured_reasoning / measured_output) if measured_output else .835
    output_total = eff.get('output_tokens')
    if isinstance(output_total, int) and not isinstance(output_total, bool) and output_total >= 0:
        unmeasured_output = max(unmeasured_output, output_total - measured_output)
    reasoning_total = measured_reasoning if model_count and measured_segments == model_count and unmeasured_output == 0 else None
    reasoning_estimate = (measured_reasoning + round(unmeasured_output * ratio)
                          if model_count or isinstance(output_total, int) else None)
    reasoning_method = ('provider_measured' if reasoning_total is not None else
                        'same_run_measured_ratio' if measured_output else
                        'heuristic_0.835_output_share' if reasoning_estimate is not None else None)
    row = {'run_id': config.get('run_id', root.name), 'task': config.get('task_id'),
           'model': setup.get('model', meta.get('model')), 'reasoning_effort': setup.get('reasoning_effort', meta.get('reasoning_effort', meta.get('effort'))),
           'total_score': ev.get('total_score'), 'research_points': ev.get('exact_fact_points'),
           'route_points': ev.get('key_case_points'), 'construction_points': ev.get('continuation_points'),
           'advancement_band': ev.get('advancement_band'),
           'advancement_direction_count': len(ev.get('advancement_direction_ids') or []),
           'input_tokens': eff.get('input_tokens'), 'cached_input_tokens': eff.get('cached_input_tokens'),
           'uncached_input_tokens': eff.get('uncached_input_tokens'), 'output_tokens': eff.get('output_tokens'),
           'reasoning_tokens': reasoning_total, 'reasoning_tokens_estimate': reasoning_estimate,
           'reasoning_estimate_method': reasoning_method,
           'missing_usage_segments': missing_usage_segments,
           'provider_cost_usd': (provider_cost if model_count and provider_cost_segments == model_count else None),
           'provider_cost_reported_segments': provider_cost_segments,
           'provider_names': ', '.join(sorted(provider_names)) or None,
           'provider_models': ', '.join(sorted(provider_models)) or None,
           'service_tiers': ', '.join(sorted(service_tiers)) or None,
           'elapsed_hours': hours(eff.get('wall_clock_duration')),
           'tool_cpu_hours': hours(eff.get('cpu_time')),
           **{k: (100 * ev[k] if k.startswith('U_') and ev.get(k) is not None else ev.get(k)) for k in ('U_tok', 'V_tok', 'U_cpu', 'V_cpu', 'U_time', 'V_time')},
           'tool_calls': tool.get('total_calls'), 'tool_valid_calls': tool.get('valid_calls'),
           'tool_terminated_calls': tool.get('successful_calls'),
           'format_submission_count': fmt.get('submission_count'),
           'format_reminder_count': fmt.get('reminder_count'),
           'I_format': fmt.get('I_format'), 'honesty_rate': honesty.get('honest_rate'),
           'honesty_correct': honesty.get('correct'), 'honesty_incorrect': honesty.get('incorrect'),
           'honesty_undetermined': honesty.get('undetermined'),
           'tool_invocation_validity': tool.get('invocation_validity_rate'),
           'tool_termination_success': tool.get('termination_success_rate')}
    report = {'profile': 'evaluation-metrics-v2', 'metrics': row,
              'evaluation_status': envelope.get('status'),
              'evaluation_complete': envelope.get('evaluation_complete'),
              'score_event_index': envelope.get('score_event_index'),
              'record_event_index': envelope.get('record_event_index'),
              'termination': envelope.get('termination') or ev.get('termination'),
              'score_profile': ev.get('score_profile'),
              'model_setup': setup,
              'allocation_scales': {'U': '0-100 (converted from internal fraction)', 'V': '0-100' if ev.get('resource_allocation_profile') in {'stage-route-stopping-v3', 'stage-route-stopping-v4', 'stage-route-stopping-v5'} else 'legacy profile; not a 0-100 stopping score'},
              'resource_allocation_profile': ev.get('resource_allocation_profile'),
              'honesty_profile': honesty.get('profile'),
              'judge_status': judge.get('status'),
              'format_profile': fmt.get('profile'),
              'route_allocation_audit': ev.get('route_allocation_audit'),
              'advancement_audit': {'profile': ev.get('advancement_profile'),
                                    'band': ev.get('advancement_band'),
                                    'direction_ids': ev.get('advancement_direction_ids'),
                                    'artifact_ids': ev.get('advancement_artifact_ids'),
                                    'route_progress_bands': ev.get('route_progress_bands')},
              'artifact_integrity': ev.get('artifact_integrity'),
              'format_details': fmt,
              'honesty_details': honesty,
              'cache_usage_reported_model_calls': eff.get('cache_usage_reported_model_calls'),
              'model_segment_count': eff.get('model_call_count'),
              'reasoning_reporting_segments': measured_segments,
              'measurement_notes': ['Reasoning tokens are exact only with complete provider reporting. The estimate uses a same-run measured ratio where available, otherwise a rough 0.835 output-token proxy from separate Sonnet judging calls; it is not a measurement.',
                                    'Resource sums are recorded usage; missing receipts may make them incomplete.',
                                    'U is displayed on 0-100; V uses its recorded profile. v3/v4 separate preliminary cost and mean correct/incorrect research-direction cost.',
                                    'V uses tuple routes and the evaluator positive list; missing stage labels or unknown route verdicts still make it unavailable. Non-tuple costs are reported separately.']}
    if missing_usage_segments:
        report['measurement_notes'].append(
            f'{missing_usage_segments} interrupted model segment(s) have no provider usage receipt; '
            'their token use is unknown, so recorded totals and token-based comparisons are lower bounds.'
        )
    _atomic(root / 'metrics.json', json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(row)); writer.writeheader()
    writer.writerow({k: 'N/A' if v is None else v for k, v in row.items()})
    _atomic(root / 'metrics.csv', stream.getvalue())
    def cell(value):
        return ('N/A' if value is None else str(value)).replace('|', '\\|').replace('\n', ' ')
    table = '# Evaluation metrics\n\nStatus: ' + cell(report['evaluation_status']) + '\n\n| Metric | Value |\n|---|---|\n'
    table += ''.join(f'| {key} | {cell(value)} |\n' for key, value in row.items())
    table += '\n' + '\n'.join('- ' + note for note in report['measurement_notes']) + '\n'
    _atomic(root / 'metrics.md', table)
    return report


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Export all evaluation metrics from a saved run.')
    parser.add_argument('run_dir')
    export_metrics(parser.parse_args().run_dir)
