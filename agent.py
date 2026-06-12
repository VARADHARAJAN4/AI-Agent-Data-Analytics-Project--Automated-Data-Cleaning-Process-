"""
AI Data Cleaning Agent
======================
A single intelligent agent that automates every data-cleaning operation:
  • Missing value detection & imputation
  • Duplicate detection & removal
  • Irrelevant / wrong data-type values
  • Outlier detection & treatment
  • String normalisation (whitespace, case, special chars)
  • Date / numeric type coercion
  • Constant & near-constant column detection
  • Cardinality & uniqueness checks
  • Encoding & range validation
  • Auto-report generation (JSON + HTML)

Usage:
    python agent.py                        # interactive REPL
    python agent.py --file data.csv        # auto-clean a single file
    python agent.py --demo                 # generate demo data & clean it
"""

import os
import sys
import json
import logging
import argparse
import textwrap
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from anthropic import Anthropic
from dotenv import load_dotenv
import time

# ── load .env ────────────────────────────────────────────────────────────────
load_dotenv()

# ── logging ──────────────────────────────────────────────────────────────────
Path("logs").mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    handlers=[
        logging.FileHandler("logs/agent.log"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("DataCleaningAgent")


# ═══════════════════════════════════════════════════════════════════════════
#  TOOL DEFINITIONS  (sent to Claude as function-calling tools)
# ═══════════════════════════════════════════════════════════════════════════
TOOLS: list[dict] = [
    # ── 1. I/O ────────────────────────────────────────────────────────────
    {
        "name": "load_dataset",
        "description": "Load a CSV, Excel (.xlsx/.xls), or JSON file into the agent.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "Absolute or relative path to the file."}
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "save_dataset",
        "description": "Save the current (cleaned) dataframe to disk.",
        "input_schema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "fmt": {"type": "string", "enum": ["csv", "excel", "json"], "description": "Output format."},
            },
            "required": ["file_path", "fmt"],
        },
    },
    # ── 2. profiling ──────────────────────────────────────────────────────
    {
        "name": "profile_dataset",
        "description": "Return a full quality profile: shape, dtypes, missing %, duplicate count, numeric stats, cardinality.",
        "input_schema": {"type": "object", "properties": {}},
    },
    # ── 3. missing values ─────────────────────────────────────────────────
    {
        "name": "handle_missing_values",
        "description": (
            "Handle missing / NaN values in one column with the chosen strategy.\n"
            "Strategies: drop_rows | mean | median | mode | ffill | bfill | constant\n"
            "For 'constant' pass fill_value."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "column":     {"type": "string"},
                "strategy":   {"type": "string",
                               "enum": ["drop_rows","mean","median","mode","ffill","bfill","constant"]},
                "fill_value": {"type": "string", "description": "Only used when strategy='constant'."},
            },
            "required": ["column", "strategy"],
        },
    },
    {
        "name": "drop_high_missing_columns",
        "description": "Drop columns whose missing-value percentage exceeds a threshold.",
        "input_schema": {
            "type": "object",
            "properties": {
                "threshold_pct": {"type": "number",
                                  "description": "0-100. Columns with missing % above this are dropped."}
            },
            "required": ["threshold_pct"],
        },
    },
    # ── 4. duplicates ─────────────────────────────────────────────────────
    {
        "name": "remove_duplicates",
        "description": "Remove duplicate rows. Optionally restrict to a subset of columns.",
        "input_schema": {
            "type": "object",
            "properties": {
                "subset": {"type": "array", "items": {"type": "string"},
                           "description": "Column names to consider. Omit for all columns."},
                "keep":   {"type": "string", "enum": ["first","last"], "default": "first"},
            },
        },
    },
    # ── 5. data-type coercion ─────────────────────────────────────────────
    {
        "name": "convert_column_type",
        "description": "Convert a column to int | float | string | datetime | category. Bad values become NaN.",
        "input_schema": {
            "type": "object",
            "properties": {
                "column":      {"type": "string"},
                "target_type": {"type": "string",
                                "enum": ["int","float","string","datetime","category"]},
                "datetime_fmt":{"type": "string",
                                "description": "Optional strptime format for datetime, e.g. '%Y-%m-%d'."},
            },
            "required": ["column", "target_type"],
        },
    },
    {
        "name": "auto_cast_types",
        "description": "Scan every object column; coerce to numeric or datetime where ≥70% of values parse successfully.",
        "input_schema": {"type": "object", "properties": {}},
    },
    # ── 6. outliers ───────────────────────────────────────────────────────
    {
        "name": "handle_outliers",
        "description": (
            "Detect and treat outliers in a numeric column.\n"
            "method: iqr | zscore\n"
            "action: remove | cap  (cap = Winsorise to the fence values)"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "column": {"type": "string"},
                "method": {"type": "string", "enum": ["iqr","zscore"]},
                "action": {"type": "string", "enum": ["remove","cap"]},
                "zscore_threshold": {"type": "number", "default": 3.0},
            },
            "required": ["column", "method", "action"],
        },
    },
    # ── 7. string normalisation ───────────────────────────────────────────
    {
        "name": "normalise_strings",
        "description": (
            "Apply a normalisation pass to a text column.\n"
            "ops (list): strip_whitespace | lowercase | uppercase | titlecase | "
            "remove_special_chars | collapse_spaces"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "column": {"type": "string"},
                "ops":    {"type": "array", "items": {"type": "string"},
                           "description": "One or more ops to apply in order."},
            },
            "required": ["column", "ops"],
        },
    },
    {
        "name": "bulk_normalise_strings",
        "description": "Apply strip_whitespace + collapse_spaces to ALL object columns at once.",
        "input_schema": {"type": "object", "properties": {}},
    },
    # ── 8. column-level utilities ─────────────────────────────────────────
    {
        "name": "rename_column",
        "description": "Rename one column.",
        "input_schema": {
            "type": "object",
            "properties": {
                "old_name": {"type": "string"},
                "new_name": {"type": "string"},
            },
            "required": ["old_name", "new_name"],
        },
    },
    {
        "name": "drop_columns",
        "description": "Drop one or more columns by name.",
        "input_schema": {
            "type": "object",
            "properties": {
                "columns": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["columns"],
        },
    },
    {
        "name": "drop_constant_columns",
        "description": "Automatically drop columns that carry zero variance (all values identical).",
        "input_schema": {"type": "object", "properties": {}},
    },
    # ── 9. validation ─────────────────────────────────────────────────────
    {
        "name": "validate_column",
        "description": (
            "Run a rule against a column and return a violation report.\n"
            "rule: not_null | unique | numeric_range | regex_pattern\n"
            "For numeric_range supply min_val / max_val.\n"
            "For regex_pattern supply pattern."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "column":  {"type": "string"},
                "rule":    {"type": "string",
                            "enum": ["not_null","unique","numeric_range","regex_pattern"]},
                "min_val": {"type": "number"},
                "max_val": {"type": "number"},
                "pattern": {"type": "string"},
            },
            "required": ["column", "rule"],
        },
    },
    # ── 10. reporting ─────────────────────────────────────────────────────
    {
        "name": "generate_report",
        "description": "Write a JSON + HTML cleaning report summarising every operation performed.",
        "input_schema": {
            "type": "object",
            "properties": {
                "output_dir": {"type": "string", "default": "reports"}
            },
        },
    },
    # ── 11. data summary ──────────────────────────────────────────────────
    {
        "name": "get_summary",
        "description": "Return a concise snapshot: shape, column list, dtypes, total missing, duplicate count.",
        "input_schema": {"type": "object", "properties": {}},
    },
]


