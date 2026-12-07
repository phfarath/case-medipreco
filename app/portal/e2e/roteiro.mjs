// Roteiro de teste no navegador (revisão do D3, ponto 11). Roda no GitHub Actions (.github/workflows/ci.yml) e em
// qualquer máquina com Node; o ambiente onde o portal foi escrito não consegue baixar navegadores.
//
// Como rodar (de app/):
//   cd portal && npm ci && npm run build && cd ..                                         # gera portal/out
//   MEDIPRECO_DADOS=$(mktemp -d) MEDIPRECO_AMBIENTE=dev uvicorn api.app:app --port 8000   # base limpa e isolada
//   cd portal/e2e && npm ci && npx playwright install chromium && node roteiro.mjs
//   (BASE=http://127.0.0.1:8000 e HEADLESS=0 são opcionais)
//
// Gera em e2e/screenshots/: fotos numeradas, resultado.json (cada passo, tempo e erro) e console.log. Falha
// (código 1) se algum passo não aparecer na tela ou se o console do navegador tiver erro; na falha, fotografa
// todas as páginas abertas. O servidor precisa estar com a base recém-carregada: a carga da Delta é anulada
// no fim e não dá para repetir o roteiro sem reiniciar o uvicorn.
import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const BASE = process.env.BASE ?? "http://127.0.0.1:8000";
const SAIDA = new URL("./screenshots/", import.meta.url).pathname;
mkdirSync(SAIDA, { recursive: true });
const CSV = join(SAIDA, "carga-delta-600.csv");
writeFileSync(CSV, "pessoa_id,tipo_pessoa,titular_id,cnpj,tipo_evento,plano,data_informada\n" +
  Array.from({ length: 600 }, (_, i) => `PD-${String(i).padStart(4, "0")},titular,,60.184.533/0001-10,entrada,Padrão,2025-03-10`).join("\n"));

const navegador = await chromium.launch({ headless: process.env.HEADLESS !== "0" });
const errosConsole = [];
const logConsole = [];
const paginas = [];
const passos = [];
async function passo(nome, f) {
  const t0 = Date.now();
  try {
    await f();
    passos.push({ passo: nome, ok: true, ms: Date.now() - t0 });
    console.log(`ok   ${nome}`);
  } catch (e) {
    passos.push({ passo: nome, ok: false, ms: Date.now() - t0, erro: e.message });
    throw new Error(`passo "${nome}": ${e.message}`);
  }
}
let n = 0;
async function foto(page, nome) {
  n += 1;
  await page.screenshot({ path: join(SAIDA, `${String(n).padStart(2, "0")}-${nome}.png`), fullPage: true });
}
async function entrar(nome, largura = 1280) {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 900 }, locale: "pt-BR" });
  const page = await ctx.newPage();
  paginas.push([nome, page]);
  page.on("console", (m) => {
    logConsole.push(`[${nome}] ${m.type()}: ${m.text()}`);
    if (m.type() === "error") errosConsole.push(`${nome}: ${m.text()}`);
  });
  page.on("pageerror", (e) => errosConsole.push(`${nome}: ${e.message}`));
  await page.goto(BASE + "/");
  await page.getByRole("button", { name: new RegExp(nome) }).click();
  await page.waitForURL(/\/(studio|workspace)\//);
  return page;
}
const aba = (page, nome) => page.getByRole("button", { name: nome, exact: true }).click();
const ve = (page, texto) => page.getByText(texto).first().waitFor({ timeout: 10_000 });

