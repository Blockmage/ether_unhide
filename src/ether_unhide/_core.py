import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import evmole
import httpx
from anyio import Path
from eth_abi.abi import decode
from eth_utils.hexadecimal import decode_hex
from rich.console import Console
from structlog import get_logger
from tenacity import retry, stop_after_attempt, wait_exponential
from web3 import Web3
from web3.types import HexStr

from ._constants import (
    ANALYSIS_DIR,
    CONTRACTS_DIR,
    ETHERSCAN_API_KEY,
    ETHERSCAN_API_URL,
    SAMPLE_CONTRACT_ADDRESS,
    SAMPLE_METHOD_ID,
    SAMPLE_PHISHING_CONTEXT,
)
from ._objects import ContractInfo, EnrichedContract, MethodAnalysis
from ._providers import PROVIDER_RPCS
from ._utils import decoder, encoder, get_contract_code, save_progress

if TYPE_CHECKING:
    from web3.types import TxParams

_console = Console()

logger = get_logger('contract_analysis')


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10), reraise=True)
async def _make_rpc_call(
    client: httpx.AsyncClient,
    method: str,
    params: list[Any],
    *,
    skip_non_https: bool = True,
) -> dict[str, Any]:
    """Make an RPC call with retry logic and endpoint fallback.

    Parameters
    ----------
    client : httpx.AsyncClient
        HTTP client to be used for making the RPC requests.
    method : str
        EVM RPC method to be called.
    params : list[Any]
        Parameters for the RPC call.
    skip_non_https : bool, optional
        Whether to skip RPCs with non-HTTPS endpoints, by default `True`.

    Returns
    -------
    dict[str, Any]
        JSON response from the RPC endpoint.
    """

    last_error = None
    for endpoint in PROVIDER_RPCS:
        if urlparse(endpoint).scheme != 'https' and skip_non_https:
            _console.print(f'Warning: Skipping non-HTTPS endpoint: {endpoint}')
            continue

        try:
            response = await client.post(
                endpoint,
                json={
                    'id': 0,
                    'jsonrpc': '2.0',
                    'method': method,
                    'params': params,
                },
                timeout=10.0,
                headers={'Content-Type': 'application/json'},
            )
            response.raise_for_status()
            return response.json()

        except Exception as e:
            last_error = e
            continue

    raise last_error or Exception('All RPC endpoints failed')


