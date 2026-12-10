"""Localização dos lotes anotados usados na distribuição e na augmentation."""

import os
from pathlib import Path

from dotenv import dotenv_values

REPO_ROOT = Path(__file__).resolve().parents[1]
AUTO_ANNOTATE_LABELS_DIR = REPO_ROOT / "DataScrapper" / "images_auto_annotate_labels"


def pasta_anotada(nome: str) -> Path:
    if nome == "dataset-projeto":
        destino = os.environ.get("DATASET_PROJETO_DIR")
        if destino is None:
            destino = dotenv_values(REPO_ROOT / ".env").get("DATASET_PROJETO_DIR")
        if destino:
            return REPO_ROOT / Path(destino).expanduser()
    return AUTO_ANNOTATE_LABELS_DIR / nome
