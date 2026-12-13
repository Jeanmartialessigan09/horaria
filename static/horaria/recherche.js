// Propositions pendant la frappe : tout champ avec data-suggestions="<adresse>" propose des enseignants et des
// classes dès la première lettre. Clic (ou toucher) sur une proposition, ou flèches haut/bas puis Entrée ; Échap pour fermer.
(function () {
  document.querySelectorAll("input[data-suggestions]").forEach((champ, numero) => {
    const adresse = champ.dataset.suggestions;
    const boite = document.createElement("ul");
    boite.className = "suggestions";
    boite.id = `suggestions-${numero}`;
    boite.setAttribute("role", "listbox");
    boite.hidden = true;
    champ.parentElement.style.position = "relative";
    champ.parentElement.appendChild(boite);
    champ.setAttribute("role", "combobox");
    champ.setAttribute("aria-autocomplete", "list");
    champ.setAttribute("aria-controls", boite.id);
    champ.setAttribute("aria-expanded", "false");
    let choisi = -1, minuterie = null, derniere = "";

    function fermer() { boite.hidden = true; champ.setAttribute("aria-expanded", "false"); choisi = -1; }

    function surligner(i) {
      const items = boite.querySelectorAll("li[role=option]");
      items.forEach((li, j) => li.setAttribute("aria-selected", j === i ? "true" : "false"));
      choisi = i;
      if (items[i]) champ.setAttribute("aria-activedescendant", items[i].id);
    }

    function afficher(resultats, q) {
      boite.innerHTML = "";
      if (!resultats.length) {
        const li = document.createElement("li");
        li.className = "aucun";
        li.textContent = `Aucun enseignant ni classe ne commence par « ${q} ».`;
        boite.appendChild(li);
      }
      resultats.forEach((r, i) => {
        const li = document.createElement("li");
        li.id = `${boite.id}-${i}`;
        li.setAttribute("role", "option");
        const a = document.createElement("a");
        a.href = r.url;
        const type = document.createElement("span");
        type.className = `type ${r.type === "Classe" ? "classe" : ""}`;
        type.textContent = r.type;
        const titre = document.createElement("b");
        titre.textContent = r.titre;
        const detail = document.createElement("small");
        detail.textContent = r.detail;
        a.append(type, titre, detail);
        li.appendChild(a);
        li.addEventListener("mousemove", () => surligner(i));
        boite.appendChild(li);
      });
      boite.hidden = false;
      champ.setAttribute("aria-expanded", "true");
      choisi = -1;
    }

    champ.addEventListener("input", () => {
      const q = champ.value.trim();
      clearTimeout(minuterie);
      if (!q) { fermer(); return; }
      minuterie = setTimeout(async () => {
        derniere = q;
        try {
          const rep = await fetch(`${adresse}?q=${encodeURIComponent(q)}`, { headers: { Accept: "application/json" } });
          if (!rep.ok) return;
          const donnees = await rep.json();
          if (derniere === q) afficher(donnees.resultats, q);
        } catch (e) { /* sans réseau : le bouton Chercher fonctionne toujours */ }
      }, 120);
    });

    champ.addEventListener("keydown", (e) => {
      const items = boite.querySelectorAll("li[role=option]");
      if (boite.hidden || !items.length) return;
      if (e.key === "ArrowDown") { e.preventDefault(); surligner((choisi + 1) % items.length); }
      else if (e.key === "ArrowUp") { e.preventDefault(); surligner((choisi - 1 + items.length) % items.length); }
      else if (e.key === "Enter" && choisi >= 0) { e.preventDefault(); window.location = items[choisi].querySelector("a").href; }
      else if (e.key === "Escape") { fermer(); }
    });
    // Clic sur une proposition : quelle que soit la durée de l'appui (souris, pavé tactile, doigt), la liste reste
    // ouverte et la page s'ouvre. Sans cela, la liste se fermait 150 ms après que le champ perdait le focus, et un
    // appui un peu long tombait dans le vide.
    let appui = null;
    boite.addEventListener("pointerdown", (e) => {
      const lien = e.target.closest("a");
      if (!lien || e.button !== 0) return;
      appui = lien;
      e.preventDefault();  // le champ garde le focus : la liste ne se ferme pas pendant l'appui
    });
    boite.addEventListener("mousedown", (e) => { if (e.target.closest("a")) e.preventDefault(); });
    boite.addEventListener("pointerup", (e) => {
      const lien = e.target.closest("a");
      if (lien && lien === appui) window.location = lien.href;
      appui = null;
    });
    boite.addEventListener("pointercancel", () => { appui = null; });
    champ.addEventListener("blur", () => setTimeout(() => { if (!appui) fermer(); }, 150));
    champ.addEventListener("focus", () => { if (champ.value.trim() && boite.children.length) { boite.hidden = false; } });
  });
})();
