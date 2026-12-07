// Tipos das respostas da API (revisão do D3, ponto 9). Escritos a partir das respostas reais das rotas, não de
// suposições: os mesmos formatos alimentam o portal e as ferramentas do agente. Valores em dinheiro chegam como
// string decimal ("48760.00") e só são formatados na tela; o portal nunca faz conta de dinheiro.

export type Decimal = string;
export type DataHora = string;

export type OrgResumo = { org_id: string; nome: string; contratos: string[] };
export type Papel = "rh" | "financeiro" | "operacao" | "aprovador";

export type Usuario = {
  usuario_id: string;
  nome: string;
  org_id: string;
  papeis: Papel[];
  interno: boolean;
  orgs: OrgResumo[];
  hoje?: DataHora;
};

// ------------------------------------------------------------------ prévia (apurado x projeção x fechado)
export type StatusRegra = "confirmado" | "hipotese";

export type Prazo = {
  competencia: string;
  corte: string;
  dias_restantes: number;
  descricao: string;
  status: StatusRegra;
  fonte: string;
};

export type LinhaPrevia = { ref: string; item: string; base_calculo: string; quantidade: string; valor: Decimal; definitiva: boolean };

export type Hipotese = {
  parametro: string;
  valor_usado: string | number | boolean;
  alternativa: string | number | boolean;
  fonte: string;
  total_com_alternativa: Decimal;
  impacto: Decimal;
  ref: string;
};

export type LoteSuspeitoResumo = { id: string; lote: string; placar: number; eventos: number; motivos: string[] };

export type Fechamento = {
  id: string;
  contrato_id: string;
  versao_contrato: number;
  cliente: string;
  competencia: string;
  versao: number;
  conhecimento_ate: DataHora;
  params_hipotese_assinados: Record<string, string | number | boolean>;
  hash_entrada: string;
  hash_resultado: string;
  hash_memoria: string;
  total: Decimal;
  status: "proposto" | "aprovado" | "substituido";
  proposto_por: string;
  proposto_em: DataHora;
  aprovado_por: string | null;
  congelado_em: DataHora | null;
  substitui: string | null;
  motivo: string | null;
  ref: string;
};

export type Previa = {
  contrato_id: string;
  cliente: string;
  competencia: string;
  prazo: Prazo;
  /** "projecao" aqui quer dizer competência ainda aberta; "fechada" quer dizer que há fechamento aprovado. */
  situacao: "projecao" | "fechada";
  apurado_ate_hoje: {
    total: Decimal;
    conhecimento_ate: DataHora;
    ref: string;
    definitivo: boolean;
    linhas: LinhaPrevia[];
  };
  fechamento: Pick<Fechamento, "id" | "total"> | null;
  projecao_com_quarentena: {
    total: Decimal;
    diferenca: Decimal;
    quantidade: number;
    lotes: string[];
    explicacao: string;
  } | null;
  o_que_pode_mudar: {
    hipoteses: Hipotese[];
    pendencias_abertas: number;
    lotes_suspeitos: LoteSuspeitoResumo[];
    dias_ate_o_corte: number;
    movimentos: string;
  };
};

// ------------------------------------------------------------------ lotes e pendências
export type StatusLote = "aceito" | "parcialmente_aceito" | "rejeitado" | "suspeito" | "anulado" | "confirmado";
export const CAMPOS_LINHA = ["pessoa_id", "tipo_pessoa", "titular_id", "cnpj", "tipo_evento", "plano", "data_informada"] as const;
export type CampoLinha = (typeof CAMPOS_LINHA)[number];
export type LinhaArquivo = Record<CampoLinha, string>;

export type Rejeicao = {
  numero: number;
  linha: LinhaArquivo;
  motivo: string;
  pendencia?: { id: string; status: string } | null;
};

export type LoteResumo = {
  id: string;
  arquivo_nome: string;
  recebido_em: DataHora;
  status: StatusLote | string;
  linhas_total: number;
  aceitas: number;
  rejeitadas: number;
  corrigidas: number;
  placar_suspeita: number | null;
};

export type Lote = LoteResumo & {
  org_id: string;
  origem: string;
  recebido_por?: string;
  motivos_suspeita: string[];
  mensagem: string;
  rejeicoes: Rejeicao[];
  colunas_ignoradas?: string[];
  avisos?: { numero: number; aviso: string }[];
  repetido?: boolean;
};

export type Pendencia = {
  id: string;
  org_id: string;
  para: string;
  tipo: string;
  ref: string | null;
  titulo: string;
  detalhe: string;
  campos: { lote_id?: string; numero?: number; fatura_id?: string; [k: string]: unknown };
  status: "aberta" | "resolvida";
  criada_em: DataHora;
  resolvida_em: DataHora | null;
  resolvida_por: string | null;
};

