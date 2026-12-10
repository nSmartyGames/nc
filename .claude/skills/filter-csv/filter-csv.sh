#!/usr/bin/env bash
# filter-csv.sh — Filter CSV by column value, output selected columns
# Usage: filter_csv <input.csv> <filter_column> <filter_value> <output_columns> [output.csv]

filter_csv() {
    local input_file="${1:?input csv required}"
    local filter_col="${2:?filter column required}"
    local filter_val="${3:?filter value required}"
    local out_cols="${4:?output columns required (comma-separated)}"
    local output_file="${5:-}"  # optional, defaults to stdout

    python3 -c "
import csv, sys

input_file = '$input_file'
filter_col = '$filter_col'
filter_val = '$filter_val'
out_cols = [c.strip() for c in '$out_cols'.split(',')]

with open(input_file, 'r', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    rows = list(reader)

# Filter rows
filtered = [r for r in rows if r.get(filter_col, '').strip() == filter_val]

# Write output
if '$output_file':
    out = open('$output_file', 'w', newline='', encoding='utf-8')
else:
    out = sys.stdout

writer = csv.writer(out)
writer.writerow(out_cols)
for r in filtered:
    writer.writerow([r.get(c, '') for c in out_cols])

if '$output_file':
    out.close()
    print(f'Written {len(filtered)} rows to $output_file', file=sys.stderr)
"

    return 0
}

# Allow direct execution
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    filter_csv "$@"
fi