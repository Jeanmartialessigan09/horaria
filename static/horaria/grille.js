// Grille modifiable : un clic sur une case vide ouvre « Ajouter un cours » avec le jour et l'heure déjà remplis.
(function () {
  const semaine = document.querySelector(".semaine[data-ajout]");
  if (!semaine || !semaine.dataset.ajout) return;
  const debut = Number(semaine.dataset.debut), etendue = Number(semaine.dataset.etendue);
  const deux = (n) => String(n).padStart(2, "0");

  function heureSous(jour, y) {
    const r = jour.getBoundingClientRect();
    const m = debut + Math.max(0, Math.min(1, (y - r.top) / r.height)) * etendue;
    const arrondi = Math.floor(m / 30) * 30;  // à la demi-heure
    return `${deux(Math.floor(arrondi / 60))}:${deux(arrondi % 60)}`;
  }

  semaine.querySelectorAll(".jour[data-jour]").forEach((jour) => {
    const bulle = document.createElement("span");
    bulle.className = "bulle-ajout";
    bulle.hidden = true;
    jour.appendChild(bulle);
    jour.addEventListener("mousemove", (e) => {
      if (e.target !== jour && e.target !== bulle) { bulle.hidden = true; return; }
      const r = jour.getBoundingClientRect();
      const h = heureSous(jour, e.clientY);
      const [hh, mm] = h.split(":").map(Number);
      bulle.style.top = `${((hh * 60 + mm - debut) / etendue) * 100}%`;
      bulle.textContent = `+ ${h}`;
      bulle.hidden = false;
    });
    jour.addEventListener("mouseleave", () => { bulle.hidden = true; });
    jour.addEventListener("click", (e) => {
      if (e.target !== jour && e.target !== bulle) return;  // clic sur un cours : son propre lien
      const sep = semaine.dataset.ajout.includes("?") ? "&" : "?";
      window.location = `${semaine.dataset.ajout}${sep}jour=${jour.dataset.jour}&debut=${heureSous(jour, e.clientY)}`;
    });
  });
})();
