# 🧹 AI Data Cleaning Agent

A single Python-based AI agent that automates **every** data-cleaning task using
Claude's tool-use API.  Tell it what to do in plain English — or hand it a file
and let it clean autonomously.

---

## What the agent can do

| Category | Operations |
|---|---|
| **Missing values** | drop rows · mean · median · mode · forward-fill · backward-fill · constant fill · drop columns >N% missing |
| **Duplicates** | full-row dedup · column-subset dedup · keep first / last |
| **Data types** | int · float · string · datetime · category · auto-cast detection |
| **Outliers** | IQR detection · Z-score detection · remove · cap (Winsorise) |
| **String normalisation** | strip whitespace · lowercase · uppercase · title case · remove special chars · collapse spaces · bulk normalise |
| **Column utilities** | rename · drop · drop constant columns · drop high-missing columns |
| **Validation** | not-null · unique · numeric range · regex pattern |
| **Reporting** | JSON report · HTML report (auto-timestamped) |

---

## Project layout

```
data_cleaning_agent/
│
├── agent.py            ← the whole agent (single file, ~500 lines)
├── requirements.txt    ← 5 packages
├── .env.example        ← copy → .env, add API key
├── setup.sh            ← one-shot setup  (Linux / macOS)
├── setup.bat           ← one-shot setup  (Windows)
├── .gitignore
│
├── data/
│   ├── input/          ← drop your raw files here
│   ├── output/         ← cleaned files land here
│   └── backup/         ← optional backups
├── reports/            ← JSON + HTML reports
└── logs/
    └── agent.log       ← full operation log
```

---

## Requirements

| Item | Minimum |
|---|---|
| Python | **3.9 or newer** |
| Anthropic API key | free tier works |
| RAM | 512 MB |
| Disk | 100 MB |

**No Docker. No database. No server.**  
One `python agent.py` command and you're running.

---

## ① Install (one-time)

### Linux / macOS

```bash
# clone or unzip the project, then:
cd data_cleaning_agent
bash setup.sh
```

The script:
1. Creates a virtual environment `venv/`
2. Installs the 5 required packages
3. Copies `.env.example` → `.env`
4. Creates the `data/`, `reports/`, `logs/` folders

### Windows

```bat
cd data_cleaning_agent
setup.bat
```

---

## ② Add your API key

Open `.env` (created by the setup script) and set:

```
ANTHROPIC_API_KEY=sk-ant-xxxxxxxxxxxxxxxxxx
```

Get a free key at → <https://console.anthropic.com/>

---

## ③ Activate the virtual environment

Every time you open a new terminal:

```bash
# Linux / macOS
source venv/bin/activate

# Windows
venv\Scripts\activate
```

You'll see `(venv)` in your prompt.

---

## ④ Run the agent

### A — Demo (no file needed)

Generates a messy 215-row CSV and fully auto-cleans it:

```bash
python agent.py --demo
```

Output: `data/output/demo_data_cleaned.csv` + a report in `reports/`.

---

### B — Auto-clean your own file

Drop your file in `data/input/` then:

```bash
python agent.py --file data/input/mydata.csv
```

The agent will:
1. Load & profile the file
2. Decide which cleaning steps are needed
3. Execute them (missing values → dupes → type fixes → outliers → normalisation)
4. Save cleaned data to `data/output/mydata_cleaned.csv`
5. Write a timestamped report

Supported formats: `.csv`  `.xlsx`  `.xls`  `.json`

---

### C — Interactive REPL

```bash
python agent.py
```

Then type plain-English instructions:

```
You › Load data/input/sales.csv
You › What's the quality like?
You › Remove all duplicate rows
You › Fill missing values in "revenue" with the median
You › Convert the "join_date" column to datetime
You › Handle outliers in "salary" using IQR — cap them
You › Normalise the "department" column: strip whitespace, lowercase
You › Save to data/output/sales_clean.csv as CSV
You › Generate a report
You › log        ← prints every operation performed
You › exit
```

---

## Operation reference

Every operation can be triggered by a plain-English request.
The agent maps your intent to the correct tool automatically.

### Load / Save

```
"Load data/input/myfile.xlsx"
"Save the cleaned data to data/output/result.csv"
"Save as Excel to data/output/result.xlsx"
```

### Profile / Summary

```
"Profile the dataset"
"What does the data look like?"
"Give me a quick summary"
```

