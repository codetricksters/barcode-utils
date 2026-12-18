// Comportamentos progressivos sem build: tema, abas acessíveis, copiar com fallback,
// downloads em Blob, arrastar-e-soltar e sincronização HTMX.

(() => {
  const copiarTimers = new WeakMap();
  let ultimaMensagemCopia = "";

  function formatarBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes < 1024) return `${bytes} B`;
    const kb = bytes / 1024;
    if (kb < 1024) return `${kb.toFixed(1).replace(".", ",")} KB`;
    return `${(kb / 1024).toFixed(2).replace(".", ",")} MB`;
  }

  function baixarBlob(blob, nome) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = nome;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function copiarLegado(texto) {
    const focoAnterior = document.activeElement;
    const campo = document.createElement("textarea");
    campo.value = texto;
    campo.setAttribute("readonly", "");
    campo.className = "visually-hidden";
    document.body.append(campo);
    campo.select();
    try {
      return document.execCommand("copy");
    } catch {
      return false;
    } finally {
      campo.remove();
      focoAnterior?.focus?.({ preventScroll: true });
    }
  }

  function reportarCopia(botao, ok) {
    const controle = botao.closest(".copy-control");
    const tip = controle?.querySelector(".copy-tip");
    clearTimeout(copiarTimers.get(botao));
    botao.removeAttribute("data-copied");
    botao.removeAttribute("data-failed");

    let msg = ok ? "Copiado" : "Falha ao copiar";
    if (msg === ultimaMensagemCopia) msg += "\u00A0";
    ultimaMensagemCopia = msg;

    if (tip) tip.textContent = "";
    void botao.offsetWidth;
    botao.setAttribute(ok ? "data-copied" : "data-failed", "");
    if (tip) requestAnimationFrame(() => (tip.textContent = msg));

    copiarTimers.set(
      botao,
      setTimeout(() => {
        botao.removeAttribute("data-copied");
        botao.removeAttribute("data-failed");
        if (tip) tip.textContent = "";
      }, 2000),
    );
  }

  async function copiarTexto(botao, texto) {
    if (!texto) return;
    try {
      await navigator.clipboard.writeText(texto);
      reportarCopia(botao, true);
    } catch {
      reportarCopia(botao, copiarLegado(texto));
    }
  }

  function selecionarAba(aba, { focar = false } = {}) {
    const grupo = aba.closest(".imagens");
    if (!grupo) return;
    const alvoId = aba.dataset.aba;
    for (const b of grupo.querySelectorAll('[role="tab"][data-aba]')) {
      const ativo = b === aba;
      b.setAttribute("aria-selected", String(ativo));
      b.tabIndex = ativo ? 0 : -1;
    }
    for (const painel of grupo.querySelectorAll(".aba-painel")) {
      if (painel.id === alvoId) {
        painel.removeAttribute("hidden");
      } else {
        painel.setAttribute("hidden", "until-found");
      }
    }
    aba.scrollIntoView({ block: "nearest", inline: "nearest" });
    if (focar) aba.focus();
  }

  // Tema claro/escuro (modelo de dois estados respeitando preferência do sistema)
  function iniciarTema() {
    const botao = document.getElementById("alternar-tema");
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (!botao || !meta) return;

    const midiaEscuro = window.matchMedia("(prefers-color-scheme: dark)");
    const aplicarMeta = (valor) => {
      meta.content = valor === "light" || valor === "dark" ? valor : "light dark";
    };

    botao.addEventListener("click", () => {
      const sistema = midiaEscuro.matches ? "dark" : "light";
      const atual = meta.content === "light" || meta.content === "dark" ? meta.content : sistema;
      const destino = atual === "dark" ? "light" : "dark";
      try {
        if (destino === sistema) {
          localStorage.removeItem("color-scheme");
          aplicarMeta("light dark");
        } else {
          localStorage.setItem("color-scheme", destino);
          aplicarMeta(destino);
        }
      } catch {
        aplicarMeta(destino);
      }
    });

    window.addEventListener("storage", (ev) => {
      if (ev.key === "color-scheme") aplicarMeta(ev.newValue);
    });
  }

  // Delegação global para cliques (downloads, cópias, abas)
  document.addEventListener("click", async (ev) => {
    const target = ev.target;
    if (!(target instanceof Element)) return;

    const baixarPng = target.closest("[data-baixar-png]");
    if (baixarPng) {
      const painel = document.getElementById(baixarPng.dataset.baixarPng);
      const img = painel?.querySelector("img");
      if (img?.src) {
        try {
          // data: URL decodificado à mão: o CSP (connect-src 'self') bloqueia fetch dele.
          const base64 = img.src.slice(img.src.indexOf(",") + 1);
          const bin = atob(base64);
          const bytes = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
          baixarBlob(
            new Blob([bytes], { type: "image/png" }),
            baixarPng.dataset.arquivo || "pagina.png",
          );
        } catch {
          // Falha silenciosa se imagem não estiver acessível
        }
      }
      return;
    }

    const baixarJson = target.closest("[data-baixar-json]");
    if (baixarJson) {
      const code = document.getElementById(baixarJson.dataset.baixarJson);
      if (code) {
        baixarBlob(
          new Blob([code.textContent ?? ""], { type: "application/json;charset=utf-8" }),
          baixarJson.dataset.arquivo || "leitura.json",
        );
      }
      return;
    }

    const copiar = target.closest("[data-copiar], [data-copiar-alvo]");
    if (copiar) {
      const texto = copiar.dataset.copiar
        ?? document.getElementById(copiar.dataset.copiarAlvo || "")?.textContent
        ?? "";
      await copiarTexto(copiar, texto);
      return;
    }

    const aba = target.closest('[role="tab"][data-aba]');
    if (aba) {
      selecionarAba(aba);
    }
  });

  // Navegação por teclado nas abas (ArrowLeft, ArrowRight, Home, End)
  document.addEventListener("keydown", (ev) => {
    const target = ev.target;
    if (!(target instanceof Element)) return;
    const aba = target.closest('[role="tab"][data-aba]');
    if (!aba) return;
    const lista = aba.closest('[role="tablist"]');
    if (!lista) return;
    const abas = [...lista.querySelectorAll('[role="tab"][data-aba]')];
    const atual = abas.indexOf(aba);
    if (atual < 0) return;

    let proximo = -1;
    if (ev.key === "ArrowRight") proximo = (atual + 1) % abas.length;
    else if (ev.key === "ArrowLeft") proximo = (atual - 1 + abas.length) % abas.length;
    else if (ev.key === "Home") proximo = 0;
    else if (ev.key === "End") proximo = abas.length - 1;
    else return;

    ev.preventDefault();
    selecionarAba(abas[proximo], { focar: true });
  });

  // Sincronizar aba quando "Localizar na página" (Ctrl+F) revelar painel oculto
  document.addEventListener("beforematch", (ev) => {
    const target = ev.target;
    if (!(target instanceof Element)) return;
    const painel = target.closest(".aba-painel");
    if (!painel?.id) return;
    const aba = painel.closest(".imagens")?.querySelector(`[role="tab"][data-aba="${CSS.escape(painel.id)}"]`);
    if (aba) selecionarAba(aba);
  });

  // Inicialização da página principal (upload, validação de texto, HTMX)
  document.addEventListener("DOMContentLoaded", () => {
    iniciarTema();

    const form = document.getElementById("form-upload");
    const zona = document.getElementById("dropzone");
    const input = document.getElementById("arquivo");
    const info = document.getElementById("arquivo-selecionado");
    const nome = document.getElementById("nome-arquivo");
    const tamanho = document.getElementById("tamanho-arquivo");
    const limparArquivo = document.getElementById("limpar-arquivo");
    const erroLocal = document.getElementById("erro-arquivo-local");

    if (form && zona && input && nome) {
      const maxBytes = Number(form.dataset.maxBytes || 0);
      const maxMb = form.dataset.maxMb || "";

      const atualizarArquivo = () => {
        const arq = input.files?.[0];
        if (erroLocal) {
          erroLocal.textContent = "";
          erroLocal.hidden = true;
        }
        input.setCustomValidity("");

        if (!arq) {
          nome.textContent = "";
          if (tamanho) tamanho.textContent = "";
          if (info) info.hidden = true;
          return;
        }

        nome.textContent = arq.name;
        if (tamanho) tamanho.textContent = formatarBytes(arq.size);
        if (info) info.hidden = false;

        if (maxBytes > 0 && arq.size > maxBytes && erroLocal) {
          const msg = `O arquivo (${formatarBytes(arq.size)}) excede o limite de ${maxMb} MB.`;
          erroLocal.textContent = msg;
          erroLocal.hidden = false;
          input.setCustomValidity(msg);
        }
      };

      input.addEventListener("change", atualizarArquivo);

      limparArquivo?.addEventListener("click", () => {
        input.value = "";
        atualizarArquivo();
        input.focus();
      });

      for (const evNome of ["dragenter", "dragover"]) {
        zona.addEventListener(evNome, (ev) => {
          ev.preventDefault();
          zona.classList.add("arrastando");
        });
      }
      for (const evNome of ["dragleave", "drop"]) {
        zona.addEventListener(evNome, (ev) => {
          ev.preventDefault();
          zona.classList.remove("arrastando");
        });
      }
      zona.addEventListener("drop", (ev) => {
        const arquivos = ev.dataTransfer?.files;
        if (arquivos?.length) {
          input.files = arquivos;
          atualizarArquivo();
        }
      });
    }

    // Colar e validar: suporte a limpar e colagem com mouse sem alterar o atributo hx-trigger
    const textarea = document.getElementById("texto-validar");
    const limparTexto = document.getElementById("limpar-texto");
    const validacao = document.getElementById("validacao");

    if (textarea && limparTexto && validacao) {
      const sincronizarBotaoLimpar = () => {
        limparTexto.hidden = textarea.value.length === 0;
      };

      textarea.addEventListener("input", sincronizarBotaoLimpar);
      textarea.addEventListener("paste", () => {
        // Garante disparo do gatilho keyup do HTMX após colar com o mouse
        setTimeout(() => {
          sincronizarBotaoLimpar();
          textarea.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true }));
        }, 0);
      });

      limparTexto.addEventListener("click", () => {
        textarea.value = "";
        validacao.replaceChildren();
        sincronizarBotaoLimpar();
        textarea.focus();
      });
    }
  });

  // Fallback para falhas de rede/conexão no HTMX
  document.addEventListener("htmx:sendError", (ev) => {
    const alvo = ev.detail?.target;
    if (!alvo) return;
    const alerta = document.createElement("div");
    alerta.className = "erro";
    alerta.setAttribute("role", "alert");
    const caixa = document.createElement("div");
    caixa.className = "erro-texto";
    const titulo = document.createElement("strong");
    titulo.textContent = "Falha de conexão";
    const msg = document.createElement("span");
    msg.textContent = "Não foi possível comunicar com o servidor. Tente novamente.";
    caixa.append(titulo, msg);
    alerta.append(caixa);
    alvo.replaceChildren(alerta);
  });
})();
