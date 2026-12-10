# Filter CSV by Column Value

Filter a CSV file by a specific column value and output selected columns.

## Usage

```bash
# From project root
bash .claude/skills/filter-csv/filter-csv.sh <input.csv> <filter_column> <filter_value> <output_columns...> [output.csv]
```

Or source and use function:

```bash
source .claude/skills/filter-csv/filter-csv.sh
filter_csv "input.csv" "column_name" "value" "col1,col2,col3" "output.csv"
```

## Parameters

| Parameter | Description |
|-----------|-------------|
| `input.csv` | Path to source CSV |
| `filter_column` | Column name to filter by |
| `filter_value` | Value to match (exact, case-sensitive) |
| `output_columns` | Comma-separated list of columns to keep |
| `output.csv` | Optional output path (defaults to stdout) |

## Example

```bash
# Filter harihara.csv for Cluj initiere, keep name,email + add empty Prezenta
filter_csv "harihara.csv" "initiere" "Cluj" "name,email,Prezenta" "cluj_output.csv"
```

## Implementation

Pure Bash + Python one-liner. No dependencies beyond Python 3.