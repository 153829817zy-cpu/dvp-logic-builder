import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / '.env')
UPLOAD_DIR = BASE_DIR / 'uploads'
UPLOAD_DIR.mkdir(exist_ok=True)

MONGODB_URI = os.getenv('MONGODB_URI', 'mongodb://localhost:27017/dvp_logic_builder')
SECRET_KEY = os.getenv('SECRET_KEY', 'dvp-logic-builder-dev-key')
MAX_CONTENT_LENGTH = 16 * 1024 * 1024

RDMP_API_BASE = os.getenv('RDMP_API_BASE', 'http://dev-rdmp.medinc.cn')
RDMP_TOKEN = os.getenv('RDMP_TOKEN', '')
