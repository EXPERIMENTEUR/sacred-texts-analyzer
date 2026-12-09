# -*- coding: ascii -*-
"""Liste les mots a majuscule du texte qui ne sont pas deja couverts par les motifs (candidats a des noms propres).
Usage : python candidats_noms.py fichier.json [--langue en] [--max 200]
Regle fixee d'avance : un candidat est un mot a majuscule initiale dont la forme en minuscules n'apparait jamais dans le texte
et qui n'est pas deja dans une entite reconnue. Le tri se fait par frequence sur tout le texte, sans tenir compte du chapitre."""
import argparse, json
from collections import Counter
import spacy
from anomalies import paragraphes, PATTERNS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fichier")
    ap.add_argument("--langue", default="en")
    ap.add_argument("--max", type=int, default=200, dest="maximum")
    a = ap.parse_args()
    paras = [p for _, p in paragraphes(a.fichier)]
    nlp = spacy.blank(a.langue)
    ruler = nlp.add_pipe("entity_ruler")
    with open(PATTERNS, encoding="utf-8") as f:
        ruler.add_patterns([json.loads(l) for l in f if l.strip()])
    minuscules, majuscules, contexte = set(), Counter(), {}
    for doc in nlp.pipe(paras, batch_size=200):
        pris = {t.i for e in doc.ents for t in e}
        for t in doc:
            if not t.is_alpha:
                continue
            if t.text.islower():
                minuscules.add(t.text)
            elif t.text[0].isupper() and t.text[1:].islower() and t.i not in pris:
                majuscules[t.text] += 1
                contexte.setdefault(t.text, doc[max(0, t.i - 4):t.i + 4].text)
    cands = [(m, n) for m, n in majuscules.most_common() if m.lower() not in minuscules]
    sortie = ["Fichier : %s ; %d paragraphes ; %d candidats (forme minuscule absente du texte)" % (a.fichier, len(paras), len(cands)),
              "mot | occurrences dans tout le texte | finit par -el | contexte"]
    for m, n in cands[:a.maximum]:
        fin = "oui" if m.lower().endswith(("el", "\u00eal", "\u00e9l")) else "non"
        sortie.append("%s | %d | %s | %s" % (m, n, fin, contexte[m].replace("\n", " ")))
    with open("candidats_noms_rapport.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(sortie) + "\n")
    print(sortie[0].encode("ascii", "replace").decode())
    print("Rapport complet : candidats_noms_rapport.txt")


if __name__ == "__main__":
    main()
