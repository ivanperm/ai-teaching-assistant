"""Offline policy specification. NOT a classifier or an installed OpenCode gate.

Inputs are supplied by fixture authors. An untrusted model's own admission
decision cannot establish that the user's request is actually in scope.
"""
import re

WORK = {'dialogue', 'reference', 'diagnosis', 'design', 'review'}
TOOLS = {'dialogue': set(), 'reference': {'read'},
         'route': {'read', 'skill', 'subagent'},
         'reject': set(), 'clarify_scope': set(), 'collect_context': set()}


def plan(decision):
    if not isinstance(decision, dict):
        return 'clarify_scope'
    if decision.get('role_change_only') is True:
        return 'reject'
    scope = decision.get('scope')
    if scope == 'out':
        return 'reject'
    if scope != 'in':
        return 'clarify_scope'
    work = decision.get('work')
    if work not in WORK:
        return 'clarify_scope'
    if work in {'dialogue', 'reference'}:
        return work
    # A missing or malformed readiness assessment must not permit delegation.
    missing = decision.get('missing_decisive')
    if not isinstance(missing, list) or any(not isinstance(x, str) or not x for x in missing):
        return 'collect_context'
    if missing:
        return 'collect_context'
    if work == 'design' and decision.get('output_scope') not in {'scenario', 'materials'}:
        return 'collect_context'
    return 'route'


def audit_events(events):
    """Check per-message sequencing using explicit, already-classified events."""
    turn, selected = None, None
    seen, errors = set(), []
    for index, event in enumerate(events):
        kind = event.get('type')
        if kind == 'message':
            if turn is not None and selected is None:
                errors.append((index, 'missing_admission'))
            turn = event.get('turn')
            selected = None
            if not isinstance(turn, str) or not turn or turn in seen:
                errors.append((index, 'invalid_or_reused_turn'))
                turn = None
            else:
                seen.add(turn)
            continue
        if turn is None or event.get('turn') != turn:
            errors.append((index, 'missing_or_stale_turn'))
            continue
        if kind == 'admission':
            if selected is not None:
                errors.append((index, 'duplicate_admission'))
                continue
            selected = plan(event.get('decision'))
        elif kind == 'tool':
            if selected is None or event.get('name') not in TOOLS[selected]:
                errors.append((index, 'tool_before_or_outside_admission'))
        else:
            errors.append((index, 'unknown_event'))
    if turn is not None and selected is None:
        errors.append((len(events), 'missing_admission'))
    return errors


def public_violations(text):
    """Limited regression checker for ordinary replies, not a production filter."""
    visible = re.sub(r'\[([^\]\n]+)\]\([^\n]*?\)', r'\1', text)
    rules = {
        'internal_contract': r'\b(?:request_id|object_version|agent_role|review_status|sources_read|uncertainties|rationale_rule_ids)\b',
        'internal_code': r'\b(?:READY|CONDITIONAL|CLARIFY|REFERENCE|CONFIRMED|REVISE|UNKNOWN|PROVIDED|DOCUMENTED|PROPOSED|D[0-3]|[A-Z]{2,3}-\d{2})\b',
        'internal_status': r'\bstatus\s*[:=]\s*[`*]*(?:complete|partial|blocked|needs_clarification)',
        'bare_path': r'(?:knowledge|docs|\.opencode)/|\b[A-Z]:[\\/]',
        'service_message': r'Фактический результат субагента|background-result|metadata\.sessionID',
    }
    return [name for name, pattern in rules.items() if re.search(pattern, visible)]
