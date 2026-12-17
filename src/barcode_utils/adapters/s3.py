"""Acesso ao S3 (spec 08, BT-1, BT-5 e BT-6): leitura de `input/`, escrita em `output/`, presign.

Um bucket com prefixos: o serviço só lê `input/` e só escreve em `output/`. Aqui a validação do
prefixo é a primeira barreira; a segunda é o IAM (Terraform). Mensagens de erro não trazem URIs
nem chaves de objeto.
"""

import re
from dataclasses import dataclass
from typing import Any

from barcode_utils.errors import BarcodeUtilsError, InputError, LimitExceeded

_URI = re.compile(r"^s3://([a-z0-9][a-z0-9.\-]{1,61}[a-z0-9])/(.+)$")


class S3IndisponivelError(BarcodeUtilsError):
    """Falha de rede, credencial ou serviço ao falar com o S3."""


def partir_uri(uri: str) -> tuple[str, str]:
    """`s3://bucket/chave` → (bucket, chave). Rejeita formato inválido e `..`/`//` na chave."""
    m = _URI.match(uri.strip())
    if m is None:
        raise InputError("`s3_uri` deve ter o formato s3://bucket/chave.")
    bucket, chave = m.groups()
    if ".." in chave.split("/") or "//" in chave or chave.startswith("/"):
        raise InputError("`s3_uri` contém caminho inválido.")
    return bucket, chave


def criar_cliente() -> Any:
    import boto3

    return boto3.client("s3")


@dataclass
class ArmazenamentoS3:
    bucket: str
    input_prefix: str = "input/"
    output_prefix: str = "output/"
    presign_ttl_s: int = 900
    client: Any = None

    def __post_init__(self) -> None:
        if self.client is None:
            self.client = criar_cliente()

    def _erro_s3(self, e: Exception) -> BarcodeUtilsError:
        from botocore.exceptions import ClientError

        if isinstance(e, ClientError):
            codigo = str(e.response.get("Error", {}).get("Code", ""))
            if codigo in ("404", "NoSuchKey", "NotFound"):
                return InputError("Objeto não encontrado.")
        return S3IndisponivelError("S3 indisponível.")

    def ler(self, uri: str, max_bytes: int) -> bytes:
        """Lê um objeto de `input/` do bucket configurado, recusando acima de `max_bytes`."""
        bucket, chave = partir_uri(uri)
        if bucket != self.bucket or not chave.startswith(self.input_prefix):
            raise InputError("`s3_uri` fora do bucket/prefixo permitido.")
        return self.ler_chave(bucket, chave, max_bytes)

    def ler_chave(self, bucket: str, chave: str, max_bytes: int) -> bytes:
        """Leitura sem checar o prefixo (uso da CLI, onde o IAM do usuário é a barreira)."""
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            resp = self.client.get_object(Bucket=bucket, Key=chave)
            tamanho = int(resp.get("ContentLength", 0))
            if tamanho > max_bytes:
                resp["Body"].close()
                raise LimitExceeded("Objeto acima do limite de tamanho.")
            data: bytes = resp["Body"].read(max_bytes + 1)
        except (BotoCoreError, ClientError) as e:
            raise self._erro_s3(e) from None
        if len(data) > max_bytes:
            raise LimitExceeded("Objeto acima do limite de tamanho.")
        return data

    def chave_anotada(self, sha256: str, pagina: int) -> str:
        return f"{self.output_prefix}{sha256}/p{pagina + 1}.png"

    def gravar(self, chave: str, png: bytes) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        if not chave.startswith(self.output_prefix):
            raise InputError("Chave fora do prefixo de saída.")
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=chave,
                Body=png,
                ContentType="image/png",
                ServerSideEncryption="AES256",
            )
        except (BotoCoreError, ClientError) as e:
            raise self._erro_s3(e) from None

    def url(self, chave: str) -> str:
        url: str = self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": chave},
            ExpiresIn=self.presign_ttl_s,
        )
        return url

    def gravar_anotadas(self, sha256: str, pngs: dict[int, bytes]) -> dict[int, str]:
        """Grava um PNG por página e devolve página → URL pré-assinada."""
        urls: dict[int, str] = {}
        for pagina, png in pngs.items():
            chave = self.chave_anotada(sha256, pagina)
            self.gravar(chave, png)
            urls[pagina] = self.url(chave)
        return urls

    def listar(self, bucket: str, prefixo: str) -> list[str]:
        """Chaves (ordenadas) sob `prefixo`, sem os "diretórios" vazios."""
        from botocore.exceptions import BotoCoreError, ClientError

        chaves: list[str] = []
        try:
            pag = self.client.get_paginator("list_objects_v2")
            for pagina in pag.paginate(Bucket=bucket, Prefix=prefixo):
                chaves += [
                    o["Key"] for o in pagina.get("Contents", []) if not o["Key"].endswith("/")
                ]
        except (BotoCoreError, ClientError) as e:
            raise self._erro_s3(e) from None
        return sorted(chaves)
