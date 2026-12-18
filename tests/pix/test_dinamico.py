"""PIX dinâmico (spec 09, seção 1): SSRF, JWS e cache. Sem rede: DNS e transporte são falsos."""

import json
from collections.abc import Callable
from decimal import Decimal

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from barcode_utils.pix_dinamico import (
    LIMITE_BYTES,
    PixFetchError,
    _Cache,
    consultar_cobranca,
    jku_aceito,
)

HOST = "pix.psp.com.br"
URL = f"{HOST}/cobv/abc123"
IP_PUBLICO = "93.184.216.34"
PAYLOAD = {
    "calendario": {"dataDeVencimento": "2026-12-30", "expiracao": 3600},
    "valor": {"original": "123.45", "final": "123.45"},
    "chave": "7f7a8126-c9bb-4e04-b506-f8abfb162c2a",
    "txid": "abc123",
    "revisao": 2,
    "status": "ATIVA",
}


def resolver_de(mapa: dict[str, list[str]]) -> Callable[[str], list[str]]:
    return lambda host: mapa.get(host, [IP_PUBLICO])


def chaves(alg: str) -> tuple[object, dict[str, object]]:
    if alg == "RS256":
        privada: object = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pub = privada.public_key()  # type: ignore[attr-defined]
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(pub))
    else:
        privada = ec.generate_private_key(ec.SECP256R1())
        pub = privada.public_key()  # type: ignore[attr-defined]
        jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(pub))
    jwk.update({"kid": "k1", "alg": alg, "use": "sig"})
    return privada, {"keys": [jwk]}


def psp(
    alg: str = "ES256",
    *,
    jku: str = f"https://{HOST}/jwks",
    payload: dict[str, object] | None = None,
    jwks_de: dict[str, object] | None = None,
    chamadas: list[httpx.Request] | None = None,
) -> httpx.MockTransport:
    privada, jwks = chaves(alg)
    token = jwt.encode(
        payload or PAYLOAD, privada, algorithm=alg, headers={"kid": "k1", "jku": jku}
    )  # type: ignore[arg-type]

    def tratar(req: httpx.Request) -> httpx.Response:
        if chamadas is not None:
            chamadas.append(req)
        assert req.url.host == IP_PUBLICO, "a conexão deve usar o IP fixado"
        assert req.headers["Host"] == HOST
        assert req.extensions["sni_hostname"] == HOST
        if req.url.path == "/jwks":
            return httpx.Response(200, json=jwks_de or jwks)
        return httpx.Response(200, text=token)

    return httpx.MockTransport(tratar)


def consultar(transport: httpx.MockTransport, **kw: object) -> object:
    kw.setdefault("resolver", resolver_de({}))
    kw.setdefault("cache", _Cache())
    return consultar_cobranca(URL, transport=transport, **kw)  # type: ignore[arg-type]


@pytest.mark.parametrize("alg", ["ES256", "RS256"])
def test_jws_valido_devolve_cobranca(alg: str) -> None:
    c = consultar(psp(alg))
    assert c.valor_original == Decimal("123.45")  # type: ignore[attr-defined]
    assert c.chave == PAYLOAD["chave"]  # type: ignore[attr-defined]
    assert (c.txid, c.revisao, c.status, c.expiracao_s) == ("abc123", 2, "ATIVA", 3600)  # type: ignore[attr-defined]
    assert str(c.vencimento) == "2026-12-30"  # type: ignore[attr-defined]


def codigo(fn: Callable[[], object]) -> str:
    with pytest.raises(PixFetchError) as e:
        fn()
    return e.value.code


def test_jws_assinado_por_outra_chave_e_rejeitado() -> None:
    _, outro_jwks = chaves("ES256")
    t = psp("ES256", jwks_de=outro_jwks)
    assert codigo(lambda: consultar(t)) == "pix_fetch_assinatura"


def test_corpo_que_nao_e_jws_e_rejeitado() -> None:
    t = httpx.MockTransport(lambda req: httpx.Response(200, text="não sou jws"))
    assert codigo(lambda: consultar(t)) == "pix_fetch_jws"


def test_algoritmo_none_e_hs256_sao_rejeitados() -> None:
    for alg, chave in (("none", None), ("HS256", "segredo" * 8)):
        token = jwt.encode(PAYLOAD, chave, algorithm=alg, headers={"jku": f"https://{HOST}/jwks"})
        t = httpx.MockTransport(lambda req, tk=token: httpx.Response(200, text=tk))
        assert codigo(lambda t=t: consultar(t)) == "pix_fetch_alg"


@pytest.mark.parametrize(
    ("jku", "esperado"),
    [
        ("https://outro.exemplo.com/jwks", "pix_fetch_jku"),
        ("https://br/jwks", "pix_fetch_url"),
        ("https://com.br/jwks", "pix_fetch_jku"),
        ("http://pix.psp.com.br/jwks", "pix_fetch_url"),
        ("https://pix.psp.com.br:8443/jwks", "pix_fetch_porta"),
    ],
)
def test_jku_invalido_e_rejeitado(jku: str, esperado: str) -> None:
    assert codigo(lambda: consultar(psp(jku=jku))) == esperado