### Missing values

```
"Handle missing values in Age — fill with the median"
"Fill missing Status with 'Unknown'"
"Drop rows where Email is null"
"Forward-fill the Price column"
"Drop any column that's more than 60% empty"
```

### Duplicates

```
"Remove duplicate rows"
"Remove duplicates based on the Email column, keep the last one"
```

### Data types

```
"Convert Age to integer"
"Convert JoinDate to datetime"
"Convert Department to category"
"Auto-detect and fix all type issues"
```

### Outliers

```
"Detect and remove outliers in Salary using IQR"
"Cap outliers in Score using Z-score (threshold 3)"
```

### String normalisation

```
"Normalise the Name column: strip whitespace and title-case it"
"Remove special characters from the Phone column"
"Fix whitespace in all text columns"
```

### Column utilities

```
"Rename 'dept' to 'department'"
"Drop the 'temp_col' column"
"Drop all constant columns"
```

### Validation

```
"Check that Email has no nulls"
"Check that Age is between 0 and 120"
"Validate that Email matches a standard email pattern"
```

### Report

```
"Generate a report"
"Save the cleaning report to reports/"
```

---

## Example: full session transcript

```
═══════════════════════════════════════════════
  AI Data Cleaning Agent  (type 'exit' to quit)
═══════════════════════════════════════════════

You › Load data/input/customers.csv

Agent › Loaded 'customers.csv': 1,842 rows × 11 columns.
        Columns: ['id', 'name', 'email', 'age', 'salary', 'dept',
                  'status', 'hire_date', 'score', 'phone', 'notes']

You › Profile the dataset

Agent › Here is the quality profile:
        • 1,842 rows, 11 columns
        • Duplicate rows: 37
        • Missing: email (4.2%), salary (8.1%), notes (61.3%), score (2.7%)
        • 'age' is object dtype (contains text like "thirty", "N/A")
        • 'hire_date' is object dtype — likely dates
        • Outliers (IQR): salary has 14 flagged values
        • Constant column: none

You › Clean everything automatically

Agent › (Calls 14 tools in sequence, then says:)
        Done! Summary of actions:
        1. Dropped 'notes' column (61.3% missing > 60% threshold)
        2. Removed 37 duplicate rows → 1,805 remaining
        3. Auto-cast 'age' → float (coerced 6 unparseable values to NaN)
        4. Auto-cast 'hire_date' → datetime
        5. Filled missing 'age' with median (39.0)
        6. Dropped 4 rows where 'email' was null
        7. Filled missing 'salary' with median
        8. Filled missing 'score' with mean
        9. Capped 14 outliers in 'salary' via IQR
        10. Bulk-normalised all string columns (strip + collapse spaces)
        11. Converted 'status' and 'dept' to category
        12. Saved → data/output/customers_cleaned.csv
        13. Report → reports/cleaning_report_20240612_143022.json
                    reports/cleaning_report_20240612_143022.html

You › exit
```

---

## Output files

| File | Description |
|---|---|
| `data/output/<name>_cleaned.csv` | Cleaned dataset |
| `reports/cleaning_report_<ts>.json` | Machine-readable ops log |
| `reports/cleaning_report_<ts>.html` | Human-readable HTML report |
| `logs/agent.log` | Full run log with timestamps |

Open the HTML report in any browser for a formatted table of every operation.

---

## Configuration

All configuration lives in `.env`:

```
# Required
ANTHROPIC_API_KEY=sk-ant-...

# Optional
LOG_LEVEL=INFO        # DEBUG | INFO | WARNING | ERROR
```

Nothing else to configure — sensible defaults are baked in.

---

## Deployment on a server (no Docker needed)

### Option A — run directly on a Linux VPS (Ubuntu / Debian)

```bash
# 1. SSH into your server
ssh user@your-server-ip

# 2. Install Python 3.9+
sudo apt update && sudo apt install -y python3 python3-venv python3-pip

# 3. Upload / clone the project
scp -r data_cleaning_agent/ user@your-server-ip:~/
# or:  git clone <your-repo-url>

# 4. Setup
cd ~/data_cleaning_agent
bash setup.sh

# 5. Edit .env
nano .env        # set ANTHROPIC_API_KEY

# 6. Activate and run
source venv/bin/activate
python agent.py --file data/input/myfile.csv
```

---

### Option B — keep it running as a systemd service (Linux)