async def analyze_sample_contract() -> ContractInfo:
    """Analyze the malicious redirect contract.

    Returns
    -------
    ContractInfo
        Complete analysis results, including redirect URL and contract details.
    """
    if not PROVIDER_RPCS:
        msg = 'No valid RPC endpoints configured.'
        raise ValueError(msg)

    raw_responses = {}

    output_dir = Path('contract_analysis')
    await output_dir.mkdir(exist_ok=True)

    async with httpx.AsyncClient() as client:
        try:
            redirect_response = await _make_rpc_call(
                client, 'eth_call', [{'to': SAMPLE_CONTRACT_ADDRESS, 'data': SAMPLE_METHOD_ID}, 'latest']
            )

            raw_responses['redirect_call'] = redirect_response

            result = redirect_response['result']
            hex_string = result[130:]
            url = ''

            while hex_string:
                char = chr(int(hex_string[:2], 16))
                if char == '\0':
                    break
                url += char
                hex_string = hex_string[2:]
        except Exception as e:
            _console.print(f'Failed to get redirect URL: {e}')
            url = 'Failed to retrieve'

        abi = None
        verified = False
        creation_timestamp = None
        balance_in_eth = 0.0
        bytecode = ''
        runtime_bytecode = ''

        try:
            bytecode_response = await _make_rpc_call(client, 'eth_getCode', [SAMPLE_CONTRACT_ADDRESS, 'latest'])
            raw_responses['bytecode'] = bytecode_response
            runtime_bytecode = bytecode_response.get('result', '')
        except Exception as e:
            _console.print(f'Failed to get runtime bytecode: {e}')

        if ETHERSCAN_API_KEY:
            contract_creation = await client.get(
                ETHERSCAN_API_URL,
                params={
                    'module': 'contract',
                    'action': 'getcontractcreation',
                    'contractaddresses': SAMPLE_CONTRACT_ADDRESS,
                    'apikey': ETHERSCAN_API_KEY,
                },
            )
            raw_responses['contract_creation'] = contract_creation.json()

            contract_response = await client.get(
                ETHERSCAN_API_URL,
                params={
                    'module': 'contract',
                    'action': 'getabi',
                    'address': SAMPLE_CONTRACT_ADDRESS,
                    'apikey': ETHERSCAN_API_KEY,
                },
            )
            raw_responses['abi'] = contract_response.json()

            balance_response = await client.get(
                ETHERSCAN_API_URL,
                params={
                    'module': 'account',
                    'action': 'balance',
                    'address': SAMPLE_CONTRACT_ADDRESS,
                    'apikey': ETHERSCAN_API_KEY,
                },
            )
            raw_responses['balance'] = balance_response.json()
            balance_in_eth = float(balance_response.json().get('result', '0')) / 10**18

            txlist_response = await client.get(
                ETHERSCAN_API_URL,
                params={
                    'module': 'account',
                    'action': 'txlist',
                    'address': SAMPLE_CONTRACT_ADDRESS,
                    'startblock': '0',
                    'endblock': '99999999',
                    'page': '1',
                    'offset': '1',
                    'sort': 'asc',
                    'apikey': ETHERSCAN_API_KEY,
                },
            )
            raw_responses['txlist'] = txlist_response.json()

            if txlist_response.json().get('result'):
                first_tx = txlist_response.json()['result'][0]
                creation_timestamp = datetime.fromtimestamp(int(first_tx['timeStamp']), tz=UTC)
                bytecode = first_tx.get('input', '')

            try:
                abi = json.loads(contract_response.json().get('result', '[]'))
                verified = True
            except json.JSONDecodeError:
                abi = None
                verified = False

        timestamp = datetime.now(UTC).strftime('%Y%m%d_%H%M%S')
        output_base = output_dir / f'contract_{SAMPLE_CONTRACT_ADDRESS}_{timestamp}'

        analysis_data = {
            'contract_info': {
                'address': SAMPLE_CONTRACT_ADDRESS,
                'redirect_url': url,
                'creation_date': creation_timestamp.isoformat() if creation_timestamp else None,
                'verified': verified,
                'balance': balance_in_eth,
            },
            'phishing_context': SAMPLE_PHISHING_CONTEXT,
            'raw_responses': raw_responses,
        }

        await Path(output_base.with_suffix('.json')).write_text(json.dumps(analysis_data, indent=2))

        if bytecode:
            await Path(output_base.with_name(f'{output_base.stem}_creation_bytecode.txt')).write_text(bytecode)
        if runtime_bytecode:
            await Path(output_base.with_name(f'{output_base.stem}_runtime_bytecode.txt')).write_text(runtime_bytecode)
        if abi:
            await Path(output_base.with_name(f'{output_base.stem}_abi.json')).write_text(json.dumps(abi, indent=2))

        return ContractInfo(
            redirect_url=url,
            contract_address=SAMPLE_CONTRACT_ADDRESS,
            creation_date=creation_timestamp,
            verified=verified,
            abi=abi,
            balance=balance_in_eth,
            bytecode=bytecode,
            runtime_bytecode=runtime_bytecode,
            raw_responses=raw_responses,
            output_dir=output_dir,
        )


