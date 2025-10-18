# This module contains code adapted from the Ankr Python SDK (License MIT), the canonical source of which is available
# here, on GitHub: https://github.com/Ankr-network/ankr-python-sdk

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Literal, Protocol, cast

from msgspec import Struct, field
from web3 import HTTPProvider, Web3
from web3._utils.empty import empty
from web3.middleware import ExtraDataToPOAMiddleware
from web3.types import RPCEndpoint, RPCResponse

from ._utils import remove_none_values

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from ens import ENS
    from eth_typing import URI
    from web3.eth import Eth
    from web3.module import Module


__all__ = (
    'APIError',
    'AnkrEthRpc',
    'AnkrRpc',
    'AnkrWeb3',
    'ArbitrumHTTPProvider',
    'AvalancheHTTPProvider',
    'BaseHttpProvider',
    'BscHTTPProvider',
    'CeloHTTPProvider',
    'EthHTTPProvider',
    'FantomHTTPProvider',
    'GnosisHTTPProvider',
    'HarmonyHTTPProvider',
    'IotexHTTPProvider',
    'MoonbeamHTTPProvider',
    'MultichainHTTPProvider',
    'NearHTTPProvider',
    'NervosHTTPProvider',
    'OptimismHTTPProvider',
    'OptimismSepoliaHTTPProvider',
    'PolygonHTTPProvider',
    'SolanaHTTPProvider',
    'SyscoinHTTPProvider',
    'TProviderConstructor',
    'http_provider_constructor',
)

_SentinelENS = cast('ENS', empty)


class APIError(Exception):
    """Base exception for API errors."""


class TProviderConstructor(Protocol):
    def __call__(self, api_key: str | None = None, request_kwargs: Any | None = None) -> HTTPProvider: ...


class _Web3NamedMeta(type):
    def __new__(
        cls,
        name: str,  # noqa: ARG004
        bases: tuple[type, ...],
        namespace: dict[str, Any],
        **kwargs: Any,
    ) -> type:
        return super().__new__(cls, 'Web3', bases, namespace)


class AnkrWeb3(Web3, metaclass=_Web3NamedMeta):
    eth: Eth
    arbitrum: Eth
    avalanche: Eth
    bsc: Eth
    celo: Eth
    fantom: Eth
    gnosis: Eth
    harmony: Eth
    iotex: Eth
    moonbeam: Eth
    nervos: Eth
    optimism: Eth
    polygon: Eth
    syscoin: Eth

    def __init__(
        self,
        api_key: str,
        request_kwargs: object | None = None,
        middlewares: Sequence[object] | None = None,
        modules: dict[str, type[Module] | Sequence[object]] | None = None,
        external_modules: dict[str, type[Module] | Sequence[object]] | None = None,
        ens: ENS = _SentinelENS,
    ) -> None:
        self._api_key = api_key
        self._request_kwargs = request_kwargs
        self._middlewares = middlewares
        self._modules = modules
        self._external_modules = external_modules
        self._ens = ens

        eth_provider = EthHTTPProvider(api_key, request_kwargs)
        super().__init__(eth_provider, middlewares, modules, external_modules, ens)

        self.arbitrum = self._new_evm_chain(ArbitrumHTTPProvider)
        self.avalanche = self._new_evm_chain(AvalancheHTTPProvider)
        self.bsc = self._new_evm_chain(BscHTTPProvider)
        self.celo = self._new_evm_chain(CeloHTTPProvider)
        self.fantom = self._new_evm_chain(FantomHTTPProvider)
        self.gnosis = self._new_evm_chain(GnosisHTTPProvider)
        self.harmony = self._new_evm_chain(HarmonyHTTPProvider)
        self.iotex = self._new_evm_chain(IotexHTTPProvider)
        self.moonbeam = self._new_evm_chain(MoonbeamHTTPProvider)
        self.nervos = self._new_evm_chain(NervosHTTPProvider)
        self.optimism = self._new_evm_chain(OptimismHTTPProvider)
        self.polygon = self._new_evm_chain(PolygonHTTPProvider)
        self.syscoin = self._new_evm_chain(SyscoinHTTPProvider)

    def _new_evm_chain(self, provider: TProviderConstructor) -> Eth:
        w3 = Web3(
            provider(self._api_key, self._request_kwargs),
            self._middlewares,
            self._modules,
            self._external_modules,
            self._ens,
        )

        w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
        return w3.eth


class AnkrRpc(Struct):
    chain_id: int
    url_base: str
    url_scheme: Literal['https', 'wss'] = field(default='https')
    explorer_url: str = field(default='')
    token_symbol: str = field(default='')
    api_key: str = field(default='')

    @property
    def explorer_tx_url_base(self) -> str:
        return f'{explr_url}/tx' if (explr_url := self.explorer_url.strip().strip('/')) else ''

    @property
    def explorer_address_url_base(self) -> str:
        return f'{explr_url}/address' if (explr_url := self.explorer_url.strip().strip('/')) else ''

    @property
    def url(self) -> str:
        if self.url_scheme == 'wss':
            return f'{self.url_scheme}://{self.url_base}/ws/{self.api_key}'
        return f'{self.url_scheme}://{self.url_base}/{self.api_key}'

    def __str__(self) -> str:
        return self.url

    def __repr__(self) -> str:
        return f"<class '{self.__class__.__name__}': '{self.url.replace(self.api_key, ('*' * len(self.api_key)))}'>"


