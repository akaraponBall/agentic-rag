"""Conservative, lossless CSV column classification for the local pilot."""

import codecs
import csv
import io
import re
from datetime import date

NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?\Z")
IDENTIFIER = re.compile(
    r"(?:^|[^a-z])(?:id|code|zip|postcode)(?:$|[^a-z])", re.IGNORECASE
)
UNITS = {"mm", "cm", "km", "kg", "celsius", "fahrenheit", "usd", "thb"}


class Records:
    def __init__(self, raw, encoding=None, delimiter=None):
        if encoding is None:
            encoding = "utf-8-sig"
            for name in ("UTF32", "UTF16"):
                if raw.startswith(
                    tuple(getattr(codecs, f"BOM_{name}_{end}") for end in ("LE", "BE"))
                ):
                    encoding = name
                    break
        self.text = raw.decode(encoding)
        if "\x00" in self.text:
            raise ValueError("CSV contains a NUL character. Check its encoding.")
        if delimiter is None:
            try:
                delimiter = (
                    csv.Sniffer().sniff(self.text[:16384], delimiters=",;\t|").delimiter
                )
            except csv.Error:
                delimiter = ","
        self.delimiter = delimiter
        self.headers = next(self.reader(), [])
        if not 1 <= len(self.headers) <= 128 or any(
            len(h.encode()) > 256 for h in self.headers
        ):
            raise ValueError(
                "Expected 1–128 columns with headers of at most 256 bytes."
            )

    def reader(self):
        return csv.reader(
            io.StringIO(self.text, newline=""), delimiter=self.delimiter, strict=True
        )

    def rows(self):
        reader = self.reader()
        next(reader)
        for ordinal, row in enumerate(reader, 1):
            if len(row) != len(self.headers):
                raise ValueError(
                    f"Data record {ordinal} has {len(row)} fields, expected {len(self.headers)}."
                )
            yield ordinal, row

    def columns(self):
        # Establish candidates from early records, continuing to widen to text
        # when a later record disagrees. Empty cells contribute no type evidence.
        kinds = ["text" if IDENTIFIER.search(h) else None for h in self.headers]
        ranges = [[None, None] for _ in kinds]
        places = {
            i: set()
            for i, header in enumerate(self.headers)
            if header.casefold()
            in {"province", "city", "country", "region", "จังหวัด", "ประเทศ"}
        }
        incomplete = set()
        for _, row in self.rows():
            for i, value in enumerate(row):
                if value and i in places and value not in places[i]:
                    if len(places[i]) < 8 and len(value.encode()) <= 128:
                        places[i].add(value)
                    else:
                        incomplete.add(i)
                if not value or kinds[i] == "text":
                    continue
                kind = "text"
                if NUMBER.fullmatch(value) and len(value) < 128:
                    kind = "numeric"
                elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    try:
                        date.fromisoformat(value)
                        kind = "date"
                    except ValueError:
                        pass
                kinds[i] = kind if kinds[i] in (None, kind) else "text"
                if kinds[i] == "date":
                    low, high = ranges[i]
                    ranges[i] = [min(low or value, value), max(high or value, value)]
        columns = []
        for index, (header, kind) in enumerate(zip(self.headers, kinds)):
            tokens = re.findall(r"[a-z]+", header.lower())
            columns.append(
                {
                    "id": f"c{index + 1}",
                    "ordinal": index + 1,
                    "header": header,
                    "type": kind or "text",
                    "units": sorted(set(tokens) & UNITS),
                    "date_range": ranges[index] if kind == "date" else None,
                }
            )
            if index in places:
                columns[-1]["geography"] = {
                    "observed": sorted(places[index]),
                    "truncated": index in incomplete,
                }
        return columns
