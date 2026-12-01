import pytest

from src.api import validacao as val

REGIOES = ["Centro-Oeste", "Nordeste", "Norte", "Sudeste", "Sul"]


def test_ler_texto_ignora_espacos_e_valor_vazio():
    assert val.ler_texto({"a": "  soja "}, "a") == "soja"
    assert val.ler_texto({"a": "   "}, "a") is None
    assert val.ler_texto({}, "a") is None


def test_parametros_desconhecidos_sao_rejeitados():
    val.exigir_parametros_conhecidos({"regiao": "Sul"}, ("regiao", "uf"))
    with pytest.raises(val.ParametroInvalido, match="regioa"):
        val.exigir_parametros_conhecidos({"regioa": "Sul"}, ("regiao", "uf"))


def test_escolher_devolve_o_valor_canonico_sem_diferenciar_maiusculas():
    assert val.escolher({"regiao": "centro-oeste"}, "regiao", REGIOES) == "Centro-Oeste"
    assert val.escolher({"regiao": " SUL "}, "regiao", REGIOES) == "Sul"
    assert val.escolher({}, "regiao", REGIOES) is None


def test_escolher_rejeita_valor_fora_da_lista_e_informa_os_aceitos():
    with pytest.raises(val.ParametroInvalido, match="Leste") as erro:
        val.escolher({"regiao": "Leste"}, "regiao", REGIOES)
    assert "Centro-Oeste, Nordeste, Norte, Sudeste, Sul" in str(erro.value)


def test_ler_data_normaliza_e_rejeita_formatos_invalidos():
    assert val.ler_data({"inicio": "2024-1-5"}, "inicio") == "2024-01-05"
    assert val.ler_data({}, "inicio") is None
    for invalida in ("2024-13-01", "05/01/2024", "20240105", "abc", "2024-02-30"):
        with pytest.raises(val.ParametroInvalido, match="AAAA-MM-DD"):
            val.ler_data({"inicio": invalida}, "inicio")


def test_ler_periodo_exige_inicio_antes_do_fim():
    assert val.ler_periodo({"inicio": "2024-01-01", "fim": "2024-01-31"}) == (
        "2024-01-01",
        "2024-01-31",
    )
    assert val.ler_periodo({"fim": "2024-01-31"}) == (None, "2024-01-31")
    with pytest.raises(val.ParametroInvalido, match="posterior"):
        val.ler_periodo({"inicio": "2024-02-01", "fim": "2024-01-01"})


def test_ler_ano_aceita_somente_quatro_digitos():
    assert val.ler_ano({"ano": "2023"}) == 2023
    assert val.ler_ano({}) is None
    for invalido in ("23", "20233", "abc", "2023.5", "-2023", "²⁰²³"):
        with pytest.raises(val.ParametroInvalido):
            val.ler_ano({"ano": invalido})


def test_ler_limite_usa_padrao_e_respeita_os_extremos():
    assert val.ler_limite({}) == 100
    assert val.ler_limite({"limite": "1"}) == 1
    assert val.ler_limite({"limite": "1000"}) == 1000
    for invalido in ("0", "1001", "-5", "abc", "10.5", "9" * 5000):
        with pytest.raises(val.ParametroInvalido):
            val.ler_limite({"limite": invalido})
