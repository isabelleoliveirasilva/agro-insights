import sqlite3
from pathlib import Path

import pytest

from src.api.app import create_app, get_db

SCHEMA = Path(__file__).resolve().parents[1] / "sql" / "schema.sql"

PRODUTOS = [
    (1, "Semente Soja Alfa-10", "Semente", "Soja", 250.5),
    (2, "Herbicida Soja Beta-20", "Herbicida", "Soja", 120.0),
    (3, "Fungicida Café Gama-30", "Fungicida", "Café", 310.9),
]
# MT e GO ficam no Centro-Oeste; PR e RS, no Sul.
VENDAS = [
    (1, "2024-01-10", 1, "MT", 10, 1000.0),
    (2, "2024-01-20", 1, "PR", 5, 500.0),
    (3, "2024-02-05", 2, "MT", 2, 300.0),
    (4, "2024-03-01", 3, "RS", 1, 310.9),
]
PRODUCAO = [
    (2023, "MT", "Soja", 10.0, 100.0, 1000.0),
    (2024, "MT", "Soja", 10.0, 150.0, 1500.0),
    (2024, "PR", "Soja", 20.0, 50.0, 500.0),
    (2024, "MT", "Milho", 5.0, None, None),
    (2024, "GO", "Milho", 4.0, 80.0, 400.0),
]


def _criar_banco(pasta):
    banco = pasta / "agro.db"
    con = sqlite3.connect(banco)
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    con.executemany("insert into produtos values (?, ?, ?, ?, ?)", PRODUTOS)
    con.executemany("insert into vendas values (?, ?, ?, ?, ?, ?)", VENDAS)
    con.executemany("insert into producao values (?, ?, ?, ?, ?, ?)", PRODUCAO)
    con.commit()
    con.close()
    return banco


def _cliente(pasta):
    return create_app(database=_criar_banco(pasta)).test_client()


def _assert_400(resposta, trecho):
    assert resposta.status_code == 400
    assert resposta.mimetype == "application/json"
    assert trecho in resposta.get_json()["erro"]


# ---------------------------------------------------------------- /health e erros gerais
def test_health_responde_ok(tmp_path):
    resposta = _cliente(tmp_path).get("/health")
    assert resposta.status_code == 200
    assert resposta.get_json() == {"status": "ok"}


def test_rota_inexistente_devolve_json_404(tmp_path):
    resposta = _cliente(tmp_path).get("/nao-existe")
    assert resposta.status_code == 404
    assert resposta.get_json() == {"erro": "Rota não encontrada."}


def test_metodo_nao_permitido_devolve_json_405(tmp_path):
    resposta = _cliente(tmp_path).post("/vendas/resumo")
    assert resposta.status_code == 405
    assert "erro" in resposta.get_json()


def test_banco_inexistente_devolve_503_sem_criar_arquivo(tmp_path):
    caminho = tmp_path / "nao_existe.db"
    cliente = create_app(database=caminho).test_client()
    resposta = cliente.get("/health")
    assert resposta.status_code == 503
    assert "run_all" in resposta.get_json()["erro"]
    assert not caminho.exists()


def test_banco_sem_tabelas_devolve_503(tmp_path):
    caminho = tmp_path / "vazio.db"
    sqlite3.connect(caminho).close()
    cliente = create_app(database=caminho).test_client()
    for rota in ("/produtos", "/vendas/resumo", "/producao"):
        assert cliente.get(rota).status_code == 503, rota


def test_conexao_da_api_e_somente_leitura(tmp_path):
    app = create_app(database=_criar_banco(tmp_path))
    with app.app_context(), pytest.raises(sqlite3.OperationalError):
        get_db().execute("delete from produtos")


