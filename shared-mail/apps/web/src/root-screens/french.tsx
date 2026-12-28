import { plainRootScreens } from "@/root-screens";
import type { RootTexts } from "@/root-screens";

const FRENCH: RootTexts = {
  lang: "fr",
  dir: "ltr",
  missingChunkTitle: "L’application a été mise à jour",
  missingChunk: "Rechargez la page pour charger la dernière version.",
  reload: "Recharger",
  errorTitle: "Une erreur est survenue",
  errorDescription: "La page n’a pas pu se charger. Réessayez dans un instant.",
  retry: "Réessayer",
  errorDetails: "Détails",
  notFound: "Page introuvable",
  notFoundDescription: "Cette adresse ne correspond à aucune page.",
  home: "Retour à l’accueil",
  starterEyebrow: "Bienvenue",
  starterHint: ({ file }) => <>Modifiez {file} pour personnaliser l’application.</>,
};

export default {
  ...plainRootScreens,
  resolveLocale: () => "fr",
  texts: () => FRENCH,
};
