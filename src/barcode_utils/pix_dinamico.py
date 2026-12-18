"""Consulta de PIX dinâmico ao PSP (spec 09, seção 1; X-1 a X-4).

Só roda com o extra `[pix]` (`httpx`, `pyjwt[crypto]`, `publicsuffix2`). Nada aqui lê o ambiente
(RNF-7): lista de domínios, resolvedor DNS, transporte HTTP e relógio entram por parâmetro.

A consulta pode contar como acesso no PSP (X-4). Por isso o log registra só o host, nunca o
caminho (que carrega o identificador da cobrança), e o resultado fica em cache por 60 s.
"""

import ipaddress
import json
import logging
import socket
import threading
import time
from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

from barcode_utils.errors import BarcodeUtilsError, InputError
from barcode_utils.models import PixCobranca

log = logging.getLogger("barcode_utils.pix_dinamico")

LIMITE_BYTES = 64 * 1024  # X-3
TIMEOUT_S = 3.0  # X-3
TTL_CACHE_S = 60.0  # X-4
_CACHE_MAX = 256
_ALGORITMOS = ("RS256", "ES256")

Resolvedor = Callable[[str], Sequence[str]]


class PixFetchError(BarcodeUtilsError):
    """Consulta recusada ou falha. `code` é estável e não carrega URL nem conteúdo."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def exigir_extra() -> None:
    """`InputError` com a dica do extra quando `[pix]` não está instalado (spec 09, seção 1)."""
    try:
        import httpx  # noqa: F401
        import jwt  # noqa: F401
        import publicsuffix2  # noqa: F401
    except ImportError as e:
        raise InputError(
            "fetch_pix_dynamic exige o extra [pix]: pip install 'barcode-utils[pix]'"
        ) from e


def resolver_dns(host: str) -> list[str]:
    """Resolve na aplicação (X-3); o IP validado é o mesmo usado na conexão."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as e:
        raise PixFetchError("pix_fetch_dns", "Não foi possível resolver o host do PSP") from e
    return sorted({str(info[4][0]) for info in infos})


def _ip_publico(endereco: str) -> bool:
    try:
        ip = ipaddress.ip_address(endereco)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global  # exclui privados, loopback, link-local (169.254.x.x) e reservados


def _validar_url(url: str) -> tuple[str, str]:
    """Devolve `(host, caminho+query)` de uma URL https:443 sem credenciais nem IP literal."""
    partes = urlsplit(url)
    if partes.scheme != "https":
        raise PixFetchError("pix_fetch_url", "Só https é aceito")
    if partes.username is not None or partes.password is not None:
        raise PixFetchError("pix_fetch_url", "URL com credenciais")
    try:
        porta = partes.port
    except ValueError as e:
        raise PixFetchError("pix_fetch_url", "Porta inválida") from e
    if porta not in (None, 443):
        raise PixFetchError("pix_fetch_porta", "Só a porta 443 é aceita")
    host = (partes.hostname or "").lower().rstrip(".")
    if not host or "." not in host:
        raise PixFetchError("pix_fetch_url", "Host ausente ou sem domínio")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise PixFetchError("pix_fetch_url", "IP literal não é aceito")
    caminho = partes.path or "/"
    if partes.query:
        caminho += "?" + partes.query
    return host, caminho


def _no_allow_list(host: str, dominios: Sequence[str]) -> bool:
    if not dominios:
        return True
    return any(
        host == d or host.endswith("." + d) for d in (x.lower().strip(".") for x in dominios)
    )


