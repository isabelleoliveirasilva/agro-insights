"""Validação dos parâmetros de URL da API (funções puras, sem dependência do Flask)."""

import re
from datetime import datetime


class ParametroInvalido(ValueError):
    """Parâmetro desconhecido, mal formatado ou fora dos valores aceitos."""


def ler_texto(args, nome):
    """Texto do parâmetro sem espaços nas pontas; None se estiver ausente ou vazio."""
    texto = args.get(nome, "").strip()
    return texto or None


def exigir_parametros_conhecidos(args, aceitos):
    """Rejeita parâmetros que a rota não conhece.

    Evita que um filtro com erro de digitação (?regioa=Sul) seja ignorado em silêncio
    e a API devolva dados sem filtrar.
    """
    desconhecidos = sorted(set(args) - set(aceitos))
    if desconhecidos:
        raise ParametroInvalido(
            f"Parâmetro(s) desconhecido(s): {', '.join(desconhecidos)}. "
            f"Aceitos: {', '.join(sorted(aceitos))}."
        )


def escolher(args, nome, validos):
    """Valida contra uma lista fechada, sem diferenciar maiúsculas e acentos.

    Devolve o valor canônico (como está na lista) ou None se o parâmetro não foi enviado.
    """
    texto = ler_texto(args, nome)
    if texto is None:
        return None
    por_chave = {valido.casefold(): valido for valido in validos}
    if texto.casefold() not in por_chave:
        aceitos = ", ".join(sorted(validos))
        raise ParametroInvalido(
            f"Parâmetro '{nome}' inválido: '{texto}'. Valores aceitos: {aceitos}."
        )
    return por_chave[texto.casefold()]


def ler_data(args, nome):
    """Data no formato AAAA-MM-DD, devolvida normalizada (ex.: 2024-1-5 vira 2024-01-05)."""
    texto = ler_texto(args, nome)
    if texto is None:
        return None
    try:
        return datetime.strptime(texto, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise ParametroInvalido(
            f"Parâmetro '{nome}' inválido: '{texto}'. Use o formato AAAA-MM-DD."
        ) from None


def ler_periodo(args):
    """Lê `inicio` e `fim` e garante que o início não seja posterior ao fim."""
    inicio, fim = ler_data(args, "inicio"), ler_data(args, "fim")
    if inicio and fim and inicio > fim:
        raise ParametroInvalido("O parâmetro 'inicio' não pode ser posterior a 'fim'.")
    return inicio, fim


def ler_ano(args, nome="ano"):
    """Ano com exatamente 4 dígitos."""
    texto = ler_texto(args, nome)
    if texto is None:
        return None
    if not re.fullmatch(r"[0-9]{4}", texto):
        raise ParametroInvalido(
            f"Parâmetro '{nome}' inválido: '{texto}'. Use um ano com 4 dígitos, como 2023."
        )
    return int(texto)


def ler_limite(args, padrao=100, maximo=1000):
    """Quantidade máxima de linhas: inteiro entre 1 e `maximo`."""
    texto = ler_texto(args, "limite")
    if texto is None:
        return padrao
    if not re.fullmatch(r"[0-9]{1,4}", texto) or not 1 <= int(texto) <= maximo:
        raise ParametroInvalido(
            f"Parâmetro 'limite' inválido: '{texto}'. Use um inteiro entre 1 e {maximo}."
        )
    return int(texto)
