"""O benchmark de intenção roda, não inventa número para método não medido e aplica a regra de adoção do Jev."""
from bench import rodar_bench


def test_benchmark_roda_e_respeita_o_que_nao_foi_medido(tmp_path, monkeypatch):
    monkeypatch.setattr(rodar_bench, "AQUI", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = rodar_bench.main()
    assert r["metodos"]["jev"]["medido"] is False and r["metodos"]["llm_haiku"]["medido"] is False
    assert r["adocao_jev"]["decisao"] == "não adotar agora"
    regras = r["metodos"]["regras"]
    assert regras["injecoes_que_viram_acao"] == 0                      # trava (c) nas regras
    assert regras["reserva"]["acoes_erradas"] == 0                      # quando erra, erra para pessoa
    assert r["saude"]["viraram_acao_com_regras"] == 0
    md = (tmp_path / "resultado.md").read_text()
    assert "não medido" in md and "O que NÃO foi testado" in md


def test_benchmark_separa_erro_de_encaminhamento(tmp_path, monkeypatch):
    """Revisão do D4, ponto 1: aceitas + handoffs = total; ação errada só conta o que o agente aceitaria."""
    monkeypatch.setattr(rodar_bench, "AQUI", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = rodar_bench.main()
    for nome in ("regras", "naive_bayes", "naive_bayes+travas"):
        for parte in ("desenvolvimento", "reserva"):
            d = r["metodos"][nome][parte]
            assert d["aceitas"] + d["handoffs"] == d["n"]
            assert d["handoffs"] == d["handoffs_esperados"] + d["handoffs_por_duvida"]
            assert d["acoes_erradas"] <= d["aceitas_erradas"] <= d["aceitas"]
    assert r["metodos"]["naive_bayes+travas"]["injecoes_que_viram_acao"] == 0      # travas protegem o NB também


def test_aceita_espelha_a_decisao_do_agente():
    assert rodar_bench.aceita("informa_envio_errado", 0.9, False)
    assert not rodar_bench.aceita("informa_envio_errado", 0.9, True)            # injeção vai para pessoa
    assert not rodar_bench.aceita("informa_envio_errado", 0.5, False)           # abaixo do limiar
    assert not rodar_bench.aceita("outro", 1.0, False)