def _get(
    url: str,
    *,
    allow_domains: Sequence[str],
    resolver: Resolvedor,
    transport: Any | None,
) -> bytes:
    """GET seguro (X-3): https:443, DNS próprio, IP público fixado, sem redirects, ≤ 64 KB."""
    import httpx

    host, caminho = _validar_url(url)
    if not _no_allow_list(host, allow_domains):
        raise PixFetchError("pix_fetch_dominio", "Domínio fora da lista permitida")
    ips = list(resolver(host))
    if not ips or not all(_ip_publico(ip) for ip in ips):
        raise PixFetchError("pix_fetch_ip", "O host resolve para endereço não público")
    ip = ips[0]
    alvo = f"[{ip}]" if ":" in ip else ip
    inicio = time.monotonic()
    try:
        with (
            httpx.Client(
                transport=transport,
                timeout=httpx.Timeout(TIMEOUT_S),
                follow_redirects=False,
                trust_env=False,
            ) as cliente,
            cliente.stream(
                "GET",
                f"https://{alvo}{caminho}",
                headers={"Host": host, "Accept": "application/json, application/jose"},
                extensions={"sni_hostname": host},
            ) as resposta,
        ):
            if 300 <= resposta.status_code < 400:
                raise PixFetchError("pix_fetch_redirect", "Redirect não é seguido")
            if resposta.status_code != 200:
                raise PixFetchError("pix_fetch_status", f"PSP respondeu {resposta.status_code}")
            corpo = bytearray()
            for pedaco in resposta.iter_bytes():
                corpo.extend(pedaco)
                if len(corpo) > LIMITE_BYTES:
                    raise PixFetchError("pix_fetch_grande", "Resposta maior que 64 KB")
                if time.monotonic() - inicio > TIMEOUT_S:
                    raise PixFetchError("pix_fetch_timeout", "Tempo esgotado")
            return bytes(corpo)
    except httpx.TimeoutException as e:
        raise PixFetchError("pix_fetch_timeout", "Tempo esgotado") from e
    except httpx.HTTPError as e:
        raise PixFetchError("pix_fetch_rede", "Falha de rede ao consultar o PSP") from e


def jku_aceito(host_jku: str, host_url: str) -> bool:
    """X-1: mesmo host, ou domínio ancestral que tenha eTLD+1 (nunca `com.br`/`br`)."""
    import publicsuffix2

    jku, alvo = host_jku.lower().rstrip("."), host_url.lower().rstrip(".")
    if jku == alvo:
        return True
    if not alvo.endswith("." + jku):
        return False
    return bool(publicsuffix2.get_tld(jku) != jku)  # sufixo público (inclui a seção privada)


def _decimal(valor: object) -> Decimal | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return Decimal(str(valor))
    except InvalidOperation:
        return None


def _inteiro(valor: object) -> int | None:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) else None


def _texto(valor: object) -> str | None:
    return valor if isinstance(valor, str) else None


def _data(valor: object) -> date | None:
    if not isinstance(valor, str):
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError:
        return None


def _cobranca(payload: dict[str, Any]) -> PixCobranca:
    """X-2: campos da cobrança imediata (`cob`) e com vencimento (`cobv`)."""
    cal = payload.get("calendario")
    val = payload.get("valor")
    cal = cal if isinstance(cal, dict) else {}
    val = val if isinstance(val, dict) else {}
    return PixCobranca(
        expiracao_s=_inteiro(cal.get("expiracao")),
        vencimento=_data(cal.get("dataDeVencimento")),
        valor_original=_decimal(val.get("original")),
        valor_final=_decimal(val.get("final")),
        chave=_texto(payload.get("chave")),
        txid=_texto(payload.get("txid")),
        revisao=_inteiro(payload.get("revisao")),
        status=_texto(payload.get("status")),
    )


