# -*- coding: ascii -*-
"""Detection d'anomalies de concentration d'entites dans un texte (outil exploratoire).

Usage : python anomalies.py fichier.json [--langue en|fr] [--min 5] [--fenetre 0] [--perm 10000] [--graine 12345]

Methode (parametres fixes avant de regarder les resultats) :
 - le texte est decoupe en paragraphes, dans l'ordre du texte ;
 - pour chaque entite presente dans au moins --min paragraphes, on mesure le plus grand nombre de ces
   paragraphes dans une fenetre de W paragraphes consecutifs (statistique de balayage) ;
 - hypothese nulle : les paragraphes contenant l'entite sont repartis au hasard (permutations) ;
 - correction du nombre de tests par Benjamini-Hochberg (q) ;
 - controle negatif : meme analyse apres melange de l'ordre des paragraphes (doit donner ~0 detection).
Un resultat est une piste exploratoire, pas une conclusion : a confirmer par une hypothese enregistree."""
import argparse, json, os, re, sys, unicodedata
from collections import Counter, defaultdict
import numpy as np
import spacy

CATS = ("DEITY", "PROPHET_FIGURE", "NEGATIVE_ENTITY", "SACRED_PLACE", "PEOPLE_GROUP", "CELESTIAL_BEING")
PATTERNS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sacred-texts-json", "patterns_religieux.jsonl")


