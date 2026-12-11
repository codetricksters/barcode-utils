"""Pré-processamento `cleanup_barcode` (spec 03, I-5). Requer o extra [cv]."""

import numpy as np
from numpy.typing import NDArray

PERCENTIL_P = 10  # constante interna; só muda por PR com evidência de recall no golden set


def cv_disponivel() -> bool:
    try:
        import cv2  # noqa: F401
    except ImportError:
        return False
    return True


def cleanup_barcode(cinza: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """Fechamento vertical, supressão de colunas escuras (percentil P) e binarização de Otsu."""
    import cv2

    elemento = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 21))
    fechada = cv2.morphologyEx(cinza, cv2.MORPH_CLOSE, elemento)
    densidade = cinza.astype(np.int64).sum(axis=0)
    limiar = np.percentile(densidade, PERCENTIL_P)
    thresh = fechada.copy()
    thresh[:, densidade < limiar] = 0
    _, binaria = cv2.threshold(thresh, 128, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return np.asarray(binaria, dtype=np.uint8)
