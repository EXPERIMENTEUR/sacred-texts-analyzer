# -*- coding: ascii -*-
"""Test de H003 (registre) : part des mentions de noms d'anges (CELESTIAL_BEING, NEGATIVE_ENTITY) dans les chapitres 6 a 16.
Usage : python test_h003.py (depuis streamlit-app). Ecrit h003_rapport.txt. Le critere est celui de la fiche H003, non modifie."""
import json, os
from collections import Counter
import spacy

ICI = os.path.dirname(os.path.abspath(__file__))
DONNEES = os.path.join(ICI, "..", "sacred-texts-json")
LABELS = ("CELESTIAL_BEING", "NEGATIVE_ENTITY")

with open(os.path.join(DONNEES, "enoch", "Enoch_complete.json"), encoding="utf-8-sig") as f:
    chapitres = json.load(f)
nlp = spacy.blank("en")
ruler = nlp.add_pipe("entity_ruler")
with open(os.path.join(DONNEES, "patterns_religieux.jsonl"), encoding="utf-8") as f:
    ruler.add_patterns([json.loads(l) for l in f if l.strip()])
par_chap, formes = Counter(), Counter()
for ch in chapitres:
    for e in nlp(ch["text"]).ents:
        if e.label_ in LABELS:
            par_chap[int(ch["chapter"])] += 1
            formes[(e.text, e.label_)] += 1
total = sum(par_chap.values())
dedans = sum(n for c, n in par_chap.items() if 6 <= c <= 16)
part = dedans / total if total else 0.0
verdict = "PREDICTION NON REFUTEE (part > 50 %)" if part > 0.5 else "PREDICTION REFUTEE (part <= 50 %)"
sortie = ["H003 : mentions de noms d'anges (CELESTIAL_BEING, NEGATIVE_ENTITY), Livre d'Henoch, %d chapitres" % len(chapitres),
          "Total : %d mentions ; chapitres 6 a 16 : %d mentions ; part = %.1f %%" % (total, dedans, 100 * part),
          "Verdict : " + verdict,
          "Mentions par chapitre (chapitres non listes : 0) :",
          ", ".join("%d:%d" % (c, par_chap[c]) for c in sorted(par_chap)),
          "Formes comptees (nom, categorie, mentions) :"]
for (nom, lab), n in formes.most_common():
    sortie.append("  %s | %s | %d" % (nom, lab, n))
with open("h003_rapport.txt", "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(sortie) + "\n")
for l in sortie[:6]:
    print(l.encode("ascii", "replace").decode())
print("Rapport complet : h003_rapport.txt")