def cle(nom):
    s = unicodedata.normalize("NFD", nom.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn" and c.isalnum())
    return s[:-1] if s.endswith("s") and len(s) > 3 else s


def etiquette(d, defaut):
    for k in ("chapter", "tablet", "title", "name", "book"):
        if k in d and not isinstance(d[k], (dict, list)):
            return str(d[k])
    return defaut


def sections(x, defaut="0"):
    if isinstance(x, dict):
        if isinstance(x.get("text"), str):
            yield etiquette(x, defaut), x["text"]
        else:
            for k, v in x.items():
                if isinstance(v, (dict, list)):
                    yield from sections(v, str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            if isinstance(v, str):
                yield "%s.%d" % (defaut, i + 1), v
            else:
                yield from sections(v, "%s.%d" % (defaut, i + 1))


def paragraphes(fichier):
    with open(fichier, encoding="utf-8-sig") as f:
        data = json.load(f)
    paras = []
    for lab, texte in sections(data):
        morceaux = [p.strip() for p in re.split(r"\n\s*\n", texte) if p.strip()]
        for j, p in enumerate(morceaux, 1):
            paras.append(("%s:%d" % (lab, j), p))
    return paras


def nul(N, W, k, B, rng):
    hist = np.zeros(k + 1, dtype=np.int64)
    C = max(10, min(2000, 5000000 // (N + 1)))
    fait = 0
    while fait < B:
        c = min(C, B - fait)
        r = rng.random((c, N), dtype=np.float32)
        idx = np.argpartition(r, k - 1, axis=1)[:, :k]
        ind = np.zeros((c, N + 1), dtype=np.int32)
        ind[np.arange(c)[:, None], idx + 1] = 1
        cs = np.cumsum(ind, axis=1, dtype=np.int32)
        mx = (cs[:, W:] - cs[:, :N + 1 - W]).max(axis=1)
        hist += np.bincount(mx, minlength=k + 1)[:k + 1]
        fait += c
    return hist


def balayage(pres, N, W):
    ind = np.zeros(N + 1, dtype=np.int32)
    ind[np.asarray(pres) + 1] = 1
    cs = np.cumsum(ind)
    win = cs[W:] - cs[:N + 1 - W]
    return int(win.max()), int(win.argmax())


def bh(ps):
    m = len(ps)
    ordre = sorted(range(m), key=lambda i: ps[i])
    q = [0.0] * m
    prec = 1.0
    for rang in range(m, 0, -1):
        i = ordre[rang - 1]
        prec = min(prec, ps[i] * m / rang)
        q[i] = prec
    return q


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fichier")
    ap.add_argument("--langue", default="en")
    ap.add_argument("--min", type=int, default=5, dest="minimum")
    ap.add_argument("--fenetre", type=int, default=0)
    ap.add_argument("--perm", type=int, default=10000)
    ap.add_argument("--graine", type=int, default=12345)
    ap.add_argument("--patterns", default=PATTERNS)
    a = ap.parse_args()
    paras = paragraphes(a.fichier)
    N = len(paras)
    if N < 20:
        sys.exit("Trop peu de paragraphes (%d) : structure non reconnue ou texte trop court." % N)
    W = a.fenetre or max(3, round(0.04 * N))
    nlp = spacy.blank(a.langue)
    ruler = nlp.add_pipe("entity_ruler")
    with open(a.patterns, encoding="utf-8") as f:
        ruler.add_patterns([json.loads(l) for l in f if l.strip()])
    presence, formes, cats = defaultdict(set), defaultdict(Counter), defaultdict(Counter)
    for i, doc in enumerate(nlp.pipe([p for _, p in paras], batch_size=200)):
        for e in doc.ents:
            if e.label_ in CATS and cle(e.text):
                c = cle(e.text)
                presence[c].add(i)
                formes[c][e.text] += 1
                cats[c][e.label_] += 1
    tests = [(c, sorted(s)) for c, s in presence.items() if a.minimum <= len(s) < N]
    if not tests:
        sys.exit("Aucune entite presente dans au moins %d paragraphes." % a.minimum)
    m, B = len(tests), a.perm
    rng = np.random.default_rng(a.graine)
    nuls = {k: nul(N, W, k, B, rng) for k in sorted({len(s) for _, s in tests})}
    lignes = []
    for c, s in tests:
        obs, debut = balayage(s, N, W)
        lignes.append((c, len(s), obs, debut, (1 + int(nuls[len(s)][obs:].sum())) / (1 + B)))
    q = bh([l[4] for l in lignes])
    perm = rng.permutation(N)
    ptem = []
    for c, s in tests:
        obs, _ = balayage(perm[np.array(s)], N, W)
        ptem.append((1 + int(nuls[len(s)][obs:].sum())) / (1 + B))
    faux = sum(1 for x in bh(ptem) if x < 0.05)
    retenus = sorted([i for i in range(m) if q[i] < 0.05], key=lambda i: (q[i], lignes[i][4]))
    sortie = ["Fichier : %s" % a.fichier,
              "Paragraphes N=%d, fenetre W=%d, minimum=%d paragraphes, permutations=%d, graine=%d, tests m=%d" % (N, W, a.minimum, B, a.graine, m),
              "Controle negatif (ordre melange) : %d detection(s) a q<0.05 (attendu : environ 0)" % faux]
    if 1.0 / (1 + B) > 0.05 / m:
        sortie.append("ATTENTION : --perm trop petit pour %d tests : aucune detection possible apres correction." % m)
    sortie.append("Detections (q<0.05) : %d" % len(retenus))
    sortie.append("entite | categorie | paragraphes | dans la fenetre (attendu) | de ... a ... | p | q")
    for i in retenus:
        c, k, obs, debut, p = lignes[i]
        nom = formes[c].most_common(1)[0][0]
        cat = cats[c].most_common(1)[0][0]
        fin = min(debut + W, N) - 1
        sortie.append("%s | %s | %d | %d (%.1f) | %s ... %s | %.5f | %.5f" % (nom, cat, k, obs, k * W / N, paras[debut][0], paras[fin][0], p, q[i]))
    with open("anomalies_rapport.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(sortie) + "\n")
    for l in sortie[:6 + min(len(retenus), 15)]:
        print(l.encode("ascii", "replace").decode())
    print("Rapport complet : anomalies_rapport.txt")


if __name__ == "__main__":
    main()
