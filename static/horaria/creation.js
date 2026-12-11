// Création rapide d'un établissement : n'affiche que ce qui concerne le type choisi et montre ce qui sera créé.
(function () {
  const form = document.getElementById("creation");
  if (!form) return;
  const reglages = JSON.parse(document.getElementById("reglages-types").textContent);
  const abreges = JSON.parse(document.getElementById("abreges").textContent);
  const champ = (id) => document.getElementById(id);
  const liste = (texte) => [...new Set((texte || "").split(/[,;\n]/).map((x) => x.trim()).filter(Boolean))];
  let dejaChoisi = form.querySelector("input[name=type]:checked")?.value;

  function typeChoisi() { return form.querySelector("input[name=type]:checked")?.value || "lycee"; }

  function cochees(type, quoi) {
    return [...form.querySelectorAll(`input[name="${type}-${quoi}"]:checked`)].map((c) => c.value);
  }

  function classes(type) {
    const r = reglages[type];
    const niveaux = cochees(type, "niveaux");
    const aFilieres = form.querySelector(`input[name="${type}-filieres"]`) !== null;
    const filieres = aFilieres ? [...cochees(type, "filieres"), ...liste(champ("id_autres_filieres").value)] : [];
    const groupes = r.groupes ? Math.max(1, parseInt(champ("id_groupes").value, 10) || 1) : 1;
    const noms = [];
    for (const n of niveaux) {
      if (aFilieres && filieres.length) {
        for (const f of filieres) noms.push(type === "superieur" ? `${f} ${abreges[n]}` : `${abreges[n] || n} ${f}`);
      } else if (groupes > 1) {
        for (let g = 1; g <= groupes; g++) noms.push(`${n} ${g}`);
      } else noms.push(n);
    }
    return [...new Set([...noms, ...liste(champ("id_autres_classes").value)])];
  }

  function majApercu() {
    const type = typeChoisi();
    const noms = classes(type);
    const matieres = cochees(type, "matieres").length + liste(champ("id_autres_matieres").value).length;
    const salles = parseInt(champ("id_nb_salles").value, 10) || 0;
    champ("nb-classes").textContent = noms.length ? `${noms.length} classe${noms.length > 1 ? "s" : ""} :` : "Aucune classe pour l'instant.";
    champ("liste-classes").textContent = noms.slice(0, 18).join(", ") + (noms.length > 18 ? "…" : "");
    champ("resume").textContent = `Seront créés : ${noms.length} classes, ${matieres} matières, ${salles} salles.`;
  }

  function majType(changement) {
    const type = typeChoisi();
    form.querySelectorAll(".selon-type").forEach((bloc) => { bloc.hidden = bloc.dataset.type !== type; });
    const r = reglages[type];
    champ("champ-groupes").hidden = !r.groupes;
    champ("champ-filieres").hidden = !form.querySelector(`input[name="${type}-filieres"]`);
    if (changement && type !== dejaChoisi) {  // horaires et salles proposés pour ce type
      champ("id_heure_debut").value = r.debut;
      champ("id_heure_fin").value = r.fin;
      champ("id_samedi").checked = r.samedi;
      champ("id_nb_salles").value = r.salles;
      dejaChoisi = type;
    }
    majApercu();
  }

  form.addEventListener("change", (e) => (e.target.name === "type" ? majType(true) : majApercu()));
  form.addEventListener("input", majApercu);
  majType(false);
})();
