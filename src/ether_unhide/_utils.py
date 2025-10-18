import asyncio
from typing import Any

import evmole
from msgspec.json import Decoder, Encoder
from structlog import get_logger
from web3 import Web3

from ._constants import ANALYSIS_DIR
from ._objects import EnrichedContract, MethodAnalysis

logger = get_logger('ether-unhide')


__all__ = (
    'decoder',
    'encoder',
    'get_contract_code',
    'remove_none_values',
    'save_progress',
)


def _enc_hook(obj: Any) -> dict[str, Any]:
    if isinstance(obj, evmole.Function):
        return {
            'selector': obj.selector,
            'bytecode_offset': obj.bytecode_offset,
            'arguments': obj.arguments,
            'state_mutability': obj.state_mutability,
        }
    msg = f'Cannot encode object of type {type(obj)}'
    raise NotImplementedError(msg)


decoder = Decoder(list[EnrichedContract])
encoder = Encoder(enc_hook=_enc_hook)


def remove_none_values(obj: list[Any] | dict[str, Any]) -> list[Any] | dict[str, Any]:
    if isinstance(obj, list):
        return [o for o in obj if o is not None]
    return {k: v for k, v in obj.items() if v is not None}


def save_progress(results: list[MethodAnalysis], chain_name: str) -> None:
    output_file = ANALYSIS_DIR / f'url_methods_{chain_name.lower().replace(" ", "_")}.json'
    output_file.write_bytes(encoder.encode(results))


async def get_contract_code(contract: EnrichedContract, providers_list: list[tuple[str, Web3]]) -> str | None:
    for provider_name, w3_instance in providers_list:
        try:
            bytecode = await asyncio.to_thread(
                w3_instance.eth.get_code,
                Web3.to_checksum_address(contract.contract_address),
            )

            bytecode_hex = '0x' + (bytecode.hex() if bytecode else '')

            if bytecode_hex and bytecode_hex != '0x':
                return bytecode_hex

        except Exception as e:
            await logger.aexception(
                'Error fetching bytecode via Ankr Web3.',
                provider_name=provider_name,
                contract_address=contract.contract_address,
                error=e,
            )
            continue
    return None
