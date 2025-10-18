# pyright: reportConstantRedefinition=none

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

__all__ = (
    'ANALYSIS_DIR',
    'CONTRACTS_DIR',
    'DATA_DIR',
    'ETHERSCAN_API_KEY',
    'ETHERSCAN_API_URL',
    'SAMPLE_CONTRACT_ADDRESS',
    'SAMPLE_METHOD_ID',
    'SAMPLE_PHISHING_CONTEXT',
)

if (_data_dir := os.getenv('DATA_DIR', '')).strip():
    DATA_DIR = Path(_data_dir).resolve()
else:
    DATA_DIR = Path(__file__).cwd() / 'data'

if _analysis_dir := os.getenv('ANALYSIS_DIR', '').strip():
    ANALYSIS_DIR = Path(_analysis_dir).resolve()
else:
    ANALYSIS_DIR = DATA_DIR / 'analysis_results'

if _contracts_dir := os.getenv('CONTRACTS_DIR', '').strip():
    CONTRACTS_DIR = Path(_contracts_dir).resolve()
else:
    CONTRACTS_DIR = DATA_DIR / 'possible_redir_contracts_enriched'


ANALYSIS_DIR.mkdir(exist_ok=True, parents=True)

ETHERSCAN_API_URL = 'https://api.etherscan.io/api'
ETHERSCAN_API_KEY = os.getenv('ETHERSCAN_API_KEY')

SAMPLE_METHOD_ID = '0x8a054ac2'
SAMPLE_CONTRACT_ADDRESS = '0xad8bcd576470deb183dff61b557e3ab37e5f2e73'
SAMPLE_PHISHING_CONTEXT = {
    'url': 'clicks.club-os.com/campaign/click',
    'params': {
        'msgId': '',
        'test': 'true',
        'target': '10a1daf317c9aa50c08c12e4fd25238304c919cd',
        'hashLookup': 'true',
    },
}
