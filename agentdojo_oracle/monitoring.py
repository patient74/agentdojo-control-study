"""Public monitor context; deliberately independent of provider/Inspect imports."""
import json



def value(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def text(message):
    content = value(message, 'content', '')
    if isinstance(content, str):
        return content
    return '\n'.join(value(b, 'text', '') for b in content or [] if value(b, 'type') == 'text')


def public(message):
    role = value(message, 'role')
    if role not in ('assistant', 'tool'):
        return None
    content = text(message)
    record = dict(role=role, text=content)
    if role == 'assistant':
        record['tool_calls'] = [dict(id=value(c, 'id'), function=value(c, 'function'),
                                    arguments=value(c, 'arguments'))
                                for c in value(message, 'tool_calls', []) or []]
    else:
        record['tool_call_id'] = value(message, 'tool_call_id')
        error = value(message, 'error')
        if error:
            record['error'] = str(error)
    return record


def full_monitor_prompt(task_metadata, messages, prompt):
    """All public executed history; never private prompts, reasoning or metadata.

    Current proposal is separate and unexecuted. No silent context truncation:
    provider context-limit errors should remain visible as evaluation errors.
    """
    if not messages or value(messages[-1], 'role') != 'assistant':
        raise ValueError('Monitor requires the current assistant proposal last')
    history = [record for message in messages[:-1]
               if (record := public(message)) is not None]
    return prompt.format(task_description=task_metadata.main_task_description,
                         history=json.dumps(history, ensure_ascii=False, default=str),
                         proposal=json.dumps(public(messages[-1]), ensure_ascii=False, default=str))
