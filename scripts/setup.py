from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parents[1]
env = root / ".env"
if not env.exists():
    lines = (root / ".env.example").read_text().splitlines()
    with env.open("x") as output:
        for line in lines:
            print(
                line + token_hex(24) if line.endswith("PASSWORD=") else line,
                file=output,
            )
(root / "logs").mkdir(exist_ok=True)
