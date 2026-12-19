"""Strict request models accept everything a JSON body can carry.

FastAPI hands Pydantic the parsed JSON body as Python data. In strict mode
Pydantic then refuses a string for a UUID, datetime or enum, and a list for
a set or tuple, so each such field must opt out with `Field(strict=False)`
(schemas._LAX, _JsonUuid, _JsonDatetime). FastAPI 0.115 accepted enum
strings in these models; 0.168 answers 422, which is how this was found.

The check is an allowlist: a field of any type not known to take JSON's own
values strictly fails until it is marked lax or added below.
"""

import inspect

import pytest
from pydantic import BaseModel

from openclef import schemas

# Core-schema nodes that strict validation accepts straight from json.loads():
# JSON's own types, containers and the wrappers Pydantic puts around fields.
# A strict float takes an int too.
STRICT_IS_FINE = {
    "str", "int", "float", "bool", "none", "any", "literal",
    "list", "dict", "nullable", "default", "union", "tagged-union",
    "model", "model-fields", "model-field", "definitions", "definition-ref",
    "function-after", "function-before", "function-wrap", "function-plain",
}

STRICT_MODELS = [
    model
    for _, model in inspect.getmembers(schemas, inspect.isclass)
    if issubclass(model, BaseModel) and model.model_config.get("strict")
]


def _refused_from_json(node, found):
    if isinstance(node, dict):
        kind = node.get("type")
        if isinstance(kind, str) and kind not in STRICT_IS_FINE and node.get("strict") is not False:
            found.append(f"{kind} {getattr(node.get('cls'), '__name__', '')}".strip())
        for value in node.values():
            _refused_from_json(value, found)
    elif isinstance(node, list):
        for value in node:
            _refused_from_json(value, found)
    return found


def test_there_are_strict_models_to_check():
    assert len(STRICT_MODELS) > 10


@pytest.mark.parametrize("model", STRICT_MODELS, ids=lambda m: m.__name__)
def test_every_field_takes_what_json_carries(model):
    assert _refused_from_json(model.__pydantic_core_schema__, []) == []


def test_parsed_json_still_validates_strictly():
    # The opt-out covers only those types: a number for a string stays refused.
    update = schemas.SetlistShareUpdate.model_validate({"permission": "view"})
    assert update.permission is schemas.SharePermission.VIEW
    with pytest.raises(ValueError):
        schemas.UserUpdate.model_validate({"email": 5})