# ---------------------------------------------------------------- /produtos
def test_lista_todos_os_produtos(tmp_path):
    resposta = _cliente(tmp_path).get("/produtos")
    corpo = resposta.get_json()
    assert resposta.status_code == 200
    assert resposta.mimetype == "application/json"
    assert corpo["total"] == 3
    assert list(corpo["produtos"][0]) == ["id", "nome", "categoria", "cultura_alvo", "preco"]
    assert corpo["produtos"][0]["preco"] == 250.5


def test_json_preserva_os_acentos(tmp_path):
    texto = _cliente(tmp_path).get("/produtos").get_data(as_text=True)
    assert "Café" in texto
    assert "\\u00e9" not in texto


def test_produtos_filtros_ignoram_maiusculas_e_acentos(tmp_path):
    cliente = _cliente(tmp_path)

    def ids(**filtros):
        corpo = cliente.get("/produtos", query_string=filtros).get_json()
        return [produto["id"] for produto in corpo["produtos"]]

    assert ids(cultura="soja") == [1, 2]
    assert ids(cultura="CAFÉ") == [3]
    assert ids(categoria="semente", cultura="soja") == [1]
    assert ids(cultura="trigo") == []


def test_produtos_filtro_sem_resultado_devolve_lista_vazia(tmp_path):
    resposta = _cliente(tmp_path).get("/produtos?cultura=trigo")
    assert resposta.status_code == 200
    assert resposta.get_json() == {"total": 0, "produtos": []}


def test_produtos_filtro_e_parametrizado_e_nao_aceita_injecao_de_sql(tmp_path):
    resposta = _cliente(tmp_path).get("/produtos", query_string={"cultura": "' OR '1'='1"})
    assert resposta.get_json()["total"] == 0


def test_produtos_rejeita_parametro_desconhecido(tmp_path):
    _assert_400(_cliente(tmp_path).get("/produtos?cultur=soja"), "cultur")


# ---------------------------------------------------------------- /vendas/resumo
def test_resumo_de_vendas_sem_filtros(tmp_path):
    corpo = _cliente(tmp_path).get("/vendas/resumo").get_json()
    assert corpo["filtros"] == {"regiao": None, "uf": None, "inicio": None, "fim": None}
    assert corpo["resumo"] == {
        "vendas": 4,
        "unidades": 18,
        "receita": 2110.9,
        "ticket_medio": 527.73,
    }
    assert [mes["mes"] for mes in corpo["por_mes"]] == ["2024-01", "2024-02", "2024-03"]
    assert corpo["por_mes"][0] == {"mes": "2024-01", "vendas": 2, "unidades": 15, "receita": 1500.0}


def test_resumo_de_vendas_por_regiao(tmp_path):
    corpo = _cliente(tmp_path).get("/vendas/resumo?regiao=Sul").get_json()
    assert corpo["filtros"]["regiao"] == "Sul"
    assert corpo["resumo"] == {
        "vendas": 2,
        "unidades": 6,
        "receita": 810.9,
        "ticket_medio": 405.45,
    }
    assert [mes["mes"] for mes in corpo["por_mes"]] == ["2024-01", "2024-03"]


def test_resumo_aceita_regiao_em_minusculas_e_devolve_o_nome_canonico(tmp_path):
    corpo = _cliente(tmp_path).get("/vendas/resumo?regiao=centro-oeste").get_json()
    assert corpo["filtros"]["regiao"] == "Centro-Oeste"
    assert corpo["resumo"]["vendas"] == 2


def test_resumo_filtra_por_uf_e_por_periodo(tmp_path):
    cliente = _cliente(tmp_path)
    por_uf = cliente.get("/vendas/resumo?uf=mt").get_json()
    assert por_uf["filtros"]["uf"] == "MT"
    assert por_uf["resumo"]["receita"] == 1300.0

    periodo = cliente.get("/vendas/resumo?inicio=2024-02-01&fim=2024-03-31").get_json()
    assert periodo["resumo"]["vendas"] == 2
    assert periodo["resumo"]["receita"] == 610.9