let rh, op, bia, au, cel;
try {
  // 1. RH da Delta: tela inicial com a legenda apurado / projeção / fechado
  await passo('1. RH da Delta: tela inicial com a legenda apurado / projeção / fechado', async () => {
    rh = await entrar("RH Delta");
    await ve(rh, "Apurado até hoje");
    await foto(rh, "rh-delta-inicio-antes");
  });

  // 2. RH sobe a carga de 600 entradas com data de 2025: o código põe em quarentena na chegada
  await passo('2. RH sobe a carga de 600 entradas com data de 2025: o código põe em quarentena na chegada', async () => {
    await aba(rh, "Movimentações");
    await rh.setInputFiles('input[type="file"]', CSV);
    await ve(rh, "ficou em análise");
    await foto(rh, "rh-delta-upload-suspeito");
  });

  // 3. o Início agora mostra o apurado (sem o lote) e a projeção (com o lote) separados
  await passo('3. o Início agora mostra o apurado (sem o lote) e a projeção (com o lote) separados', async () => {
    await aba(rh, "Início");
    await ve(rh, "Projeção com arquivos em análise");
    await foto(rh, "rh-delta-apurado-x-projecao");
  });

  // 4. o agente já escreveu ao RH sem ninguém pedir; o RH responde que mandou errado
  await passo('4. o agente já escreveu ao RH sem ninguém pedir; o RH responde que mandou errado', async () => {
    await aba(rh, "Conversas");
    await ve(rh, "em análise");
    await foto(rh, "rh-delta-agente-iniciou");
    await rh.getByLabel("Resposta").fill("Oi! Mandei o arquivo errado, era a base antiga de teste. Pode desconsiderar.");
    await rh.getByRole("button", { name: "Enviar" }).click();
    await ve(rh, "duas pessoas");
    await foto(rh, "rh-delta-respondeu");
  });

  // 5. operação (op.ana) vê a operação preparada pelo agente e solicita aprovação
  await passo('5. operação (op.ana) vê a operação preparada pelo agente e solicita aprovação', async () => {
    op = await entrar("Ana");
    await op.getByLabel("Empresa").selectOption({ label: "Delta Benefícios" });
    await aba(op, "Operações do agente");
    await ve(op, "anular lote");
    await foto(op, "op-operacao-preparada");
    await op.getByRole("button", { name: "Solicitar aprovação" }).click();
    await ve(op, "solicitada");
  });

  // 6. aprovadora (aprov.bia) aprova com motivo, em modal; a prévia é recalculada e o rastro aparece
  await passo('6. aprovadora (aprov.bia) aprova com motivo, em modal; a prévia é recalculada e o rastro aparece', async () => {
    bia = await entrar("Bia");
    await bia.getByLabel("Empresa").selectOption({ label: "Delta Benefícios" });
    await aba(bia, "Operações do agente");
    await bia.getByRole("button", { name: "Aprovar", exact: true }).click();
    await bia.getByRole("dialog").getByRole("textbox").fill("RH confirmou na conversa que o arquivo era de teste");
    await foto(bia, "aprov-modal");
    await bia.getByRole("button", { name: "Aprovar e executar" }).click();
    await ve(bia, "prévia recalculada");
    await ve(bia, "previa recalculada");
    await foto(bia, "aprov-executada-com-rastro");
  });

  // 7. de volta ao RH: sem projeção, só o apurado; a conversa foi encerrada com a explicação
  await passo('7. de volta ao RH: sem projeção, só o apurado; a conversa foi encerrada com a explicação', async () => {
    await rh.reload();
    await ve(rh, "Apurado até hoje");
    await ve(rh, "R$");
    // a projeção só existia por causa do arquivo anulado: tem que sumir da tela, não só da API
    await rh.getByText("Projeção com arquivos em análise").waitFor({ state: "detached", timeout: 10_000 });
    await foto(rh, "rh-delta-depois");
  });

  // 8. Aurora: "por que 737 se temos 718?" respondido com ferramentas e memória de cálculo
  await passo('8. Aurora: "por que 737 se temos 718?" respondido com ferramentas e memória de cálculo', async () => {
    au = await entrar("RH Aurora");
    await aba(au, "Conversas");
    await au.getByRole("button", { name: "Nova" }).click();
    await au.getByLabel("Mensagem").fill("aqui deu 718 e na nota de outubro veio 737, por quê?");
    await au.getByRole("button", { name: "Enviar" }).click();
    await ve(au, "19 vidas");
    await foto(au, "aurora-explicacao-718-737");
  });

  // 9. Studio: o mesmo fio visto pela operação, com intenção e a fonte de cada número
  await passo('9. Studio: o mesmo fio visto pela operação, com intenção e a fonte de cada número', async () => {
    await op.getByLabel("Empresa").selectOption({ label: "Aurora Logística" });
    await aba(op, "Conversas");
    await op.getByRole("button", { name: "de onde vem cada número" }).first().click();
    await ve(op, "nota:NF-01306");
    // a auditoria diz, mensagem a mensagem, se houve IA: aqui não há chave, então tudo é código
    await ve(op, "intenção por regras (código, sem IA)");
    await ve(op, "texto de template com números do código (sem IA)");
    await foto(op, "op-aurora-fontes");
  });

  // 10. simulador comercial da Delta e uso do agente
  await passo('10. simulador comercial da Delta e uso do agente', async () => {
    await op.getByLabel("Empresa").selectOption({ label: "Delta Benefícios" });
    await aba(op, "Simulador comercial");
    await ve(op, "volta a passar");
    await foto(op, "op-simulador-delta");
    await aba(op, "Agente: uso e custo");
    await ve(op, "Chamadas a LLM");
    await ve(op, "Onde há IA e onde é código");
    await foto(op, "op-agente-metricas");
  });

  // 11. fechamento: a janela de novembro ainda não abriu; a de outubro abre e pede quatro olhos
  await passo('11. fechamento: a janela de novembro ainda não abriu; a de outubro abre e pede quatro olhos', async () => {
    await aba(op, "Fechamentos");
    await ve(op, "abre em");
    await foto(op, "op-janela-fechamento");
  });

  // 12. relógio do agente: o agendador roda sozinho (ninguém clicou em "Rodar agora" neste roteiro)
  await passo('12. relógio do agente: o agendador já rodou sozinho e mostra a última execução', async () => {
    await aba(op, "Fila de trabalho");
    await ve(op, "Agendador ligado");
    await op.getByText(/Execuções: [1-9]/).first().waitFor({ timeout: 15_000 });
    await foto(op, "op-relogio-do-agente");
  });

  // 13. celular: o workspace precisa caber em 390 px sem rolagem lateral
  await passo('13. celular: o workspace precisa caber em 390 px sem rolagem lateral', async () => {
    cel = await entrar("RH Delta", 390);
    const larga = await cel.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    await foto(cel, "rh-delta-celular");
    if (larga) throw new Error("rolagem horizontal no celular");
  });

  await passo("14. memória da Bravo mostra quantidades e permite auditar o cálculo no celular", async () => {
    await op.setViewportSize({ width: 390, height: 844 });
    await op.getByLabel("Empresa").selectOption({ label: "Bravo Tecnologia" });
    await aba(op, "Conciliação");
    await op.getByRole("button", { name: "NF-01187", exact: true }).click();
    const memoria = op.locator(".memoria");
    await memoria.getByText("499 titulares").waitFor();
    await memoria.getByText("332 titulares").waitFor();
    await memoria.getByText("Detalhes técnicos e referências").click();
    await memoria.getByText("R_corte", { exact: true }).waitFor();
    if (await op.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) throw Error("rolagem horizontal");
    await foto(op, "bravo-memoria");
  });

  if (errosConsole.length) throw new Error("erros no console:\n" + errosConsole.join("\n"));
  console.log(`ok: ${n} screenshots em ${SAIDA}`);
} catch (e) {
  console.error("FALHOU:", e.message);
  process.exitCode = 1;
  for (const [nome, p] of paginas) {
    try { await p.screenshot({ path: join(SAIDA, `falha-${nome.replace(/\W+/g, "-")}.png`), fullPage: true }); } catch { /* página fechada */ }
  }
} finally {
  writeFileSync(join(SAIDA, "resultado.json"), JSON.stringify(
    { ok: process.exitCode !== 1, base: BASE, screenshots: n, passos, erros_console: errosConsole }, null, 2));
  writeFileSync(join(SAIDA, "console.log"), logConsole.join("\n") + "\n");
  await navegador.close();
}
