"""Settings of the built-in nodes, as Pydantic models."""

from __future__ import annotations

from enum import Enum
from typing import Any, ClassVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)

from workflow_core.processors import HttpMethod, Operator
from workflow_core.validation import NodeParams


class FieldType(str, Enum):
    STR = "str"
    INT = "int"
    FLOAT = "float"
    BOOL = "bool"


class OperationType(str, Enum):
    WRITE = "write"
    READ = "read"
    DELETE = "delete"


_NUMERIC = frozenset({FieldType.INT, FieldType.FLOAT})
_NO_VALUE = frozenset({Operator.EXISTS, Operator.NOT_EXISTS})
_LIST_VALUE = frozenset({Operator.IN, Operator.NOT_IN})


class FieldRules(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    type: FieldType | None = None
    required: StrictBool = True
    min: StrictFloat | None = None  # StrictFloat accepts ints but not numeric strings
    max: StrictFloat | None = None
    min_length: StrictInt | None = Field(default=None, ge=0)
    max_length: StrictInt | None = Field(default=None, ge=0)
    enum: list[Any] | None = None  # Any: allowed values follow the field's own type

    @model_validator(mode="after")
    def _limits_apply(self) -> FieldRules:
        if self.type not in _NUMERIC and (self.min is not None or self.max is not None):
            raise ValueError("'min' and 'max' need type 'int' or 'float'")
        if self.type != FieldType.STR and (
            self.min_length is not None or self.max_length is not None
        ):
            raise ValueError("'min_length' and 'max_length' need type 'str'")
        for low, high in ((self.min, self.max), (self.min_length, self.max_length)):
            if low is not None and high is not None and low > high:
                raise ValueError(f"the minimum {low:g} is above the maximum {high:g}")
        return self


class UIFieldRules(FieldRules):
    label: StrictStr | None = None  # passed to the template


class FormParams(NodeParams):
    fields: dict[str, FieldRules] = Field(min_length=1)
    source: StrictStr = "input"


class UIParams(NodeParams):
    always_routed: ClassVar[frozenset[str]] = frozenset({"render"})
    may_be_routed: ClassVar[frozenset[str]] = frozenset({"error", "submitted", "failure"})

    template: StrictStr = Field(min_length=1)
    partial_template: StrictStr | None = None
    fields: dict[str, UIFieldRules] = Field(default_factory=dict)
    source: StrictStr = "input"

    def required_routes(self) -> frozenset[str]:
        # A page without fields is only shown, so nothing is submitted from it.
        return self.always_routed | {"error", "submitted"} if self.fields else self.always_routed


class DecisionParams(NodeParams):
    always_routed: ClassVar[frozenset[str]] = frozenset({"true", "false"})

    key: StrictStr = Field(min_length=1)
    operator: Operator = Operator.EQ
    value: Any = None  # Any: compared against caller-defined context data

    @field_validator("key")
    @classmethod
    def _key_is_top_level(cls, key: str) -> str:
        if "." in key:
            raise ValueError("a decision reads top-level keys only; copy it with 'transform' first")
        return key

    @model_validator(mode="after")
    def _value_fits_operator(self) -> DecisionParams:
        if self.operator in _NO_VALUE:
            return self
        if "value" not in self.model_fields_set:
            raise ValueError(f"operator '{self.operator.value}' needs a 'value'")
        if self.operator in _LIST_VALUE and not isinstance(self.value, (list, tuple, set)):
            raise ValueError(f"operator '{self.operator.value}' needs a list as its 'value'")
        return self


class HTTPParams(NodeParams):
    url: StrictStr = Field(min_length=1)
    method: HttpMethod = HttpMethod.GET
    body_key: StrictStr | None = None
    response_key: StrictStr = "http_response"
    headers: dict[str, StrictStr] | None = None

    @field_validator("method", mode="before")
    @classmethod
    def _any_case(cls, method: Any) -> Any:  # Any: raw input, checked by the field's own type
        return method.upper() if isinstance(method, str) else method


class TransformParams(NodeParams):
    mapping: dict[str, StrictStr] = Field(min_length=1)


class PersistParams(NodeParams):
    operation: OperationType = OperationType.WRITE
    key: StrictStr = Field(min_length=1)
    data_key: StrictStr = "validated"
    output_key: StrictStr = "record"


class ResponseParams(NodeParams):
    status: StrictInt = Field(default=200, ge=100, le=599)
    include: list[StrictStr] | None = None