class MultichainHTTPProvider(HTTPProvider):
    def __init__(
        self,
        api_key: str,
        endpoint_uri: URI | str | None = None,
        request_kwargs: Any | None = None,
        session: Any | None = None,
    ) -> None:
        endpoint_uri = endpoint_uri or ''
        super().__init__(endpoint_uri + api_key, request_kwargs, session)

    def make_request(self, method: RPCEndpoint, params: Any) -> RPCResponse:
        response = super().make_request(method, remove_none_values(params.to_dict().copy()))
        if response.get('error'):
            raise APIError(response.get('error', 'Something went wrong!'))
        if 'result' not in response:
            msg = 'Result returned empty!'
            raise APIError(msg)
        return response

    def call_method(
        self,
        rpc: str,
        request: Any,
        reply: Any,
    ) -> Any:
        response = self.make_request(RPCEndpoint(rpc), request)
        return reply.from_dict(**response['result'])  # pyright: ignore[reportTypedDictNotRequiredAccess]

    def call_method_paginated(
        self,
        *,
        rpc: str,
        request: Any,
        reply: Any,
        iterable_name: str,
        iterable_type: type[Any],
        limit: int | None = None,
    ) -> Iterable[Any]:
        response = self.make_request(RPCEndpoint(rpc), request)
        reply = reply.from_dict(**response['result'])  # pyright: ignore[reportTypedDictNotRequiredAccess]

        items: list[Any] = getattr(reply, iterable_name) or []

        if limit:
            if limit <= len(items):
                yield from items[:limit]
                return
            limit -= len(items)

        yield from items

        if reply.nextPageToken:
            request.pageToken = reply.nextPageToken
            yield from self.call_method_paginated(
                rpc=RPCEndpoint(rpc),
                request=request,
                reply=reply,
                iterable_name=iterable_name,
                iterable_type=iterable_type,
                limit=limit,
            )


def http_provider_constructor(url: str) -> TProviderConstructor:
    def init(
        api_key: str | None = None,
        request_kwargs: Any | None = None,
    ) -> HTTPProvider:
        if api_key is None:
            api_key = ''

        cleaned_api_key = api_key.strip('"')
        return HTTPProvider(f'{url}/{cleaned_api_key}', request_kwargs)

    return init


AnkrEthRpc = AnkrRpc(
    chain_id=1,
    url_base='rpc.ankr.com/eth/',
    api_key=os.getenv('ANKR_API_KEY', ''),
)

ArbitrumHTTPProvider = http_provider_constructor('https://rpc.ankr.com/arbitrum')
AvalancheHTTPProvider = http_provider_constructor('https://rpc.ankr.com/avalanche')
BscHTTPProvider = http_provider_constructor('https://rpc.ankr.com/bsc')
CeloHTTPProvider = http_provider_constructor('https://rpc.ankr.com/celo')
EthHTTPProvider = http_provider_constructor('https://rpc.ankr.com/eth')
BaseHttpProvider = http_provider_constructor('https://rpc.ankr.com/base')
FantomHTTPProvider = http_provider_constructor('https://rpc.ankr.com/fantom')
GnosisHTTPProvider = http_provider_constructor('https://rpc.ankr.com/gnosis')
HarmonyHTTPProvider = http_provider_constructor('https://rpc.ankr.com/harmony')
IotexHTTPProvider = http_provider_constructor('https://rpc.ankr.com/iotex')
MoonbeamHTTPProvider = http_provider_constructor('https://rpc.ankr.com/moonbeam')
NervosHTTPProvider = http_provider_constructor('https://rpc.ankr.com/nervos')
OptimismHTTPProvider = http_provider_constructor('https://rpc.ankr.com/optimism')
OptimismSepoliaHTTPProvider = http_provider_constructor('https://rpc.ankr.com/optimism')
PolygonHTTPProvider = http_provider_constructor('https://rpc.ankr.com/polygon')
SyscoinHTTPProvider = http_provider_constructor('https://rpc.ankr.com/syscoin')
NearHTTPProvider = http_provider_constructor('https://rpc.ankr.com/near')
SolanaHTTPProvider = http_provider_constructor('https://rpc.ankr.com/solana')


_rpc_configs = {
    'Ethereum': {'providers': [('ankr', EthHTTPProvider(os.getenv('ANKR_API_KEY')))], 'priority': 1},
    'Arbitrum One': {'providers': [('ankr', ArbitrumHTTPProvider(os.getenv('ANKR_API_KEY')))], 'priority': 2},
    'BSC': {'providers': [('ankr', BscHTTPProvider(os.getenv('ANKR_API_KEY')))], 'priority': 3},
    'Optimism': {'providers': [('ankr', OptimismHTTPProvider(os.getenv('ANKR_API_KEY')))], 'priority': 4},
    'Polygon': {'providers': [('ankr', PolygonHTTPProvider(os.getenv('ANKR_API_KEY')))], 'priority': 5},
    'Base': {'providers': [('ankr', BaseHttpProvider(os.getenv('ANKR_API_KEY')))], 'priority': 6},
}

PROVIDER_RPCS: dict[str, dict[str, Any]] = {}

for chain_name, config in _rpc_configs.items():
    prepared_providers_list = []

    for provider_type, provider_val in config['providers']:
        prepared_providers_list.append((provider_type, Web3(provider_val)))

    PROVIDER_RPCS[chain_name] = {'providers': prepared_providers_list, 'priority': config['priority']}
