#!/usr/bin/env bash
# ─── AI Data Cleaning Agent ── setup.sh ──────────────────────────────────────
# Run once:  bash setup.sh
# Then run:  source venv/bin/activate && python agent.py --demo
set -e

PYTHON=${PYTHON:-python3}

echo ""
echo "═══════════════════════════════════════════════════"
echo "  AI Data Cleaning Agent — Setup"
echo "═══════════════════════════════════════════════════"

# 1. Python version check
PY_VER=$($PYTHON -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "  Python: $PY_VER"
if [[ "$($PYTHON -c 'import sys; print(sys.version_info >= (3,9))')" != "True" ]]; then
  echo "  ERROR: Python 3.9+ required."
  exit 1
fi

# 2. Create virtual environment
if [ ! -d "venv" ]; then
  echo "  Creating virtual environment …"
  $PYTHON -m venv venv
else
  echo "  Virtual environment already exists — skipping."
fi

# 3. Activate & install
echo "  Installing dependencies …"
source venv/bin/activate
pip install --upgrade pip --quiet
pip install -r requirements.txt --quiet

# 4. .env
if [ ! -f ".env" ]; then
  cp .env.example .env
  echo ""
  echo "  ⚠  .env created from template."
  echo "     Open .env and set your ANTHROPIC_API_KEY before running the agent."
else
  echo "  .env already exists — skipping."
fi

# 5. Directories
mkdir -p data/input data/output data/backup reports logs

echo ""
echo "  Setup complete!"
echo ""
echo "  Next steps:"
echo "  ① Edit .env  →  set ANTHROPIC_API_KEY=sk-ant-..."
echo "  ② source venv/bin/activate"
echo "  ③ python agent.py --demo              # auto demo"
echo "     python agent.py --file myfile.csv  # auto-clean your file"
echo "     python agent.py                    # interactive REPL"
echo ""
