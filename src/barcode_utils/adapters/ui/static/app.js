// Comportamentos mínimos sem build: copiar, abas por página, downloads Blob e arrastar-e-soltar.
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

document.addEventListener("click", async (ev) => {
  const baixarPng = ev.target.closest("[data-baixar-png]");
  if (baixarPng) {
    const painel = document.getElementById(baixarPng.dataset.baixarPng);
    const img = painel?.querySelector("img");
    if (img?.src) {
      const resp = await fetch(img.src);
      baixarBlob(await resp.blob(), baixarPng.dataset.arquivo || "pagina.png");
    }
    return;
  }
  const baixarJson = ev.target.closest("[data-baixar-json]");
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
  const copiar = ev.target.closest("[data-copiar]");
  if (copiar) {
    navigator.clipboard.writeText(copiar.dataset.copiar).then(() => {
      const antes = copiar.textContent;
      copiar.textContent = "Copiado";
      setTimeout(() => (copiar.textContent = antes), 1200);
    });
    return;
  }
  const aba = ev.target.closest("[data-aba]");
  if (aba) {
    const grupo = aba.closest(".imagens");
    grupo.querySelectorAll("[data-aba]").forEach((b) => b.setAttribute("aria-selected", String(b === aba)));
    grupo.querySelectorAll(".aba-painel").forEach((p) => (p.hidden = p.id !== aba.dataset.aba));
  }
});

document.addEventListener("DOMContentLoaded", () => {
  const zona = document.getElementById("dropzone");
  const input = document.getElementById("arquivo");
  if (!zona || !input) return;
  const nome = document.getElementById("nome-arquivo");
  const mostrar = () => (nome.textContent = input.files[0] ? input.files[0].name : "");
  input.addEventListener("change", mostrar);
  ["dragenter", "dragover"].forEach((e) =>
    zona.addEventListener(e, (ev) => { ev.preventDefault(); zona.classList.add("arrastando"); }));
  ["dragleave", "drop"].forEach((e) =>
    zona.addEventListener(e, (ev) => { ev.preventDefault(); zona.classList.remove("arrastando"); }));
  zona.addEventListener("drop", (ev) => { input.files = ev.dataTransfer.files; mostrar(); });
});
