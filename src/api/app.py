"""API Flask do Agro Insights (somente leitura).

Uso:
    flask --app src.api.app run

Rotas: /health, /produtos, /vendas/resumo, /producao
"""

import sqlite3
from pathlib import Path

from flask import Flask, current_app, g, jsonify, request
from werkzeug.exceptions import HTTPException

from src.api import validacao
from src.etl.load import resolver_caminho_do_banco

MENSAGENS_HTTP = {
    404: "Rota não encontrada.",
    405: "Método não permitido para esta rota.",
}

# Parâmetro da URL -> coluna da tabela `produtos`
FILTROS_PRODUTOS = {"categoria": "categoria", "cultura": "cultura_alvo"}
PARAMETROS_VENDAS = ("regiao", "uf", "inicio", "fim")
PARAMETROS_PRODUCAO = ("cultura", "uf", "ano", "limite")


class BancoIndisponivel(RuntimeError):
    """O arquivo do banco não existe (o ETL ainda não foi executado)."""


def _casefold(texto):
    """Comparação sem diferença de maiúsculas/minúsculas, inclusive com acentos."""
    return texto.casefold() if isinstance(texto, str) else texto


def get_db():
    """Devolve a conexão da requisição atual, abrindo-a na primeira chamada.

    A conexão é somente leitura: a API nunca altera o banco, e um caminho errado
    não cria um arquivo vazio por acidente (o que o sqlite3 faria por padrão).
    """
    if "db" not in g:
        caminho = Path(current_app.config["DATABASE"])
        if not caminho.exists():
            current_app.logger.error("Banco não encontrado em %s", caminho)
            raise BancoIndisponivel(
                "Banco de dados não encontrado. Rode: python -m src.etl.run_all"
            )
        con = sqlite3.connect(f"{caminho.resolve().as_uri()}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        con.create_function("casefold", 1, _casefold, deterministic=True)
        g.db = con
    return g.db


def fechar_db(_erro=None):
    """Fecha a conexão ao final de cada requisição."""
    con = g.pop("db", None)
    if con is not None:
        con.close()


def _valores(sql):
    """Primeira coluna de cada linha (usado para obter as listas de valores válidos)."""
    return [linha[0] for linha in get_db().execute(sql)]


def _montar_where(filtros):
    """Recebe pares (condição SQL, valor) e monta a cláusula where só com os valores enviados.

    As condições são textos fixos escritos no código. Os valores vão sempre como
    parâmetros (?), nunca concatenados no SQL.
    """
    ativos = [(condicao, valor) for condicao, valor in filtros if valor is not None]
    if not ativos:
        return "", []
    onde = " where " + " and ".join(condicao for condicao, _ in ativos)
    return onde, [valor for _, valor in ativos]


def create_app(database=None):
    """Cria a aplicação. `database` permite apontar para outro arquivo (usado nos testes)."""
    app = Flask(__name__)
    app.config["DATABASE"] = str(database or resolver_caminho_do_banco())
    app.json.ensure_ascii = False  # mantém acentos legíveis ("Café", e não "Caf\u00e9")
    app.json.sort_keys = False  # preserva a ordem das colunas
    app.teardown_appcontext(fechar_db)

    @app.errorhandler(validacao.ParametroInvalido)
    def tratar_parametro_invalido(erro):
        return jsonify(erro=str(erro)), 400

    @app.errorhandler(HTTPException)
    def tratar_erro_http(erro):
        return jsonify(erro=MENSAGENS_HTTP.get(erro.code, erro.description)), erro.code

    @app.errorhandler(BancoIndisponivel)
    def tratar_banco_indisponivel(erro):
        return jsonify(erro=str(erro)), 503

    @app.errorhandler(sqlite3.Error)
    def tratar_erro_de_banco(erro):
        app.logger.error("Erro no banco: %s", erro)
        return jsonify(erro="Banco de dados incompleto. Rode: python -m src.etl.run_all"), 503

    @app.get("/health")
    def health():
        get_db().execute("select 1").fetchone()
        return jsonify(status="ok")

    @app.get("/produtos")
    def listar_produtos():
        validacao.exigir_parametros_conhecidos(request.args, FILTROS_PRODUTOS)
        filtros = [
            (f"casefold({coluna}) = casefold(?)", validacao.ler_texto(request.args, parametro))
            for parametro, coluna in FILTROS_PRODUTOS.items()
        ]
        onde, valores = _montar_where(filtros)
        sql = "select id, nome, categoria, cultura_alvo, preco from produtos" + onde
        sql += " order by id"

        produtos = [dict(linha) for linha in get_db().execute(sql, valores)]
        return jsonify(total=len(produtos), produtos=produtos)

    @app.get("/vendas/resumo")
    def resumir_vendas():
        validacao.exigir_parametros_conhecidos(request.args, PARAMETROS_VENDAS)
        regiao = validacao.escolher(
            request.args, "regiao", _valores("select distinct regiao from estados")
        )
        uf = validacao.escolher(request.args, "uf", _valores("select uf from estados"))
        inicio, fim = validacao.ler_periodo(request.args)

        onde, valores = _montar_where(
            [
                ("e.regiao = ?", regiao),
                ("v.uf = ?", uf),
                ("v.data_venda >= ?", inicio),
                ("v.data_venda <= ?", fim),
            ]
        )
        base = " from vendas v join estados e on e.uf = v.uf" + onde
        db = get_db()

        resumo = db.execute(
            "select count(*) as vendas,"
            " coalesce(sum(v.quantidade), 0) as unidades,"
            " coalesce(round(sum(v.valor_total), 2), 0.0) as receita,"
            " round(avg(v.valor_total), 2) as ticket_medio" + base,
            valores,
        ).fetchone()
        por_mes = db.execute(
            "select strftime('%Y-%m', v.data_venda) as mes, count(*) as vendas,"
            " sum(v.quantidade) as unidades, round(sum(v.valor_total), 2) as receita"
            + base
            + " group by mes order by mes",
            valores,
        )
        return jsonify(
            filtros={"regiao": regiao, "uf": uf, "inicio": inicio, "fim": fim},
            resumo=dict(resumo),
            por_mes=[dict(linha) for linha in por_mes],
        )

    @app.get("/producao")
    def listar_producao():
        validacao.exigir_parametros_conhecidos(request.args, PARAMETROS_PRODUCAO)
        cultura = validacao.ler_texto(request.args, "cultura")
        uf = validacao.escolher(request.args, "uf", _valores("select uf from estados"))
        ano = validacao.ler_ano(request.args)
        limite = validacao.ler_limite(request.args)

        onde, valores = _montar_where(
            [
                ("casefold(p.cultura) = casefold(?)", cultura),
                ("p.uf = ?", uf),
                ("p.ano = ?", ano),
            ]
        )
        db = get_db()
        total = db.execute("select count(*) from producao p" + onde, valores).fetchone()[0]
        linhas = db.execute(
            "select p.ano, p.uf, e.regiao, p.cultura, p.area_colhida_ha, p.quantidade_t,"
            " p.valor_mil_reais,"
            " round(p.quantidade_t / nullif(p.area_colhida_ha, 0), 2) as produtividade_t_ha"
            " from producao p join estados e on e.uf = p.uf"
            + onde
            + " order by p.ano desc, p.quantidade_t is null, p.quantidade_t desc, p.uf"
            " limit ?",
            [*valores, limite],
        )
        return jsonify(
            filtros={"cultura": cultura, "uf": uf, "ano": ano},
            total=total,
            limite=limite,
            producao=[dict(linha) for linha in linhas],
        )

    return app
