export const fr = {
  app: {
    title: "Sprint Lab",
    tagline: "Analyse vidéo des départs de sprint",
    disclaimer:
      "Des indications chiffrées avec leur niveau de confiance, pas le verdict d'un entraîneur.",
  },
  nav: { sessions: "Séances", main: "Navigation principale" },
  settings: {
    language: "Langue",
    theme: "Thème",
    themes: { system: "Système", light: "Clair", dark: "Sombre" },
  },
  api: {
    online: "Serveur d'analyse connecté",
    offline: "Serveur d'analyse injoignable",
    hint: "Lancez « uv run sprintlab serve » puis réessayez.",
    retry: "Réessayer",
    retrying: "Nouvelle tentative…",
    error: "Le serveur a refusé la requête",
  },
  sessions: {
    title: "Séances",
    loading: "Chargement des séances…",
    empty: "Aucune séance pour l'instant.",
    emptyHint: "Chaque séance regroupe les départs filmés le même jour.",
    clips_one: "{{count}} départ",
    clips_other: "{{count}} départs",
    noPlace: "Lieu non renseigné",
  },
  status: {
    uploading: "Envoi",
    queued: "En attente",
    running: "Analyse",
    done: "Terminé",
    failed: "Échec",
  },
  notFound: { title: "Page introuvable", back: "Retour aux séances" },
};