def test_jku_ancestral_com_etld1_e_aceito() -> None:
    assert jku_aceito("psp.com.br", "pix.psp.com.br")
    assert jku_aceito("pix.psp.com.br", "pix.psp.com.br")
    assert not jku_aceito("com.br", "pix.psp.com.br")
    assert not jku_aceito("br", "pix.psp.com.br")
    assert not jku_aceito("blogspot.com", "x.blogspot.com")  # sufixo público privado
    assert not jku_aceito("psp.com.br", "xpsp.com.br")  # rótulos inteiros
    assert not jku_aceito("pix.psp.com.br", "psp.com.br")  # filho não vale como pai


def test_jku_de_dominio_ancestral_busca_o_jwks_no_pai() -> None:
    privada, jwks = chaves("ES256")
    token = jwt.encode(
        PAYLOAD,
        privada,
        algorithm="ES256",  # type: ignore[arg-type]
        headers={"kid": "k1", "jku": "https://psp.com.br/jwks"},
    )

    def tratar(req: httpx.Request) -> httpx.Response:
        if req.headers["Host"] == "psp.com.br":
            return httpx.Response(200, json=jwks)
        return httpx.Response(200, text=token)

    c = consultar(httpx.MockTransport(tratar))
    assert c.txid == "abc123"  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "ip",
    [
        "10.0.0.5",
        "127.0.0.1",
        "169.254.169.254",
        "169.254.170.2",
        "192.168.1.1",
        "::1",
        "fe80::1",
        "::ffff:10.0.0.1",
        "100.64.0.1",
    ],
)
def test_ip_nao_publico_e_rejeitado(ip: str) -> None:
    chamadas: list[httpx.Request] = []
    t = psp(chamadas=chamadas)
    assert codigo(lambda: consultar(t, resolver=resolver_de({HOST: [ip]}))) == "pix_fetch_ip"
    assert chamadas == []  # nem chegou a conectar


def test_um_ip_privado_entre_varios_rejeita() -> None:
    r = resolver_de({HOST: [IP_PUBLICO, "10.0.0.5"]})
    assert codigo(lambda: consultar(psp(), resolver=r)) == "pix_fetch_ip"


@pytest.mark.parametrize(
    ("url", "esperado"),
    [
        ("http://pix.psp.com.br/x", "pix_fetch_url"),
        ("ftp://pix.psp.com.br/x", "pix_fetch_url"),
        ("pix.psp.com.br:8080/x", "pix_fetch_porta"),
        ("169.254.169.254/latest/meta-data", "pix_fetch_url"),
        ("usuario:senha@pix.psp.com.br/x", "pix_fetch_url"),
        ("localhost/x", "pix_fetch_url"),
    ],
)
def test_url_invalida_e_rejeitada(url: str, esperado: str) -> None:
    with pytest.raises(PixFetchError) as e:
        consultar_cobranca(url, transport=psp(), resolver=resolver_de({}), cache=_Cache())
    assert e.value.code == esperado


def test_redirect_nao_e_seguido() -> None:
    chamadas: list[str] = []

    def tratar(req: httpx.Request) -> httpx.Response:
        chamadas.append(str(req.url))
        return httpx.Response(302, headers={"Location": "https://169.254.169.254/"})

    assert codigo(lambda: consultar(httpx.MockTransport(tratar))) == "pix_fetch_redirect"
    assert len(chamadas) == 1


def test_resposta_maior_que_64kb_e_rejeitada() -> None:
    t = httpx.MockTransport(lambda req: httpx.Response(200, content=b"a" * (LIMITE_BYTES + 1)))
    assert codigo(lambda: consultar(t)) == "pix_fetch_grande"


def test_resposta_de_erro_do_psp_e_rejeitada() -> None:
    t = httpx.MockTransport(lambda req: httpx.Response(500))
    assert codigo(lambda: consultar(t)) == "pix_fetch_status"


def test_timeout_e_rejeitado() -> None:
    def tratar(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("lento", request=req)

    assert codigo(lambda: consultar(httpx.MockTransport(tratar))) == "pix_fetch_timeout"


def test_allow_list_de_dominios() -> None:
    t = psp()
    assert consultar(t, allow_domains=["psp.com.br"]).txid == "abc123"  # type: ignore[attr-defined]
    assert codigo(lambda: consultar(t, allow_domains=["outro.com.br"])) == "pix_fetch_dominio"


def test_cache_de_60s_por_url() -> None:
    chamadas: list[httpx.Request] = []
    t = psp(chamadas=chamadas)
    relogio = [1000.0]
    cache = _Cache()
    kw = {"cache": cache, "agora": lambda: relogio[0]}
    consultar(t, **kw)
    n = len(chamadas)  # cobrança + JWKS
    consultar(t, **kw)
    assert len(chamadas) == n  # dentro do TTL: sem nova consulta
    relogio[0] += 59.9
    consultar(t, **kw)
    assert len(chamadas) == n
    relogio[0] += 0.2  # passou de 60 s
    consultar(t, **kw)
    assert len(chamadas) == 2 * n


def test_falha_nao_e_cacheada() -> None:
    cache = _Cache()
    ruim = httpx.MockTransport(lambda req: httpx.Response(500))
    assert codigo(lambda: consultar(ruim, cache=cache)) == "pix_fetch_status"
    assert consultar(psp(), cache=cache).txid == "abc123"  # type: ignore[attr-defined]


def test_log_nao_traz_o_caminho(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("INFO", logger="barcode_utils.pix_dinamico"):
        consultar(psp())
    texto = " ".join(r.getMessage() for r in caplog.records)
    assert HOST in texto
    assert "abc123" not in texto
