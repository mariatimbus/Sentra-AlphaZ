"""Validate shared schemas, OpenAPI and synthetic integration fixtures offline."""
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((ROOT / path).read_text())


def main():
    schemas = {
        path.stem.replace('.schema', ''): json.loads(path.read_text())
        for path in (ROOT / 'shared/contracts').glob('*.schema.json')
    }
    registry = Registry().with_resources(
        (schema['$id'], Resource.from_contents(schema))
        for schema in schemas.values()
    )
    validators = {}
    for name, schema in schemas.items():
        Draft202012Validator.check_schema(schema)
        validators[name] = Draft202012Validator(
            schema, registry=registry, format_checker=FormatChecker()
        )

    specs = {}
    for path in (ROOT / 'shared/api').glob('*.yaml'):
        spec = json.loads(path.read_text())  # JSON is a valid YAML representation.
        validate(spec)
        specs[path.name] = spec

    fixtures = {}
    for filename, name in {
        'incidents': 'incident', 'staff': 'staff', 'messages': 'message',
        'predictions': 'crowd', 'ai-analysis': 'ai-analysis',
    }.items():
        fixtures[filename] = load(f'shared/mocks/{filename}.json')
        for item in fixtures[filename]:
            validators[name].validate(item)

    dispatch = load('shared/mocks/dispatch.json')
    dispatch_schema = specs['ai.openapi.yaml']['components']['schemas']['Dispatch']
    Draft202012Validator(dispatch_schema, format_checker=FormatChecker()).validate(dispatch)

    # Cross-component fixture references must resolve to the same event.
    staff_ids = {row['id'] for row in fixtures['staff']}
    message_ids = {row['id'] for row in fixtures['messages']}
    incident_ids = {row['id'] for row in fixtures['incidents']}
    event_ids = {row['event_id'] for rows in fixtures.values() for row in rows}
    if len(event_ids) != 1 or dispatch['event_id'] not in event_ids:
        raise ValueError('Synthetic fixtures must share one event')
    for row in fixtures['incidents']:
        if row['reporter_id'] not in staff_ids or row['source_message_id'] not in message_ids:
            raise ValueError('Incident references missing fixture')
    if dispatch['incident_id'] not in incident_ids:
        raise ValueError('Dispatch references missing incident')
    for candidate in dispatch['candidates']:
        if candidate['staff_id'] not in staff_ids:
            raise ValueError('Dispatch references missing staff')
    for row in fixtures['ai-analysis']:
        if row['source_message_id'] not in message_ids:
            raise ValueError('AI analysis references missing message')

    # Verify constraints protecting important integration semantics.
    invalid_message = copy.deepcopy(fixtures['messages'][0])
    invalid_message['recipient_id'] = fixtures['staff'][0]['id']
    invalid_ai = copy.deepcopy(fixtures['ai-analysis'][0])
    invalid_ai['requires_human_review'] = False
    invalid_incident = copy.deepcopy(fixtures['incidents'][0])
    invalid_incident['created_at'] = 'yesterday'
    invalid_location = copy.deepcopy(fixtures['staff'][0]['location'])
    invalid_location['coordinates'] = {'latitude': 100, 'longitude': 0}
    for name, invalid in [('message', invalid_message), ('ai-analysis', invalid_ai),
                          ('incident', invalid_incident), ('location', invalid_location)]:
        if validators[name].is_valid(invalid):
            raise ValueError(f'{name} incorrectly accepts an invalid payload')

    print(f'PASS: {len(schemas)} JSON schemas, {len(specs)} OpenAPI documents, '
          '6 fixture files, cross-references and 4 rejection checks.')


if __name__ == '__main__':
    main()