# ═══════════════════════════════════════════════════════════════════════════
#  AGENT CLASS
# ═══════════════════════════════════════════════════════════════════════════
class DataCleaningAgent:
    """Single-agent data-cleaning system powered by Claude tool-use."""

    MODEL = "claude-sonnet-4-5"

    SYSTEM_PROMPT = textwrap.dedent("""
        You are an expert data-cleaning AI agent.
        You receive plain-English instructions about a dataset and respond by
        calling the provided tools in the right order to fully clean it.

        Guidelines
        ──────────
        • Always start a new conversation by loading the data and profiling it.
        • After profiling, decide which cleaning steps are needed and execute them.
        • Call tools one at a time; wait for each result before deciding the next step.
        • Explain every step you take in plain language after each tool result.
        • When you finish, call generate_report, then provide a short summary.
        • If a tool returns an error, explain what went wrong and try an alternative.
        • Never guess column names; use only names confirmed by profile or load results.
    """).strip()

    # ── init ─────────────────────────────────────────────────────────────
    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        if not api_key:
            raise EnvironmentError(
                "ANTHROPIC_API_KEY not set. "
                "Add it to .env or export it as an environment variable."
            )
        self.client    = Anthropic(api_key=api_key)
        self.df: Optional[pd.DataFrame] = None
        self.history:  list[dict] = []
        self.ops_log:  list[dict] = []   # every operation + metadata
        self._source_path: str   = ""

    # ── public: chat ──────────────────────────────────────────────────────
    def chat(self, user_msg: str) -> str:
        """Send a user message; drive the agentic loop until end_turn."""
        self.history.append({"role": "user", "content": user_msg})

        while True:
            try:
                response = self.client.messages.create(
                    model      = self.MODEL,
                    max_tokens = 4096,
                    system     = self.SYSTEM_PROMPT,
                    tools      = TOOLS,
                    messages   = self.history,
                )
            except Exception as e:
                log.error("API request failed: %s", str(e))
                return (
                    "ERROR: API request failed — check your ANTHROPIC_API_KEY and billing/credits."
                    f"\nDetails: {e}"
                )
            # append assistant turn
            self.history.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "tool_use":
                tool_results = []
                for block in response.content:
                    if block.type == "tool_use":
                        log.info("→ tool: %s  args: %s", block.name, block.input)
                        result = self._dispatch(block.name, block.input)
                        log.info("← result: %s", str(result)[:200])
                        tool_results.append({
                            "type":        "tool_result",
                            "tool_use_id": block.id,
                            "content":     result,
                        })
                self.history.append({"role": "user", "content": tool_results})

            else:  # end_turn
                texts = [b.text for b in response.content if hasattr(b, "text")]
                return "\n".join(texts)

    # ── public: cleaning report ───────────────────────────────────────────
    def get_ops_log(self) -> list[dict]:
        return self.ops_log

    # ── internal: tool dispatcher ─────────────────────────────────────────
    def _dispatch(self, name: str, args: dict) -> str:
        fn = getattr(self, f"_tool_{name}", None)
        if fn is None:
            return f"ERROR: unknown tool '{name}'"
        try:
            return fn(**args)
        except Exception as exc:
            log.exception("Tool %s raised an exception", name)
            return f"ERROR in {name}: {exc}"

    def _log_op(self, op: str, details: dict):
        self.ops_log.append({
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "operation": op,
            **details,
        })

    # ══════════════════════════════════════════════════════════════════════
    #  TOOL IMPLEMENTATIONS
    # ══════════════════════════════════════════════════════════════════════

    # ── I/O ───────────────────────────────────────────────────────────────
    def _tool_load_dataset(self, file_path: str) -> str:
        p = Path(file_path)
        if not p.exists():
            return f"ERROR: file not found: {file_path}"
        suffix = p.suffix.lower()
        if suffix == ".csv":
            self.df = pd.read_csv(file_path)
        elif suffix in (".xlsx", ".xls"):
            self.df = pd.read_excel(file_path)
        elif suffix == ".json":
            self.df = pd.read_json(file_path)
        else:
            return f"ERROR: unsupported extension '{suffix}' (use .csv .xlsx .json)"
        self._source_path = file_path
        self._log_op("load_dataset", {"file": file_path, "shape": list(self.df.shape)})
        return (
            f"Loaded '{p.name}':  {self.df.shape[0]:,} rows × {self.df.shape[1]} columns.\n"
            f"Columns: {list(self.df.columns)}"
        )

    def _tool_save_dataset(self, file_path: str, fmt: str) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        Path(file_path).parent.mkdir(parents=True, exist_ok=True)
        if fmt == "csv":
            self.df.to_csv(file_path, index=False)
        elif fmt == "excel":
            self.df.to_excel(file_path, index=False)
        elif fmt == "json":
            self.df.to_json(file_path, orient="records", indent=2)
        self._log_op("save_dataset", {"path": file_path, "format": fmt})
        return f"Saved cleaned dataset → {file_path}  ({self.df.shape[0]:,} rows, {self.df.shape[1]} cols)"

    # ── profiling ─────────────────────────────────────────────────────────
    def _tool_profile_dataset(self) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        df = self.df
        profile: dict = {
            "shape":        {"rows": df.shape[0], "columns": df.shape[1]},
            "duplicate_rows": int(df.duplicated().sum()),
            "columns":      {},
        }
        for col in df.columns:
            null_n = int(df[col].isnull().sum())
            info: dict = {
                "dtype":        str(df[col].dtype),
                "null_count":   null_n,
                "null_pct":     round(null_n / len(df) * 100, 2) if len(df) else 0,
                "unique_count": int(df[col].nunique(dropna=True)),
            }
            if pd.api.types.is_numeric_dtype(df[col]):
                s = df[col].dropna()
                if len(s):
                    info["min"]  = round(float(s.min()), 4)
                    info["max"]  = round(float(s.max()), 4)
                    info["mean"] = round(float(s.mean()), 4)
                    info["std"]  = round(float(s.std()), 4)
                    q1, q3 = s.quantile(0.25), s.quantile(0.75)
                    iqr = q3 - q1
                    outliers_iqr = int(((s < q1 - 1.5*iqr) | (s > q3 + 1.5*iqr)).sum())
                    info["outliers_iqr"] = outliers_iqr
            elif df[col].dtype == object:
                top = df[col].value_counts().head(3).to_dict()
                info["top_values"] = {str(k): int(v) for k, v in top.items()}
            profile["columns"][col] = info
        self._log_op("profile_dataset", {"shape": list(df.shape)})
        return json.dumps(profile, indent=2)

    # ── missing values ────────────────────────────────────────────────────
    def _tool_handle_missing_values(self, column: str, strategy: str,
                                    fill_value: str = "") -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        if column not in self.df.columns:
            return f"ERROR: column '{column}' not found."
        before = int(self.df[column].isnull().sum())
        if before == 0:
            return f"Column '{column}' has no missing values — nothing to do."
        col = self.df[column]
        if strategy == "drop_rows":
            self.df = self.df.dropna(subset=[column]).reset_index(drop=True)
        elif strategy == "mean":
            self.df[column] = col.fillna(col.mean())
        elif strategy == "median":
            self.df[column] = col.fillna(col.median())
        elif strategy == "mode":
            self.df[column] = col.fillna(col.mode().iloc[0] if len(col.mode()) else np.nan)
        elif strategy == "ffill":
            self.df[column] = col.ffill()
        elif strategy == "bfill":
            self.df[column] = col.bfill()
        elif strategy == "constant":
            self.df[column] = col.fillna(fill_value)
        after = int(self.df[column].isnull().sum())
        self._log_op("handle_missing_values",
                     {"column": column, "strategy": strategy, "before": before, "after": after})
        return (f"'{column}': filled {before - after} missing values using '{strategy}'. "
                f"Remaining nulls: {after}.")

    def _tool_drop_high_missing_columns(self, threshold_pct: float) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        pct = self.df.isnull().mean() * 100
        to_drop = pct[pct > threshold_pct].index.tolist()
        if not to_drop:
            return f"No columns exceed {threshold_pct}% missing — nothing dropped."
        self.df.drop(columns=to_drop, inplace=True)
        self._log_op("drop_high_missing_columns",
                     {"threshold_pct": threshold_pct, "dropped": to_drop})
        return f"Dropped {len(to_drop)} column(s) with >{threshold_pct}% missing: {to_drop}"

    # ── duplicates ────────────────────────────────────────────────────────
    def _tool_remove_duplicates(self, subset: list = None, keep: str = "first") -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        before = len(self.df)
        self.df = self.df.drop_duplicates(subset=subset or None, keep=keep).reset_index(drop=True)
        removed = before - len(self.df)
        self._log_op("remove_duplicates",
                     {"subset": subset, "keep": keep, "removed": removed})
        return (f"Removed {removed:,} duplicate row(s). "
                f"Rows remaining: {len(self.df):,}.")

    # ── type coercion ─────────────────────────────────────────────────────
    def _tool_convert_column_type(self, column: str, target_type: str,
                                  datetime_fmt: str = None) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        if column not in self.df.columns:
            return f"ERROR: column '{column}' not found."
        old_dtype = str(self.df[column].dtype)
        try:
            if target_type == "int":
                self.df[column] = pd.to_numeric(self.df[column], errors="coerce").astype("Int64")
            elif target_type == "float":
                self.df[column] = pd.to_numeric(self.df[column], errors="coerce")
            elif target_type == "string":
                self.df[column] = self.df[column].astype(str)
            elif target_type == "datetime":
                self.df[column] = pd.to_datetime(self.df[column],
                                                  format=datetime_fmt, errors="coerce")
            elif target_type == "category":
                self.df[column] = self.df[column].astype("category")
        except Exception as exc:
            return f"ERROR converting '{column}': {exc}"
        new_dtype = str(self.df[column].dtype)
        new_nulls = int(self.df[column].isnull().sum())
        self._log_op("convert_column_type",
                     {"column": column, "from": old_dtype,
                      "to": target_type, "new_nulls": new_nulls})
        return (f"'{column}': {old_dtype} → {new_dtype}. "
                f"Unparseable values coerced to NaN: {new_nulls}.")

    def _tool_auto_cast_types(self) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        changed = []
        for col in self.df.select_dtypes(include="object").columns:
            # try numeric
            numeric = pd.to_numeric(self.df[col], errors="coerce")
            if numeric.notna().mean() >= 0.7:
                self.df[col] = numeric
                changed.append(f"{col} → float")
                continue
            # try datetime
            dt = pd.to_datetime(self.df[col], errors="coerce")
            if dt.notna().mean() >= 0.7:
                self.df[col] = dt
                changed.append(f"{col} → datetime")
        self._log_op("auto_cast_types", {"converted": changed})
        return (f"Auto-cast {len(changed)} column(s): {changed}"
                if changed else "No columns needed auto-casting.")

    # ── outliers ──────────────────────────────────────────────────────────
    def _tool_handle_outliers(self, column: str, method: str, action: str,
                              zscore_threshold: float = 3.0) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        if column not in self.df.columns:
            return f"ERROR: column '{column}' not found."
        if not pd.api.types.is_numeric_dtype(self.df[column]):
            return f"ERROR: '{column}' is not numeric."
        s = self.df[column].dropna()
        if method == "iqr":
            q1, q3 = s.quantile(0.25), s.quantile(0.75)
            iqr = q3 - q1
            lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        else:  # zscore
            mu, sigma = s.mean(), s.std()
            lo = mu - zscore_threshold * sigma
            hi = mu + zscore_threshold * sigma
        mask = (self.df[column] < lo) | (self.df[column] > hi)
        n_outliers = int(mask.sum())
        if action == "remove":
            self.df = self.df[~mask].reset_index(drop=True)
        else:  # cap
            self.df[column] = self.df[column].clip(lower=lo, upper=hi)
        self._log_op("handle_outliers",
                     {"column": column, "method": method,
                      "action": action, "outliers": n_outliers})
        return (f"'{column}': found {n_outliers} outlier(s) via {method.upper()}. "
                f"Action: {action}. Bounds: [{lo:.4f}, {hi:.4f}].")

    # ── string normalisation ──────────────────────────────────────────────
    def _tool_normalise_strings(self, column: str, ops: list) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        if column not in self.df.columns:
            return f"ERROR: column '{column}' not found."
        s = self.df[column].astype(str)
        for op in ops:
            if op == "strip_whitespace":
                s = s.str.strip()
            elif op == "lowercase":
                s = s.str.lower()
            elif op == "uppercase":
                s = s.str.upper()
            elif op == "titlecase":
                s = s.str.title()
            elif op == "remove_special_chars":
                s = s.str.replace(r"[^A-Za-z0-9\s]", "", regex=True)
            elif op == "collapse_spaces":
                s = s.str.replace(r"\s+", " ", regex=True).str.strip()
        self.df[column] = s
        self._log_op("normalise_strings", {"column": column, "ops": ops})
        return f"'{column}': applied {ops}."

    def _tool_bulk_normalise_strings(self) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        cols = self.df.select_dtypes(include="object").columns.tolist()
        for col in cols:
            self.df[col] = (self.df[col].astype(str)
                                        .str.strip()
                                        .str.replace(r"\s+", " ", regex=True))
        self._log_op("bulk_normalise_strings", {"columns": cols})
        return f"Stripped & collapsed spaces in {len(cols)} text column(s): {cols}"

    # ── column utilities ──────────────────────────────────────────────────
    def _tool_rename_column(self, old_name: str, new_name: str) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        if old_name not in self.df.columns:
            return f"ERROR: column '{old_name}' not found."
        self.df.rename(columns={old_name: new_name}, inplace=True)
        self._log_op("rename_column", {"old": old_name, "new": new_name})
        return f"Renamed '{old_name}' → '{new_name}'."

    def _tool_drop_columns(self, columns: list) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        missing = [c for c in columns if c not in self.df.columns]
        if missing:
            return f"ERROR: column(s) not found: {missing}"
        self.df.drop(columns=columns, inplace=True)
        self._log_op("drop_columns", {"dropped": columns})
        return f"Dropped column(s): {columns}."

    def _tool_drop_constant_columns(self) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        constant = [c for c in self.df.columns if self.df[c].nunique(dropna=False) <= 1]
        if not constant:
            return "No constant columns found."
        self.df.drop(columns=constant, inplace=True)
        self._log_op("drop_constant_columns", {"dropped": constant})
        return f"Dropped {len(constant)} constant column(s): {constant}."

    # ── validation ────────────────────────────────────────────────────────
    def _tool_validate_column(self, column: str, rule: str,
                              min_val: float = None, max_val: float = None,
                              pattern: str = None) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        if column not in self.df.columns:
            return f"ERROR: column '{column}' not found."
        violations = 0
        if rule == "not_null":
            violations = int(self.df[column].isnull().sum())
            detail = f"{violations} null value(s)"
        elif rule == "unique":
            violations = int(self.df[column].duplicated(keep=False).sum())
            detail = f"{violations} non-unique value(s)"
        elif rule == "numeric_range":
            out = pd.to_numeric(self.df[column], errors="coerce")
            mask = pd.Series(False, index=self.df.index)
            if min_val is not None:
                mask |= out < min_val
            if max_val is not None:
                mask |= out > max_val
            violations = int(mask.sum())
            detail = f"{violations} value(s) outside [{min_val}, {max_val}]"
        elif rule == "regex_pattern":
            does_match = self.df[column].astype(str).str.fullmatch(pattern or ".*", na=False)
            violations = int((~does_match).sum())
            detail = f"{violations} value(s) not matching pattern '{pattern}'"
        else:
            return f"ERROR: unknown rule '{rule}'"
        status = "PASS ✓" if violations == 0 else "FAIL ✗"
        self._log_op("validate_column",
                     {"column": column, "rule": rule, "violations": violations})
        return f"Validation [{status}] '{column}' / {rule}: {detail}."

    # ── reporting ─────────────────────────────────────────────────────────
    def _tool_generate_report(self, output_dir: str = "reports") -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = Path(output_dir) / f"cleaning_report_{ts}"

        # ── JSON ──────────────────────────────────────────────────────────
        report = {
            "generated_at":  datetime.now().isoformat(),
            "source_file":   self._source_path,
            "final_shape":   {"rows": self.df.shape[0], "cols": self.df.shape[1]},
            "operations":    self.ops_log,
        }
        json_path = str(base) + ".json"
        with open(json_path, "w") as f:
            json.dump(report, f, indent=2, default=str)

        # ── HTML ──────────────────────────────────────────────────────────
        rows_html = "".join(
            f"<tr><td>{i+1}</td><td>{op['timestamp']}</td>"
            f"<td><strong>{op['operation']}</strong></td>"
            f"<td><code>{json.dumps({k:v for k,v in op.items() if k not in ('timestamp','operation')}, default=str)}</code></td></tr>"
            for i, op in enumerate(self.ops_log)
        )
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Data Cleaning Report</title>
<style>
  body{{font-family:system-ui,sans-serif;max-width:1100px;margin:40px auto;padding:0 20px;color:#1a1a2e}}
  h1{{color:#16213e;border-bottom:3px solid #0f3460;padding-bottom:10px}}
  .meta{{background:#f0f4ff;border-radius:8px;padding:16px 24px;margin-bottom:24px}}
  .meta span{{margin-right:32px;font-size:.95rem}}
  table{{width:100%;border-collapse:collapse;font-size:.88rem}}
  th{{background:#0f3460;color:#fff;padding:10px 14px;text-align:left}}
  td{{padding:9px 14px;border-bottom:1px solid #e0e0e0;vertical-align:top}}
  tr:nth-child(even){{background:#f9f9ff}}
  code{{background:#eef;border-radius:4px;padding:2px 6px;font-size:.82rem;word-break:break-all}}
  .footer{{margin-top:30px;font-size:.8rem;color:#888}}
</style>
</head>
<body>
<h1>🧹 Data Cleaning Report</h1>
<div class="meta">
  <span>📂 <strong>Source:</strong> {self._source_path or "—"}</span>
  <span>📅 <strong>Generated:</strong> {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</span>
  <span>📊 <strong>Final shape:</strong> {self.df.shape[0]:,} rows × {self.df.shape[1]} cols</span>
  <span>🔧 <strong>Operations:</strong> {len(self.ops_log)}</span>
</div>
<table>
<thead><tr><th>#</th><th>Timestamp</th><th>Operation</th><th>Details</th></tr></thead>
<tbody>{rows_html}</tbody>
</table>
<p class="footer">AI Data Cleaning Agent · auto-generated</p>
</body>
</html>"""
        html_path = str(base) + ".html"
        with open(html_path, "w") as f:
            f.write(html)

        self._log_op("generate_report", {"json": json_path, "html": html_path})
        return (f"Report saved:\n  JSON → {json_path}\n  HTML → {html_path}\n"
                f"Total operations logged: {len(self.ops_log)}")

    # ── summary ───────────────────────────────────────────────────────────
    def _tool_get_summary(self) -> str:
        if self.df is None:
            return "ERROR: no dataset loaded."
        return json.dumps({
            "rows":        self.df.shape[0],
            "columns":     self.df.shape[1],
            "column_list": list(self.df.columns),
            "dtypes":      self.df.dtypes.astype(str).to_dict(),
            "total_missing": int(self.df.isnull().sum().sum()),
            "duplicate_rows": int(self.df.duplicated().sum()),
        }, indent=2)


# ═══════════════════════════════════════════════════════════════════════════
#  DEMO DATA GENERATOR
# ═══════════════════════════════════════════════════════════════════════════
def create_demo_data(path: str | None = None):
    """Generate a realistic messy dataset for demonstration."""
    np.random.seed(42)
    n = 200

    names_pool = ["Alice","Bob","Charlie","Diana","Eve","Frank","Grace","Henry",
                  "Iris","Jack","karen","LISA","  michael  ","Nancy","Oscar"]
    depts      = ["Engineering","  marketing  ","SALES","HR","engineering","Marketing",None]
    statuses   = ["Active","ACTIVE","inactive","Inactive","active","pending",None]

    df = pd.DataFrame({
        "id":            range(1, n + 1),
        "name":          np.random.choice(names_pool, n),
        "age":           np.random.choice(
                             list(range(22, 65)) + ["thirty", "N/A", None], n),
        "salary":        np.concatenate([
                             np.random.normal(60000, 15000, n - 10),
                             [999999, -5000, 1e7, None, None, None, None, None, None, None]
                         ]),
        "department":    np.random.choice(depts, n),
        "hire_date":     pd.to_datetime("2018-01-01") + pd.to_timedelta(
                             np.random.randint(0, 2000, n), unit="D"),
        "status":        np.random.choice(statuses, n),
        "email":         [f"user{i}@company.com" if i % 7 != 0 else None for i in range(n)],
        "score":         np.random.choice(
                             list(np.random.uniform(0, 100, n - 5).round(1)) + [None]*5, n),
        "constant_col":  ["same_value"] * n,
    })

    # inject duplicates
    dupes = df.sample(15, random_state=1)
    df = pd.concat([df, dupes], ignore_index=True)

    # shuffle
    df = df.sample(frac=1, random_state=99).reset_index(drop=True)

    if path is None:
        timestamp = int(time.time())
        path = f"data/input/demo_data_{timestamp}.csv"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    print(f"Demo data saved → {path}  ({len(df)} rows)")
    return path


# ═══════════════════════════════════════════════════════════════════════════
#  CLI ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════
def run_interactive(agent: DataCleaningAgent):
    print("\n" + "═"*60)
    print("  AI Data Cleaning Agent  (type 'exit' to quit)")
    print("═"*60)
    print("  Commands:")
    print("  • Any natural-language instruction")
    print("  • 'log'  — show operations performed so far")
    print("  • 'exit' — quit")
    print("═"*60 + "\n")

    while True:
        try:
            user = input("You › ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye!")
            break
        if not user:
            continue
        if user.lower() == "exit":
            print("Bye!")
            break
        if user.lower() == "log":
            log_data = agent.get_ops_log()
            print(json.dumps(log_data, indent=2, default=str))
            continue
        reply = agent.chat(user)
        print(f"\nAgent › {reply}\n")


def run_auto_clean(agent: DataCleaningAgent, file_path: str):
    """Fully automated clean: profile → clean → save → report."""
    print(f"\nAuto-cleaning: {file_path}\n")
    stem    = Path(file_path).stem
    out_csv = f"data/output/{stem}_cleaned.csv"
    prompt  = (
        f"Load the dataset at '{file_path}'. "
        "Profile it, then perform a full automated cleaning: "
        "drop columns with >60% missing, "
        "handle all missing values intelligently, "
        "remove duplicates, "
        "auto-cast types where appropriate, "
        "handle outliers in numeric columns using IQR capping, "
        "normalise all string columns, "
        "drop constant columns, "
        f"save the result to '{out_csv}' as CSV, "
        "and finally generate a report."
    )
    reply = agent.chat(prompt)
    print(f"Agent › {reply}\n")


def main():
    parser = argparse.ArgumentParser(
        description="AI-powered data-cleaning agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples
            ────────
            python agent.py                          # interactive REPL
            python agent.py --demo                   # generate demo CSV then auto-clean
            python agent.py --file mydata.csv        # auto-clean an existing file
        """),
    )
    parser.add_argument("--file",        help="Path to a CSV/XLSX/JSON file to auto-clean.")
    parser.add_argument("--demo", action="store_true",
                        help="Generate demo data and run a full auto-clean.")
    args = parser.parse_args()

    agent = DataCleaningAgent()

    if args.demo:
        demo_path = create_demo_data()
        run_auto_clean(agent, demo_path)
    elif args.file:
        run_auto_clean(agent, args.file)
    else:
        run_interactive(agent)


if __name__ == "__main__":
    main()
