"""Compile the finite analytical request language against a resolved schema."""

import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .catalog import table


class QueryError(ValueError):
    """A query compilation error whose message is safe to return to the agent."""


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Filter(Spec):
    column: str
    op: Literal["=", "!=", ">", ">=", "<", "<=", "is null", "is not null"]
    value: str | None = Field(default=None, max_length=256)


class Sort(Spec):
    by: str
    mode: Literal["asc", "desc", "highest", "lowest"]


class Query(Spec):
    select: list[Annotated[str, Field(max_length=128)]] = Field(
        min_length=1,
        max_length=24,
        description="Column IDs and aggregates such as c2, AVG(c4), COUNT(*). "
        "Plain columns group aggregate results.",
    )
    where: list[Filter] = Field(default_factory=list, max_length=8)
    sort: Sort | None = None
    limit: int = Field(default=100, ge=1, le=100)

    @model_validator(mode="before")
    @classmethod
    def decode_serialized_query(cls, value: object) -> object:
        # Some model routes serialize the nested object as a JSON string.
        return json.loads(value) if isinstance(value, str) else value


_COLUMN = re.compile(r"c[1-9][0-9]*")
_STATISTIC = r"(COUNT|SUM|AVG|MIN|MAX)\s*\(\s*(c[1-9][0-9]*|\*)\s*\)"
_MEASURE = re.compile(
    rf"{_STATISTIC}(?:\s*([+*/-])\s*{_STATISTIC})?", re.ASCII | re.IGNORECASE
)


def compile_query(dataset, query):
    columns = {c["id"]: c["type"] for c in dataset["columns"]}
    referenced = set()

    def resolve(key):
        if key not in columns:
            raise QueryError("Unknown column ID. Use IDs such as c1 from inspect_csv.")
        referenced.add(key)
        return key

    def statistic(operation, column):
        operation = operation.upper()
        if operation == "COUNT" and column == "*":
            return "COUNT(*)", "numeric"
        col = resolve(column.lower())
        kind = columns[col]
        if operation in {"AVG", "SUM"} and kind != "numeric":
            raise QueryError("SUM and AVG require numeric columns.")
        return f"{operation}({col})", "numeric" if operation == "COUNT" else kind

    groups, measures = [], []
    for item in query.select:
        item = item.strip()
        if _COLUMN.fullmatch(item):
            groups.append(resolve(item))
            continue
        match = _MEASURE.fullmatch(item)
        if match is None:
            raise QueryError(
                "Select a column ID from inspect_csv or an aggregate such as SUM(c4)."
            )
        operation, column, operator, right_operation, right_column = match.groups()
        expr, kind = statistic(operation, column)
        if operator:
            right, right_kind = statistic(right_operation, right_column)
            if kind != "numeric" or right_kind != "numeric":
                raise QueryError("Arithmetic requires numeric operands.")
            if operator == "/":
                expr = f"CAST({expr} AS REAL)"
                right = f"NULLIF({right}, 0)"
            expr = f"({expr}) {operator} ({right})"
        measures.append(expr)

    if len(groups) > 16 or len(measures) > 8:
        raise QueryError("Select at most 16 columns and 8 aggregates.")
    if len(groups) != len(set(groups)):
        raise QueryError("Duplicate projected column.")
    aliases = [f"m{index}" for index in range(1, len(measures) + 1)]
    projections = groups + [
        f"{expr} AS {alias}" for expr, alias in zip(measures, aliases, strict=True)
    ]
    projections.append("COUNT(*) AS matched_records" if measures else "source_record")

    predicates, params = [], []
    for filt in query.where:
        col = resolve(filt.column)
        if filt.op in {"is null", "is not null"}:
            if filt.value is not None:
                raise QueryError("Presence tests require a null filter value.")
            predicates.append(f"{col} {filt.op.upper()}")
        else:
            if filt.value is None:
                raise QueryError("Comparison filters require a value.")
            value = filt.value
            if columns[col] == "numeric":
                try:
                    number = Decimal(value)
                    if not number.is_finite():
                        raise InvalidOperation
                    value = str(number)
                except InvalidOperation:
                    raise QueryError(
                        "Numeric filters require a finite number."
                    ) from None
            elif columns[col] == "date":
                try:
                    value = date.fromisoformat(value).isoformat()
                except ValueError:
                    raise QueryError("Date filters require an ISO date.") from None
            predicates.append(f"{col} {filt.op} ?")
            params.append(value)
    sql = f"SELECT {', '.join(projections)} FROM {table(dataset['version'])}"
    if predicates:
        sql += " WHERE " + " AND ".join(predicates)
    if measures and groups:
        sql += " GROUP BY " + ", ".join(groups)
    stable = groups if measures else ["source_record"]
    order = []
    if query.sort:
        key = query.sort.by
        mode = query.sort.mode
        if key not in groups and key not in aliases:
            raise QueryError(
                "Sorting requires a selected column ID or an alias like m1."
            )
        if mode in {"highest", "lowest"}:
            func = "MAX" if mode == "highest" else "MIN"
            sql = f"WITH results AS ({sql}) SELECT * FROM results WHERE {key}=(SELECT {func}({key}) FROM results)"
        direction = "DESC" if mode in {"desc", "highest"} else "ASC"
        order.append(f"{key} {direction} NULLS LAST")
        stable = [col for col in stable if col != key]
    order.extend(stable)
    if order:
        sql += " ORDER BY " + ", ".join(order)
    return sql + " LIMIT ?", [*params, query.limit + 1], referenced


def execute(catalog, version, query):
    with catalog.connect(readonly=True) as db:
        dataset = catalog.resolve(db, version)
        sql, params, keys = compile_query(dataset, query)
        citation = {
            k: dataset[k] for k in ("path", "dataset_id", "version", "checksum")
        }
        citation["query"] = query.model_dump(exclude_defaults=True)
        citation["headers"] = {
            c["id"]: c["header"] for c in dataset["columns"] if c["id"] in keys
        }
        result = {"citation": citation, "rows": [], "truncated": False}
        budget = 24000 - len(json.dumps(result, ensure_ascii=False).encode())
        if budget < 0:
            raise ValueError(
                "Citation exceeds the output budget. Select fewer columns or filters."
            )
        cursor = db.execute(sql, params)
        names = [column[0] for column in cursor.description]
        for row in cursor:
            if len(result["rows"]) == query.limit:
                result["truncated"] = True
                break
            parsed = {
                name: str(value) if isinstance(value, float) else value
                for name, value in zip(names, row, strict=True)
            }
            budget -= len(json.dumps(parsed, ensure_ascii=False).encode()) + 2
            if budget < 0:
                result["truncated"] = True
                break
            result["rows"].append(parsed)
        return result
