"""Keeps the scraper out of private networks, such as a cloud server's own metadata address."""

import socket
from ipaddress import ip_address

from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.resolver import ThreadedResolver


class PrivateAddressError(OSError):
    pass


def check_public(address: str) -> None:
    ip = ip_address(address.partition("%")[0])
    if not ip.is_global or ip.is_multicast:
        raise PrivateAddressError(f"{address} is a private address")


def check_literal(host: str) -> None:
    """A host written as an address is never looked up, so it is checked here."""
    try:
        ip_address(host.partition("%")[0])
    except ValueError:
        return
    check_public(host)


class PublicResolver(AbstractResolver):
    """Checks the address that is really used for the connection, so a changed DNS answer cannot pass."""

    def __init__(self) -> None:
        self._resolver = ThreadedResolver()

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        results = await self._resolver.resolve(host, port, family)
        for result in results:
            check_public(result["host"])
        return results

    async def close(self) -> None:
        await self._resolver.close()