async def analyze_all_contracts() -> AsyncIterator[MethodAnalysis]:  # noqa: PLR0912
    """Analyze all enriched contracts for potential URL redirects.

    Yields
    ------
    AsyncIterator[MethodAnalysis]
        Analysis results for each method found with a potential URL.
    """
    processed_chains = set()
    all_ankr_w3_instances: list[Web3] = []

    for chain_cfg in sorted(PROVIDER_RPCS.values(), key=lambda x: x['priority']):
        for _, w3_instance in chain_cfg['providers']:
            all_ankr_w3_instances.append(w3_instance)

    async with httpx.AsyncClient():
        sorted_chain_configs = sorted(PROVIDER_RPCS.items(), key=lambda item: item[1]['priority'])

        for file_path in CONTRACTS_DIR.glob('*_enriched.json'):
            file_prefix = file_path.stem.replace('_enriched', '')

            chain_name = None
            chain_config = None

            for name, config in sorted_chain_configs:
                if file_prefix == 'test_ethereum' and name == 'Ethereum':
                    chain_name = name
                    chain_config = config
                    break

                normalized_chain_name = name.lower().replace(' ', '_').replace('one', '')
                if file_prefix.startswith((normalized_chain_name, name.lower().split()[0])):
                    chain_name = name
                    chain_config = config
                    break

                # This could/should be cleaned up
                if (
                    (file_prefix == 'eth_mainnet' and name == 'Ethereum')
                    or (file_prefix == 'arb_mainnet' and name == 'Arbitrum One')
                    or (file_prefix == 'op_mainnet' and name == 'Optimism')
                    or (file_prefix == 'pol_mainnet' and name == 'Polygon')
                    or (file_prefix == 'base_mainnet' and name == 'Base')
                    or (file_prefix == 'bsc_testnet' and name == 'BSC')
                    or (file_prefix == 'eth_testnet_sepolia' and name == 'Ethereum')
                    or (file_prefix == 'pol_testnet_amoy' and name == 'Polygon')
                ):
                    chain_name = name
                    chain_config = config
                    break

            if not chain_name or not chain_config:
                await logger.awarning(
                    'Could not map file to chain config. Skipping.',
                    file_path=str(file_path),
                    file_prefix=file_prefix,
                )
                continue

            if chain_name in processed_chains:
                await logger.awarning(
                    'Chain already processed. Skipping duplicate file.',
                    chain_name=chain_name,
                    file_path=str(file_path),
                )
                continue

            processed_chains.add(chain_name)
            chain_results: list[MethodAnalysis] = []

            try:
                contracts: list[EnrichedContract] = decoder.decode(file_path.read_bytes())
            except Exception as e:
                await logger.aexception(
                    'Error decoding contracts.',
                    chain_name=chain_name,
                    file_path=str(file_path),
                    error=e,
                )
                continue

            await logger.ainfo(
                'Analyzing contracts.',
                num_contracts=len(contracts),
                chain_name=chain_name,
                file_path=str(
                    file_path,
                ),
            )

            for i, contract in enumerate(contracts, 1):
                if i % 10 == 0:
                    await logger.ainfo(
                        'Progress for chain.',
                        chain_name=chain_name,
                        processed=i,
                        total=len(contracts),
                    )
                    save_progress(chain_results, chain_name)

                bytecode = await get_contract_code(contract, chain_config['providers'])
                if not bytecode or bytecode == '0x':
                    await logger.adebug(
                        'No bytecode found.',
                        contract_address=contract.contract_address,
                        chain_name=chain_name,
                    )
                    continue

                try:
                    contract_info = evmole.contract_info(
                        bytecode,
                        selectors=True,
                        arguments=True,
                        state_mutability=True,
                    )

                    if not contract_info.functions:
                        await logger.adebug(
                            'No functions identified by evmole.',
                            contract_address=contract.contract_address,
                        )
                        continue

                    for func in contract_info.functions:
                        if func.state_mutability in ('view', 'pure'):
                            for ankr_w3_instance in all_ankr_w3_instances:
                                try:
                                    call_params: TxParams = {
                                        'to': Web3.to_checksum_address(contract.contract_address),
                                        'data': HexStr(f'0x{func.selector}'),
                                    }
                                    data_bytes = await asyncio.to_thread(
                                        ankr_w3_instance.eth.call, call_params, 'latest'
                                    )
                                    data = '0x' + (data_bytes.hex() if data_bytes else '')
                                    if data and len(data) > 66:
                                        try:
                                            decoded_value = decode(['string'], decode_hex(data))[0]
                                            if any(
                                                proto in decoded_value.lower() for proto in ['http', 'www.', '.com']
                                            ):
                                                analysis = MethodAnalysis(
                                                    contract_address=contract.contract_address,
                                                    chain_name=contract.chain_name,
                                                    chain_id=contract.chain_id,
                                                    method_id=func.selector,
                                                    potential_url=decoded_value,
                                                    bytecode=bytecode,
                                                    functions=contract_info.functions,
                                                )
                                                chain_results.append(analysis)
                                                yield analysis
                                                break

                                        except Exception as decode_err:
                                            await logger.adebug(
                                                'Decode error for Ankr method.',
                                                contract_address=contract.contract_address,
                                                method_selector=func.selector,
                                                error=decode_err,
                                            )
                                            continue

                                    if not data:
                                        break
                                    else:
                                        break

                                except Exception as e:
                                    await logger.awarning(
                                        'Error during Ankr eth_call.',
                                        contract_address=contract.contract_address,
                                        method_selector=func.selector,
                                        error=e,
                                    )
                                    continue

                except Exception as e:
                    await logger.aexception(
                        'Error analyzing contract with evmole.',
                        contract_address=contract.contract_address,
                        error=e,
                    )

            save_progress(chain_results, chain_name)


