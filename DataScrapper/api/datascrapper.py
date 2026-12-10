from __future__ import annotations

import re
import os
import json
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool

from DataScrapper.dataset_paths import AUTO_ANNOTATE_LABELS_DIR, pasta_anotada
from DataScrapper.listas_termos.gerar_termos import GeradorTermosBusca, normalizar_lista_classes


REPO_ROOT = Path(__file__).resolve().parents[2]
LISTAS_TERMOS_DIR = REPO_ROOT / "DataScrapper" / "listas_termos"
IMAGES_DIR = REPO_ROOT / "DataScrapper" / "images"
SCRIPT_PATH = REPO_ROOT / "coleta_e_limpeza.sh"
AUGMENT_TONALIDADES_SCRIPT_PATH = REPO_ROOT / "DataScrapper" / "augment_tonalidades.py"


class ColetaLimpezaRequest(BaseModel):
    nome_lista: str = Field(
        default="api_termos",
        description="Nome do arquivo .txt temporario criado em DataScrapper/listas_termos, sem extensao.",
        examples=["Dinheiro"],
    )
    limite: int = Field(default=80, ge=1, description="Limite de imagens por termo.")
    min_larg: int = Field(default=200, ge=1, description="Largura minima aceita.")
    min_alt: int = Field(default=200, ge=1, description="Altura minima aceita.")
    max_larg: int = Field(default=1280, ge=1, description="Largura maxima aceita.")
    max_alt: int = Field(default=720, ge=1, description="Altura maxima aceita.")
    limpeza: bool = Field(
        default=True,
        description="Se false, pula a etapa de limpeza do dataset.",
    )
    limpeza_visual: bool = Field(
        default=True,
        description="Equivale ao argumento --limpeza_visual do shell.",
    )
    anonimo: bool = Field(
        default=False,
        description="Se true, executa o ChromeDriver em modo anonimo.",
    )

    @field_validator("nome_lista")
    @classmethod
    def validar_nome_lista(cls, value: str) -> str:
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
            raise ValueError("Use apenas letras, numeros, hifen e underline.")
        return value

    @field_validator("max_larg")
    @classmethod
    def validar_largura_maxima(cls, value: int, info) -> int:
        min_larg = info.data.get("min_larg")
        if min_larg is not None and value < min_larg:
            raise ValueError("max_larg deve ser maior ou igual a min_larg.")
        return value

    @field_validator("max_alt")
    @classmethod
    def validar_altura_maxima(cls, value: int, info) -> int:
        min_alt = info.data.get("min_alt")
        if min_alt is not None and value < min_alt:
            raise ValueError("max_alt deve ser maior ou igual a min_alt.")
        return value


class ColetaLimpezaResponse(BaseModel):
    comando: list[str]
    arquivo_termos: str
    images_dir: str
    auto_annotate_labels_dir: str
    returncode: int
    termos_submetidos: list[str]
    imagens_resultantes: int


class GerarTermosRequest(BaseModel):
    classes: str = Field(
        ...,
        description="Classes separadas por virgula ou quebra de linha.",
        examples=["dinheiro, arma, faca, municao, drogas, cartao, documento, boleto, print"],
        json_schema_extra={"format": "textarea"},
    )

    @field_validator("classes")
    @classmethod
    def validar_classes(cls, value: str) -> str:
        classes = normalizar_lista_classes(value)
        if len(classes) < 2:
            raise ValueError("Informe pelo menos duas classes.")
        return ", ".join(classes)


class GerarTermosResponse(BaseModel):
    arquivo_termos: str
    data: str
    classes: list[str]
    total_termos: int
    conteudo: str


class AugmentTonalidadesRequest(BaseModel):
    nome_pasta: str = Field(
        default="",
        description="Nome do lote em DataScrapper/images_auto_annotate_labels ou dataset-projeto (DATASET_PROJETO_DIR). Se vazio, usa a data de hoje.",
        examples=["2026-05-30"],
    )

    @field_validator("nome_pasta")
    @classmethod
    def validar_nome_pasta(cls, value: str) -> str:
        value = value.strip()
        if value in {".", ".."} or "/" in value or "\\" in value or "\0" in value:
            raise ValueError("Informe apenas o nome da pasta, sem caminho.")
        return value


class AugmentTonalidadesResponse(BaseModel):
    comando: list[str]
    nome_pasta: str
    input_dir: str
    output_dir: str
    returncode: int
    imagens_resultantes: int
    imagens_encontradas: int = 0
    imagens_validas: int = 0
    imagens_invalidas: int = 0
    labels_faltantes: int = 0
    originais_copiadas: int = 0
    transformadas_geradas: int = 0
    transformacoes_puladas: int = 0
    erros: int = 0
    duracao_segundos: float = 0


