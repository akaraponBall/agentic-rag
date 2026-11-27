"""Compile the finite analytical request language against a resolved schema."""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .catalog import reader, table


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Filter(Spec):
    column: str
    op: Literal["eq", "ne", "gt", "ge", "lt", "le", "is_null", "is_present"]
    value: str | None = Field(max_length=256)


class Statistic(Spec):
    operation: Literal["count", "sum", "avg", "min", "max"]
    column: str | None


class Measure(Spec):
    left: Statistic
    operator: Literal["+", "-", "*", "/"] | None
    right: Statistic | None


class Query(Spec):
    columns: list[str] = Field(
        max_length=16,
        description="Projected column IDs. Group by these when measures are present.",
    )
    filters: list[Filter] = Field(max_length=8, description="AND conditions.")
    measures: list[Measure] = Field(
        max_length=8,
        description="Output IDs are m1, m2, etc. COUNT with null column counts rows.",
    )
    order_by: str | None = Field(description="Projected column or measure ID.")
    descending: bool
    extreme: bool = Field(
        description="When true return all non-null rows tied for first under the specified ordering."
    )
    limit: int = Field(ge=1, le=100)


def compile_query(dataset, query):
    columns = {c["id"]: c["type"] for c in dataset["columns"]}

    def resolve(key):
        if key not in columns:
            raise ValueError("Unknown column ID.")
        return key

    def statistic(spec):
        if spec.operation == "count" and spec.column is None:
            return "COUNT(*)", "numeric"
        col = resolve(spec.column)
        kind = columns[col]
        if spec.operation in {"avg", "sum"} and kind != "numeric":
            raise ValueError("SUM and AVG require numeric columns.")
        return (
            f"{spec.operation.upper()}({col})",
            "numeric" if spec.operation == "count" else kind,
        )

    projections = [resolve(col) for col in query.columns]
    if len(projections) != len(set(projections)):
        raise ValueError("Duplicate projected column.")
    outputs = projections.copy()
    for number, measure in enumerate(query.measures, 1):
        expr, kind = statistic(measure.left)
        if (measure.right is None) != (measure.operator is None):
            raise ValueError(
                "Arithmetic requires both an operator and right statistic."
            )
        if measure.right:
            right, right_kind = statistic(measure.right)
            if kind != "numeric" or right_kind != "numeric":
                raise ValueError("Arithmetic requires numeric operands.")
            if measure.operator == "/":
                right = f"NULLIF({right}, 0)"
            expr = f"({expr})::numeric {measure.operator} ({right})"
        outputs.append(f"m{number}")
        projections.append(f"{expr} AS m{number}")
    if not outputs:
        raise ValueError("Select a column or a measure.")
    if query.measures:
        projections.append("count(*) AS matched_records")
    else:
        projections.append("source_record")

    ops = {"eq": "=", "ne": "<>", "gt": ">", "ge": ">=", "lt": "<", "le": "<="}
    predicates, params = [], []
    for filt in query.filters:
        col = resolve(filt.column)
        if filt.op in {"is_null", "is_present"}:
            if filt.value is not None:
                raise ValueError("Presence tests require a null filter value.")
            predicates.append(
                f"{col} IS {'NOT ' if filt.op == 'is_present' else ''}NULL"
            )
        else:
            if filt.value is None:
                raise ValueError("Comparison filters require a value.")
            predicates.append(f"{col} {ops[filt.op]} %s::{columns[col]}")
            params.append(filt.value)
    sql = f"SELECT {', '.join(projections)} FROM {table(dataset['version'])}"
    if predicates:
        sql += " WHERE " + " AND ".join(predicates)
    if query.measures and query.columns:
        sql += " GROUP BY " + ", ".join(query.columns)
    stable = query.columns if query.measures else ["source_record"]
    key = query.order_by
    if key is not None and key not in outputs:
        raise ValueError("Ordering requires a selected column or measure ID.")
    if query.extreme:
        if key is None:
            raise ValueError("Extrema require an ordering.")
        func = "MAX" if query.descending else "MIN"
        sql = f"WITH results AS ({sql}) SELECT * FROM results WHERE {key}=(SELECT {func}({key}) FROM results)"
    order = (
        [key + (" DESC" if query.descending else " ASC") + " NULLS LAST"] if key else []
    )
    order.extend(col for col in stable if col != key)
    if order:
        sql += " ORDER BY " + ", ".join(order)
    return sql + " LIMIT %s", [*params, query.limit + 1]


def execute(catalog, version, query):
    with reader() as db:
        dataset = catalog.resolve(db, version)
        sql, params = compile_query(dataset, query)
        citation = {
            k: dataset[k] for k in ("path", "dataset_id", "version", "checksum")
        }
        citation["query"] = query.model_dump()
        keys = set(query.columns) | {f.column for f in query.filters}
        for measure in query.measures:
            keys.update(s.column for s in (measure.left, measure.right) if s)
        citation["headers"] = {
            c["id"]: c["header"] for c in dataset["columns"] if c["id"] in keys
        }
        result = {"citation": citation, "rows": [], "truncated": False}
        budget = 24000 - len(json.dumps(result, ensure_ascii=False).encode())
        if budget < 0:
            raise ValueError(
                "Citation exceeds the output budget. Select fewer columns or filters."
            )
        # Limit each serialized row on the server before sending it to Python.
        # Use a named cursor so a large projection never buffers the entire result.
        with db.cursor(name="csv_result") as cursor:
            cursor.execute(
                f"""SELECT CASE WHEN octet_length(row_to_json(r)::text)<=24000
                               THEN row_to_json(r)::text END FROM ({sql}) r""",
                params,
            )
            while row := cursor.fetchone():
                (payload,) = row
                if payload is None or len(result["rows"]) == query.limit:
                    result["truncated"] = True
                    break
                # Keep exact PostgreSQL decimals across JSON serialization.
                parsed = json.loads(payload, parse_float=str)
                budget -= len(json.dumps(parsed, ensure_ascii=False).encode()) + 2
                if budget < 0:
                    result["truncated"] = True
                    break
                result["rows"].append(parsed)
        return result