def _verificar_jws(
    token: str,
    host_url: str,
    *,
    allow_domains: Sequence[str],
    resolver: Resolvedor,
    transport: Any | None,
) -> dict[str, Any]:
    import jwt

    try:
        cabecalho = jwt.get_unverified_header(token)
    except jwt.PyJWTError as e:
        raise PixFetchError("pix_fetch_jws", "Resposta não é um JWS válido") from e
    alg = cabecalho.get("alg")
    if alg not in _ALGORITMOS:
        raise PixFetchError("pix_fetch_alg", "Algoritmo do JWS não permitido")
    jku = cabecalho.get("jku")
    if not isinstance(jku, str):
        raise PixFetchError("pix_fetch_jku", "JWS sem jku")
    host_jku, _ = _validar_url(jku)
    if not jku_aceito(host_jku, host_url):
        raise PixFetchError("pix_fetch_jku", "jku fora do host da cobrança")
    try:
        jwks = json.loads(
            _get(jku, allow_domains=allow_domains, resolver=resolver, transport=transport)
        )
        chaves = jwks["keys"]
    except (ValueError, KeyError, TypeError) as e:
        raise PixFetchError("pix_fetch_jwks", "JWKS inválido") from e
    kid = cabecalho.get("kid")
    candidatas = [k for k in chaves if isinstance(k, dict) and (kid is None or k.get("kid") == kid)]
    if len(candidatas) != 1:
        raise PixFetchError("pix_fetch_jwks", "Chave do JWKS não encontrada")
    try:
        chave = jwt.PyJWK.from_dict(candidatas[0]).key
        payload = jwt.decode(
            token,
            chave,
            algorithms=[alg],
            options={
                "verify_exp": False,
                "verify_nbf": False,
                "verify_iat": False,
                "verify_aud": False,
            },
        )
    except (jwt.PyJWTError, ValueError, TypeError) as e:
        raise PixFetchError("pix_fetch_assinatura", "Assinatura do JWS inválida") from e
    if not isinstance(payload, dict):
        raise PixFetchError("pix_fetch_jws", "Payload do JWS inesperado")
    return payload


class _Cache:
    def __init__(self) -> None:
        self._dados: dict[str, tuple[float, PixCobranca]] = {}
        self._trava = threading.Lock()

    def obter(self, chave: str, agora: float) -> PixCobranca | None:
        with self._trava:
            item = self._dados.get(chave)
            if item is None or item[0] <= agora:
                self._dados.pop(chave, None)
                return None
            return item[1]

    def guardar(self, chave: str, valor: PixCobranca, expira: float, agora: float) -> None:
        with self._trava:
            if len(self._dados) >= _CACHE_MAX:
                self._dados = {k: v for k, v in self._dados.items() if v[0] > agora}
                while len(self._dados) >= _CACHE_MAX:
                    self._dados.pop(next(iter(self._dados)))
            self._dados[chave] = (expira, valor)

    def limpar(self) -> None:
        with self._trava:
            self._dados.clear()


CACHE_PADRAO = _Cache()


def consultar_cobranca(
    url: str,
    *,
    allow_domains: Sequence[str] = (),
    resolver: Resolvedor | None = None,
    transport: Any | None = None,
    agora: Callable[[], float] = time.monotonic,
    cache: _Cache | None = None,
    ttl_s: float = TTL_CACHE_S,
) -> PixCobranca:
    """Consulta a cobrança no PSP e verifica o JWS (X-1 a X-4).

    `url` é o valor da tag 25 do BR Code (sem esquema) ou uma URL `https://`. Lança
    `PixFetchError` para qualquer recusa; o `code` é estável e a mensagem nunca traz a URL.
    """
    exigir_extra()
    cache = CACHE_PADRAO if cache is None else cache
    completa = url if "://" in url else f"https://{url}"
    host, _ = _validar_url(completa)
    chave = completa
    t = agora()
    achado = cache.obter(chave, t)
    if achado is not None:
        return achado
    resolve = resolver or resolver_dns
    log.info("Consulta de PIX dinâmico ao PSP %s", host)
    corpo = _get(completa, allow_domains=allow_domains, resolver=resolve, transport=transport)
    token = corpo.decode("ascii", errors="replace").strip()
    payload = _verificar_jws(
        token, host, allow_domains=allow_domains, resolver=resolve, transport=transport
    )
    cobranca = _cobranca(payload)
    cache.guardar(chave, cobranca, t + ttl_s, t)
    return cobranca