router = APIRouter(prefix="/api/1/datascrapper", tags=["DataScrapper"])
gerador_termos_busca = GeradorTermosBusca()


def contar_imagens() -> int:
    return contar_imagens_em(IMAGES_DIR)


def contar_imagens_em(images_dir: Path) -> int:
    if not images_dir.exists():
        return 0

    extensoes = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".avif"}
    return sum(1 for path in images_dir.iterdir() if path.is_file() and path.suffix.lower() in extensoes)


def criar_diretorio_com_permissao(caminho: Path) -> Path:
    caminho.mkdir(parents=True, exist_ok=True, mode=0o777)
    caminho.chmod(0o777)
    return caminho


def ajustar_dono_pelo_diretorio_pai(caminho: Path) -> None:
    if not caminho.exists():
        return

    referencia = caminho.parent
    try:
        stat_referencia = referencia.stat()
    except OSError:
        return

    uid = stat_referencia.st_uid
    gid = stat_referencia.st_gid

    caminhos = [caminho]
    if caminho.is_dir():
        caminhos.extend(caminho.rglob("*"))

    for path in caminhos:
        try:
            os.chown(path, uid, gid)
        except PermissionError:
            return
        except OSError:
            continue


def criar_dirs_do_dia() -> tuple[Path, Path]:
    hoje = obter_nome_pasta_hoje()
    images_dir = IMAGES_DIR / hoje
    labels_dir = AUTO_ANNOTATE_LABELS_DIR / hoje
    criar_diretorio_com_permissao(images_dir)
    criar_diretorio_com_permissao(labels_dir)
    return images_dir, labels_dir


def obter_nome_pasta_hoje() -> str:
    return datetime.now(timezone(timedelta(hours=-3))).date().isoformat()


def normalizar_termo_busca(value: str) -> tuple[str, list[str]]:
    termos = [termo.strip() for termo in re.split(r"[;\n]+", value) if termo.strip()]
    if not termos:
        raise HTTPException(status_code=422, detail="Informe pelo menos um termo de busca.")
    return "\n".join(f"{termo};" for termo in termos) + "\n", termos


def executar_gerar_termos(payload: GerarTermosRequest) -> GerarTermosResponse:
    data = obter_nome_pasta_hoje()
    classes = normalizar_lista_classes(payload.classes)
    termos = gerador_termos_busca.gerar(classes)
    conteudo = gerador_termos_busca.gerar_conteudo(classes)

    LISTAS_TERMOS_DIR.mkdir(parents=True, exist_ok=True)
    termos_path = LISTAS_TERMOS_DIR / f"Classes_e_contextos_{data}.txt"
    termos_path.write_text(conteudo, encoding="utf-8")
    ajustar_dono_pelo_diretorio_pai(termos_path)

    return GerarTermosResponse(
        arquivo_termos=str(termos_path.relative_to(REPO_ROOT)),
        data=data,
        classes=classes,
        total_termos=len(termos),
        conteudo=conteudo,
    )


def executar_fluxo(payload: ColetaLimpezaRequest, termo_busca: str, termos_submetidos: list[str]) -> ColetaLimpezaResponse:
    print("\nTermos submetidos para coleta:")
    for indice, termo in enumerate(termos_submetidos, start=1):
        print(f"{indice}. {termo}")
    sys.stdout.flush()

    LISTAS_TERMOS_DIR.mkdir(parents=True, exist_ok=True)
    images_dir, labels_dir = criar_dirs_do_dia()

    termos_path = LISTAS_TERMOS_DIR / f"{payload.nome_lista}.txt"
    termos_path.write_text(termo_busca, encoding="utf-8")

    comando = [
        str(SCRIPT_PATH),
        payload.nome_lista,
        str(payload.limite),
        str(payload.min_larg),
        str(payload.min_alt),
        str(payload.max_larg),
        str(payload.max_alt),
    ]
    if not payload.limpeza:
        comando.append("--sem_limpeza")
    if payload.limpeza_visual:
        comando.append("--limpeza_visual")
    if payload.anonimo:
        comando.append("--anonimo")

    env = {
        **os.environ,
        "DATASCRAPPER_IMAGES_DIR": str(images_dir),
    }

    processo = subprocess.Popen(
        comando,
        cwd=REPO_ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=1,
    )

    def encaminhar_stdout() -> None:
        if processo.stdout is None:
            return
        for linha in processo.stdout:
            sys.stdout.write(linha)
            sys.stdout.flush()

    def capturar_stderr() -> None:
        if processo.stderr is None:
            return
        for linha in processo.stderr:
            sys.stderr.write(linha)
            sys.stderr.flush()

    stdout_thread = threading.Thread(target=encaminhar_stdout)
    stderr_thread = threading.Thread(target=capturar_stderr)
    stdout_thread.start()
    stderr_thread.start()

    returncode = processo.wait()
    stdout_thread.join()
    stderr_thread.join()

    ajustar_dono_pelo_diretorio_pai(images_dir)
    ajustar_dono_pelo_diretorio_pai(labels_dir)
    ajustar_dono_pelo_diretorio_pai(termos_path)

    response = ColetaLimpezaResponse(
        comando=comando,
        arquivo_termos=str(termos_path.relative_to(REPO_ROOT)),
        images_dir=str(images_dir.relative_to(REPO_ROOT)),
        auto_annotate_labels_dir=str(labels_dir.relative_to(REPO_ROOT)),
        returncode=returncode,
        termos_submetidos=termos_submetidos,
        imagens_resultantes=contar_imagens_em(images_dir),
    )

    if returncode != 0:
        raise HTTPException(status_code=500, detail=response.model_dump())

    return response


