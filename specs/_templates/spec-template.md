# Spec NN: <nome da fase ou feature>

## Objetivo
Uma ou duas frases: o que entrega e para quem.

## Requisitos
Numere por prefixo da área (`B-1`, `I-3`...). Cada requisito é verificável e cita módulo e símbolo (`src/barcode_utils/parsers/boleto/bancario.py:parse`).
Para códigos: tipo (`ITF`, `QR_CODE`...), tamanho (44 barras, 47 linha bancária, 48 convênio), módulo de DV (10 ou 11).

## Modelos e contratos
Campos dos modelos Pydantic envolvidos (spec 00, seção 5), assinaturas públicas, flags da CLI `bd`, rotas `/v1` e códigos de erro. Mudanças em `v1` só aditivas.

## Critérios de aceite
Given/When/Then com dados concretos e sintéticos.

- **CA-1** Given <entrada>, When <ação>, Then <resultado observável>.

## Casos de borda
Entradas vazias, tamanhos inesperados, deadline estourado, limites de pixels e páginas, datas de fronteira (relógio injetável).

## Fora de escopo
O que esta spec explicitamente não faz.
