import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent


def settings():
    return {**dotenv_values(ROOT / ".env"), **os.environ}
