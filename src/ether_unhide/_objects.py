from datetime import datetime
from typing import Any

import evmole
from anyio import Path
from msgspec import Struct, field


class ContractInfo(Struct):
    redirect_url: str
    contract_address: str
    creation_date: datetime | None
    verified: bool
    abi: list[dict[str, Any]] | None
    balance: float
    bytecode: str
    runtime_bytecode: str
    raw_responses: dict[str, dict[str, Any]]
    output_dir: Path | str | None = None


class NodeAttributes(Struct):
    rpc_evm: bool = field(default=False)
    rpc_tendermint: bool = field(default=False)
    rest_tendermint: bool = field(default=False)
    rest_cosmos: bool = field(default=False)
    testnet: bool = field(default=False)
    beacon: bool = field(default=False)


class BlockchainRpc(Struct):
    rpc_evm_supported_methods: list[str] = field(default_factory=list)
    rpc_tendermint_supported_methods: list[str] = field(default_factory=list)
    rest_cosmos_supported_methods: list[str] = field(default_factory=list)
    rest_tendermint_supported_methods: list[str] = field(default_factory=list)


class EnrichedContract(Struct):
    creation_tx_hash: str
    contract_address: str
    chain_name: str
    chain_id: int | None
    network_id: int | None
    explorer_url: str | None
    native_currency: dict[str, str | int] | None


class MethodAnalysis(Struct):
    contract_address: str
    chain_name: str
    chain_id: int | None
    method_id: str
    potential_url: str | None
    bytecode: str
    functions: list[evmole.Function]
