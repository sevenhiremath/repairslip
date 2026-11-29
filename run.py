"""Run locally. Read simple KEY=VALUE settings without executing shell text."""
import os
from pathlib import Path

if __name__ == '__main__':
    root = Path(__file__).parent
    os.chdir(root)
    env = root / '.env'
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            name, value = line.split('=', 1)
            os.environ.setdefault(name.strip(), value.strip())
    import uvicorn
    uvicorn.run('app:app', host='127.0.0.1', port=8000)