Use this when you want the agent to auto-clean files that are dropped into
`data/input/` on a schedule or via a file-watcher.

Create `/etc/systemd/system/datacleaner.service`:

```ini
[Unit]
Description=AI Data Cleaning Agent
After=network.target

[Service]
Type=simple
User=YOUR_LINUX_USERNAME
WorkingDirectory=/home/YOUR_LINUX_USERNAME/data_cleaning_agent
ExecStart=/home/YOUR_LINUX_USERNAME/data_cleaning_agent/venv/bin/python agent.py --file data/input/latest.csv
Restart=on-failure
RestartSec=10
EnvironmentFile=/home/YOUR_LINUX_USERNAME/data_cleaning_agent/.env
StandardOutput=append:/home/YOUR_LINUX_USERNAME/data_cleaning_agent/logs/service.log
StandardError=append:/home/YOUR_LINUX_USERNAME/data_cleaning_agent/logs/service.log

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable datacleaner
sudo systemctl start  datacleaner
sudo systemctl status datacleaner   # check
journalctl -u datacleaner -f        # live log
```

---

### Option C — Windows Task Scheduler

1. Open **Task Scheduler** → *Create Basic Task*
2. Trigger: *Daily* or *On file-change* (via a watch script)
3. Action: `Start a program`
   - Program: `C:\path\to\data_cleaning_agent\venv\Scripts\python.exe`
   - Arguments: `agent.py --file data\input\myfile.csv`
   - Start in: `C:\path\to\data_cleaning_agent`

---

### Option D — macOS launchd

Create `~/Library/LaunchAgents/com.datacleaner.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>         <string>com.datacleaner</string>
  <key>ProgramArguments</key>
  <array>
    <string>/Users/YOU/data_cleaning_agent/venv/bin/python</string>
    <string>/Users/YOU/data_cleaning_agent/agent.py</string>
    <string>--file</string>
    <string>/Users/YOU/data_cleaning_agent/data/input/myfile.csv</string>
  </array>
  <key>WorkingDirectory</key>
  <string>/Users/YOU/data_cleaning_agent</string>
  <key>RunAtLoad</key>     <true/>
  <key>KeepAlive</key>     <false/>
  <key>StandardOutPath</key>
  <string>/Users/YOU/data_cleaning_agent/logs/launchd.log</string>
  <key>StandardErrorPath</key>
  <string>/Users/YOU/data_cleaning_agent/logs/launchd.log</string>
</dict>
</plist>
```

```bash
launchctl load  ~/Library/LaunchAgents/com.datacleaner.plist
launchctl start com.datacleaner
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `EnvironmentError: ANTHROPIC_API_KEY not set` | Edit `.env` and add `ANTHROPIC_API_KEY=sk-ant-...` |
| `ModuleNotFoundError` | Run `pip install -r requirements.txt` inside the activated venv |
| `(venv)` not showing | Run `source venv/bin/activate` (Linux/macOS) or `venv\Scripts\activate` (Windows) |
| File not found | Use the exact relative or absolute path; check `data/input/` |
| Rate-limit error | The agent retries; if persistent, reduce frequency of calls |
| `openpyxl` missing when loading Excel | `pip install openpyxl` |
| Datetime parsing wrong | Tell the agent the format: *"convert hire_date to datetime, format is DD/MM/YYYY"* |

---

## Extending the agent

To add a new cleaning operation:

1. Add an entry to the `TOOLS` list in `agent.py` (JSON Schema spec)
2. Add a method `_tool_<name>(self, ...)` on the `DataCleaningAgent` class
3. That's it — Claude will discover and use the new tool automatically

---

## Security notes

- `.env` is in `.gitignore` — never committed
- The agent never sends your data to any service except the Anthropic API (for instructions)
- Pandas operations run 100% locally

---

## Quick-reference card

```
Setup          bash setup.sh              (Linux/macOS)
               setup.bat                  (Windows)

Activate venv  source venv/bin/activate   (Linux/macOS)
               venv\Scripts\activate      (Windows)

Run demo       python agent.py --demo
Auto-clean     python agent.py --file data/input/myfile.csv
Interactive    python agent.py

Show ops log   (in REPL) type: log
Exit REPL      (in REPL) type: exit

Logs           logs/agent.log
Reports        reports/cleaning_report_<timestamp>.html
Cleaned data   data/output/<name>_cleaned.csv
```