// ------------------------------------------------------------------ notas, divergências e contestações
export type AjusteAplicado = { ref: string; valor: Decimal; motivo: string };

export type NotaLinha = {
  nota_id: string;
  competencia: string;
  data_emissao: string;
  tomador: string;
  base_calculo: string;
  item: string;
  quantidade: number;
  valor_unitario: number;
  valor_item: number;
  observacao: string;
  ref: string;
  ajustes_aplicados: AjusteAplicado[];
  ajustes_da_competencia: AjusteAplicado[];
};

export type Notas = { notas: NotaLinha[]; pagamentos: null; pagamentos_observacao: string };

export type Componente = { nome: string; valor: Decimal; objetivo: boolean; quem_resolve: string; ref: string };

export type Divergencia = {
  ref: string;
  nota: string;
  nota_id: string;
  competencia: string;
  linha: string;
  cobrado: Decimal;
  valor_pela_regra_hoje: Decimal;
  diferenca_hoje: Decimal;
  componentes: Componente[];
};

export type Contestacao = { id: string; ref: string; motivo: string; situacao: string; criada_em: DataHora };

export type Ajuste = {
  id: string;
  contrato_id: string;
  competencia_origem: string;
  componente: string;
  valor: Decimal;
  status: "proposto" | "aprovado" | "rejeitado" | "aplicado";
  motivo: string;
  nota_destino: string | null;
  hipoteses: Record<string, string | number | boolean>;
  ref: string;
};

export type RespostaRetroativo = { ajuste: Ajuste | null; mensagem?: string };

// ------------------------------------------------------------------ fechamento, faturas, pagamentos
export type Janela = {
  contrato_id: string;
  competencia: string;
  abre_em: DataHora;
  regra: string;
  fonte: string;
  status: StatusRegra;
  aberta: boolean;
  bloqueios: string[];
};

export type SituacaoFatura = "em_aberto" | "quitada" | "parcial" | "a_maior";
export type Pagamento = { id: string; valor: Decimal; recebido_em: DataHora; simulado: number | boolean };

export type Fatura = {
  id: string;
  fechamento_id: string;
  contrato_id: string;
  competencia: string;
  tomador_cnpj: string;
  valor: Decimal;
  hash_resultado: string;
  nota_numero: string;
  nota_protocolo: string;
  nosso_numero: string;
  simulado: boolean;
  emitida_por?: string;
  emitida_em: DataHora;
  situacao: SituacaoFatura;
  recebido: Decimal;
  pagamentos: Pagamento[];
  saldo: Decimal;
  ref: string;
  fechamento_ref: string;
};

export const CENARIOS_PAGAMENTO = ["integral", "parcial_metade", "duplicado", "nao_pago"] as const;
export type CenarioPagamento = (typeof CENARIOS_PAGAMENTO)[number];

// ------------------------------------------------------------------ simulador comercial
export type PontoSimulacao = {
  quantidade: number;
  totais: Record<string, Decimal>;
  unitario: Record<string, Decimal | null>;
  diferenca: Decimal;
};

export type Degrau = {
  limite: number;
  total_no_limite: Decimal;
  total_logo_depois: Decimal;
  volta_a_passar_em: number | null;
  vidas_mais_baratas: number | null;
};

export type Simulacao = {
  contrato_id: string;
  cliente: string;
  versao: number;
  parametro: string;
  valor_usado: string;
  status: StatusRegra;
  fonte: string;
  alternativas: string[];
  faixas: { ate: number | null; preco: Decimal }[];
  pontos: PontoSimulacao[];
  degraus: Record<string, Degrau[]>;
  aviso: string;
};

// ------------------------------------------------------------------ agente operacional (D4)
export type StatusConversa = "aguardando_cliente" | "aguardando_operacao" | "encerrada" | "aberta";
export type AutorTipo = "agente" | "cliente" | "operacao" | "sistema";

export type ConversaResumo = {
  id: string;
  org_id: string;
  assunto: string;
  ref: string | null;
  cadeia: string | null;
  status: StatusConversa | string;
  iniciada_por: string;
  workflow: string | null;
  criada_em: DataHora;
  atualizada_em: DataHora;
  lembretes: number;
};

export type Afirmacao = {
  id: string;
  conceito: string;
  valor: string;
  unidade: string;
  fonte: string;
  competencia: string | null;
};