def print_contract_analysis(info: ContractInfo) -> None:
    """Print the analysis results for a contract.

    Parameters
    ----------
    info : ContractInfo
        Complete analysis results for a contract.
    """
    _console.print('\n=== Malicious Contract Analysis ===')
    _console.print(f'\nContract Address: {info.contract_address}')
    _console.print(f'Redirect URL: {info.redirect_url}')
    _console.print(f'Contract Creation Date: {info.creation_date or "Unknown"}')
    _console.print(f'Contract Balance: {info.balance} ETH')
    _console.print(f'Contract Verified: {info.verified}')
    _console.print(f'\nBytecode Length: {len(info.bytecode) // 2} bytes')
    _console.print(f'Runtime Bytecode Length: {len(info.runtime_bytecode) // 2} bytes')

    if info.abi:
        _console.print('\nContract Methods:')
        for item in info.abi:
            if item.get('type') == 'function':
                inputs = ', '.join(f'{inp["type"]} {inp["name"]}' for inp in item.get('inputs', []))
                outputs = ', '.join(f'{out["type"]}' for out in item.get('outputs', []))
                _console.print(f'- {item["name"]}({inputs}) -> ({outputs})')
    else:
        _console.print('\nContract is not verified - ABI unavailable')


async def async_main() -> None:
    """Execute the main contract analysis workflow.

    This function orchestrates the analysis of all enriched contracts,
    logs the findings, and saves the results to a JSON file.
    """
    all_results = []
    method_ids = {}

    async for analysis in analyze_all_contracts():
        all_results.append(analysis)
        await logger.ainfo(
            'Found URL in contract.',
            chain_name=analysis.chain_name,
            contract_address=analysis.contract_address,
            method_id=analysis.method_id,
            url=analysis.potential_url,
        )

    output_file = ANALYSIS_DIR / 'url_methods_all.json'
    output_file.write_bytes(encoder.encode(all_results))
    await logger.ainfo('Analysis complete.', num_found_urls=len(all_results))

    for r in all_results:
        method_ids[r.method_id] = method_ids.get(r.method_id, 0) + 1

    await logger.ainfo('Method ID Distribution.', distribution=method_ids)


def main() -> None:
    asyncio.run(async_main())