def executar_augment_tonalidades(payload: AugmentTonalidadesRequest) -> AugmentTonalidadesResponse:
    nome_pasta = payload.nome_pasta or obter_nome_pasta_hoje()
    input_dir = pasta_anotada(nome_pasta)
    input_display = str(input_dir.relative_to(REPO_ROOT)) if input_dir.is_relative_to(REPO_ROOT) else str(input_dir)
    output_dir = AUTO_ANNOTATE_LABELS_DIR / f"{nome_pasta}_aug"

    if not input_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Diretório de entrada não encontrado: {input_display}")
    if contar_imagens_em(input_dir) == 0:
        raise HTTPException(status_code=400, detail=f"Nenhuma imagem encontrada em: {input_display}")

    comando = [
        sys.executable,
        str(AUGMENT_TONALIDADES_SCRIPT_PATH),
        nome_pasta,
    ]

    processo = subprocess.Popen(
        comando,
        cwd=REPO_ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=1,
    )

    linhas_stdout: list[str] = []

    def encaminhar_stdout() -> None:
        if processo.stdout is None:
            return
        for linha in processo.stdout:
            linhas_stdout.append(linha)
            sys.stdout.write(linha)
            sys.stdout.flush()

    def capturar_stderr() -> None:
        if processo.stderr is None:
            return
        for linha in processo.stderr:
            sys.stderr.write(linha)
            sys.stderr.flush()

    stdout_thread = threading.Thread(target=encaminhar_stdout)
    stderr_thread = threading.Thread(target=capturar_stderr)
    stdout_thread.start()
    stderr_thread.start()

    returncode = processo.wait()
    stdout_thread.join()
    stderr_thread.join()

    ajustar_dono_pelo_diretorio_pai(output_dir)

    resumo = {}
    for linha in reversed(linhas_stdout):
        if linha.startswith("RESUMO_AUGMENTACAO="):
            try:
                resumo = json.loads(linha.removeprefix("RESUMO_AUGMENTACAO="))
            except json.JSONDecodeError:
                pass
            break

    response = AugmentTonalidadesResponse(
        comando=comando,
        nome_pasta=nome_pasta,
        input_dir=input_display,
        output_dir=str(output_dir.relative_to(REPO_ROOT)),
        returncode=returncode,
        imagens_resultantes=contar_imagens_em(output_dir),
        **resumo,
    )

    if returncode != 0:
        raise HTTPException(status_code=500, detail=response.model_dump())

    return response


@router.post("/coleta-e-limpeza", response_model=ColetaLimpezaResponse)
async def coleta_e_limpeza(
    payload: ColetaLimpezaRequest,
    termo_busca: str = Query(
        ...,
        description=(
            "Texto obrigatorio com os termos de busca. Cada linha nao vazia "
            "sera usada como um termo de busca independente."
        ),
        examples=["cedula de 20 reais\nnota de 50 reais\ndinheiro brasileiro"],
    ),
) -> ColetaLimpezaResponse:
    termo_busca_normalizado, termos_submetidos = normalizar_termo_busca(termo_busca)
    return await run_in_threadpool(executar_fluxo, payload, termo_busca_normalizado, termos_submetidos)


@router.post("/gerar_termos", response_model=GerarTermosResponse)
async def gerar_termos(payload: GerarTermosRequest) -> GerarTermosResponse:
    return await run_in_threadpool(executar_gerar_termos, payload)


@router.post(
    "/augment-tonalidades",
    response_model=AugmentTonalidadesResponse,
    description=(
        "Aplica augmentations de tonalidade nas imagens e labels YOLO. "
        "Use este endpoint depois de concluir a anotacao YOLO em http://localhost:3000."
    ),
)
async def augment_tonalidades(payload: AugmentTonalidadesRequest) -> AugmentTonalidadesResponse:
    return await run_in_threadpool(executar_augment_tonalidades, payload)