/** O que o RH vê de uma mensagem: sem confiança, método ou afirmações internas. */
export type MensagemCliente = {
  id: number;
  autor_tipo: AutorTipo | string;
  texto: string;
  criada_em: DataHora;
  acoes_sugeridas: string[];
};

/** O que a operação vê: inclui como a mensagem foi classificada e de onde vieram os números. */
export type MensagemOperacao = MensagemCliente & {
  conversa_id: string;
  autor: string;
  intencao: string | null;
  confianca: number | null;
  flags: Partial<Record<"injecao" | "dado_saude" | "ambigua", boolean>>;
  dados: { afirmacoes?: Afirmacao[]; ferramentas?: string[]; redacao?: string; motivo_redacao?: string; metodo?: string } | null;
  redigida: number;
};

export type Mensagem = MensagemCliente | MensagemOperacao;
export const ehDaOperacao = (m: Mensagem): m is MensagemOperacao => "autor" in m;

export type Conversa = ConversaResumo & { mensagens: Mensagem[] };

export type Classificacao = {
  intencao: string;
  confianca: number;
  metodo: string;
  flags: Partial<Record<"injecao" | "dado_saude" | "ambigua", boolean>>;
};

export type RespostaMensagem = { conversa: Conversa; classificacao: Classificacao };

export type Atividade = {
  id: string;
  org_id: string;
  tipo: string;
  titulo: string;
  detalhe: string;
  para: string;
  status: "aberta" | "concluida";
  ref: string | null;
  cadeia: string | null;
  conversa_id: string | null;
  prazo: DataHora | null;
  criada_em: DataHora;
  concluida_em: DataHora | null;
  concluida_por: string | null;
};

export type StatusOperacao = "proposta" | "solicitada" | "executada" | "rejeitada";

export type Operacao = {
  id: string;
  org_id: string;
  tipo: "anular_lote" | string;
  ref: string;
  cadeia: string;
  motivo: string;
  conversa_id: string | null;
  evidencia: { confianca?: number; conversa?: string; intencao?: string; metodo?: string; resposta_de?: string };
  impacto: {
    atravessa?: string | null;
    competencia?: string;
    contrato_id?: string;
    quantidade_com_o_lote?: number;
    quantidade_sem_o_lote?: number;
    total_com_o_lote?: Decimal;
    total_sem_o_lote?: Decimal;
  };
  status: StatusOperacao;
  proposta_por: string;
  proposta_em: DataHora;
  solicitada_por: string | null;
  solicitada_em: DataHora | null;
  decidida_por: string | null;
  decidida_em: DataHora | null;
  decisao_motivo: string | null;
  previa?: {
    contrato_id: string;
    competencia: string;
    confirmado_antes: Decimal;
    confirmado_depois: Decimal;
    projecao_antes: Decimal | null;
    projecao_depois: Decimal | null;
  }[];
};

export type EventoTrilha = {
  id: number;
  org_id: string;
  cadeia: string;
  ref: string | null;
  tipo: string;
  descricao: string;
  dados: Record<string, unknown> | null;
  autor?: string;
  criada_em: DataHora;
};

export type MetricaTipo = {
  tipo: string;
  metodo: string;
  modelo: string | null;
  chamadas: number;
  falhas: number;
  tokens_entrada: number | null;
  tokens_saida: number | null;
  custo_usd: Decimal | null;
  latencia_p50_ms: number;
  latencia_p95_ms: number;
};

export type Metricas = { chamadas: number; por_tipo: MetricaTipo[]; custo_total_usd: Decimal | null; llm_chamadas: number };

export type ChamadaAgente = {
  id: number;
  org_id: string | null;
  conversa_id: string | null;
  workflow: string | null;
  tipo: string;
  nome: string;
  metodo: string;
  modelo: string | null;
  entrada: Record<string, unknown>;
  resultado: Record<string, unknown> | null;
  tokens_entrada: number | null;
  tokens_saida: number | null;
  custo_usd: Decimal | null;
  latencia_ms: number;
  ok: number;
  erro: string | null;
  criada_em: DataHora;
};

export type ResultadoTick = { lembretes: string[]; escalonados: string[]; previas: string[] };
export type ExecucaoTick = { executado: boolean; origem?: string; resultado: ResultadoTick | null; erro?: string | null; motivo?: string };
export type StatusAgendador = {
  ativo: boolean; intervalo_segundos: number; execucoes: number; puladas: number;
  ultima_inicio: string | null; ultima_fim: string | null; ultima_origem: string | null;
  ultimo_resultado: ResultadoTick | null; ultimo_erro: string | null;
};

/** Árvore genérica da memória de cálculo: o portal só navega, não interpreta. */
export type Json = string | number | boolean | null | Json[] | { [k: string]: Json };