def test_resumo_sem_resultados_devolve_zeros_e_ticket_nulo(tmp_path):
    corpo = _cliente(tmp_path).get("/vendas/resumo?regiao=Sul&uf=MT").get_json()
    assert corpo["resumo"] == {"vendas": 0, "unidades": 0, "receita": 0.0, "ticket_medio": None}
    assert corpo["por_mes"] == []


def test_resumo_de_vendas_rejeita_entradas_invalidas(tmp_path):
    cliente = _cliente(tmp_path)
    casos = {
        "/vendas/resumo?regiao=Leste": "Valores aceitos: Centro-Oeste, Nordeste",
        "/vendas/resumo?uf=XX": "'XX'",
        "/vendas/resumo?inicio=2024-13-01": "AAAA-MM-DD",
        "/vendas/resumo?inicio=05/01/2024": "AAAA-MM-DD",
        "/vendas/resumo?inicio=2024-02-01&fim=2024-01-01": "posterior",
        "/vendas/resumo?regioa=Sul": "regioa",
    }
    for rota, trecho in casos.items():
        _assert_400(cliente.get(rota), trecho)


def test_resumo_nao_aceita_injecao_de_sql(tmp_path):
    resposta = _cliente(tmp_path).get("/vendas/resumo", query_string={"regiao": "Sul' OR '1'='1"})
    _assert_400(resposta, "Valores aceitos")


# ---------------------------------------------------------------- /producao
def test_producao_sem_filtros_vem_ordenada_do_mais_recente_e_maior(tmp_path):
    corpo = _cliente(tmp_path).get("/producao").get_json()
    assert corpo["total"] == 5
    assert corpo["limite"] == 100
    ordem = [(linha["ano"], linha["uf"], linha["cultura"]) for linha in corpo["producao"]]
    assert ordem == [
        (2024, "MT", "Soja"),
        (2024, "GO", "Milho"),
        (2024, "PR", "Soja"),
        (2024, "MT", "Milho"),  # quantidade nula fica depois dos valores conhecidos
        (2023, "MT", "Soja"),
    ]
    assert corpo["producao"][0]["regiao"] == "Centro-Oeste"
    assert corpo["producao"][0]["produtividade_t_ha"] == 15.0
    assert corpo["producao"][3]["produtividade_t_ha"] is None


def test_producao_filtra_por_cultura_uf_e_ano(tmp_path):
    cliente = _cliente(tmp_path)

    def chaves(consulta):
        corpo = cliente.get("/producao", query_string=consulta).get_json()
        return [(linha["ano"], linha["uf"], linha["cultura"]) for linha in corpo["producao"]]

    assert len(chaves({"cultura": "SOJA"})) == 3
    assert len(chaves({"uf": "mt"})) == 3
    soja_2024 = chaves({"cultura": "soja", "ano": "2024"})
    assert soja_2024 == [(2024, "MT", "Soja"), (2024, "PR", "Soja")]
    assert chaves({"cultura": "banana"}) == []


def test_producao_limite_restringe_as_linhas_mas_o_total_continua(tmp_path):
    corpo = _cliente(tmp_path).get("/producao?limite=2").get_json()
    assert corpo["total"] == 5
    assert corpo["limite"] == 2
    assert len(corpo["producao"]) == 2


def test_producao_rejeita_entradas_invalidas(tmp_path):
    cliente = _cliente(tmp_path)
    casos = {
        "/producao?ano=24": "4 dígitos",
        "/producao?ano=abc": "4 dígitos",
        "/producao?limite=0": "entre 1 e 1000",
        "/producao?limite=5000": "entre 1 e 1000",
        "/producao?limite=abc": "entre 1 e 1000",
        "/producao?uf=ZZ": "'ZZ'",
        "/producao?cultur=soja": "cultur",
    }
    for rota, trecho in casos.items():
        _assert_400(cliente.get(rota), trecho)
