// Choix du directeur : n'affiche que les champs du choix coché (nouveau compte ou compte existant).
(function () {
  document.querySelectorAll(".choix-directeur").forEach((bloc) => {
    const montrer = () => {
      const choix = bloc.querySelector("input[type=radio]:checked")?.value || "nouveau";
      bloc.querySelectorAll(".bloc-directeur").forEach((b) => { b.hidden = b.dataset.choix !== choix; });
    };
    bloc.querySelectorAll("input[type=radio]").forEach((r) => r.addEventListener("change", montrer));
    montrer();
  });
})();
