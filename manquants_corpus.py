# -*- coding: ascii -*-
"""Rapport par corpus : densite d'entites reconnues et noms propres frequents NON couverts par les motifs.
Ne modifie aucun fichier. Usage : python manquants_corpus.py [dossier_donnees]  -> ecrit manquants_rapport.txt"""
import json, os, re, sys
from collections import Counter, defaultdict
import spacy

DONNEES = (sys.argv[1] if len(sys.argv) > 1 else "../sacred-texts-json").rstrip("/\\")
MOTIFS = os.path.join(DONNEES, "patterns_religieux.jsonl")
nlp = spacy.blank("en")
ruler = nlp.add_pipe("entity_ruler")
ruler.from_disk(MOTIFS)
CUSTOM = set(json.loads(l)["label"] for l in open(MOTIFS, encoding="utf-8-sig") if l.strip())
IGNORER = {"notes", "note", "texte_quiche", "quiche", "commentary", "footnotes", "license", "edition", "work",
           "title", "titre", "translator", "source", "sources"}
FICHIERS_IGNORES = {"metadonnees_corpus.json", "popol_vuh_complete_ocr.json"}

def chaines(o):
    if isinstance(o, str):
        if len(o) > 30:
            yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            if k not in IGNORER:
                for s in chaines(v):
                    yield s
    elif isinstance(o, list):
        for v in o:
            for s in chaines(v):
                yield s

groupes = defaultdict(list)
for racine, _, fichiers in os.walk(DONNEES):
    if ".git" in racine.split(os.sep):
        continue
    for nom in sorted(fichiers):
        if not nom.endswith(".json") or nom in FICHIERS_IGNORES:
            continue
        chemin = os.path.join(racine, nom)
        rel = os.path.relpath(chemin, DONNEES)
        cle = rel.split(os.sep)[0] if os.sep in rel else nom
        groupes[cle].append(chemin)

SEP = ".!?:;\"'()[]"
sortie = []
for cle in sorted(groupes):
    textes = []
    for chemin in groupes[cle]:
        try:
            with open(chemin, "r", encoding="utf-8-sig") as f:
                textes.extend(chaines(json.load(f)))
        except Exception as e:
            sortie.append("!! %s illisible : %s" % (chemin, e))
    if not textes:
        continue
    morceaux, cur = [], ""
    for t in textes:
        if len(cur) + len(t) > 90000:
            morceaux.append(cur)
            cur = ""
        cur += t + "\n"
    morceaux.append(cur)
    nb_mots, nb_ent = 0, 0
    cap, bas = Counter(), Counter()
    for doc in nlp.pipe(morceaux):
        couverts = set()
        for e in doc.ents:
            if e.label_ in CUSTOM:
                nb_ent += 1
                couverts.update(range(e.start, e.end))
        prec = ""
        for t in doc:
            if t.is_space:
                continue
            if t.is_alpha:
                nb_mots += 1
                if t.text.islower():
                    bas[t.text.lower()] += 1
                elif t.text[0].isupper() and t.i not in couverts and len(t.text) >= 3 and prec and prec[-1] not in SEP and not t.is_stop:
                    cap[t.text] += 1
            prec = t.text
    cand = [(k, v) for k, v in cap.most_common() if v >= 3 and bas[k.lower()] < v]
    sortie.append("=== %s : %d fichier(s), %d mots, %d entites reconnues (%.1f pour 1000 mots)" % (
        cle, len(groupes[cle]), nb_mots, nb_ent, 1000.0 * nb_ent / max(nb_mots, 1)))
    sortie.append("    Candidats (majuscule, hors debut de phrase, non couverts, >= 3 fois) : " +
                  (", ".join("%s %d" % kv for kv in cand[:60]) or "aucun"))
rapport = "\n".join(sortie)
open("manquants_rapport.txt", "w", encoding="utf-8").write(rapport + "\n")
print(rapport)
