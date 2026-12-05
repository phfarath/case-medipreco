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
    assert "não medido" in (tmp_path / "resultado.md").read_text()
