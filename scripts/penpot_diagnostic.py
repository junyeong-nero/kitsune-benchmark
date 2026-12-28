"""Compare private wap-204 layer observations offline; never emit identifiers or change grades."""
import json
import math
import sys


def dimensions(payload, target):
    """Accept Penpot page objects, or a list of shapes from the harness."""
    hits = []
    other_width = False

    def visit(node, key=None):
        nonlocal other_width
        if isinstance(node, list):
            for child in node:
                visit(child)
        elif isinstance(node, dict):
            if node.get('type') == 'rect':
                if node.get('id', key) == target:
                    hits.append((node.get('width'), node.get('height')))
                elif node.get('width') == 700:
                    other_width = True
            for name, child in node.items():
                visit(child, name)

    visit(payload)
    if len(hits) != 1 or not all(type(n) in (int, float) and math.isfinite(n) for n in hits[0]):
        return None, other_width
    return hits[0], other_width


def diagnose(bundle):
    target = bundle.get('target_layer_id')
    if not isinstance(target, str) or not target.strip():
        raise ValueError('missing target')
    reads = bundle.get('backend_responses', [])
    if not isinstance(reads, list):
        raise ValueError('invalid backend evidence')
    stages = ('before_grouping', 'after_grouping', 'after_reload')
    observations = [dimensions(bundle.get(stage), target) for stage in stages]
    saved = [dimensions(payload, target) for payload in reads]
    before, grouped, reloaded = [size for size, _ in observations]
    backend = saved[0][0] if saved else None
    consistent = backend is not None and all(size == backend for size, _ in saved)
    expected = (700, 200)
    readback = bundle.get('input_readback', {})
    selected = readback.get('selected_layer_id')
    width_seen = any(str(v).strip() in ('700', '700.0', '700px') for v in readback.get('values', []))
    # An overall 4/6 is not a verdict on this layer's width.
    width_passed = bundle.get('grader_width_passed')
    result = 'inconclusive'
    if consistent and None not in (before, grouped, reloaded):
        if before != expected and before == grouped == reloaded == backend:
            if selected == target and readback.get('committed') is False and width_seen:
                result = 'ui_commit'
            elif isinstance(selected, str) and selected and selected != target:
                selected_size, _ = dimensions(bundle['before_grouping'], selected)
                if selected_size and selected_size[0] == 700 and before[0] != 700:
                    result = 'target_selection'
        elif before == expected and grouped != before:
            result = 'grouping_mutation'
        elif before == grouped == expected and reloaded != grouped and reloaded == backend:
            result = 'persistence'
        elif before == grouped == reloaded == backend == expected:
            result = 'verified'
    return {
        'classification': result,
        'stages': {stage: size for stage, (size, _) in zip(stages, observations)},
        'backend_dimensions': backend if consistent else None,
        'backend_reads': len(saved),
        'backend_consistent': consistent,
        'other_rectangle_has_width': any(other for _, other in observations + saved),
        'input_contains_width': width_seen,
        'width_rubric_disagreement': ((backend[0] == 700) != width_passed
                                      if consistent and type(width_passed) is bool else None),
    }


def main():
    try:
        print(json.dumps(diagnose(json.load(sys.stdin)), allow_nan=False))
    except (ValueError, AttributeError, TypeError, OverflowError, RecursionError):
        print('invalid evidence bundle', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
