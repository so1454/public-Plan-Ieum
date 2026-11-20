"""설정 파일은 프로젝트 루트에서 읽고, 실제 값은 호출할 때 조회한다."""
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
